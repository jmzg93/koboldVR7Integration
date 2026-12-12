"""
Este módulo inicializa la integración Kobold VR7 en Home Assistant.

Proporciona métodos para configurar y desinstalar la integración.
"""

import logging
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api.robots_api_client import RobotsApiClient
from .const import CONF_ID_TOKEN, DOMAIN, ORBITAL_HOST
from .service.robot_service import RobotsService

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["vacuum", "sensor", "button"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Configura la integración desde una entrada de configuración."""
    id_token = entry.data[CONF_ID_TOKEN]
    session = async_get_clientsession(hass)
    robots_service = RobotsService(
        RobotsApiClient(session, token=id_token, host=ORBITAL_HOST)
    )

    # Se obtienen los robots una sola vez aquí. Si no hay conexión (por ejemplo,
    # Home Assistant arranca antes que la red) lanzamos ConfigEntryNotReady para
    # que Home Assistant reintente la configuración más tarde.
    try:
        robots = await robots_service.get_all_robots(id_token)
    except Exception as error:
        raise ConfigEntryNotReady(
            f"No se pudo contactar con la API de Kobold: {error}"
        ) from error

    robots_state = {}
    for robot in robots:
        robots_state[robot.id] = {
            "robot": robot,
            "battery_level": None,
            "is_charging": False,
            "bag_status": None,
        }

    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = {
        "config": entry.data,
        "runtime": {
            "robots_service": robots_service,
            "robots": robots_state,
        },
    }

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    _LOGGER.debug("Successfully loaded %s integration", DOMAIN)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry):
    """Desinstala una entrada de configuración."""
    try:
        unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
        if unloaded:
            hass.data[DOMAIN].pop(entry.entry_id)
        return unloaded
    except Exception as e:
        _LOGGER.error(f"Error unloading {DOMAIN} integration: {e}")
        return False
