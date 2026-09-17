# Milestone 3 Report — Controller Transport Switchover

## 1. Architecture Before M3

```
User Request → AgentConversation → agent/tool_router.execute_tool()
    → tool function (open_task_manager / open_laptop_app / ...)
    → tools/executor.execute_action()  (always in-process, same machine)
```

`device_agent/` (Milestones 1–2) existed as a fully working, independently
tested transport + pairing/trust stack (`WindowsDeviceAgent`,
`DeviceAgentConnectionManager`, `WindowsAgentClient`), but **nothing in
`agent/tool_router.py` or `planner/task_planner.py` ever called it.** Every
laptop action ran in-process even when a remote agent was paired.

## 2. Architecture After M3

```
User Request
  → Planner (run_laptop_task) / Tool Router (open_task_manager, open_laptop_app,
    open_storage_settings, open_network_settings)
  → agent/device_dispatch.dispatch_device_action()   ← new
        - resolves target device_id (explicit or default)
        - validates device is registered
        - validates device supports the requested action
        - reads execution mode (IN_PROCESS default, REMOTE_AGENT if configured)
  → IN_PROCESS:      tools/executor.execute_action()            (unchanged)
  → REMOTE_AGENT:     device_agent.connection_manager.DeviceAgentConnectionManager
        - rejects unpaired/revoked devices without contacting the agent
        - WindowsAgentClient → LocalAgentClient (authenticated local HTTP)
        → WindowsDeviceAgent → tools/executor.execute_action() (same executor)
  → Structured result → Controller
```

`agent/device_dispatch.py` is the **only** new integration point. It never
calls the executor allowlist itself for remote actions — it only ever calls
either `tools.executor.execute_action` (IN_PROCESS) or
`DeviceAgentConnectionManager.execute` (REMOTE_AGENT), so the safe action
allowlist and permission gate are exercised exactly once, on whichever side
actually executes the action.

## 3. Changed / Added Files

| File | Change |
|---|---|
| `agent/execution_config.py` | **New.** `ExecutionMode` enum (`IN_PROCESS`, `REMOTE_AGENT`) + `get_execution_mode()` reading `DEVICE_EXECUTION_MODE` env var (default `in_process`). |
| `agent/device_dispatch.py` | **New.** Device selection, capability validation, mode switch, structured error classification, connection-manager singleton (injectable for tests). |
| `agent/tool_router.py` | `open_task_manager`, `open_storage_settings`, `open_network_settings`, `open_laptop_app` now take an optional `device_id` and call `dispatch_device_action` instead of `tools.executor.execute_action` directly. |
| `agent/tool_schema.py` | Added optional `device_id` string property to the 4 tools above (not required — backward compatible). |
| `devices/device_registry.py` | Added `"open_laptop_app"` to the laptop device's `supported_actions` (was missing, would have blocked capability validation). |
| `devices/laptop_node.py` | `execute_safe_action` now takes optional `device_id` and calls `dispatch_device_action` instead of `tools.executor.execute_action` directly. |
| `planner/task_planner.py` | `run_laptop_task` accepts optional `device_id`, passed through to `execute_safe_action`. |
| `tools/safe_actions.py` | Added `agent_health_check()` — a READ_ONLY, side-effect-free diagnostic action (no subprocess, no filesystem writes). |
| `tools/action_registry.py` | Registered `agent_health_check` with `risk: "READ_ONLY"`. |
| `tools/executor.py` | `execute_action` now skips the confirmation prompt **only** for actions explicitly tagged `risk == "READ_ONLY"`; every other risk tier's confirmation gate is unchanged. |
| `tests/test_milestone3.py` | **New.** 30 tests: 25 covering device selection, capability validation, execution modes, unpaired/revoked handling, and error classification (including one same-process real-transport end-to-end class), plus 5 in a genuine separate-OS-process end-to-end class. |
| `tests/_subprocess_agent_runner.py` | **New.** Standalone entry point (not a test) that runs a real `WindowsDeviceAgent` when launched via `subprocess.Popen`, printing its host/port/device_id and pairing code to stdout. |

No changes were made to `device_agent/*` (transport, pairing, trust store,
identity) — Milestone 3 only wires the existing, already-tested stack into
the controller. The only production-code addition beyond the dispatch
layer itself is the new `agent_health_check` diagnostic action, added
specifically to support safe automated transport testing (see §9).

## 4. Execution Flow (detailed)

1. `tool_router.execute_tool("open_task_manager", {"device_id": "laptop"})`
2. → `dispatch_device_action("open_task_manager", device_id="laptop")`
3. Resolve device: explicit `device_id`, else `DEFAULT_DEVICE_ID` (env, default `"laptop"`).
4. `devices.device_registry.get_device(device_id)` — `None` → `unknown_device`.
5. Capability check: `action_id in device["supported_actions"]` — else `unsupported_action`.
6. Mode check (`agent.execution_config.get_execution_mode()`):
   - `IN_PROCESS` → `tools.executor.execute_action(action_id, **kwargs)`, return as-is.
   - `REMOTE_AGENT` → check `device["pairing_state"]`:
     - `"revoked"` → `device_revoked`
     - not `"paired"` → `device_not_paired`
     - `"paired"` → `DeviceAgentConnectionManager.execute(device_id, action_id, **kwargs)`
       - controller-side credential store checked again (defense in depth) before any network call
       - transport failure / auth failure / agent-side failure all come back as `{"success": False, ...}`, never raised
       - classified into an `error_type` (see §6) and returned; connection state updated in the registry
       - success is returned unchanged

## 5. Configuration

```
DEVICE_EXECUTION_MODE = "in_process"     # default; identical to pre-M3 behavior
DEVICE_EXECUTION_MODE = "remote_agent"   # explicit opt-in, required before any device is contacted remotely
DEFAULT_DEVICE_ID = "laptop"             # default device when a tool call omits device_id
```

`get_execution_mode()` raises `ValueError` on any unrecognized value rather
than silently defaulting — a typo in configuration fails loudly, not
silently in-process.

**Default is `IN_PROCESS`.** Existing deployments and existing tests are
unaffected unless `DEVICE_EXECUTION_MODE=remote_agent` is set explicitly.

## 6. Device Selection

- **Explicit device ID**: `device_id` argument on `open_task_manager`, `open_storage_settings`, `open_network_settings`, `open_laptop_app`, and `run_laptop_task`.
- **Default configured device**: `DEFAULT_DEVICE_ID` env var, falls back to `"laptop"`.
- **Unknown device**: `device_registry.get_device()` returns `None` → `unknown_device`, rejected before any mode branch.
- **Unpaired / revoked / unreachable**: only meaningful in `REMOTE_AGENT` mode (see §4/§7); IN_PROCESS mode never contacts pairing state at all — it is the local machine.
- **Ambiguous / blank device_id**: an explicit blank string is rejected as `missing_device_id`; it is never silently coerced to the default.

## 7. Error Handling

All dispatch failures return a structured, non-raising result:

```json
{
  "success": false,
  "error_type": "device_not_paired",
  "device_id": "laptop",
  "action": "open_task_manager",
  "message": "Device 'laptop' is not paired. Pair it before using remote_agent mode.",
  "retryable": false
}
```

| Case | `error_type` | `retryable` |
|---|---|---|
| Missing/blank device id | `missing_device_id` | false |
| Unknown device | `unknown_device` | false |
| Unsupported action | `unsupported_action` | false |
| Device not paired | `device_not_paired` | false |
| Device revoked | `device_revoked` | false |
| Invalid/expired credential (agent rejects auth) | `invalid_credentials` | false |
| Connection timeout | `connection_timeout` | true |
| Agent unreachable | `agent_unavailable` | true |
| Malformed agent response | `malformed_response` | false |
| Agent-side execution failure / permission denied | passed through unchanged from the executor (`success: false`, original `message`), with `error_type: "remote_execution_failed"` attached | false |

No secrets, tokens, or filesystem paths are included in any message —
messages are built from the existing sanitized transport/credential-store
reasons (`"device is not paired"`, `"credential revoked"`,
`"authentication rejected by device agent"`, etc.), never raw exception
text from lower layers that could contain paths or internals.

## 8. Security Considerations

- No new code path bypasses `tools/action_registry` or `tools/executor`'s allowlist — `dispatch_device_action` only ever calls `execute_action` (local) or the existing `DeviceAgentConnectionManager`/`WindowsAgentClient`/`WindowsDeviceAgent` chain (remote), both of which already enforce the allowlist.
- No fallback: a `REMOTE_AGENT` failure is always returned as a structured error. `dispatch_device_action` never calls `execute_action` after a remote failure — verified by `test_no_silent_fallback_to_in_process_on_remote_failure`, which asserts `execute_action` was never invoked.
- Pairing/trust/revocation checks happen twice in `REMOTE_AGENT` mode: once against `device_registry.pairing_state` (fast, local) and again against the controller's real `ControllerCredentialStore` inside `DeviceAgentConnectionManager` — a device revoked only in one place is still rejected.
- Permission confirmation (`security.permissions.request_confirmation`) is preserved unchanged: it still runs wherever the action actually executes (locally in IN_PROCESS mode, on the agent process in REMOTE_AGENT mode via `tools.executor.execute_action`).
- No shell/arbitrary command execution was introduced; `dispatch_device_action` only ever forwards an already-allowlisted `action_id` plus already-schema-validated keyword arguments.
- `tools/executor.execute_action` gained one narrow, explicit exception: it skips `request_confirmation` only when the target action's registry entry has `risk == "READ_ONLY"`. Today that is exactly one action, `agent_health_check`, which performs no OS-level side effect (no subprocess, no filesystem write, no window) and returns a fixed diagnostic message. Every pre-existing action (`open_task_manager`, `open_laptop_app`, `open_storage_settings`, `open_network_settings`) keeps its confirmation gate untouched. This exception exists to support automated transport testing without requiring a fake application launch or a blocked stdin prompt, and is not a general bypass mechanism — adding risk to any existing action or adding a new non-read-only action to this list would require deliberately changing its `risk` tag in `tools/action_registry.py`.

## 9. Test Results

```
python -m unittest discover -s tests -v   → 207 passed, 0 failed, 0 errors
python -m compileall . -q                  → clean, no errors
```

`tests/test_milestone3.py` has 30 tests, in two distinct categories that
are **not** the same kind of proof and are reported separately below.

### 9.1 Same-process integration tests (`TestRealRemoteAgentEndToEnd`, 7 tests)

Runs a real `WindowsDeviceAgent` HTTP server on a background thread of the
*same* test process, paired with a real `DeviceAgentConnectionManager` also
in that process, driven through
`tool_router.execute_tool(..., {"device_id": "remote_laptop"})` in
`REMOTE_AGENT` mode. Transport, auth, pairing, and the executor allowlist
are all real; only `subprocess.Popen` (the actual Task Manager launch) and
the interactive confirmation `input()` prompt are mocked, the same
convention already used by the Milestone 1/2 suites. This proves the
transport/auth/dispatch logic is correct, but it does **not** prove the
controller and agent can run as separate OS processes.

### 9.2 Genuine separate-OS-process end-to-end tests (`TestSeparateOSProcessRemoteAgent`, 5 tests)

The agent is launched via `subprocess.Popen` running
`tests/_subprocess_agent_runner.py` — a real child process with its own
PID and its own `WindowsDeviceAgent` instance that the test process never
holds a Python reference to. The test process (acting as the controller)
learns the agent's host/port/device_id and pairing code only by reading
them back off the child's stdout, then reaches it purely over a real
`127.0.0.1` TCP connection.

- **Action used**: `agent_health_check`, a new READ_ONLY, side-effect-free
  diagnostic action (no subprocess, no filesystem writes, no window). It is
  the only executor action explicitly allowlisted to skip the confirmation
  prompt, so the child process can run with `stdin=subprocess.DEVNULL` —
  there is no interactive prompt for it to block on, and no other action's
  confirmation gate is affected.
- **What proves separate-OS-process execution**:
  1. `self.proc.pid != os.getpid()` — a distinct OS process (`test_agent_runs_in_a_different_os_process`).
  2. A successful call succeeds only while that PID is alive; after
     `self.proc.terminate()`, the identical call immediately fails with
     `agent_unavailable`/`connection_timeout` — proving the earlier success
     genuinely depended on that live, separate process rather than any
     accidental in-process code path (`test_agent_process_termination_proves_boundary_dependency`).
  3. Pairing/auth/dispatch happen entirely over the real HTTP transport —
     the test process has no constructor reference to the agent's
     `WindowsDeviceAgent`, `TrustStore`, or `PairingManager` objects; it only
     has host/port/credential strings parsed from subprocess stdout.
- **Process termination**: `_terminate_process()` calls `proc.terminate()`
  then `proc.wait(timeout=5)`, escalating to `proc.kill()` +
  `proc.wait(timeout=5)` if the graceful terminate doesn't land in time.
  This runs in `tearDown()` unconditionally, and `setUp()` wraps agent
  startup/pairing in `try/except` so a failure partway through setup still
  terminates the child before re-raising — no test path can leave an
  orphaned process behind. Verified manually post-run: 0 lingering
  `python.exe` processes after the suite completes.
- **No hardcoded ports/credentials**: the child is started with `--port 0`
  (OS-assigned ephemeral port) and pairing credentials are generated by the
  real pairing flow (`secrets.token_hex`), exactly as in production.
- **Invalid/revoked credential handling**, exercised against the real
  separate process: tampering the stored credential produces
  `invalid_credentials` from the agent's real 401 response
  (`test_invalid_credential_rejected_by_separate_process`); revoking
  controller-side trust produces `device_revoked` without the agent process
  ever being contacted, confirmed by asserting `self.proc.poll() is None`
  immediately after (`test_revoked_credential_rejected_without_contacting_agent`).

All 207 tests, including all 12 in `test_milestone3.py`'s two end-to-end
classes, pass with no hangs or timeouts.

## 10. Known Limitations

- Phone (`android`) devices are not yet routed through `device_agent`; only
  the `laptop` device type is wired to `DeviceAgentConnectionManager` in
  this milestone.
- `agent/device_dispatch.py` classifies remote failures via message-string
  matching against the existing transport/credential-store error strings.
  This is stable because those strings are already treated as a contract
  within `device_agent` (used verbatim in M1/M2 tests), but it is still
  string-based rather than a typed error contract from the transport layer.
- The separate-OS-process test only exercises one READ_ONLY action
  (`agent_health_check`). No confirmation-gated action (e.g.
  `open_task_manager`) has been proven safe to execute across a real
  process boundary in an automated test, since that would require feeding
  a real `y`/`n` answer into the child process's stdin without risking a
  hang — deliberately out of scope here to avoid any risk of launching a
  real GUI application or blocking on stdin during CI.
- The separate-process test's reader thread reads the child's combined
  stdout/stderr stream; if the agent process ever writes unexpected
  interleaved output before the `READY`/`PAIRING` markers, the line-matching
  helper will still find them as it filters by prefix, but this has not been
  stress-tested under heavy log volume.

## 11. What Remains for M4

- Route phone/Android actions through an equivalent device agent transport.
- Replace message-string classification with a typed error contract
  returned by `device_agent.transport` (e.g. an `error_code` field on every
  transport-level failure) instead of parsing human-readable messages.
- Extend the separate-OS-process harness to a confirmation-gated action
  using a scripted, non-interactive answer channel (e.g. a dedicated
  test-only auto-approve hook that is explicitly disabled outside of tests),
  without weakening the production confirmation gate.
- Per-device default execution mode (currently one global
  `DEVICE_EXECUTION_MODE` for all devices) if mixed local/remote fleets are
  needed.
