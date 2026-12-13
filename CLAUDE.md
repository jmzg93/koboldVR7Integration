# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

This is a **Home Assistant custom integration** for Kobold VR7 vacuum robots. It's written in Python and provides cloud-based control and monitoring via the official Kobold API (v2). The integration uses WebSocket connections for real-time robot status updates.

**Important Context**: The original developer notes this is their first integration and first time using Python, so code may not follow best practices everywhere.

## Project Structure

```
custom_components/kobold_vr7/
├── __init__.py              # Integration setup/teardown
├── config_flow.py           # UI configuration flow (email + OTP + market selection)
├── const.py                 # Constants (hosts, markets, error codes)
├── manifest.json            # Integration metadata
├── vacuum.py                # Main vacuum entity implementation
├── sensor.py                # Battery sensor entity
├── services.yaml            # Custom service definitions
├── translations/            # i18n files (en, es, de)
├── api/                     # API client layer
│   ├── model/              # Data models for API requests/responses
│   ├── profile_api_client.py
│   ├── robots_api_client.py
│   ├── user_api_client.py
│   └── websocket_client.py  # WebSocket client for real-time updates
└── service/                 # Service layer (business logic)
    ├── model/
    ├── profile_service.py
    ├── robot_service.py
    ├── user_data_service.py
    └── websocket_service.py
```

## Architecture

### Three-Layer Architecture

1. **Platform Layer** (`vacuum.py`, `sensor.py`)
   - Home Assistant entity implementations
   - Entity state management
   - Service registration (clean_zone, clean_map)

2. **Service Layer** (`service/`)
   - Business logic and data transformations
   - Abstracts API complexity from platform layer
   - Example: `RobotsService` wraps `RobotsApiClient`

3. **API Client Layer** (`api/`)
   - HTTP requests to Kobold REST APIs
   - WebSocket connection management
   - Response parsing into model objects

### Key Components

**Authentication Flow** (config_flow.py):
- Multi-market support (Spain, Germany, France, Italy, UK)
- OTP-based email authentication
- Stores `id_token` for API access

**WebSocket Client** (api/websocket_client.py):
- Phoenix WebSocket protocol
- Real-time robot state updates
- Battery level updates dispatched via Home Assistant signals (`SIGNAL_ROBOT_BATTERY`)

**Vacuum Entity** (vacuum.py):
- Implements `StateVacuumEntity`
- Features: start, pause, stop, return_to_base, locate, fan_speed
- Custom services: `clean_zone` (supports multiple zones), `clean_map`
- Maps and zones stored as entity attributes

**Battery Sensor** (sensor.py):
- Separate diagnostic sensor entity
- Listens to battery updates from WebSocket via dispatcher signals
- Dynamic icon based on battery level and charging state

## Development Commands

### Testing in Home Assistant

This integration must be tested within a running Home Assistant instance:

1. **Install to Home Assistant**:
   ```bash
   # Copy to config directory
   cp -r custom_components/kobold_vr7 <HA_CONFIG>/custom_components/
   ```

2. **Restart Home Assistant**:
   ```bash
   # From Home Assistant CLI or UI
   ha core restart
   ```

3. **Enable debug logging** (configuration.yaml):
   ```yaml
   logger:
     default: info
     logs:
       custom_components.kobold_vr7: debug
   ```

4. **View logs**:
   - Home Assistant UI: Settings > System > Logs
   - Filter for "kobold_vr7"

### No Standalone Tests

The `tests/` directory is currently empty. There are no unit tests, pytest configuration, or standalone test commands available.

## Important Conventions

### Markets and Localization

- Market selection affects API language headers and OTP email language
- Supported markets defined in `const.py:SUPPORTED_MARKETS`
- Each market has: `label`, `locale`, `accept_language`

### State Management

- Robot state stored in `hass.data[DOMAIN][entry.entry_id]["runtime"]["robots"][robot_id]`
- Shared state between vacuum entity and battery sensor via this dictionary
- WebSocket updates trigger signal dispatches to update both entities

### Error Handling

- Error codes from API mapped to friendly descriptions in `const.py:ERROR_CODE_DESCRIPTIONS`
- SSL context creation uses Home Assistant's event loop to avoid blocking operations (critical for Raspberry Pi compatibility)

### Multi-Zone Cleaning

- `clean_zone` service accepts comma-separated zone UUIDs
- Validation ensures all zones belong to the same map
- Example: `"zone123,zone456,zone789"`

## Known Issues & Compatibility Notes

1. **Home Assistant Version**: Requires HA 2025.5.0+ (uses new API patterns for service schemas and platform setup)

2. **SSL on Raspberry Pi**: Earlier versions had blocking SSL operations. Version 2.0.2+ uses proper async SSL context creation.

3. **Entity Setup API**: Uses `async_forward_entry_setups()` (plural) instead of deprecated singular form.

4. **Battery Updates**: Battery sensor updates must be dispatched on Home Assistant's event loop using `hass.loop.call_soon_threadsafe()` to avoid thread-safety issues.

5. **Maps Without Names**: Only maps with names are shown. Maps without names are filtered out.

## API Endpoints

**Authentication**: `https://mykobold.eu.auth0.com`
**Robot Management**: `https://orbital.ksecosys.com`
**Companion API**: `https://api-2-prod.companion.kobold.vorwerk.com`
**WebSocket**: `wss://api-2-prod.companion.kobold.vorwerk.com/api/ws`

## Code Language

- Comments and logging messages are primarily in Spanish
- User-facing strings (entity names, service descriptions) are in English with i18n support
- Variable names are in Spanish (e.g., `estado_robot`, `cargando`)
