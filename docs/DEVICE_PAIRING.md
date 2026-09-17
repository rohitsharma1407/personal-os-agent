# Device Pairing

This document describes the controller-agent pairing protocol, trust model,
credential lifecycle, storage, and revocation process introduced in
Milestone 2. It covers the Windows Device Agent only; Android pairing is out
of scope for this milestone (see `docs/PROFESSIONAL_DEVICE_AGENT_ARCHITECTURE.md`).

## Trust Model

There are two parties:

- **Agent** (e.g. `WindowsDeviceAgent`) - runs on the controlled device, holds a
  persistent identity (`docs/DEVICE_IDENTITY.md`) and a **trust store**
  (`device_agent.security.trust_store.TrustStore`) mapping
  `controller_id -> paired credential`.
- **Controller** - runs the brain/planner, holds its own persistent identity
  and a **controller credential store**
  (`device_agent.security.controller_credentials.ControllerCredentialStore`)
  mapping `device_id -> {controller_id, credential, host, port}`.

Trust is established once, explicitly, through the pairing flow below, and
then used for every subsequent `/execute` and `/rotate` request. There is no
implicit trust based on device name, IP address, or process ownership.

## Pairing Flow

```
Unpaired Agent
    |  (local operator action, e.g. typing "pair" at the agent's own console)
Pairing Request (pairing_id + short-lived pairing_code)
    |
User Approval  <- the operator manually communicates pairing_id/pairing_code
    |             to the controller through some channel outside this system
    |             (this is the actual point of "user approval": only someone
    |              with access to the agent's own console/output can obtain it)
Identity Verification (controller presents pairing_id + pairing_code + its own controller_id)
    |
Credential Establishment (agent generates a new random secret, stores it
    |                       against controller_id in its trust store)
Paired State (both sides now hold the same secret, keyed by controller_id / device_id)
    |
Authenticated Communication (/execute, /rotate all require the credential)
```

### Step-by-step

1. **`WindowsDeviceAgent.begin_pairing()`** must be invoked by a local operator
   action (the reference CLI's `pair` command). It is *never* reachable over
   the network. It returns `{pairing_id, pairing_code, expires_at}`.
   - `pairing_code` is 8 hex characters (32 bits) of `secrets.token_hex`.
   - The session expires after `PAIRING_TTL_SECONDS` (default 300s).
   - The code is hashed (SHA-256) in memory; the plaintext is never persisted
     and is discarded once consumed.
2. The operator relays `pairing_id` and `pairing_code` to whoever is
   configuring the controller (in a single-user personal deployment this is
   the same person, typically by reading it off the agent's own console).
3. The controller calls `DeviceAgentConnectionManager.pair_with_agent(device_id,
   host, port, pairing_id, pairing_code)`, which POSTs to the agent's `/pair`
   endpoint with its own `controller_id` (from its persistent identity).
4. The agent's `PairingManager.complete_pairing(...)`:
   - Rejects unknown/expired/already-consumed pairing IDs.
   - Rejects a wrong code, up to `MAX_PAIRING_ATTEMPTS` (default 5) attempts,
     after which the session is destroyed outright (`PairingAttemptsExceeded`).
   - On success, generates a new random credential via `TrustStore.add()` and
     returns it in the (one-time) `/pair` response body.
5. The controller stores `{controller_id, credential, host, port}` in its
   `ControllerCredentialStore`, keyed by `device_id`.
6. All subsequent requests present `Authorization: Bearer <credential>` and
   `X-Controller-Id: <controller_id>`; the agent's `CredentialAuthenticator`
   checks these against the trust store on every request.

### Replay Protection

Every `/execute`, `/pair`, and `/rotate` request includes a `nonce` and
`timestamp`. The agent's `ReplayGuard` rejects:

- Timestamps more than 30 seconds from the agent's clock.
- A `nonce` value it has already seen within that window.

This applies to pairing requests too - an attacker cannot replay a captured
`/pair` request even before a credential exists.

## Credential Rotation

`DeviceAgentConnectionManager.rotate_credential(device_id)`:

1. Sends an authenticated request to `/rotate` (must present the **current**
   valid credential - an unauthenticated caller cannot rotate anything).
2. The agent's `TrustStore.rotate(controller_id)` generates a new credential,
   replacing the old one immediately (the old one stops working the instant
   rotation completes).
3. The controller updates its local `ControllerCredentialStore` entry.

Rotation on a revoked credential raises `PermissionError` and is rejected.

## Revocation

Revocation is enforced independently on both sides:

- **Agent-side** (`WindowsDeviceAgent.revoke_controller(controller_id)` ->
  `TrustStore.revoke()`): the agent will reject that controller's credential
  on every future request, even if the controller never finds out. This is
  the authoritative enforcement point - a compromised or lost controller
  credential can always be cut off directly at the agent.
- **Controller-side** (`DeviceAgentConnectionManager.revoke_device(device_id)`
  -> `ControllerCredentialStore.revoke()`): the controller refuses to even
  attempt to contact a device it has locally revoked. `execute()` and
  `get_client()` fail closed **without making a network call**.

Revocation takes effect immediately; there is no cache or grace period.

## Re-pairing

If a controller's local credential store is lost (e.g. deleted, corrupted),
it has no way to reconstruct trust - it must go through `begin_pairing()` /
`pair_with_agent()` again. Because `controller_id` comes from the
controller's own persistent identity, re-pairing under the *same*
`controller_id` simply overwrites the trust-store entry for that controller
with a new credential (`TrustStore.add()`); it does not require the agent to
forget the previous pairing history, and it still requires a fresh,
explicit, local pairing code.

## No Silent Pairing

- `/pair` never succeeds without a caller presenting a valid, unexpired,
  unconsumed, correctly-guessed pairing code that was created by a local
  agent-side action.
- `/execute` and `/rotate` never succeed without a previously-established,
  non-revoked credential.
- A corrupted identity or trust store is never silently repaired or replaced
  with a fresh one - see `docs/DEVICE_IDENTITY.md` and the "Corruption
  Handling" section below.

## Corruption Handling

Both the agent's trust store and the controller's credential store use the
same `AtomicJSONStore` pattern as identity: schema-validated JSON, atomic
writes, and quarantine-then-raise on any parse or schema failure
(`TrustStoreCorruptionError` / `ControllerCredentialStoreCorruptionError`).
A corrupted trust store means **all** paired controllers for that agent lose
access simultaneously and must re-pair - this is intentional fail-closed
behavior; the alternative (best-effort partial recovery of a tampered trust
file) is not implemented and would be a security risk if it were.

## Known Limitations

- **Symmetric credentials, not asymmetric keys.** Trust is a shared secret
  (`secrets.token_hex(32)`), authenticated via constant-time comparison, not
  a public/private keypair or certificate. This avoids adding a new
  cryptography dependency in this milestone but means the agent and
  controller both hold the same bearer secret (compromise of either side
  compromises the pairing). A future milestone could move to per-device
  asymmetric keys (e.g. `cryptography`'s Ed25519) for stronger properties
  (no secret needs to be transmitted at all after initial exchange).
- **Local trust only.** `begin_pairing()` is a local, in-process/console
  action; there is no remote "approve pairing" UI. This is deliberate - it
  guarantees pairing requires physical/local access to the agent - but it
  means pairing cannot be initiated purely from the controller side.
- **Headless confirmation.** Executing an action that requires interactive
  permission confirmation (`security.permissions.request_confirmation`) still
  reads from the agent process's own stdin. When the agent runs headless (no
  attached console, or its stdin is being used for the pairing REPL), a
  confirmation-gated `/execute` call will time out from the controller's
  point of view rather than complete. This was observed directly in the
  Milestone 2 real-process validation (see `docs/MILESTONE_2_REPORT.md`) and
  is an open item for a later milestone (e.g. controller-mediated approval
  over the same authenticated channel, instead of local stdin).
- **No mutual TLS / LAN transport yet.** The transport in this milestone is
  still loopback-only (`127.0.0.1`). Pairing and credentials are designed to
  carry over to a LAN transport, but that transport itself is a later
  milestone.
- **Best-effort file permissions.** `chmod 0o600` is applied to store files
  but is a no-op on filesystems without POSIX permission semantics.
