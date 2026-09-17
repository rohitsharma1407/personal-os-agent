# Architecture

## Logical Flow

```
User (CLI)
    |
agent.py  (startup health check + conversation loop)
    |
agent.conversation.AgentConversation
    |
agent.brain.AIBrain  ──>  agent.model_adapter.ModelAdapter (provider-independent)
    |                         OpenAICompatibleAdapter | OllamaAdapter | GeminiAdapter
    |
agent.tool_schema.TOOLS  (19 allowlisted tools with metadata)
    |
agent.tool_router.execute_tool  (allowlist + schema validation + audit log)
    |
    +──── Windows tools ──────────────────────────────────────────────────+
    |     agent.diagnostics -> system/{hardware,performance,storage,...}  |
    |     devices.laptop_node (wraps diagnostics + safe actions)          |
    |     tools.executor -> tools.safe_actions (Task Manager, Settings,   |
    |                        open_laptop_app for 7 allowlisted apps)      |
    |                                                                      |
    +──── Android tools ───────────────────────────────────────────────── +
    |     devices.phone_node (ADB: device info, battery, storage,         |
    |                         app launch, text input)                      |
    |     planner.task_planner (confirmation + verification + recording)   |
    |                                                                      |
    +──── Registry / Memory ───────────────────────────────────────────── +
          devices.device_registry (in-memory, copy-isolated)
          memory.shared_memory (SQLite, thread-safe, atomic writes)
          security.permissions (interactive confirmation + audit log)
```

## Provider Independence

`agent.model_adapter.ModelAdapter` is an abstract base class. Three implementations exist:

- `OpenAICompatibleAdapter` — OpenAI API or any compatible endpoint (configurable via `OPENAI_BASE_URL`).
- `OllamaAdapter` — Local Ollama instance via its OpenAI-compatible `/v1` endpoint.
- `GeminiAdapter` — Google Gemini via its OpenAI-compatible endpoint.

The active provider is selected by the `MODEL_PROVIDER` environment variable.

## Tool Metadata

Every tool declares:
- `device_type`: `windows`, `android`, or `any`
- `risk`: `READ_ONLY`, `LOW_RISK`, or `MEDIUM_RISK`
- `permission`: `None` (no confirmation needed) or `"confirmation"` (user must approve)
- `verification`: method used to verify execution (`response`, `process`, `adb_response`, etc.)

The router enforces the allowlist and validates arguments before dispatch.

## Security Boundaries

- The LLM receives only allowlisted tool schemas — it cannot invoke arbitrary code.
- Tool arguments are schema-validated (type, length, required fields, no unknown fields).
- Sensitive actions require interactive user confirmation before execution.
- Phone text input is regex-validated; shell metacharacters are rejected.
- No `shell=True` in any subprocess call.
- No arbitrary shell execution or file deletion tools exist.
- All tool calls are audit-logged to `logs/tool_audit.log`.
- All permission decisions are audit-logged to `logs/permissions.log`.

## Shared Memory (SQLite)

Three tables:
- `devices` — device state snapshots (keyed by device_id).
- `tasks` — rolling 200-task history with success/verified/message fields.
- `conversations` — per-session conversation turns (rolling 200 turns per session).

Writes use `INSERT OR REPLACE` for atomicity. A `RLock` serializes concurrent access.
Existing `shared_memory.json` is migrated to SQLite on first run.

## Dead Code (Harmless)

- `agent/command_engine.py` — keyword-based intent parser, not connected to conversation loop.
- `agent/response_engine.py` — print helper, not connected to conversation loop.
- `system/startup.py` — PowerShell startup programs query, not exposed as a tool.
- `system/services.py` — PowerShell running services query, not exposed as a tool.

## What Is Not Implemented

- Laptop battery status (psutil.sensors_battery() available but not yet exposed).
- `get_installed_apps` phone tool (adb shell pm list packages -3).
- Wi-Fi ADB (USB only).
- Android companion application.
- Secure pairing or encrypted cross-device transport.
- Voice input.
- Device registry persistence across restarts (currently in-memory).
