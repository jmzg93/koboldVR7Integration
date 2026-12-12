import logging
from typing import List, Dict, Any, Optional
import aiohttp

from ..const import (
    MOBILE_APP_BUILD,
    MOBILE_APP_OS,
    MOBILE_APP_OS_VERSION,
    MOBILE_APP_USER_AGENT,
    MOBILE_APP_VERSION,
)
from .model._parsing import dataclass_from_dict
from .model.robot_map_zones import CleaningTracksResponse
from .model.robot_response import RobotResponse
from .model.cleaning_modes_response import CleaningModesResponse
from .model.robot_map_response import RobotMapResponse


class RobotsApiClient:
    def __init__(self, session: aiohttp.ClientSession, token: str, host: str):
        self._session = session
        self._token = token
        self._host = host
        self._logger = logging.getLogger(__name__)

    async def get_user_robots(self) -> List[RobotResponse]:
        url = f"{self._host}/users/me/robots"
        response = await self._make_request("GET", url)
        return [RobotResponse.from_dict(robot) for robot in response]

    async def get_cleaning_modes(self, robot_id: str) -> CleaningModesResponse:
        url = f"{self._host}/robots/{robot_id}/features"
        response = await self._make_request("GET", url)
        return dataclass_from_dict(CleaningModesResponse, response)

    async def get_robot_maps(self, robot_id: str) -> List[RobotMapResponse]:
        url = f"{self._host}/robots/{robot_id}/floorplans?sort_by=promoted_at&sort_order=asc"
        response = await self._make_request("GET", url)
        return [dataclass_from_dict(RobotMapResponse, map_data) for map_data in response]

    async def get_zones_by_floor_plan(self, floorplan_uuid: str) -> List[CleaningTracksResponse]:
        url = f"{self._host}/maps/floorplans/{floorplan_uuid}/tracks"
        response = await self._make_request("GET", url)
        return [dataclass_from_dict(CleaningTracksResponse, zone) for zone in response]

    async def start_cleaning(self, robot_id, cleaning_request):
        """Inicia la limpieza con la configuración especificada."""
        url = f"{self._host}/robots/{robot_id}/cleaning/v2"
        
        # Si cleaning_request ya es un diccionario, lo usamos directamente
        if isinstance(cleaning_request, dict):
            payload = cleaning_request
        else:
            # Si no, asumimos que es un objeto modelo que necesita ser serializado
            payload = cleaning_request.to_dict() if hasattr(cleaning_request, 'to_dict') else cleaning_request.__dict__
        
        headers = {
            'mobile-app-version': MOBILE_APP_VERSION,
            'mobile-app-build': MOBILE_APP_BUILD,
            'mobile-app-os': MOBILE_APP_OS,
            'mobile-app-os-version': MOBILE_APP_OS_VERSION,
        }
        
        response = await self._make_request("POST", url, json=payload, additional_headers=headers)
        return response

    async def send_to_base(self, serial_robot_id: str) -> str:
        return await self._send_message_to_robot(serial_robot_id, "navigation.return_to_base")

    async def pause_cleaning(self, serial_robot_id: str) -> str:
        return await self._send_message_to_robot(serial_robot_id, "cleaning.pause")

    async def resume_clean(self, serial_robot_id: str) -> str:
        return await self._send_message_to_robot(serial_robot_id, "cleaning.resume")

    async def find_me(self, serial_robot_id: str) -> str:
        return await self._send_message_to_robot(serial_robot_id, "utilities.find_me")

    async def start_extraction(self, serial_robot_id: str) -> str:
        """Empty the robot dust container."""
        return await self._send_message_to_robot(serial_robot_id, "extraction.start")

    async def _send_message_to_robot(self, robot_id: str, ability: str) -> Any:
        url = f"{self._host}/vendors/3/robots/{robot_id}/messages"
        payload = {"ability": ability}
        response = await self._make_request("POST", url, json=payload)
        return response

    async def _make_request(
        self,
        method: str,
        url: str,
        json: Optional[Dict[str, Any]] = None,
        additional_headers: Optional[Dict[str, str]] = None,
    ) -> Any:
        headers = self._create_headers()
        if additional_headers:
            headers.update(additional_headers)

        # Log del body enviado
        self._logger.debug(
            "Making %s request to %s with body: %s and headers %s", method, url, json, headers)

        async with self._session.request(method, url, json=json, headers=headers) as response:
            if response.status == 200:
                response_json = await response.json()  # Resuelve el JSON de la respuesta
                self._logger.debug(
                    "Received response: %s. Response: %s",  response, response_json)
                return response_json

            error_text = await response.text()
            self._logger.error("Request failed: %s %s",
                               response.status, error_text)
            raise Exception(
                f"Request failed: {response.status} {error_text}")

    def _create_headers(self) -> Dict[str, str]:
        return {
            "Authorization": f"Auth0Bearer {self._token}",
            "accept": "application/vnd.neato.orbital-http.v1+json",
            "user-agent": MOBILE_APP_USER_AGENT,
            "Content-Type": "application/json",
        }
