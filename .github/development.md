# Development

This guide provides information for developers who want to contribute to or understand the AutoPi Home Assistant integration.

## Architecture Overview

```mermaid
graph TD
    A[Config flow] --> B[Config entry]
    B --> C[Base coordinator]
    B --> D[Position coordinator]
    B --> E[Trip coordinator]
    C --> F[API client]
    D --> F
    E --> F
    C --> G[Entities]
    D --> G
    E --> G
```

### Component Responsibilities

| Component | Purpose | Key files |
|-----------|---------|-----------|
| Config flow | Setup, discovery, reauthentication and options | `config_flow.py` |
| Coordinators | Polling: vehicles and account data, positions and telemetry, trips | `coordinator.py` |
| API client | Requests, retries and errors | `client.py` |
| Platforms | Entities | `sensor.py`, `binary_sensor.py`, `device_tracker.py`, `event.py` |
| Telemetry sensors | Sensors created from data fields | `data_field_sensors.py`, `position_sensors.py` |
| Auto-zero | Zeroing stale metrics | `auto_zero.py` |
| Base classes | Shared entity behaviour | `entities/base.py` |

All three coordinators poll at the same interval. Constants and endpoint paths are in `const.py`,
response types in `types.py` and errors in `exceptions.py`.

## Development Environment

### Prerequisites

- **Python**: 3.14 (at least 3.14.2)
- **Home Assistant**: Development environment
- **Git**: Version control
- **just**: Task runner
- **uv**: Python package manager
- **IDE**: VS Code recommended with Python extensions

### Setup

1. **Clone Repository**:
   ```bash
   git clone https://github.com/rknightion/autopi-ha.git
   cd autopi-ha
   ```

2. **Install Dependencies and Hooks**:
   ```bash
   just setup
   ```

3. **Development Tools**:
   ```bash
   # Run the full local gate
   just check
   ```

### Testing

#### Unit Tests

```bash
# Run all tests, with coverage
just test

# Run the tests that match a name
just test filter=<name>
```

#### Integration Testing

Test with real Home Assistant:

1. **Copy Integration**:
   ```bash
   cp -r custom_components/autopi /path/to/ha/config/custom_components/
   ```

2. **Restart Home Assistant**

3. **Add Integration** through UI

4. **Test Functionality**

#### Mock Testing

Tests never call the AutoPi API. `tests/conftest.py` provides `mock_autopi_client`,
`mock_coordinator` and `mock_vehicle` fixtures.

## API Integration

- **Base URL**: `https://api.autopi.io`, configurable during setup
- **Authentication**: `Authorization: APIToken <key>` header
- **Methods**: `GET` only

### Endpoints

| Endpoint | Data |
|----------|------|
| `/vehicle/v2/profile` | Vehicles |
| `/logbook/storage/data_fields/` | Telemetry fields |
| `/logbook/v2/most_recent_positions/` | Last position and communication |
| `/logbook/v2/recent_stats/` | Movement events |
| `/logbook/v2/trips/` | Trips |
| `/logbook/events/` | Device events |
| `/logbook/simplified_events/` | Simplified events |
| `/logbook/events_histogram/` | Harsh and speeding event counts |
| `/logbook/fleet_summary/alerts/` | Fleet alerts |
| `/logbook/fleet_summary/vehicles/` | Fleet vehicle summary |
| `/fleet/alerts/summary/` | Fleet alert summary |
| `/fleet/alerts/` | Vehicle alerts |
| `/fleet/vehicles/{vehicle_id}/geofence_summary/` | Geofences and locations |
| `/logbook/charging_sessions/` | Charging sessions |
| `/logbook/diagnostics/` | Diagnostics |
| `/obd/dtcs/` | Diagnostic trouble codes |
| `/rfid_events/` | RFID scans |

### Error Handling

- Server errors and connection errors are retried three times, after 1, 2 and 3 seconds.
- Timeouts and HTTP 429 are not retried. `Retry-After` is not read.
- HTTP 401 starts the reauthentication flow.
- An optional endpoint that returns HTTP 404 is skipped until the integration reloads.

## Adding New Features

### Adding a telemetry sensor

1. Add a class in `data_field_sensors.py` (or `position_sensors.py` for `track.pos.*` fields).
2. Register it in `FIELD_ID_TO_SENSOR_CLASS` (or `POSITION_FIELD_TO_SENSOR_CLASS`). A class with no
   entry is never created.
3. Give it a unit only if you have evidence for it: the API returns none.
4. Add tests and run `just docgen`.

### Adding a platform

Create the platform file and add it to `PLATFORMS` in `const.py`.

### Adding an endpoint

1. Add the path as a constant in `const.py`.
2. Add a method to `AutoPiClient` in `client.py`.
3. Call it from a coordinator and handle HTTP 404 if the endpoint is optional. Entities never call
   the client.
4. Add types in `types.py`.

## Code Quality

### Linting and Formatting

The project uses several tools for code quality:

```bash
# Format code in place (Ruff)
just fmt

# Run Ruff and Bandit checks
just lint

# Run ty type checking
just typecheck

# Run the complete local gate
just check
```

### Pre-commit Hooks

Run `just setup` to install the locked tools and hooks. The Python hooks use the same
Ruff, ty and pytest versions as CI. See [the hook configuration](https://github.com/rknightion/autopi-ha/blob/main/.pre-commit-config.yaml)
for the other checks.

### Testing Standards

- **Coverage**: Full test runs measure integration setup and unload and enforce the minimum in
  [`pyproject.toml`](../pyproject.toml). Filtered runs do not measure coverage. Aim for more than
  90% overall coverage.
- **Unit tests**: Test individual components
- **Integration tests**: Test component interaction
- **Mock external services**: Don't depend on live APIs

## Documentation

### Code Documentation

Follow these documentation standards:

```python
class ExampleClass:
    """Brief description of the class.

    Longer description with usage examples and important notes.

    Attributes:
        attr1: Description of attribute
        attr2: Another attribute
    """

    def method(self, param: str) -> bool:
        """Brief description of method.

        Args:
            param: Description of parameter

        Returns:
            Description of return value

        Raises:
            ValueError: When parameter is invalid
        """
```

### User Documentation

The m7kni.io hub builds the site from `docs/` and `docs.toml`. Generate the entity reference with:

```bash
just docgen
```

## Release Process

Releases are made by [Release Please](https://github.com/googleapis/release-please):

1. Each push to `main` (other than changes only to `.github/` or Renovate settings) updates a release
   pull request from the Conventional Commit subjects. It bumps the version in `manifest.json` and
   writes `CHANGELOG.md`. Do not edit either by hand, and do not create tags.
2. A maintainer merges the release pull request.
3. Release Please tags the release as `vX.Y.Z` and creates the GitHub release.
4. The same workflow builds `autopi.zip` from `custom_components/autopi/` and attaches it to the
   release. HACS installs that file.

### CI

The tests workflow runs the docs check, `just check` on Python 3.14, `hassfest`, HACS validation,
`ac-evidence` and `pr-metadata` (privacy sweep, actionlint, `zizmor` and dependency review) on pull
requests, and `zizmor` SARIF upload on pushes. `ci-success` is the required result. Separate
workflows run CodeQL and Bandit.

## Contributing Guidelines

### Pull Request Process

1. **Fork Repository**
2. **Create Feature Branch**:
   ```bash
   git checkout -b feature/new-feature
   ```
3. **Make Changes** with tests
4. **Run Quality Checks**:
   ```bash
   just check
   ```
5. **Submit Pull Request**

### Code Review

Pull requests are reviewed for:

- **Functionality**: Does it work as intended?
- **Code quality**: Follows project standards?
- **Tests**: Adequate test coverage?
- **Documentation**: Changes documented?
- **Breaking changes**: Properly noted?

### Issue Reporting

When reporting issues:

1. **Search existing issues**
2. **Use issue templates**
3. **Provide reproduction steps**
4. **Include relevant logs**
5. **Specify environment details**

## Debugging

### Debug Logging

Enable detailed logging:

```yaml
# configuration.yaml
logger:
  default: info
  logs:
    custom_components.autopi: debug
    custom_components.autopi.client: debug
    custom_components.autopi.coordinator: debug
```

### Common Debug Techniques

1. **API Communication**:
   ```python
   _LOGGER.debug("API request: %s", url)
   _LOGGER.debug("API response: %s", response.json())
   ```

2. **Data Flow**:
   ```python
   _LOGGER.debug("Vehicle data: %s", vehicle_data)
   _LOGGER.debug("Entity state: %s", self.state)
   ```

3. **Error Handling**:
   ```python
   try:
       result = await self.api_call()
   except Exception as err:
       _LOGGER.exception("Unexpected error: %s", err)
       raise
   ```

### Development Tools

Useful tools for debugging:

- **Home Assistant Logs**: Real-time log monitoring
- **Developer Tools**: Entity state inspection
- **Network Monitor**: API call analysis
- **Database Browser**: Historical data review
