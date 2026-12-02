# Home Assistant integration

Use Python 3.14 (at least 3.14.2), not the shared 3.15 default. The Home Assistant test and runtime
stack requires 3.14. The repository root keeps the AutoPi API conventions.

Set sensor units with `_attr_native_unit_of_measurement`, not an override of
`native_unit_of_measurement`. The property wins over the attribute and can leave Home Assistant
with contradictory metadata.
