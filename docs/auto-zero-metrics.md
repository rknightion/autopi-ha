---
title: Auto-Zero Metrics (BETA)
description: How the Auto-Zero Metrics beta feature zeroes stale vehicle telemetry in the AutoPi Home Assistant integration, and how to configure it
kind: explanation
reader: user
---

# Auto-Zero Metrics (BETA)

## Overview

Auto-Zero Metrics is a **BETA** feature that automatically sets certain vehicle metrics to zero when the underlying data becomes stale (older than 15 minutes). This prevents outdated sensor values from being displayed for extended periods when the vehicle is parked or turned off.

## ⚠️ BETA Warning

This feature is currently in BETA and may not work correctly in all scenarios. Please report any issues you encounter.

## How It Works

### Simple Time-Based Detection

The integration monitors each metric's `last_seen` timestamp from the AutoPi API:

1. **Staleness Check**: On every update, checks if each metric's `last_seen` is older than 15 minutes
2. **Automatic Zeroing**: If data is stale (> 15 minutes old), the metric is set to zero
3. **Automatic Recovery**: When fresh data arrives (≤ 15 minutes old), the metric automatically returns to showing the actual value
4. **No Complex Logic**: No trip detection, no consecutive call counting, just simple time comparison

### Update Interval Considerations

To ensure the auto-zero feature works reliably:
- **Maximum polling interval**: 10 minutes (enforced by the integration)
- **Recommended interval**: 1-5 minutes for best results
- **Why it matters**: Data is checked on each update, so it is zeroed up to one interval after it passes 15 minutes

## Affected Metrics

The following sensors are affected by this feature when enabled:

- **Engine Metrics (OBD)**
  - Coolant Temperature
  - Engine Load
  - Engine RPM
  - Engine Run Time
  - Fuel Rate (OBD)
  - Throttle Position
  - Vehicle Speed

- **GPS Metrics**
  - Fuel Used (GPS-calculated)

- **Acceleration Metrics**
  - X-Axis Acceleration
  - Y-Axis Acceleration
  - Z-Axis Acceleration

## Configuration

1. Navigate to **Settings** → **Devices & Services** → **AutoPi**
2. Click **Configure**
3. Enable **"Auto-zero Metrics (BETA)"**
4. Set your preferred **"Update Interval"** (1-10 minutes)
5. Click **Submit**

The feature is **disabled by default** to ensure existing behavior is maintained.

## Behavior Details

### When Metrics Are Zeroed

- The metric's `last_seen` timestamp is older than 15 minutes
- The auto-zero feature is enabled
- The metric is in the affected metrics list

### When Metrics Return to Normal

- Fresh data arrives with a `last_seen` timestamp within 15 minutes
- The auto-zero feature is disabled

### State Persistence

The auto-zero feature includes state persistence to handle Home Assistant restarts:

- **Automatic State Restoration**: The auto-zero manager restores a stored zeroed status if the data behind it is less than 24 hours old. The sensor also restores its last state from Home Assistant. See [Vehicle data](vehicle-data.md#telemetry-sensors) for when sensors are created.
- **Storage of Zeroed Status**: Each zeroed metric's state is saved to disk
- **Graceful Recovery**: If storage files are corrupted or missing, the system logs a warning and starts fresh
- **Per-Entity Tracking**: Each metric is tracked individually - one metric's stale data won't affect others

## Limitations

1. **API Update Frequency**: Effectiveness depends on how frequently your AutoPi device reports data
2. **15-Minute Threshold**: Fixed at 15 minutes - not configurable
3. **Beta Status**: Edge cases may exist that aren't properly handled

## Entity Attributes

### Auto Zero Enabled Indicator

Telemetry sensors, and the Status, Trip Count, Last Trip Distance, Vehicle Count, Fleet Alert Count and Update Duration sensors, include an `auto_zero_enabled` attribute that shows whether auto-zero is available for that sensor:

- **`auto_zero_enabled: true`** - The sensor supports auto-zero functionality (appears on sensors listed in "Affected Metrics" above)
- **`auto_zero_enabled: false`** - The sensor does not support auto-zero functionality

This attribute appears regardless of whether the auto-zero feature is enabled in the integration configuration. It simply indicates whether the sensor *could* be auto-zeroed if the feature were enabled.

Sensors with `auto_zero_enabled: true` also have:

- `auto_zero_active` - Whether the sensor is marked as zeroed
- `auto_zero_last_zeroed` - The `last_seen` time of the stale data behind the zero (only while zeroed)

## Troubleshooting

### Metrics Not Zeroing

1. Verify the feature is enabled in configuration
2. Check that the metric's `last_seen` is actually older than 15 minutes
3. Ensure affected sensors have the `last_seen` attribute in their state

### Metrics Zeroing Too Quickly/Slowly

1. Adjust your polling interval - shorter intervals detect stale data faster
2. Check if your vehicle is reporting data regularly
3. Consider disabling the feature if it's not working correctly for your use case

### Performance Impact

The feature adds minimal overhead as checks are performed only during regular data updates.

## Feedback

This is a BETA feature. Include these details in a bug report:

- Vehicle make/model
- Which metrics are affected
- Screenshots of sensor states and attributes
- Your polling interval setting

Report issues at: https://github.com/rknightion/autopi-ha/issues
