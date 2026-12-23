# Contributing

Thank you for your interest in contributing to the AutoPi Home Assistant integration! This guide will help you get started with contributing to the project.

## Ways to Contribute

### 🐛 Bug Reports
Help us improve by reporting bugs you encounter:

- **Search existing issues** before creating new ones
- **Use issue templates** for consistent reporting
- **Provide detailed information** including logs and steps to reproduce
- **Test with latest version** to ensure the bug still exists

### 💡 Feature Requests
Suggest new features or improvements:

- **Check existing requests** to avoid duplicates
- **Describe the use case** and how it would benefit users
- **Consider implementation complexity** and AutoPi API capabilities
- **Be open to discussion** about the best approach

### 📝 Documentation
Improve documentation for users and developers:

- **Fix typos and errors** in existing documentation
- **Add missing information** or clarify confusing sections
- **Create examples** and tutorials
- **Translate documentation** to other languages

### 💻 Code Contributions
Contribute code improvements and new features:

- **Bug fixes** for reported issues
- **New features** that enhance functionality
- **Performance improvements** and optimizations
- **Test coverage** improvements

## Getting Started

### Development Environment

1. **Prerequisites**:
   - Python 3.14 (at least 3.14.2)
   - Git
   - `just`
   - `uv`
   - Home Assistant development environment
   - AutoPi account for testing

2. **Setup**:
   ```bash
   # Fork and clone the repository
   git clone https://github.com/YOUR_USERNAME/autopi-ha.git
   cd autopi-ha
   
   # Install dependencies and commit hooks
   just setup
   ```

3. **Verify Setup**:
   ```bash
   # Run the full local gate
   just check
   ```

### Project Structure

```text
autopi-ha/
├── custom_components/autopi/    # Main integration code
├── tests/                       # Test suite
├── docs/                        # Documentation
├── scripts/                     # Development scripts
├── .github/                     # GitHub workflows
├── pyproject.toml              # Project configuration
└── justfile                    # Development task surface
```

## Development Workflow

### 1. Choose an Issue

- **Browse open issues** on GitHub
- **Look for "good first issue"** labels for beginners
- **Ask questions** if you need clarification
- **Assign yourself** to avoid duplicate work

### 2. Create a Branch

```bash
# Create and switch to a new branch
git checkout -b feature/your-feature-name

# Or for bug fixes
git checkout -b fix/issue-description
```

### 3. Make Changes

#### Code Guidelines

- **Follow existing patterns** in the codebase
- **Use type hints** throughout your code
- **Add docstrings** to classes and functions
- **Keep functions focused** and single-purpose
- **Handle errors gracefully** with appropriate exceptions

#### Example Code Style

```python
class ExampleSensor(AutoPiVehicleEntity, SensorEntity):
    """Example sensor for demonstration.
    
    This sensor shows how to implement a new vehicle sensor
    following the project's conventions.
    """
    
    _attr_icon = "mdi:example"
    _attr_device_class = SensorDeviceClass.TEMPERATURE
    
    def __init__(
        self,
        coordinator: AutoPiDataUpdateCoordinator,
        vehicle_id: str,
    ) -> None:
        """Initialize the example sensor.
        
        Args:
            coordinator: The data coordinator
            vehicle_id: The vehicle ID
        """
        super().__init__(coordinator, vehicle_id, "example")
        self._attr_name = "Example"
    
    @property
    def native_value(self) -> float | None:
        """Return the sensor value."""
        if vehicle := self.vehicle:
            return vehicle.example_data
        return None
```

### 4. Write Tests

Changes to behaviour need tests in `tests/`, using the shared fixtures in `tests/conftest.py`:

```python
async def test_vehicle_sensor_state(mock_coordinator, mock_vehicle):
    """The status sensor shows the registration plate."""
    sensor = AutoPiVehicleSensor(mock_coordinator, str(mock_vehicle.id))

    assert sensor.native_value == mock_vehicle.license_plate
```

### 5. Update Documentation

- **Update docstrings** for new or changed code
- **Add user documentation** in `docs/` for new features
- **Leave `CHANGELOG.md` alone**: Release Please writes it from commit subjects
- **Regenerate the entity reference** when entity definitions change, and commit the result:
  ```bash
  just docgen
  ```

### 6. Test Your Changes

```bash
# Run all tests, with coverage
just test

# Run the tests that match a name
just test filter=<name>

# Test with a real Home Assistant
cp -r custom_components/autopi /path/to/ha/config/custom_components/
```

### 7. Commit Changes

```bash
# Stage only the files you changed
git add -- path/to/file

git commit -m "feat: add example sensor for vehicle data"
```

A pre-commit hook runs the whole test suite when a Python file is staged.

#### Commit Message Format

Use conventional commits. The subject decides the release notes and the next version:

- `feat:` for new features
- `fix:` for bug fixes
- `docs:` for documentation changes
- `test:` for test additions/changes
- `refactor:` for code refactoring
- `chore:` for maintenance tasks

Mark a breaking change with `!`, as in `feat!:`.

### 8. Push and Create Pull Request

```bash
git push origin feature/your-feature-name
```

Open a pull request and fill in the template.

## Pull Request Guidelines

### PR Requirements

- **Clear description** of changes and motivation
- **Tests included** for new functionality
- **Documentation updated** as needed
- **All checks passing** (tests, linting, etc.)
- **No breaking changes** without discussion

### Relating a PR to an issue

Say how your pull request relates to an issue, on a line of its own in the description:

- `Refs #N` when it works on issue N.
- `Task: none, <reason>` when there is no issue.

Do not write a closing keyword such as `Closes #N` in the description. Closing an issue is a
maintainer's step, and it needs acceptance evidence that the repository's checks read.

### PR Template

GitHub fills the description from
[the pull request template](pull_request_template.md): what changed, why, what you verified, what
you did not, and a checklist.

### Review Process

1. The required `ci-success` check must pass
2. A maintainer reviews the code and approach
3. You address the findings
4. A maintainer merges

## Coding Standards

### Code Quality

The project uses several tools to maintain code quality:

```bash
# Format code in place with Ruff
just fmt

# Run Ruff and Bandit checks
just lint

# Type check with ty
just typecheck

# Run the full local gate
just check
```

### Testing Standards

- **Unit tests** for individual components
- **Integration tests** for component interaction
- **Mock external dependencies** (don't call real APIs)
- **Aim for >90% coverage** on new code
- **Test error conditions** and edge cases

### Documentation Standards

- **Docstrings** for all public classes and methods
- **Type hints** throughout the codebase
- **User documentation** for new features
- **Code comments** for complex logic
- **Examples** for usage patterns

## Specific Contribution Areas

### 🔌 Adding New Sensors

1. **Identify data source** in AutoPi API
2. **Design sensor class** extending base entities
3. **Implement data fetching** in coordinator
4. **Add tests** for sensor behavior
5. **Update documentation** with new sensor info

### 🗺️ Improving Device Tracking

1. **Enhance GPS accuracy** handling
2. **Add location features** (zones, geocoding)
3. **Optimize update frequency** based on movement
4. **Implement geofencing** capabilities

### 📊 API Optimization

1. **Reduce API calls** through better caching
2. **Implement smart scheduling** based on usage
3. **Add connection pooling** improvements
4. **Enhance error recovery** mechanisms

### 🧪 Testing Improvements

1. **Add integration tests** with Home Assistant
2. **Mock more API scenarios** for thorough testing
3. **Performance testing** for large fleets
4. **User acceptance testing** scenarios

## Community Guidelines

### Code of Conduct

- **Be respectful** and inclusive in all interactions
- **Provide constructive feedback** in reviews
- **Help newcomers** get started with contributions
- **Follow GitHub community guidelines**

### Communication

- **Use GitHub issues** for bug reports and feature requests
- **Join discussions** on existing issues before starting work
- **Ask questions** if you're unsure about implementation
- **Provide updates** on work in progress

### Recognition

Contributors are recognized in:

- **Changelog** entries generated from commit subjects
- **GitHub contributors** section
- **Release notes** for major features
- **Documentation** acknowledgments

## Development Resources

### Useful Links

- **[Home Assistant Developer Docs](https://developers.home-assistant.io/)**: Core development guide
- **[AutoPi API Docs](https://docs.autopi.io/cloud/api/)**: API reference
- **[Python Type Hints](https://docs.python.org/3/library/typing.html)**: Type annotation guide
- **[Pytest Documentation](https://docs.pytest.org/)**: Testing framework

### Development Tools

```bash
# Task-surface commands
just --list         # Show available commands
just test           # Run tests
just lint           # Run linting
just typecheck      # Run type checking
just fmt            # Format code
just check          # Run the full local gate
just docgen         # Generate documentation
```

### Debugging Tips

1. **Enable debug logging**:
   ```yaml
   logger:
     logs:
       custom_components.autopi: debug
   ```

2. **Use VS Code debugger** with Home Assistant
3. **Test with mock data** before real API calls
4. **Check entity registry** for proper registration

## Release Process

Release Please manages releases. See [Releases](development.md#release-process).

## Getting Help

### Where to Get Help

- **GitHub Issues**: Questions, ideas, specific bugs or feature requests
- **Code Comments**: In-line questions during review
- **Documentation**: Comprehensive guides and references

### Maintainer Response

- **Issues**: Usually within 1-3 days
- **Pull Requests**: Review within 1 week
- **Questions**: Best effort response
- **Security Issues**: Report them privately from the repository's Security tab, not as an issue

Thank you for contributing to the AutoPi Home Assistant integration! Your contributions help make the project better for everyone. 🚗✨ 
