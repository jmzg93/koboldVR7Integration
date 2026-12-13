"""Button entities for the Kobold VR7 integration."""

from __future__ import annotations

from typing import Any

from homeassistant.components.button import ButtonEntity
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity import DeviceInfo

from .api.model.robot_response import RobotResponse
from .const import DOMAIN
from .device import robot_device_info
from .service.robot_service import RobotsService, UserDataServiceException


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up the buttons."""
    runtime = hass.data[DOMAIN][entry.entry_id]["runtime"]
    robots_service: RobotsService = runtime["robots_service"]
    robots_state: dict[str, dict[str, Any]] = runtime["robots"]

    buttons = [
        KoboldEmptyDustContainerButton(
            robot_state["robot"], robot_state, robots_service
        )
        for robot_state in robots_state.values()
        if robot_state.get("robot") is not None
    ]
    if buttons:
        async_add_entities(buttons)


class KoboldEmptyDustContainerButton(ButtonEntity):
    """Button that empties the robot dust container."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_name = "Empty dust container"
    _attr_icon = "mdi:delete-empty"

    def __init__(
        self,
        robot: RobotResponse,
        robot_state: dict[str, Any],
        robots_service: RobotsService,
    ) -> None:
        """Initialize the button."""
        self._robot = robot
        self._robot_state = robot_state
        self._robots_service = robots_service
        self._attr_unique_id = f"{robot.id}_empty_dust_container"

    async def async_press(self) -> None:
        """Start emptying the dust container."""
        commands = self._robot_state.get("available_commands")
        if not (commands and commands.extract):
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="extraction_not_available"
            )
        try:
            await self._robots_service.start_extraction(
                self._robot.serial
            )
        except UserDataServiceException as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="extraction_failed"
            ) from err

    @property
    def device_info(self) -> DeviceInfo:
        """Attach the button to the vacuum device."""
        return robot_device_info(self._robot)
