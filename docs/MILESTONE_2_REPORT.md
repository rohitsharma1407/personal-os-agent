# Milestone 2 Report: Secure Device Pairing and Persistent Identity

**Date:** 2026-09-17
**Scope:** Windows Device Agent only. Android pairing is explicitly out of
scope for this milestone. No advanced autonomy was added.

## Summary

Milestone 1 gave the Windows agent a real local-transport process boundary
authenticated by a single static per-process token. Milestone 2 replaces that
with a persistent device identity for both the agent and the controller, a
trust store of paired controller credentials, an explicit pairing protocol
with expiry/attempt-limiting/replay protection, credential rotation, and
two-sided revocation. The controller now integrates through a
`DeviceAgentConnectionManager` that never silently falls back to in-process
execution and always fails closed with a structured error when a device is
unreachable, unpaired, or revoked.

## Files Changed / Added

### New

- `device_agent/storage/json_store.py` - generic atomic JSON store with corruption quarantine
- `device_agent/security/identity.py` - persistent `DeviceIdentity` + `IdentityStore`
- `device_agent/security/trust_store.py` - agent-side controller credential store
- `device_agent/security/pairing.py` - `PairingManager`, pairing session state machine, error taxonomy
- `device_agent/security/controller_credentials.py` - controller-side device credential store
- `device_agent/connection_manager.py` - `DeviceAgentConnectionManager` (controller integration)
- `tests/test_pairing.py` - 21 new regression tests
- `docs/DEVICE_IDENTITY.md`, `docs/DEVICE_PAIRING.md`, `docs/MILESTONE_2_REPORT.md`

### Modified

- `device_agent/transport/local_http.py` - added `Authenticator` abstraction
  (`StaticTokenAuthenticator` for Milestone 1 compatibility,
  `CredentialAuthenticator` for Milestone 2), `/pair` and `/rotate` endpoints,
  `LocalAgentClient.pair()` / `.rotate()`, `controller_id` header support.
  `/execute` behavior for Milestone 1 callers (static token) is unchanged.
- `device_agent/windows_agent.py` - loads/creates a persistent identity,
  wires a `TrustStore` + `PairingManager`, exposes `begin_pairing()` /
  `revoke_controller()`, manifest `device_id` now comes from identity instead
  of the hardcoded string `"windows-agent"`.
- `device_agent/client.py` - `WindowsAgentClient` accepts `controller_id` and
  adds `rotate_credential()`.
- `devices/device_registry.py` - added `pairing_state`, `connection_state`,
  `agent_version`, `last_heartbeat`, `transport` fields to every device
  record, plus `mark_paired()`, `mark_revoked()`, `set_connection_state()`,
  `record_heartbeat()`. Existing fields and functions are unchanged; existing
  tests continue to pass unmodified.
- `tests/test_device_agent.py` - integration test `setUp` updated to pair a
  fresh controller identity against the agent (via `begin_pairing()` +
  `LocalAgentClient.pair()`) instead of using a static token, since
  `WindowsDeviceAgent` no longer accepts a `token=` constructor argument.
  No assertions were weakened or removed.

## Tests

- 21 new tests in `tests/test_pairing.py`, split into three explicitly
  labeled sections:
  1. **Identity persistence and corruption** (`TestIdentityPersistence`) -
     real filesystem, no network, no mocking.
  2. **Pairing/trust-store logic** (`TestPairingLogic`) - in-memory, no
     transport at all; exercises approval, denial, expiry, duplicate use,
     attempt-limiting, revocation, rotation, unknown-controller rejection.
  3. **Connection manager integration** (`TestConnectionManagerIntegration`)
     - real HTTP transport, a real `WindowsDeviceAgent` process wrapper, and
     a real `DeviceAgentConnectionManager`; Windows action execution itself
     is mocked at the `subprocess.Popen` boundary only, matching the
     mocking convention already used throughout the existing suite.
- `tests/test_device_agent.py`'s existing 19 Milestone 1 tests were updated
  (not weakened) to use the new pairing-based credential flow.
- Full suite: **177 tests, 177 passed, 0 failed, 0 errors.**
- `python -m compileall . -q`: clean, exit code 0.

## Transport Integration Status

- `DeviceAgentConnectionManager.execute()` is now the controller-side entry
  point for reaching the Windows agent. It:
  - Returns `{"success": False, "message": "...not paired..."}` immediately,
    without any network call, for an unpaired device.
  - Returns `{"success": False, "message": "...revoked..."}` immediately,
    without any network call, for a revoked device.
  - Returns `{"success": False, "message": "Windows device agent
    unreachable: ..."}` for a paired-but-unreachable agent (verified with a
    real dead loopback socket in tests).
  - Never falls back to calling `tools.executor.execute_action` in-process.
- The rest of the controller (`agent/tool_router.py`, `planner/task_planner.py`)
  has **not** been switched over to `DeviceAgentConnectionManager` yet - that
  in-process call path is unchanged pending a later milestone that also
  covers the Android side and the capability-based device selection work
  from Phase 3 of the original architecture request. This milestone's scope
  was the pairing and transport-security layer, not the switchover of every
  caller.

## Real vs. Mocked Validation

**Mocked (unit/integration test suite):** all 177 tests, including the 21
new pairing tests. Windows `subprocess.Popen` is patched wherever an action
would otherwise actually launch a program; permission confirmation is
patched (`builtins.input`) wherever a test exercises an allowlisted action.

**Real, separate-process validation performed manually during this
milestone** (not part of the automated suite, but executed and observed
directly):

1. Started `python -m device_agent.windows_agent` as its own OS process
   (`Windows Device Agent listening on 127.0.0.1:63824`, real random device
   ID from `IdentityStore`).
2. Issued the agent's local `pair` console command, producing a real
   `pairing_id` / `pairing_code`.
3. From a **second, separate Python process**, used
   `DeviceAgentConnectionManager.pair_with_agent(...)` to complete pairing
   over real loopback HTTP. Result: `{'success': True, 'device_id':
   'windows-laptop'}`.
4. From that same second process, called `.execute('windows-laptop',
   'not_a_real_action')` - a real authenticated `/execute` round trip across
   two OS processes - and got back `{'success': False, 'message': 'Unknown
   action: not_a_real_action'}`, proving the credential authenticated
   correctly and the allowlist rejection is enforced end-to-end for real.
5. From a third script, sent a forged credential
   (`token="forged-credential"`, `controller_id="attacker"`) to the same
   live agent process and confirmed it was rejected:
   `authentication rejected by device agent`.
6. Re-using an already-consumed pairing code against the same agent process
   correctly failed with `"pairing session already used"`.

**Known limitation surfaced by real-process testing (not previously
covered by mocked tests):** executing an action that requires interactive
permission confirmation (e.g. `open_task_manager`) against a *headless,
separately-running* agent process could not be completed end-to-end in this
manual validation, because `security.permissions.request_confirmation()`
reads from the agent process's own `stdin`, which was concurrently occupied
by the agent's local pairing REPL loop. This is now documented as a known
limitation in `docs/DEVICE_PAIRING.md` and is an open item for a future
milestone (e.g. a controller-mediated approval channel over the same
authenticated transport, rather than local `input()`).

No Android device or Android code path was touched or validated in this
milestone.

## Security Properties Verified

- No hardcoded identity or credential anywhere in source (`grep`-verified:
  the old `device_id="windows-agent"` literal is gone).
- No credential or pairing code is ever logged in plaintext (only pairing
  IDs and controller IDs are logged, never codes or credentials).
- Pairing codes are single-use, expire after 5 minutes, hashed at rest in
  memory, and lock out after 5 failed attempts.
- Every `/execute` and `/rotate` request is replay-guarded (nonce + 30s
  timestamp window) in addition to being authenticated.
- Revocation is enforced independently on both the agent and controller
  sides and takes effect immediately (no cache, no grace period).
- Credential rotation invalidates the old credential atomically.

## Limitations Carried Forward

See `docs/DEVICE_PAIRING.md` "Known Limitations" for the full list:
symmetric (not asymmetric) credentials, local-only pairing initiation,
headless-confirmation blocking, loopback-only transport, and best-effort
file permissions.

## Milestone 3 Readiness

Milestone 2 is validated: full suite green, compile clean, and real
cross-process pairing/authentication behavior manually confirmed. Milestone
3 (capability registry v2 and capability-based device selection) can begin
on request.
