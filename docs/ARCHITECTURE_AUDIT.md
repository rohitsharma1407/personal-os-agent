# Architecture Audit

Updated: remediation pass (137 tests, 0 failures)

## Repository Structure

```
agent.py                        CLI entry point with startup health check
agent/
  brain.py                      AIBrain: loads adapter, holds system prompt
  conversation.py               Multi-turn loop with tool calling and SQLite history
  diagnostics.py                Composes Windows system collectors
  model_adapter.py              ModelAdapter ABC + OpenAI / Ollama / Gemini implementations
  tool_router.py                Allowlist dispatch, schema validation, audit logging
  tool_schema.py                19 tools, TOOL_METADATA, validate_arguments
  command_engine.py             Dead code: keyword parser (not used by conversation loop)
  response_engine.py            Dead code: print helper (not used by conversation loop)
devices/
  device_registry.py            In-memory device registry with copy isolation
  laptop_node.py                Wraps diagnostics and allowlisted safe actions
  phone_node.py                 ADB wrapper: device info, battery, storage, app launch, text
memory/
  shared_memory.py              SQLite-backed, thread-safe, atomic writes
                                Tables: devices, tasks, conversations
planner/
  task_planner.py               run_phone_task + run_laptop_task with confirmation + recording
security/
  permissions.py                Interactive confirmation, audit log, session expiry, NON_INTERACTIVE
system/
  analyzer.py                   Findings, severity, overall status
  hardware.py                   OS, CPU, RAM info
  performance.py                CPU %, RAM %, used/available GB
  storage.py                    Drive partitions with usage
  network.py                    Network interfaces and status
  processes.py                  Top processes by RAM
  health.py                     Standalone health check (used by startup check)
  verifier.py                   Post-action CPU/RAM snapshot
  startup.py                    Dead code: PowerShell startup programs (not exposed)
  services.py                   Dead code: PowerShell running services (not exposed)
tools/
  action_registry.py            Allowlisted action metadata
  executor.py                   Confirmation + dispatch for Windows safe actions
  safe_actions.py               subprocess.Popen wrappers (no shell=True)
reports/
  action_report.py              Structured action report printer
tests/
  test_core.py                  137 unit + integration tests
docs/                           All documentation files
```

## Working Modules (verified by tests)

- All system collectors (hardware, performance, storage, network, processes)
- system/analyzer.py — findings, severity, overall status
- devices/device_registry.py — register, update, remove, list, supports, copy isolation
- devices/laptop_node.py — diagnosis wrapper, safe action allowlist
- devices/phone_node.py — ADB device detection, app launch, text input with validation
- memory/shared_memory.py — SQLite, thread-safe, atomic, migration from JSON
- security/permissions.py — interactive + non-interactive mode, session expiry, audit log
- agent/tool_schema.py — 19 tools, TOOL_METADATA, strict argument validation
- agent/tool_router.py — allowlist dispatch, schema validation, audit log
- agent/model_adapter.py — ModelAdapter ABC, OpenAI / Ollama / Gemini adapters
- planner/task_planner.py — phone task + laptop task with confirmation and recording
- tools/safe_actions.py — open_laptop_app (7 apps), Task Manager, Settings

## Previously Fixed Bugs

1. Duplicate TOOLS definition in tool_schema.py — second comprehension overwrote the first.
2. conversation.py called model client directly, bypassing the adapter abstraction.
3. brain.py exposed self.client (adapter implementation detail).
4. phone_node.send_text previously allowed shell metacharacters through ADB paths; it now rejects them and uses argument-based Unicode input.
5. device_registry missing "unavailable" and "error" statuses; task_planner raised ValueError.
6. shared_memory used fragile JSON; migrated to SQLite with migration path.
7. ARCHITECTURE_AUDIT.md referenced 69 tests; now 137 tests.

## Dead Code

- agent/command_engine.py — keyword-based intent parser, never called by conversation loop.
  Kept because it does not break anything and may be useful for offline/fallback mode.
- agent/response_engine.py — print helper, never called. Kept for same reason.
- system/startup.py — PowerShell startup programs query. Not exposed as a tool.
- system/services.py — PowerShell running services query. Not exposed as a tool.
- system/health.py — standalone health check. Used only by agent.py startup check.

## Dependency Graph (simplified)

```
agent.py
  -> agent.conversation
       -> agent.brain -> agent.model_adapter
       -> agent.tool_schema
       -> agent.tool_router
            -> agent.diagnostics -> system/*
            -> tools.executor -> tools.safe_actions
            -> devices.laptop_node
            -> devices.phone_node
            -> devices.device_registry
            -> planner.task_planner
                 -> devices.phone_node
                 -> devices.device_registry
                 -> memory.shared_memory
                 -> security.permissions
```

No circular imports detected.

## Security Status

- Tool router: allowlist enforced, schema validated, audit logged.
- Phone text input: regex-validated, length-limited, shell metacharacters rejected.
- Permissions: interactive confirmation with audit log; NON_INTERACTIVE flag for tests.
- No arbitrary shell execution tool exposed.
- No file deletion tool exposed.
- No API keys in source code.
- No shell=True in any active subprocess call.
- ADB trust is device-local; no unauthenticated network control server.

## Test Results

137 tests, 0 failures, 0 errors.

Coverage areas:
- Tool schema validation (12 tests)
- Device registry (11 tests)
- Phone node / ADB (14 tests)
- Phone storage (4 tests)
- Shared memory / SQLite (15 tests)
- Model adapter — OpenAI, Ollama, Gemini (14 tests)
- Tool router (5 tests)
- Permissions + session expiry (9 tests)
- Planner (4 tests)
- Security boundaries (5 tests)
- open_laptop_app (5 tests)
- Unicode send_text (3 tests)
- compare_storage (3 tests)
- get_task_history (7 tests)
- Settings tools (5 tests)
- Device capability refresh (4 tests)
- Integration (5 tests)
- Ollama adapter (5 tests)
- Gemini adapter (6 tests)
