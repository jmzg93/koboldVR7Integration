"""Tests del parseo tolerante de las respuestas de la API."""

import asyncio

from custom_components.kobold_vr7.api.model._parsing import dataclass_from_dict
from custom_components.kobold_vr7.api.model.cleaning_modes_response import (
    CleaningModesResponse,
)
from custom_components.kobold_vr7.api.model.robot_map_response import RobotMapResponse
from custom_components.kobold_vr7.api.model.robot_map_zones import (
    CleaningTracksResponse,
)
from custom_components.kobold_vr7.api.model.robot_response import RobotResponse
from custom_components.kobold_vr7.api.model.validate_otp_response import (
    ValidateOtpResponse,
)
from custom_components.kobold_vr7.api.robots_api_client import RobotsApiClient
from custom_components.kobold_vr7.api.user_api_client import UserApiClient
from custom_components.kobold_vr7.api.websocket_client import (
    _parse_cleaning_state_body,
    _parse_response_body,
)

MAP = {
    "default": True,
    "name": "Casa",
    "original": {"height": 1, "width": 1, "resolution": 1},
    "inserted_at": "2024-01-01",
    "updated_at": "2024-01-01",
    "floorplan_uuid": "fp-1",
    "promotable": False,
    "promoted_at": None,
    "rank_uuid": "r-1",
    "started_by": "app",
    "robot": {},
    "real_crop": {},
    "rank_crop": {},
    "processed_real_binary": "",
    "processed_rank_binary": "",
    "map_colors": {},
}

ZONE = {
    "track_uuid": "z-1",
    "name": "Cocina",
    "icon_id": "kitchen",
    "type": "cleaning",
    "shapes": [],
    "binary": "",
    "cleaning_mode": "auto",
    "inserted_at": "2024-01-01",
    "updated_at": "2024-01-01",
}


def test_ignora_campos_desconocidos():
    result = dataclass_from_dict(RobotMapResponse, {**MAP, "campo_nuevo": 1})
    assert result.floorplan_uuid == "fp-1"
    assert not hasattr(result, "campo_nuevo")


def test_rellena_campos_ausentes_con_none():
    zona = dataclass_from_dict(CleaningTracksResponse, {"track_uuid": "z-1"})
    assert zona.track_uuid == "z-1"
    assert zona.name is None


def test_respeta_valores_por_defecto():
    mapa = dataclass_from_dict(RobotMapResponse, MAP)
    assert mapa.map_versions_count is None
    assert mapa.last_modified_at is None


def test_modelos_toleran_campos_nuevos():
    assert dataclass_from_dict(
        CleaningModesResponse, {"max_floorplans": 3, "nuevo": True}
    ).max_floorplans == 3
    assert dataclass_from_dict(
        ValidateOtpResponse, {"id_token": "t", "refresh_token": "x"}
    ).id_token == "t"
    assert RobotResponse.from_dict({"id": "1", "name": "R", "nuevo": 1}).name == "R"


class _FakeRobotsClient(RobotsApiClient):
    def __init__(self, response):
        super().__init__(session=None, token="t", host="h")
        self._response = response

    async def _make_request(self, *args, **kwargs):
        return self._response


def test_cliente_robots_parsea_mapas_y_zonas_con_campos_nuevos():
    mapas = asyncio.run(
        _FakeRobotsClient([{**MAP, "nuevo": 1}]).get_robot_maps("r")
    )
    assert mapas[0].floorplan_uuid == "fp-1"

    zonas = asyncio.run(
        _FakeRobotsClient([{**ZONE, "nuevo": 1}]).get_zones_by_floor_plan("fp-1")
    )
    assert zonas[0].track_uuid == "z-1"


def test_cliente_usuario_parsea_login_con_campos_nuevos():
    client = UserApiClient(None, "h", "/a", "/b")

    async def _fake_request(*args, **kwargs):
        return {
            "access_token": "a",
            "expires_in": 1,
            "id_token": "i",
            "scope": "s",
            "token_type": "Bearer",
            "refresh_token": "nuevo",
        }

    client._make_request = _fake_request
    respuesta = asyncio.run(client.validate_otp("e", "1"))
    assert respuesta.id_token == "i"


def test_estado_websocket_tolera_campos_nuevos_y_ausentes():
    body = {
        "action": "cleaning",
        "state": "busy",
        "autonomy_states": {"docking": 1, "nuevo_estado": 2},
        "available_commands": {"pause": True, "nuevo_comando": True},
        "cleaning_center": {"bag_status": "full", "nuevo": 1},
        "details": {"charge": 80, "is_charging": False, "nuevo": "x"},
        "errors": [{"code": "bumper_stuck", "severity": "error", "nuevo": 1}],
        "campo_desconocido": {},
    }
    result = _parse_response_body(body)
    assert result.available_commands.pause is True
    assert result.available_commands.start is False
    assert result.autonomy_states.docking == 1
    assert result.autonomy_states.undocking is None
    assert result.cleaning_center.bag_status == "full"
    assert result.details.charge == 80
    assert result.details.is_docked is None
    assert result.errors[0].code == "bumper_stuck"


def test_estado_websocket_vacio():
    result = _parse_response_body({})
    assert result.details.charge is None
    assert result.errors is None


def test_cleaning_state_tolera_campos_nuevos():
    payload = {
        "body": {
            "runs": [{"timing": {"start": "s", "nuevo": 1}}],
            "timing": {"end": "e", "nuevo": 2},
        }
    }
    result = _parse_cleaning_state_body(payload)
    assert result.body.runs[0].timing.start == "s"
    assert result.body.timing.end == "e"
