# Dual Human Agent Architecture Review

**Date:** 2026-09-17  
**Scope:** Source review after Phases 1-4 remediation. No source code was changed for this review.  
**Test boundary:** Existing tests are unit/mock tests. No real Android device, ADB session, or live model provider was used. Passing tests are not treated as proof of production device capability.

## Executive Summary

The current project provides a unified model-facing tool interface for Windows and Android, process-local device capability metadata, SQLite-backed task/conversation/device-state storage, permission gates, and limited action verification. These are useful foundations for a Dual Human Agent architecture.

It does not yet implement the architecture as a persistent cross-device task orchestrator. There is no capability-based planner, no composite goal/task graph, no durable task queue, no pause/resume state machine, no retry policy, no task identity or step dependency model, and no reliable before/after observation contract across both devices. The phone planner performs one bounded workflow with ADB-based verification; the laptop planner performs one bounded action and explicitly reports that launch completion is not verified.

The strongest accurate classification is **partially implemented**, with several core orchestration capabilities **not implemented**. Android and Windows external behavior remains **only mocked/tested** in the repository tests; no real-device support claim is made.

## Classification Summary

| Question | Classification | Summary |
|---|---|---|
| 1. One goal across Windows and Android | Partially implemented | Both device families are exposed, and `compare_storage` reads both, but no multi-step cross-device goal planner exists. |
| 2. Planner selects by capabilities | Not implemented | Capability metadata and `supports()` exist, but no planner consumes them to select a device/action. |
| 3. Shared memory across devices | Partially implemented | Both planners write to the same SQLite module, but records are independent and not linked into shared goal context. |
| 4. Pause/resume after permission | Not implemented | Permission blocks synchronously; no persisted waiting state or resume operation exists. |
| 5. Observe state before/after execution | Partially implemented | Phone prechecks and app verification exist; laptop actions lack action-specific observation and the generic verifier is not integrated. |
| 6. Verification uses real state | Partially implemented | Phone app verification queries ADB state; Windows action success is primarily process-launch acceptance, not verified state. |
| 7. Safe retry of failed step | Not implemented | No retry policy, idempotency model, attempt record, or retry API exists. |
| 8. Execution vs verification failure | Partially implemented | Status vocabulary and phone branching distinguish some cases, but there is no uniform lifecycle/status update system. |
| 9. Context across multiple steps | Partially implemented | Conversation history persists, but task steps have no IDs/dependencies and the conversation loop currently stops after one tool-calling round. |
| 10. Ready for persistent task queue | Partially implemented | SQLite and status vocabulary provide a starting point, but the schema/API lacks queue identity, leases, transitions, recovery, and step data. |

## 1. Can One User Goal Be Executed Across Both Windows and Android?

**Classification: Partially implemented.**

Evidence:

- `agent/tool_schema.py` exposes Windows, Android, and cross-device tools through one tool list.
- `agent/tool_router.py` dispatches both device families through one router.
- `compare_storage()` collects laptop storage and phone storage in one response.
- `planner/task_planner.py` contains separate `run_phone_task()` and `run_laptop_task()` functions.

Missing behavior:

- There is no goal object containing multiple device steps.
- There is no cross-device plan such as “inspect the laptop, then open/search on the phone, then report the combined outcome.”
- There is no dependency, ordering, handoff, compensation, or aggregate success policy between Windows and Android steps.
- The LLM may emit multiple tool calls, but that is model behavior rather than a controlled cross-device planner. The conversation loop does not currently complete a follow-up model round after tool calls.

The current system can expose both devices in one interface and run a deliberately coded cross-device read operation. It cannot reliably execute an arbitrary user goal as a coordinated Windows-and-Android workflow.

## 2. Can the Planner Select a Device Based on Capabilities?

**Classification: Not implemented.**

Evidence:

- `devices/device_registry.py` stores `capabilities` and `supported_actions`.
- `devices.device_registry.supports(device_id, capability)` can answer a single capability query.
- Built-in device records list capabilities for laptop and phone.

Missing behavior:

- `planner/task_planner.py` accepts a concrete phone app or laptop action; it does not accept a goal and select a device.
- No function searches registered devices for a capability.
- `agent/tool_schema.py` metadata describes `device_type`, but the router does not use it to select or validate a target device.
- There is no availability, priority, health, or capability negotiation policy.

The metadata is a registry foundation, not an active capability-based planner.

## 3. Is Shared Memory Genuinely Shared Across Devices?

**Classification: Partially implemented.**

Evidence:

- Both phone and laptop planners import `memory.shared_memory.record_task()`.
- Phone execution writes live ADB state through `update_device_state("phone", status)`.
- SQLite contains shared `devices`, `tasks`, and `conversations` tables.
- `get_task_history` reads task records without restricting to one device.
- Conversation history is keyed by session ID rather than device.

Limitations:

- The laptop planner does not persist a pre-execution laptop device-state snapshot or post-action state snapshot.
- Task records contain device and instruction, but no goal ID, task ID, step ID, parent ID, dependency, or cross-device correlation ID.
- The device registry itself remains process-local and is not persisted in SQLite.
- Shared memory is shared storage, not yet shared task context or shared state coordination.
- SQLite behavior is covered by mocked/temp-database tests; production multi-process operation and real deployment recovery remain unverified.

## 4. Can a Task Pause and Resume After Permission Approval?

**Classification: Not implemented.**

Current behavior:

- `request_confirmation()` blocks synchronously on `input()`.
- A denial immediately returns a terminal `failed` result in the planners.
- An approval is cached by a target-specific permission key for the configured expiry window.
- No planner record is created with `waiting_for_permission` before the prompt.
- There is no persisted pending task, continuation token, resume API, or worker that can continue after a later approval.

The permission cache is approval replay control, not task pause/resume. The `waiting_for_permission` value exists in `TASK_STATUSES`, but current code does not use it as a durable lifecycle transition.

## 5. Can the System Observe Device State Before and After Execution?

**Classification: Partially implemented.**

Before execution:

- The phone workflow calls `get_connected_devices()` before permission and execution, updates the phone registry, and stores the ADB status in SQLite.
- The laptop workflow checks only that the laptop registry entry exists; it does not collect a pre-action snapshot.

After execution:

- The phone workflow calls `verify_app_open()` after launching the app and before sending optional search text.
- It does not verify that search text reached the intended field.
- The laptop action wrapper calls `Popen` and returns a launch-request response. It does not query whether the target process or settings page actually appeared.
- `system/verifier.py` can collect generic CPU/RAM values, but `execute_safe_action()` and `run_laptop_task()` do not call it as an action-specific before/after observation.

Therefore, observation is present in one phone workflow, not implemented as a common lifecycle contract across both devices.

## 6. Does Verification Use Real State or Only Command Return Values?

**Classification: Partially implemented.**

Real-state verification present in source:

- `verify_app_open()` runs `dumpsys window windows` and searches for the expected Android package.
- Phone device, battery, storage, and property tools parse actual ADB command output.

Command-result or weak verification:

- Windows `subprocess.Popen` success means only that the launch request was accepted. The target process/UI is not checked.
- `devices/laptop_node.py` intentionally sets successful safe actions to `verified=False` and `status="verification_failed"` because completion is not observed.
- `system/verifier.py` reports a generic system snapshot, not whether a requested action happened.
- Android app verification can be false-negative depending on Android version/window behavior, as documented; no real device has been tested here.

The source distinguishes a real-state check from a command return for the phone app launch, but there is no uniform verification adapter for all device actions.

## 7. Can a Failed Step Be Retried Safely?

**Classification: Not implemented.**

No retry mechanism was found in the planner, router, memory, or task schema:

- No attempt count, retry limit, backoff, retry reason, or retry endpoint exists.
- No idempotency key prevents repeating an action such as opening an app or typing text.
- No action-specific retry policy distinguishes a transient ADB timeout from a failed verification or a user denial.
- A failed planner call records a terminal task history row and returns; it does not create a resumable step.

A caller could manually invoke a planner again, but that is not a safe, auditable retry implementation.

## 8. Can the Agent Distinguish Execution Failure From Verification Failure?

**Classification: Partially implemented.**

Evidence:

- `TASK_STATUSES` includes `failed`, `completed`, and `verification_failed`, as well as future lifecycle statuses.
- Phone app launch failure records `failed`.
- Phone app launch with a failed `verify_app_open()` records `verification_failed`.
- Laptop successful launch requests are explicitly recorded as `verification_failed` because no completion verifier exists.
- `memory.shared_memory._status_for_result()` derives `completed` only from `success=True` and `verified=True`.

Limitations:

- There is no durable task state transition API; statuses are derived while recording a terminal row.
- There is no structured failure category or failed-step field.
- Text-entry failure after a verified app launch is recorded as a generic failed result without preserving the completed app-launch step as a separate step.
- Router-level errors and planner-level task records are not linked by task identity.

The distinction exists in selected paths but is not a complete cross-device execution model.

## 9. Can the System Maintain Task Context Across Multiple Steps?

**Classification: Partially implemented.**

What works:

- `AgentConversation` persists system, user, tool, and assistant turns in SQLite by `session_id`.
- The in-memory history retains recent context and reloads persisted conversation history for the same session.
- A phone workflow keeps local context from app validation through launch, verification, and optional text entry.

What is missing or broken for multi-step task context:

- Task history stores one instruction/result record, not a sequence of typed steps.
- There are no task IDs, step IDs, dependencies, checkpoints, or continuation state.
- Planner state is local to one synchronous function call and is lost when it returns.
- `AgentConversation.run()` has a `for` loop intended for multiple tool rounds, but the `return "The model reached the tool execution limit"` is indented within the loop after the tool-call branch. It therefore returns after the first tool-calling round instead of requesting the model's follow-up response.
- Conversation history is context for the model, not durable execution context for a resumable multi-device task.

Existing tests exercise mocked conversation persistence and one-step planner flows; they do not establish multi-step production orchestration.

## 10. Is the Current Architecture Ready for a Persistent Task Queue?

**Classification: Partially implemented.**

Useful prerequisites already present:

- SQLite storage with schema validation, WAL, busy timeout, rollback, and corruption quarantine.
- A bounded `tasks` table and explicit status vocabulary.
- Task history reads and writes are parameterized and covered by unit tests.
- Permission keys and verification fields can support future lifecycle records.

Required queue capabilities absent:

- Stable task identity and step identity exposed to callers.
- A queue state transition API for `pending -> running -> waiting_for_permission -> running -> completed/failed/verification_failed`.
- Atomic claim/lease ownership, worker identity, heartbeat, stale-task recovery, and concurrency-safe dequeue.
- Persisted plan/step parameters and serialized execution context.
- Idempotency keys and retry/attempt records.
- Resume-after-restart behavior.
- Queue ordering, priority, cancellation, and dependency handling.
- Separate event/audit records for transitions rather than only terminal task history.

SQLite is a possible implementation substrate, but the current `tasks` table is history, not a persistent task queue.

## Architectural Gaps by Layer

### Device layer

Device wrappers exist for bounded Windows and Android actions. Capability metadata exists. Device identity persistence and consistent state snapshots do not.

### Planning layer

One-shot phone and laptop functions exist. Goal decomposition, capability selection, cross-device sequencing, dependencies, retries, and resumability do not.

### Authorization layer

Target-specific confirmation and expiry exist. Waiting-task persistence and later continuation do not.

### Execution layer

Allowlisted execution exists. A common action lifecycle abstraction and idempotent retry semantics do not.

### Observation and verification layer

ADB app verification exists. Windows action verification and a common before/after state contract do not.

### Persistence layer

Shared SQLite memory and terminal status vocabulary exist. Queue records, leases, transitions, and step context do not.

### Conversation layer

Session context persists. Durable task context is separate and absent; the current tool-round control flow prevents reliable multi-step model continuation.

## Next Three Implementation Phases

These phases are ordered by architectural dependency.

### Phase 1: Durable Task and Step Lifecycle

Define stable task/step IDs, goal context, device target, parameters, status transitions, permission-waiting records, event history, and atomic SQLite APIs. Add queue claim/lease/recovery semantics and preserve terminal distinctions between execution and verification failure. This must precede retries or multi-device orchestration because those features need durable identity and state.

### Phase 2: Unified Device Planning, Observation, and Verification

Build a planner that consumes capabilities and live device state, decomposes one goal into ordered device steps, and applies a common Understand -> Plan -> Authorize -> Execute -> Observe -> Verify -> Record lifecycle. Add device-specific observation/verifier adapters, explicit pre/post snapshots, and action-specific idempotency/retry policies. This must follow Phase 1 so every step can be persisted and resumed.

### Phase 3: Resumable Cross-Device Execution and Real Integration Validation

Add a worker/orchestrator that pauses at `waiting_for_permission`, resumes by task ID, executes dependent Windows/Android steps, retries only policy-approved transient failures, and records every transition. Then validate with separate live-provider, real-Windows, and authorized real-Android integration suites. Only after those tests should broader autonomy or richer cross-device goals be considered.

## Final Assessment

The project is a **partially implemented Dual Human Agent foundation**, not a complete Dual Human Agent architecture. It has a shared interface, bounded device actions, shared SQLite persistence, permission controls, and selected verification. It lacks the durable orchestration machinery required to coordinate, pause, resume, retry, verify, and recover a multi-step goal across Windows and Android.
