# Milestone 4 Report — Capability-Based Device Selection and Registry Improvement

## 1. Architecture Analysis Recap

See the Phase 0 analysis delivered before implementation for the full
inspection of `devices/device_registry.py`, `devices/laptop_node.py`,
`devices/phone_node.py`, `planner/task_planner.py`, `agent/tool_router.py`,
`agent/device_dispatch.py`, `agent/execution_config.py`, and
`device_agent/connection_manager.py`. Key findings that shaped this
milestone:

- The registry already had separate `capabilities` and `supported_actions`
  fields, but nothing enforced a relationship between them, and no central
  "what does action X require" table existed.
- Laptop's `capabilities` list was stale (missing 4 of its 5 real actions).
- Phone's real dispatch path (`run_phone_task`) never consulted the
  registry's `supported_actions`/`capabilities` at all — it only checked
  `phone_node.is_known_app`, a separate, hardcoded allowlist.
- Phone has no pairing/trust model (`device_agent` is Windows-only); its
  "availability" is a live ADB query, not a registry-tracked state.

## 2. Device Capability Model

Every device entry (unchanged shape, `devices/device_registry.py`) still
carries:

```
device_id (id), device_type (type), display_name (name), agent_version,
capabilities, supported_actions, connection_state, pairing_state,
last_seen, transport (endpoint metadata)
```

M4 treats these as four **separable** concerns, never substituting one for
another:

| Concern | Field(s) | Meaning |
|---|---|---|
| A. Advertised capability | `capabilities` | The device *claims* it can do this. Never itself proof of safety or current executability. |
| B. Supported action | `supported_actions` | The device is wired to a real executor/ADB path for this specific `action_id`. |
| C. Current availability | `connection_state` (Windows) / live ADB query (Android) | Whether the device is reachable *right now*. |
| D. Trust/pairing status | `pairing_state` | Windows-only; Android has no equivalent (see §6). |

`agent/device_selector.py` checks all four, in that order, before ever
returning a device as selected — a capability claim alone never authorizes
anything.

## 3. Action Capability Mapping (`agent/action_capabilities.py`)

Single source of truth, one `ActionRequirement` per real action:

| action_id | required_capability | device_types | risk | confirmation | args |
|---|---|---|---|---|---|
| `open_task_manager` | `open_task_manager` | windows | LOW | yes | – |
| `open_storage_settings` | `open_storage_settings` | windows | LOW | yes | – |
| `open_network_settings` | `open_network_settings` | windows | LOW | yes | – |
| `open_laptop_app` | `open_laptop_app` | windows | LOW | yes | `app_name` |
| `agent_health_check` | `agent_health_check` | windows | READ_ONLY | no | – |
| `open_app` | `open_app` | android | MEDIUM | yes | `app_name` |
| `send_text` | `send_text` | android | MEDIUM | yes | `text` |

This does not duplicate or replace `tools/action_registry.py` (the
executor's own allowlist), `agent/tool_schema.py` (the LLM-facing schema),
or `devices/phone_node.KNOWN_APPS` (the phone app allowlist) — all three
remain fully in force and are checked independently, later, at execution
time. Only actions that are genuinely implemented today are listed; no
Android capability was invented.

## 4. Device Selection (`agent/device_selector.py`)

`select_device(action_id, device_id=None)` returns either
`{"success": True, "device_id": ..., "device": {...}}` or a structured
failure. Rules implemented:

- **Explicit `device_id`** is always respected: if it fails any check, that
  exact failure is returned — the selector never substitutes a different
  device (`test_explicit_device_cannot_silently_switch`).
- **No `device_id`**: the type-appropriate default
  (`agent.device_dispatch.DEFAULT_DEVICE_ID`, `"laptop"`, for windows;
  `DEFAULT_ANDROID_DEVICE_ID`, `"phone"`, for android) is preferred if
  eligible.
- If the default isn't eligible and exactly one other device is, that one
  is selected.
- If zero devices are eligible → `no_matching_device`.
- If 2+ are eligible and neither is the default → `ambiguous_device`
  (with a `candidates` list), never guessed.
- Blank explicit `device_id` → `missing_device_id`, never silently coerced
  to the default.

Windows pairing/mode checks call `agent.device_dispatch.get_execution_mode()`
directly (not a separately-imported copy), so the selector and the
dispatcher can never disagree about which mode is active — patching the
dispatcher's mode in tests automatically keeps the selector consistent.
Android devices skip pairing/mode checks entirely (see §6).

## 5. Laptop Support

All 5 laptop actions (`open_task_manager`, `open_storage_settings`,
`open_network_settings`, `open_laptop_app`, `agent_health_check`) are
unchanged in behavior and now flow through
`agent/tool_router._dispatch_with_selection`:

```
tool_router.<action>(device_id=None)
  → device_selector.select_device(action_id, device_id)
  → (on success) device_dispatch.dispatch_device_action(action_id, device_id=<resolved>, ...)
```

`dispatch_device_action` is untouched and still independently re-validates
capability/pairing/mode before executing — the selector is a filter in
front of it, not a replacement.

## 6. Android / Phone Support

**Inspected first, as required.** `devices/phone_node.py` is ADB-only:
`open_app` (via `monkey -p <pkg> -c android.intent.category.LAUNCHER`),
`send_text` (via `input text` / clipboard broadcast), `get_device_info`,
`get_battery_info`, `get_storage_info`, plus `verify_app_open` and
`is_known_app` helpers. There is no APK, no wireless control, no
accessibility service, no device-owner mode, and no silent install — none
of that was added in this milestone, and `ActionRequirement.execution_constraints`
for `open_app`/`send_text` says so explicitly ("Requires a USB-authorized
('device' state) adb connection... No wireless, accessibility,
device-owner, or silent-install control is implemented.").

`planner.task_planner.run_phone_task` now calls
`device_selector.select_device("open_app", device_id=device_id)` before its
existing logic, and **only** before it — every existing check is
unchanged and runs in the same order as before:

```
select_device("open_app")   ← new
  → get_connected_devices() / update_device / update_device_state   ← unchanged
  → is_known_app() allowlist check                                  ← unchanged
  → build_permission_key / request_confirmation                     ← unchanged
  → open_app() / verify_app_open() / send_text()                    ← unchanged
```

Phone's registry entry was corrected for accuracy (§7) but no pairing
model was introduced — `_pairing_ok()` in the selector returns `(True, None)`
unconditionally for non-windows device types, with an explicit comment
that Android availability is intentionally left to the real, live ADB
query rather than an invented trust/heartbeat state.

## 7. Registry Consistency Changes (`devices/device_registry.py`)

- Laptop `capabilities` now includes all 5 real actions (previously only
  listed `open_task_manager`); the pre-existing diagnostic tags
  (`system_diagnosis`, `cpu_status`, etc., relied on by
  `device_registry.supports(...)` in `tests/test_core.py`) were preserved.
- Phone `capabilities` gained `get_storage` (already implemented via
  `phone_node.get_storage_info`, previously unlisted). `supported_actions`
  is unchanged (`open_app`, `send_text` — the only two actions that are
  confirmation-gated and go through `run_phone_task`).

## 8. Availability and Connection State

States in use (unchanged from M2/M3, no new/contradictory system
introduced): `pairing_state ∈ {unpaired, pairing, paired, revoked}`,
`connection_state ∈ {disconnected, connecting, connected, unreachable}`.
The selector's `_pairing_ok` combines them for windows devices only, and
only when `get_execution_mode() != IN_PROCESS` (IN_PROCESS never contacts
a remote agent, so pairing is irrelevant to it — unchanged from M3). No
periodic heartbeat loop exists; `device_registry.record_heartbeat()` is
called only reactively (after a successful remote dispatch), never on a
timer. This is an explicitly documented limitation, not simulated.

## 9. Structured Results

All selector failures share one shape (matching M3's `dispatch_device_action`
error convention so existing result-shape expectations are preserved):

```json
{
  "success": false,
  "error_type": "capability_mismatch",
  "device_id": "laptop",
  "action": "open_app",
  "message": "...",
  "retryable": false
}
```

`error_type` values introduced/reused: `missing_device_id`, `unknown_device`,
`unsupported_action`, `capability_mismatch`, `device_not_paired`,
`device_revoked`, `device_unavailable` (`retryable: true`),
`no_matching_device`, `ambiguous_device` (adds a `candidates` list). No
credentials, tokens, or filesystem paths appear in any message.

## 10. Security Considerations

- The selector never bypasses `tools/action_registry`, `tools/executor`'s
  confirmation gate, `device_agent`'s pairing/trust/replay checks, or
  `phone_node`'s ADB/`KNOWN_APPS` allowlist — it only decides which
  *device* is a candidate, strictly before any of those run.
- A capability claim never authorizes execution by itself
  (`test_capability_mismatch_rejected_without_reaching_dispatch`,
  `test_capability_mismatch_prevents_any_adb_call` prove the underlying
  dispatcher/ADB call is never reached when the selector rejects).
- No new fallback path was introduced: a selector rejection is returned
  immediately by `tool_router`/`run_phone_task`, never retried against a
  different device or a different execution mode
  (`test_selector_rejection_never_falls_through_to_dispatch`).
- No shell/arbitrary command execution, no new phone pairing/trust model,
  no wireless/accessibility/device-owner/silent-install behavior was added.

## 11. Changed / Added Files

| File | Change |
|---|---|
| `agent/action_capabilities.py` | **New.** Central action → capability/device-type/risk/confirmation/argument-schema table. |
| `agent/device_selector.py` | **New.** Capability + pairing/availability-based device selection, structured results. |
| `devices/device_registry.py` | Corrected laptop/phone `capabilities` lists for accuracy (no behavior change to any function). |
| `agent/tool_router.py` | Added `_dispatch_with_selection`; the 5 laptop tool functions now resolve their device via `select_device` before `dispatch_device_action`. |
| `planner/task_planner.py` | `run_phone_task` gained optional `device_id`, now calls `select_device("open_app", ...)` before its existing (unchanged) ADB/permission flow. |
| `tests/test_milestone3.py` | Updated 3 dynamically-registered test devices to include `capabilities` (previously only `supported_actions`), required once the selector started enforcing the capability check. |
| `tests/test_milestone4.py` | **New.** 38 tests across capability mapping, explicit/automatic selection, laptop/phone integration, and no-silent-fallback. |
| `docs/MILESTONE_4_REPORT.md` | **New.** This report. |

`agent/device_dispatch.py`, `agent/execution_config.py`, `device_agent/*`,
`tools/executor.py`, `tools/action_registry.py`, and
`devices/phone_node.py` were **not modified** — execution/authorization
logic itself is untouched; only what gates entry to it changed.

## 12. Test Results

```
python -m unittest discover -s tests -v   → 245 passed, 0 failed, 0 errors
python -m compileall . -q                  → clean, no errors
```

245 = 207 pre-M4 tests (all still passing, unmodified in behavior) + 38 new
`tests/test_milestone4.py` tests.

### Implemented functionality (verified by passing tests)
- Central action capability table, covering exactly the 7 actions that are
  genuinely implemented today.
- Deterministic device selection: explicit-device respect, default-device
  tie-breaking, single-candidate auto-selection, ambiguous/no-match
  failure — all with real `device_registry` state, no mocked selection
  logic.
- Genuine integration into both entry points: `tool_router` (spied, not
  mocked, via `wraps=`) and `run_phone_task` (same), proving the selector
  is actually called, not merely present in the codebase.
- Proof that a capability-mismatched device never reaches the real
  dispatcher (`mock_dispatch.assert_not_called()`) or a real ADB call
  (`mock_adb.assert_not_called()`).
- All pre-existing M1–M3 functionality (177 + 25 + 5 tests) unaffected.

### Prepared interfaces (exist, not yet exercised end-to-end with real hardware)
- `agent.device_selector` supports arbitrary future android device_ids
  beyond `"phone"` (e.g. a second physical phone) — the selection logic is
  device-count-agnostic, only the `phone_node` ADB layer itself currently
  assumes a single connected device (`_first_device()`).

### Explicitly not implemented (documented, not claimed)
- No Android capability beyond what `phone_node.py` already does (no APK,
  no wireless/accessibility/device-owner/silent-install control).
- No phone pairing/trust/revocation model — Android availability remains a
  live ADB query, not a tracked state.
- No periodic heartbeat/liveness loop for Windows devices.

### Mocked vs. real-device tests
- All Milestone 4 tests use mocked ADB (`patch.object(phone_node, "_run_adb", ...)`)
  and mocked `subprocess.Popen`, consistent with the rest of the suite —
  no real phone or real Task Manager launch is exercised here.
- Real-transport/real-process validation (genuine HTTP + genuine separate
  OS process) remains as established in Milestone 3
  (`tests/test_milestone3.py`); M4 adds a selection layer in front of that
  already-real path without re-testing the transport itself.

## 13. Known Limitations

- `run_phone_task` only capability-validates the primary `open_app` action;
  a conditional `send_text` capability check (when `search_text` is passed)
  is not separately validated by the selector — it still runs through the
  existing, unchanged `phone_node.send_text` call. Documented here rather
  than added speculatively.
- The read-only phone tools (`get_phone_info`, `get_phone_battery`,
  `get_phone_storage`, `get_phone_devices`) are not routed through the
  selector, matching the same scope boundary as M3 (only confirmation-gated
  actions are selector/dispatch-gated; plain diagnostic getters are not).
- Availability for Windows devices is still reactive (updated after a
  dispatch attempt), not a live heartbeat; documented, not invented.

## 14. M5 Recommendations

- Extend `phone_node` to support multiple concurrently connected ADB
  devices (currently `_first_device()` picks the first one), so the
  selector's multi-android-device logic has something real to select
  between.
- Add a conditional capability check for `send_text` when `search_text` is
  provided, instead of relying solely on `open_app`'s validation.
- Add a periodic heartbeat scheduler for Windows devices so
  `connection_state` reflects reality between dispatch attempts, not just
  immediately after one.
