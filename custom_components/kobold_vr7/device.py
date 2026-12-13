"""Utilidades compartidas por las entidades de la integración."""

from homeassistant.helpers.entity import DeviceInfo

from .const import DOMAIN


def robot_device_info(robot) -> DeviceInfo:
    """Devuelve la información del dispositivo de un robot.

    La usan la aspiradora, los sensores y el botón para quedar agrupados en el
    mismo dispositivo de Home Assistant.
    """
    return DeviceInfo(
        identifiers={(DOMAIN, robot.serial or robot.id)},
        manufacturer=getattr(robot, "vendor", None) or "Kobold",
        model=getattr(robot, "model_name", None),
        name=robot.name,
        sw_version=getattr(robot, "firmware", None),
    )
