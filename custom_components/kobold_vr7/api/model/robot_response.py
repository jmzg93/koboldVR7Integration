from dataclasses import dataclass
from typing import Any, Dict, Optional

from ._parsing import dataclass_from_dict


@dataclass
class RobotResponse:
    id: str
    name: str
    serial: str
    user_id: str
    timezone: str
    vendor: str
    firmware: str
    model_name: str
    birth_date: str
    mac_address: Optional[str] = None  # Si puede ser None, usa Optional

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RobotResponse":
        return dataclass_from_dict(cls, data)
