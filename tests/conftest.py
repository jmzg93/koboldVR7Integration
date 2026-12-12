"""Configuración de pytest.

Los tests cubren el parseo de modelos, que no necesita Home Assistant. Si
Home Assistant no está instalado se registran módulos mínimos para poder
importar el paquete de la integración.
"""

import enum
import os
import sys
import types

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

try:  # pragma: no cover - depende del entorno
    import homeassistant  # noqa: F401
except ImportError:  # pragma: no cover - depende del entorno

    def _module(name, **attrs):
        module = types.ModuleType(name)
        module.__dict__.update(attrs)
        sys.modules[name] = module
        return module

    class VacuumActivity(enum.StrEnum):
        CLEANING = "cleaning"
        DOCKED = "docked"
        IDLE = "idle"
        PAUSED = "paused"
        RETURNING = "returning"
        ERROR = "error"

    class ConfigEntryNotReady(Exception):
        pass

    _module("homeassistant")
    _module("homeassistant.components")
    _module("homeassistant.components.vacuum", VacuumActivity=VacuumActivity)
    _module("homeassistant.config_entries", ConfigEntry=object)
    _module("homeassistant.core", HomeAssistant=object)
    _module("homeassistant.exceptions", ConfigEntryNotReady=ConfigEntryNotReady)
    _module("homeassistant.helpers")
    _module("homeassistant.helpers.aiohttp_client", async_get_clientsession=None)
    _module("homeassistant.helpers.dispatcher", async_dispatcher_send=None)
