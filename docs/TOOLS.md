# Tools Reference

All tools are allowlisted. The LLM cannot invoke tools outside this list.
Every tool has declared `device_type`, `risk` level, `permission` requirement, and `verification` method.

## Windows / Laptop Tools

| Tool | Risk | Permission | Description |
|------|------|-----------|-------------|
| get_system_diagnosis | READ_ONLY | None | Full hardware, performance, storage, network, process analysis |
| get_ram_status | READ_ONLY | None | RAM usage %, used GB, available GB |
| get_cpu_status | READ_ONLY | None | CPU usage percentage |
| get_storage_status | READ_ONLY | None | All drive usage (total, used, free, percent) |
| get_network_status | READ_ONLY | None | Network interface status (IPv4, IPv6, MAC, up/down) |
| get_top_processes | READ_ONLY | None | Top 10 RAM-consuming processes |
| get_laptop_info | READ_ONLY | None | Hardware summary (OS, CPU, RAM, architecture) |
| open_task_manager | LOW_RISK | confirmation | Opens Windows Task Manager |
| open_laptop_app | LOW_RISK | confirmation | Opens an allowlisted app: chrome, notepad, calculator, explorer, vscode, paint, wordpad |
| open_storage_settings | LOW_RISK | confirmation | Opens Windows Storage settings (Storage Sense) |
| open_network_settings | LOW_RISK | confirmation | Opens Windows Network & Internet settings |

## Android / Phone Tools

| Tool | Risk | Permission | Description |
|------|------|-----------|-------------|
| get_phone_devices | READ_ONLY | None | Lists ADB-connected devices and authorization state |
| get_phone_info | READ_ONLY | None | Model, manufacturer, Android version |
| get_phone_battery | READ_ONLY | None | Battery level and charging status |
| get_phone_storage | READ_ONLY | None | Storage usage for /sdcard, /data, /storage/emulated/0 |
| open_phone_app | MEDIUM_RISK | confirmation | Opens an allowlisted app; optionally sends bounded search text |

Allowlisted phone apps: instagram, spotify, whatsapp, youtube, chrome, gmail, maps, settings, telegram, camera.

## Cross-Device Tools

| Tool | Risk | Permission | Description |
|------|------|-----------|-------------|
| list_devices | READ_ONLY | None | Lists all registered devices with status and capabilities |
| compare_storage | READ_ONLY | None | Side-by-side storage comparison: laptop drives + phone storage |
| get_task_history | READ_ONLY | None | Recent agent tasks (limit 1–50, default 10) |

## Argument Validation

All tool arguments are validated before execution:
- Required arguments must be present.
- Unknown arguments are rejected.
- String arguments must be strings (not numbers or objects).
- String arguments are limited to 500 characters.

## Unsupported (Not Exposed)

- Arbitrary shell execution
- File deletion or modification
- Reading private files or credentials
- Installing or uninstalling applications
- Sending messages via WhatsApp or other apps
- Spotify playback control (app launch only)
- Any action not in the above allowlist
