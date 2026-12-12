"""Tests de la reconexión cuando falla el heartbeat del WebSocket."""

import asyncio

from custom_components.kobold_vr7.api.websocket_client import KoboldWebSocketClient


class _FakeWebSocket:
    def __init__(self):
        self.closed = False

    async def send_str(self, _payload):
        raise ConnectionResetError("red caída")

    async def close(self):
        self.closed = True


class _FakeHass:
    def __init__(self, loop):
        self.loop = loop


def test_fallo_de_heartbeat_cierra_socket_y_reconecta():
    async def _run():
        client = KoboldWebSocketClient(
            _FakeHass(asyncio.get_running_loop()),
            session=None,
            id_token="t",
            robot_id="r",
            entity=None,
            profile_login=None,
        )
        client._heartbeat_interval = 0
        client.websocket = _FakeWebSocket()
        client.connected = True

        reconexiones = []
        client._schedule_reconnect = lambda: reconexiones.append(True)

        client._start_heartbeat()
        await asyncio.wait_for(client._heartbeat_task, timeout=1)

        assert client.websocket.closed
        assert client.connected is False
        assert reconexiones == [True]

    asyncio.run(_run())
