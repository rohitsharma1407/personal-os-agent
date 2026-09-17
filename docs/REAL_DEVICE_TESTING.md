# Real Device Testing

This document covers exact steps to run integration tests against real hardware.

---

## Test Categories

| Category | Command | Requires |
|----------|---------|---------|
| Unit tests (mocked) | `python -m unittest discover -s tests -v` | Python + dependencies only |
| Compile check | `python -m compileall . -q` | Python only |
| Real laptop tests | See section below | Windows + psutil |
| Real Android tests | See section below | ADB + USB debugging |

Unit tests use mocks for all ADB calls and subprocess calls. They never touch real hardware.

---

## Real Laptop Tests

The laptop system collectors run against the real OS. They are exercised indirectly by
the unit tests that call `compare_storage` and `get_system_diagnosis` (which call
`psutil` directly). No special setup is needed beyond installing dependencies.

```
pip install -r requirements.txt
python -m unittest discover -s tests -v
```

To manually verify laptop tools:

```python
from agent.tool_router import execute_tool
print(execute_tool("get_laptop_info", {}))
print(execute_tool("get_cpu_status", {}))
print(execute_tool("get_ram_status", {}))
print(execute_tool("get_storage_status", {}))
print(execute_tool("get_network_status", {}))
print(execute_tool("get_top_processes", {}))
print(execute_tool("get_system_diagnosis", {}))
```

---

## Real Android Tests

### Requirements

1. **ADB installed and on PATH**

   Download Android Platform Tools:
   https://developer.android.com/tools/releases/platform-tools

   Extract and add the folder to your Windows PATH.

   Verify:
   ```
   adb version
   ```

2. **USB Debugging enabled on the phone**

   - Settings → About Phone → tap Build Number 7 times to enable Developer Options.
   - Settings → Developer Options → enable USB Debugging.

3. **Phone connected via USB**

   Connect the phone. When prompted on the phone screen, tap "Allow" to authorize the computer.

4. **Verify authorization**

   ```
   adb devices
   ```

   Expected output:
   ```
   List of devices attached
   ABC123DEF    device
   ```

   If you see `unauthorized`, disconnect and reconnect the USB cable, then tap Allow on the phone.

5. **Multiple devices**

   If multiple devices are connected, the agent uses the first authorized device returned
   by `adb devices`. To target a specific device, set the `ANDROID_SERIAL` environment
   variable or modify `_first_device()` in `devices/phone_node.py`.

### Manual Verification Commands

```python
from devices.phone_node import (
    get_connected_devices,
    get_device_info,
    get_battery_info,
    get_storage_info,
    open_app,
    verify_app_open,
)

# Check connection
print(get_connected_devices())

# Device info
print(get_device_info())

# Battery
print(get_battery_info())

# Storage
print(get_storage_info())

# Open an app (requires ADB authorization)
print(open_app("settings"))

# Verify it opened
import time; time.sleep(2)
print(verify_app_open("settings"))
```

### Tool Router Verification

```python
from agent.tool_router import execute_tool
import security.permissions as p
p.NON_INTERACTIVE = False  # enable interactive confirmation

print(execute_tool("get_phone_devices", {}))
print(execute_tool("get_phone_info", {}))
print(execute_tool("get_phone_battery", {}))
print(execute_tool("get_phone_storage", {}))
# The following will prompt for confirmation:
print(execute_tool("open_phone_app", {"app_name": "settings"}))
```

---

## Known Limitations

- `verify_app_open()` checks `dumpsys window windows` for the package name. On some
  Android versions or launchers this may return a false negative even when the app is open.
  This is a known ADB limitation, not a bug in the agent.

- `send_text()` Unicode clipboard path requires the `clipper` broadcast receiver or a
  compatible ROM. On stock Android 7+ the `am broadcast -a clipper.set` approach may
  not work without a companion app. The fallback (`adb shell input text`) handles
  most cases but may drop non-ASCII characters on some devices.

- Wi-Fi ADB is not supported. USB connection is required.

---

## Reporting Real-Device Results

When reporting test results, clearly state:

- Whether tests used mocks or real hardware.
- ADB version used.
- Android version of the test device.
- Whether `adb devices` showed `device` (authorized) or `unauthorized`.

Do not report real-device success when only mocks were used.
