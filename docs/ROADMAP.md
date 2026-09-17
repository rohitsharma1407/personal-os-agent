# Roadmap

## Completed

- Windows system diagnostics (CPU, RAM, storage, network, processes)
- 19 allowlisted tools with metadata (device_type, risk, permission, verification)
- Tool router with schema validation and audit logging
- Device registry with copy isolation, status tracking, remove_device
- Phone node: ADB device detection, device info, battery, storage, app launch
- send_text: ASCII fast path + Unicode clipboard path + fallback
- Shared memory: SQLite (devices, tasks, conversations tables)
- JSON → SQLite migration on first run (existing data preserved)
- Conversation history persistence across sessions (per session_id)
- Permission system: interactive confirmation, audit log, session expiry, NON_INTERACTIVE flag
- Task planner: phone tasks and laptop tasks with confirmation and task recording
- Model adapter abstraction: OpenAI-compatible, Ollama, Gemini (all provider-independent)
- open_laptop_app: explicit allowlist (chrome, notepad, calculator, explorer, vscode, paint, wordpad)
- get_phone_storage: adb shell df -h with /sdcard, /data, /storage/emulated/0 parsing
- compare_storage: cross-device storage comparison (laptop drives + phone storage)
- get_task_history tool: LLM can report recent actions (limit 1-50, defaults to 10)
- open_storage_settings + open_network_settings exposed as tools (confirmation required)
- Per-device capability refresh: registry updated on every phone tool call
- Startup health check: laptop health + ADB phone status printed on agent.py launch
- 137 unit + integration tests (0 failures)
- docs/FULL_PROJECT_AUDIT.md
- docs/REAL_DEVICE_TESTING.md

## Near-Term

1. Add `get_laptop_battery` tool using `psutil.sensors_battery()`.
2. Add `get_installed_apps` tool using `adb shell pm list packages -3`.
3. Add session management: `clear_history` tool or CLI command.
4. Add structured logging for all conversation turns (not just tool calls).

## Medium-Term

5. Persist device registry to SQLite (reuse shared_memory.py connection).
6. Expose `system/startup.py` as a read-only tool (get_startup_programs).
7. Add `GEMINI_API_KEY` documentation to `.env` template.
8. Design secure Wi-Fi ADB pairing flow.
9. Add clearly separated integration test suite (unit / mock-integration / real-laptop / real-android).

## Long-Term

10. Design and build an opt-in Kotlin Android companion application with:
    - Visible permission management
    - Secure local pairing (not exposed to public internet)
    - Device information service
    - Audit log interface
11. Add voice input support (local STT, not cloud-dependent).
12. Add remote access option with strong authentication (mutual TLS or similar).
