import asyncio
import logging
from typing import Any
from homeassistant.components.vacuum import (
    Segment,
    StateVacuumEntity,
    VacuumEntityFeature,
    VacuumActivity,
)

import voluptuous as vol
from homeassistant.core import callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_platform
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.entity import DeviceInfo

from .service.model.map_with_zones import MapWithZones
from .service.websocket_service import WebSocketService
from .const import (
    DOMAIN,
    CONF_ID_TOKEN,
    ORBITAL_HOST,
    COMPANION_HOST,
    CONF_MARKET,
    DEFAULT_MARKET,
    SUPPORTED_MARKETS,
)
from .service.robot_service import RobotsService
from .api.robots_api_client import RobotsApiClient
from .api.websocket_client import KoboldWebSocketClient
from .api.profile_api_client import ProfileApiClient
from .service.profile_service import ProfileService

_LOGGER = logging.getLogger(__name__)


SERVICE_CLEAN_ZONE = 'clean_zone'
SERVICE_CLEAN_MAP = 'clean_map'


MAPS_RETRY_DELAYS = (60, 120, 300, 600)  # Segundos entre reintentos de mapas


async def _async_load_maps(robots_service, id_token, robot_id):
    """Descarga los mapas y zonas de un robot.

    Devuelve la lista de MapWithZones y si se descargó todo (mapas y zonas).
    Si algo falla, el segundo valor es False para que la entidad lo reintente
    más tarde en lugar de quedarse sin zonas.
    """
    map_with_zones_list = []
    try:
        maps = await robots_service.get_robot_map(id_token, robot_id)
    except Exception as e:
        _LOGGER.warning(f"Error getting maps for robot {robot_id}: {e}")
        return [], False

    if not maps:
        _LOGGER.info(f"No maps found for robot {robot_id}, continuing without maps")
        return [], True

    for robot_map in maps:
        # Obtener las zonas para cada mapa
        try:
            zones = await robots_service.get_zones_by_floor_plan(id_token, robot_map.floorplan_uuid)
        except Exception as e:
            _LOGGER.warning(f"Error getting zones for map {robot_map.floorplan_uuid}: {e}")
            # Agregar el mapa sin zonas
            zones = None
        map_with_zones_list.append(MapWithZones(map=robot_map, zones=zones))
    # Si faltan zonas de algún mapa también se reintenta más tarde
    return map_with_zones_list, all(mwz.zones is not None for mwz in map_with_zones_list)


async def async_setup_entry(hass, entry, async_add_entities):
    """Configura la entidad de aspiradora basada en una entrada de configuración."""
    entry_data = hass.data[DOMAIN][entry.entry_id]
    config = entry_data["config"]
    runtime = entry_data.setdefault("runtime", {})

    id_token = config[CONF_ID_TOKEN]

    market_key = config.get(CONF_MARKET, DEFAULT_MARKET)
    market_settings = SUPPORTED_MARKETS.get(
        market_key, SUPPORTED_MARKETS[DEFAULT_MARKET]
    )
    accept_language = market_settings["accept_language"]

    session = async_get_clientsession(hass)

    robots_service = runtime.get("robots_service")
    if not robots_service:
        robots_api_client = RobotsApiClient(
            session, token=id_token, host=ORBITAL_HOST
        )
        robots_service = RobotsService(robots_api_client)
        runtime["robots_service"] = robots_service

    profile_service = runtime.get("profile_service")
    if not profile_service:
        profile_api_client = ProfileApiClient(
            session, host=COMPANION_HOST, language=accept_language
        )
        profile_service = ProfileService(profile_api_client)
        runtime["profile_service"] = profile_service

    robots_state = runtime.setdefault("robots", {})
    # Los robots se obtienen en __init__.async_setup_entry; solo se consultan
    # aquí si, por algún motivo, no están disponibles todavía.
    if robots_state:
        robots = [
            estado["robot"] for estado in robots_state.values() if estado.get("robot")
        ]
    else:
        robots = await robots_service.get_all_robots(id_token)

    entities = []

    for robot in robots:
        map_with_zones_list, maps_loaded = await _async_load_maps(
            robots_service, id_token, robot.id
        )

        # Siempre añadimos la entidad, incluso sin mapas o zonas
        robot_state = robots_state.setdefault(robot.id, {})
        robot_state["robot"] = robot
        robot_state.setdefault("battery_level", None)
        robot_state.setdefault("is_charging", False)
        robot_state.setdefault("bag_status", None)

        entities.append(KoboldVacuumEntity(
            hass,
            entry.entry_id,
            robot,
            robots_service,
            profile_service,
            session,
            id_token,
            map_with_zones_list,
            accept_language,
            maps_loaded,
        ))

    async_add_entities(entities, update_before_add=True)

    # Registrar servicios personalizados después de haber añadido las entidades
    try:
        platform = entity_platform.async_get_current_platform()
        
        # Modificamos la forma de registrar servicios para evitar problemas de esquema
        platform.async_register_entity_service(
            SERVICE_CLEAN_ZONE,
            {
                vol.Required('zones_uuid'): cv.string,
            },
            'async_clean_zone'
        )

        platform.async_register_entity_service(
            SERVICE_CLEAN_MAP,
            {
                vol.Required('map_uuid'): cv.string,
            },
            'async_clean_map'
        )
        _LOGGER.debug("Successfully registered custom vacuum services")
    except Exception as e:
        _LOGGER.error(f"Error registering custom services: {e}")


class KoboldVacuumEntity(StateVacuumEntity):
    """Representa una aspiradora Kobold."""

    def __init__(
        self,
        hass,
        entry_id,
        robot,
        robots_service,
        profile_service,
        session,
        id_token,
        map_with_zones_list,
        accept_language,
        maps_loaded=True,
    ):
        self.hass = hass
        self._entry_id = entry_id
        # Almacena los mapas y zonas del robot
        self.map_with_zones_list = map_with_zones_list
        # False si la descarga de mapas falló al arrancar: se reintenta en
        # segundo plano y, mientras tanto, no se comparan las zonas.
        self._maps_loaded = maps_loaded
        self._maps_retry_task = None
        self._robot = robot
        self._robots_service = robots_service
        self._profile_service = profile_service
        self._id_token = id_token
        self._attr_name = robot.name
        self._attr_unique_id = robot.id
        self._attr_supported_features = (
            VacuumEntityFeature.START
            | VacuumEntityFeature.PAUSE
            | VacuumEntityFeature.RETURN_HOME
            | VacuumEntityFeature.STATE
            | VacuumEntityFeature.STATUS
            | VacuumEntityFeature.STOP
            # | VacuumEntityFeature.CLEAN_SPOT
            | VacuumEntityFeature.FAN_SPEED
            | VacuumEntityFeature.LOCATE
            | VacuumEntityFeature.MAP
            | VacuumEntityFeature.CLEAN_AREA
        )

        # Por defecto, establecemos la actividad como IDLE
        self._attr_activity = VacuumActivity.IDLE
        self._attr_status = None

        self._attr_fan_speed_list = ['auto', 'eco', 'turbo']
        self._attr_fan_speed = 'auto'
        self._ultimo_error: str | None = None
        self._errores_detallados: list[dict[str, Any]] = []
        self._accept_language = accept_language

        runtime = hass.data[DOMAIN][entry_id].setdefault("runtime", {})
        robots_state = runtime.setdefault("robots", {})
        self._robot_state = robots_state.setdefault(robot.id, {"robot": robot})
        self._robot_state["robot"] = robot
        self._is_charging = self._robot_state.get("is_charging", False)

        # Inicializar el servicio WebSocket y pasar self como entidad
        self.websocket_service = WebSocketService(
            KoboldWebSocketClient(
                hass,
                session,
                id_token,
                robot.id,
                self,
                profile_service.login,
                self._accept_language,
            )
        )

    async def async_added_to_hass(self):
        """Se llama cuando la entidad ha sido agregada a hass."""
        # Llamar al método de la clase base
        await super().async_added_to_hass()
        self._check_segments_changed()
        if not self._maps_loaded:
            self._maps_retry_task = self.hass.loop.create_task(
                self._async_retry_load_maps()
            )
        # Iniciar el cliente WebSocket
        self.hass.loop.create_task(self.websocket_service.start())

    async def async_will_remove_from_hass(self):
        """Se llama cuando la entidad está a punto de ser removida."""
        if self._maps_retry_task:
            self._maps_retry_task.cancel()
        await self.websocket_service.stop()
        await super().async_will_remove_from_hass()

    async def _async_retry_load_maps(self):
        """Reintenta descargar los mapas si fallaron al arrancar."""
        attempt = 0
        while not self._maps_loaded:
            delay = MAPS_RETRY_DELAYS[min(attempt, len(MAPS_RETRY_DELAYS) - 1)]
            attempt += 1
            await asyncio.sleep(delay)
            map_with_zones_list, loaded = await _async_load_maps(
                self._robots_service, self._id_token, self._robot.id
            )
            if map_with_zones_list:
                self.map_with_zones_list = map_with_zones_list
            if not loaded:
                if map_with_zones_list:
                    self.async_write_ha_state()
                continue
            self.map_with_zones_list = map_with_zones_list
            self._maps_loaded = True
            _LOGGER.info("Maps loaded for robot %s after retry", self._robot.id)
            self._check_segments_changed()
            self.async_write_ha_state()

    @property
    def activity(self):
        """Devuelve la actividad actual de la aspiradora usando VacuumActivity."""
        return self._attr_activity

    @property
    def status(self):
        """Devuelve el estado detallado de la aspiradora."""
        if self._attr_activity == VacuumActivity.CLEANING and self.available_commands and self.available_commands.pause:
            return "Pausar"
        elif self._attr_activity == VacuumActivity.PAUSED and self.available_commands and self.available_commands.return_to_base:
            return "Enviar a la Base"
        return self._attr_status

    @property
    def icon(self):
        """Define el icono predeterminado de la aspiradora."""
        return "mdi:robot-vacuum-variant"

    @property
    def device_info(self) -> DeviceInfo:
        """Devuelve la información del dispositivo para enlazar sensores auxiliares."""
        identificador = self._robot.serial or self._robot.id
        fabricante = getattr(self._robot, 'vendor', None) or "Kobold"
        return DeviceInfo(
            identifiers={(DOMAIN, identificador)},
            manufacturer=fabricante,
            model=getattr(self._robot, 'model_name', None),
            name=self._robot.name,
            sw_version=getattr(self._robot, 'firmware', None),
        )

    @property
    def available_commands(self):
        """Devuelve los comandos disponibles para el robot."""
        return getattr(self, "_attr_available_commands", None)

    @property
    def fan_speed(self):
        """Devuelve los comandos disponibles para el robot."""
        return getattr(self, "_attr_fan_speed", 'auto')

    @property
    def bag_status(self):
        """Devuelve el estado de la bolsa de la aspiradora."""
        return getattr(self, "_attr_bag_status", None)

    @property
    def extra_state_attributes(self):
        """Devuelve los atributos de estado adicionales de la aspiradora."""
        attributes: dict[str, Any] = {}

        if self._ultimo_error:
            attributes['ultimo_error'] = self._ultimo_error
        if self._errores_detallados:
            attributes['errores_detallados'] = self._errores_detallados

        bag_status = getattr(self, "_attr_bag_status", None)
        if bag_status:
            attributes['bag_status'] = bag_status

        if self.map_with_zones_list:
            # 1) maps: map_id → map_name
            attributes['maps'] = {}
            # 2) zones: map_name → lista de zonas
            attributes['zones'] = {}

            for mwz in self.map_with_zones_list:
                mapa = mwz.map
                # Necesitamos al menos el floorplan_uuid para identificar el mapa
                if not (mapa and hasattr(mapa, 'floorplan_uuid')):
                    continue

                map_id = mapa.floorplan_uuid
                # Si el nombre viene vacío mostramos el UUID para no perder el mapa
                map_name = getattr(mapa, 'name', None) or map_id

                # 1) rellenamos maps con todos los mapas disponibles
                attributes['maps'][map_id] = map_name

                # 2) rellenamos zones usando el nombre visible
                zone_list: list[dict[str, Any]] = []
                for zone in getattr(mwz, 'zones', []) or []:
                    z = {'zone_uuid': zone.track_uuid}
                    if getattr(zone, 'name', None):
                        z['name'] = zone.name
                    zone_list.append(z)

                attributes['zones'][map_name] = zone_list

        return attributes

    async def async_start(self):
        """Inicia o reanuda la limpieza sin mapas (limpieza general)."""
        if self.available_commands:
            if self.available_commands.start:
                # Iniciar limpieza sin un mapa específico (pasando None)
                await self._robots_service.start_cleaning(
                    self._id_token, self._robot.id, self.fan_speed, None
                )
            elif self.available_commands.resume:
                await self._robots_service.resume_cleaning(
                    self._id_token, self._robot.serial
                )
        else:
            _LOGGER.warning("Start command is not available for the robot.")

    async def async_locate(self):
        """Buscar el robot."""
        await self._robots_service.find_me(self._id_token, self._robot.serial)

    # async def async_clean_spot(self):
    #  _LOGGER.info("Start command is not available for the robot.")

    async def async_set_fan_speed(self, fan_speed: str):
        self._attr_fan_speed = fan_speed

    async def async_stop(self):
        """Detiene la limpieza."""
        if self.available_commands and self.available_commands.pause:
            await self._robots_service.pause_cleaning(self._id_token, self._robot.serial)
        else:
            _LOGGER.warning("Pause command is not available for the robot.")

    async def async_pause(self):
        """Pausa la limpieza."""
        if self.available_commands and self.available_commands.pause:
            await self._robots_service.pause_cleaning(self._id_token, self._robot.serial)
        else:
            _LOGGER.warning("Pause command is not available for the robot.")

    async def async_return_to_base(self, **kwargs):
        """Envía la aspiradora a la base."""
        if self.available_commands:
            if self.available_commands.return_to_base:
                await self._robots_service.send_to_base(self._id_token, self._robot.serial)
            elif self.available_commands.pause:
                await self._robots_service.pause_cleaning(self._id_token, self._robot.serial)
                await asyncio.sleep(2)
                await self._robots_service.send_to_base(self._id_token, self._robot.serial)
            else:
                _LOGGER.warning(
                    "Return to base command is not available for the robot.")
        else:
            _LOGGER.warning(
                "Return to base command is not available for the robot.")



    async def async_clean_zone(self, zones_uuid):
        """Inicia la limpieza de una o varias zonas específicas."""
        if self.available_commands and self.available_commands.start:
            # Convertir zone_uuid en una lista si es un string
            zone_uuids = [zones_uuid.strip() for zones_uuid in zones_uuid.split(',')] if isinstance(zones_uuid, str) else [zones_uuid]
            
            # Verificar que tenemos al menos una zona
            if not zone_uuids:
                _LOGGER.error("No se especificó ninguna zona para limpiar")
                return
                
            # Buscar las zonas y verificar que pertenezcan al mismo mapa
            found_zones = []
            parent_map = None
            
            for map_with_zones in self.map_with_zones_list:
                if not map_with_zones.zones:
                    continue
                    
                # Verificamos las zonas de este mapa
                for zone in map_with_zones.zones:
                    if zone.track_uuid in zone_uuids:
                        if parent_map is None:
                            # Primera zona encontrada, establecemos el mapa padre
                            parent_map = map_with_zones.map
                            found_zones.append(zone)
                        elif parent_map.floorplan_uuid == map_with_zones.map.floorplan_uuid:
                            # La zona es del mismo mapa, la agregamos
                            found_zones.append(zone)
                        else:
                            # La zona pertenece a otro mapa, lo reportamos como error
                            _LOGGER.error(
                                f"La zona {zone.track_uuid} pertenece a un mapa diferente. "
                                f"Todas las zonas deben pertenecer al mismo mapa."
                            )
            
            # Verificar si encontramos al menos una zona
            if not found_zones:
                _LOGGER.warning(f"No se encontraron las zonas con UUID: {zone_uuids}")
                return
                
            # Verificar si hay zonas que no se encontraron
            found_uuids = [zone.track_uuid for zone in found_zones]
            missing_uuids = [uuid for uuid in zone_uuids if uuid not in found_uuids]
            if missing_uuids:
                _LOGGER.warning(f"No se encontraron las siguientes zonas: {missing_uuids}")
            
            # Iniciar la limpieza con las zonas encontradas
            if parent_map and found_zones:
                _LOGGER.info(f"Iniciando limpieza de {len(found_zones)} zonas en el mapa {parent_map.name}")
                await self._robots_service.start_cleaning(
                    self._id_token, self._robot.id, self.fan_speed, 
                    MapWithZones(map=parent_map, zones=found_zones)
                )
        else:
            _LOGGER.warning("El comando de inicio no está disponible para el robot.")


    async def async_clean_map(self, map_uuid):
        """Inicia la limpieza de un mapa específico."""
        if self.available_commands and self.available_commands.start:
            # Buscar el mapa correspondiente al map_uuid
            selected_map_with_zones = None
            
            for map_with_zones in self.map_with_zones_list:
                if map_with_zones.map.floorplan_uuid == map_uuid:
                    selected_map_with_zones = map_with_zones
                    break
                    
            if selected_map_with_zones:
                _LOGGER.info(f"Iniciando limpieza con mapa específico: {map_uuid}")
                # Iniciar la limpieza usando el mapa seleccionado
                await self._robots_service.start_cleaning(
                    self._id_token, self._robot.id, self.fan_speed, MapWithZones(map=selected_map_with_zones.map, zones=None)
                )
            else:
                _LOGGER.warning(f"Map with UUID {map_uuid} not found.")
        else:
            _LOGGER.warning("Start command is not available for the robot.")

    def _build_segments(self) -> list[Segment]:
        """Convert the zones of every map into Home Assistant segments."""
        segments = []
        for mwz in self.map_with_zones_list:
            if not mwz.zones:
                continue
            group = getattr(mwz.map, "name", None) or mwz.map.floorplan_uuid
            for zone in mwz.zones:
                # Skip no-go zones
                if zone.type == "no-go":
                    continue
                name = getattr(zone, "name", None) or f"Zone {zone.track_uuid[:8]}"
                segments.append(Segment(id=zone.track_uuid, name=name, group=group))
        return segments

    @callback
    def _check_segments_changed(self) -> None:
        """Raise a repair issue if the zones no longer match the mapped ones."""
        last_seen = self.last_seen_segments
        if last_seen is None:
            return
        # The maps could not be downloaded yet: the zones are unknown, not gone
        if not self._maps_loaded:
            return
        # Avoid false alarms when the zones of a map could not be fetched
        if any(mwz.zones is None for mwz in self.map_with_zones_list):
            return
        if {s.id for s in last_seen} != {s.id for s in self._build_segments()}:
            self.async_create_segments_issue()

    async def async_get_segments(self) -> list[Segment]:
        """Return the cleanable zones."""
        return self._build_segments()

    async def async_clean_segments(self, segment_ids: list[str], **kwargs: Any) -> None:
        """Clean the given zones."""
        if not (self.available_commands and self.available_commands.start):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="cannot_start_cleaning"
            )

        wanted = set(segment_ids)
        found_ids: set[str] = set()  # requested zones that exist
        map_ids: set[str] = set()  # maps those zones belong to
        for mwz in self.map_with_zones_list:
            for zone in mwz.zones or []:
                if zone.track_uuid in wanted:
                    found_ids.add(zone.track_uuid)
                    map_ids.add(mwz.map.floorplan_uuid)

        missing = wanted - found_ids
        if missing:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="zones_missing",
                translation_placeholders={"zones": ", ".join(sorted(missing))},
            )
        if len(map_ids) > 1:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="zones_multiple_maps"
            )

        await self.async_clean_zone(",".join(segment_ids))
