# Dual Human Agent Foundation

**Date:** 2026-09-17  
**Purpose:** Preserve a unified, security-first foundation for coordinated Windows and Android assistance without adding advanced autonomy before the security baseline is reliable.

## Architectural Intent

The project remains a local personal assistant with two device-facing agents:

- **Windows agent:** reads laptop hardware, performance, storage, network, and process state, and requests permission for bounded Windows actions.
- **Android agent:** reads authorized ADB device state and performs only allowlisted app-launch and text-input operations after confirmation.
- **Shared context:** SQLite stores device state, task history, and conversation turns; the tool router presents one model-facing interface across devices.

This is a foundation, not a claim that either device integration has passed real hardware acceptance testing.

## Unified Interface

The model-facing contract remains the allowlisted tool schema in `agent/tool_schema.py`. Every routed tool now returns a structured object whose `success` field is authoritative. The router preserves nested failure details and records the actual outcome.

Device records in `devices/device_registry.py` provide a common shape with:

- device identifier, name, and type
- current status and `last_seen`
- capabilities and supported actions
- metadata such as live ADB information

The registry is currently process-local. Persistent device registry storage remains a future hardening task.

## Shared Context and State

`memory/shared_memory.py` provides shared persistence for:

- current device state snapshots
- bounded task history
- per-session conversation history

Writes are parameterized and protected by an in-process lock. SQLite uses WAL and busy timeouts for common contention, validates the schema, and quarantines corrupt database files before reinitialization. The quarantined database is retained; automatic record reconstruction is not claimed.

## Task Status Model

Task records support these statuses:

- `pending`
- `running`
- `waiting_for_permission`
- `failed`
- `completed`
- `verification_failed`

The current planner records terminal outcomes. A task is `completed` only when the result is successful and verified. A command or process-launch request that cannot be independently verified is recorded as `verification_failed`, not as completed. The current implementation does not yet expose a durable live task queue for observing `pending`, `running`, or `waiting_for_permission` transitions; those states are reserved in the persistence model for the next lifecycle layer.

## Action Lifecycle

The intended lifecycle is:

1. **Understand:** interpret the user request through the model and the allowlisted tool schema.
2. **Plan:** select the device, bounded action, and validated parameters.
3. **Authorize:** request confirmation using a target-specific permission key containing device, action, and parameters.
4. **Execute:** invoke only the allowlisted Windows or ADB implementation.
5. **Observe:** collect the returned process, ADB, or device response.
6. **Verify:** require an independent success/verification signal where the platform supports one.
7. **Record:** persist the result, verification state, status, and relevant task context.

The model is not permitted to bypass the router, permission layer, or allowlists. There is no unrestricted shell tool, arbitrary package tool, or filesystem path tool.

## Current Verification Boundaries

- Windows read-only collectors are implemented with `psutil`, but broad production acceptance still needs a real Windows test record.
- Windows launch wrappers confirm that a launch request was accepted; Settings and application completion are not universally verified yet.
- Android app verification uses an ADB window-state query and can be false-negative on some Android versions.
- Android text input now uses validated argument-based ADB calls, but real Unicode behavior varies by device and ROM.
- Model adapters are tested with provider fakes; live API behavior is not verified here.

## Security Invariants

- No unrestricted shell execution.
- No raw user text embedded in ADB command strings.
- Shell/control characters are rejected for phone text input.
- Phone packages and laptop applications are allowlisted.
- Confirmation approvals are target-specific, expiring, and revocable.
- Tool success is based on the returned structured result, not merely dispatch completion.
- Invalid provider responses fail closed before field access.
- Corrupt memory is quarantined rather than silently discarded.
- Real-device success is never inferred from mocked tests.

## Next Foundation Work

1. Add a durable task lifecycle API for pending/running/permission-waiting transitions.
2. Add independent Windows process/UI verification where technically reliable.
3. Add configured Android serial selection and device identity pinning.
4. Persist the device registry with migration and integrity checks.
5. Add separate live-provider, real-laptop, and real-Android integration suites.
6. Only after those controls are operational, consider richer cross-device planning or autonomy.
