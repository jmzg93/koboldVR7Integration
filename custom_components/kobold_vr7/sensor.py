"""Sensores auxiliares para la integración Kobold VR7."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE
from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import DeviceInfo, EntityCategory
from homeassistant.helpers.icon import icon_for_battery_level

from .const import (
    DOMAIN,
    SIGNAL_ROBOT_BAG,
    SIGNAL_ROBOT_BATTERY,
)
from .device import robot_device_info

_LOGGER = logging.getLogger(__name__)


async def async_setup_entry(hass, entry, async_add_entities):
    """Configura los sensores asociados a una entrada de la integración."""
    runtime = hass.data[DOMAIN][entry.entry_id]["runtime"]
    robots_state: dict[str, dict[str, Any]] = runtime["robots"]

    sensores = []
    for robot_id, estado_robot in robots_state.items():
        robot = estado_robot.get("robot")
        if robot is None:
            _LOGGER.debug("Omitiendo sensor de batería para robot %s sin datos", robot_id)
            continue
        sensores.extend(
            (
                KoboldBatterySensor(hass, robot, estado_robot),
                KoboldBagStatusSensor(hass, robot, estado_robot),
            )
        )

    if sensores:
        async_add_entities(sensores)


class KoboldBatterySensor(SensorEntity):
    """Sensor de batería separado para los robots Kobold."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_device_class = SensorDeviceClass.BATTERY
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hass, robot, estado_robot: dict[str, Any]):
        """Inicializa el sensor de batería."""
        self.hass = hass
        self._robot = robot
        self._robot_state = estado_robot
        self._is_charging = estado_robot.get("is_charging", False)

        self._attr_unique_id = f"{robot.id}_battery"
        # Nombre del sensor sin repetir el nombre del robot porque Home Assistant
        # añadirá automáticamente el nombre del dispositivo cuando
        # ``_attr_has_entity_name`` es verdadero.
        # Aunque los comentarios siguen en español para mantener la consistencia
        # del proyecto, el nombre del sensor se define explícitamente en inglés
        # para que Home Assistant no lo traduzca automáticamente.
        self._attr_name = "Battery"
        self._attr_native_value = estado_robot.get("battery_level")

        self._actualizar_icono()

    async def async_added_to_hass(self):
        """Se suscribe a las actualizaciones del robot al añadirse al sistema."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_ROBOT_BATTERY}_{self._robot.id}",
                self._procesar_actualizacion_bateria,
            )
        )

    def _procesar_actualizacion_bateria(self, nivel: int | None, cargando: bool):
        """Programa una actualización segura para el hilo principal."""
        self.hass.loop.call_soon_threadsafe(
            self._actualizar_estado_desde_evento,
            nivel,
            cargando,
        )

    @callback
    def _actualizar_estado_desde_evento(
        self, nivel: int | None, cargando: bool
    ) -> None:
        """Actualiza el estado de la batería en el bucle de eventos."""
        self._robot_state["battery_level"] = nivel
        self._robot_state["is_charging"] = cargando
        self._attr_native_value = nivel
        self._is_charging = cargando
        self._actualizar_icono()
        self.async_write_ha_state()

    def _actualizar_icono(self):
        """Establece el icono adecuado según el estado de la batería."""
        nivel = self._attr_native_value
        if nivel is None:
            self._attr_icon = "mdi:battery-unknown"
        elif self._is_charging:
            self._attr_icon = "mdi:battery-charging"
        else:
            self._attr_icon = icon_for_battery_level(nivel)

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Devuelve atributos adicionales del sensor."""
        # Atributo adicional también en inglés para evitar traducciones
        # implícitas por parte de Home Assistant.
        return {"charging": self._is_charging}

    @property
    def device_info(self) -> DeviceInfo:
        """Enlaza el sensor con el dispositivo principal de la aspiradora."""
        return robot_device_info(self._robot)


class KoboldBagStatusSensor(SensorEntity):
    """Sensor de estado de la bolsa de la base de carga."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, hass, robot, estado_robot: dict[str, Any]):
        """Inicializa el sensor de estado de la bolsa."""
        self.hass = hass
        self._robot = robot
        self._robot_state = estado_robot
        self._attr_unique_id = f"{robot.id}_bag_status"
        self._attr_name = "Bag status"
        self._attr_native_value = estado_robot.get("bag_status")
        self._actualizar_icono()

    async def async_added_to_hass(self):
        """Se suscribe a las actualizaciones del estado de la bolsa."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                f"{SIGNAL_ROBOT_BAG}_{self._robot.id}",
                self._procesar_actualizacion_bolsa,
            )
        )

    def _procesar_actualizacion_bolsa(self, estado_bolsa: str | None):
        """Programa una actualización segura para el hilo principal."""
        self.hass.loop.call_soon_threadsafe(
            self._actualizar_estado_desde_evento,
            estado_bolsa,
        )

    @callback
    def _actualizar_estado_desde_evento(self, estado_bolsa: str | None) -> None:
        """Actualiza el estado de la bolsa en el bucle de eventos."""
        self._robot_state["bag_status"] = estado_bolsa
        self._attr_native_value = estado_bolsa
        self._actualizar_icono()
        self.async_write_ha_state()

    def _actualizar_icono(self):
        """Establece el icono según el estado conocido de la bolsa."""
        estado = self._attr_native_value
        if estado == "bag_ok":
            self._attr_icon = "mdi:trash-can-outline"
        elif estado:
            self._attr_icon = "mdi:trash-can-alert-outline"
        else:
            self._attr_icon = "mdi:trash-can-outline"

    @property
    def device_info(self) -> DeviceInfo:
        """Enlaza el sensor con el dispositivo principal de la aspiradora."""
        return robot_device_info(self._robot)
