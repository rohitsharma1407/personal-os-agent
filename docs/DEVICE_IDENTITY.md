# Device Identity

Every device agent and the controller each hold a persistent, cryptographically
random identity. This document describes what identity is, how it is created,
where it lives, and how corruption is handled.

## What Identity Is

An identity record (`device_agent.security.identity.DeviceIdentity`) contains:

| Field | Description |
|---|---|
| `device_id` | A random UUID4 - the stable, unique identifier. Never a human-chosen name. |
| `role` | `"agent"` or `"controller"`. |
| `platform` | `"windows"`, `"android"`, or `"controller"`. |
| `agent_version` | Semantic version of the running agent/controller package. |
| `capabilities_hash` | Reserved reference to the capability manifest in effect when the identity was created. |
| `created_at` | ISO-8601 UTC timestamp. |

Identity is **not** the device's human-readable name (`"Laptop"`, `"Phone"`). The
existing device registry name field is a label for humans; `device_id` is the
trust anchor and is what pairing, the trust store, and the credential store key
off of.

## Creation and Loading

`IdentityStore(path).load_or_create(role, platform, agent_version)`:

1. If a valid identity file exists at `path`, it is loaded and returned unchanged.
2. If no file exists, a new identity is generated (`uuid.uuid4()`) and written
   atomically to `path`.
3. If a file exists but is **not valid** (corrupted JSON, or missing/malformed
   required fields), it is quarantined (renamed to `<path>.corrupt-<timestamp>`)
   and `IdentityCorruptionError` is raised. **The store never silently
   regenerates a new identity on corruption** - a silently-regenerated identity
   would look legitimate to the rest of the system while actually representing
   a loss of everything that identity had been trusted for. An operator must
   notice the error and decide whether to re-pair from scratch.

## Storage

Identity is stored as JSON via `device_agent.storage.json_store.AtomicJSONStore`:

- Writes go to a temp file in the same directory, then `os.replace()` onto the
  final path (atomic on both POSIX and Windows).
- The file is `chmod 0o600` on a best-effort basis (a no-op on filesystems
  without POSIX permission bits, e.g. default NTFS ACL model - see Known
  Limitations in `docs/DEVICE_PAIRING.md`).
- Default locations:
  - Windows agent: `logs/device_agent_data/windows_agent/identity.json`
  - Controller: `logs/device_agent_data/controller/identity.json`
  - Both are configurable via the `storage_dir` constructor argument, and
    tests always use a temporary directory so no test run touches real
    identity state.

## What Identity Is Not

- It is not a credential. The identity file contains no secret material - it
  only names the device. Trust (the ability to authenticate as that device
  or as a controller of it) lives entirely in `device_agent.security.trust_store`
  (agent side) and `device_agent.security.controller_credentials` (controller
  side), described in `docs/DEVICE_PAIRING.md`.
- It is not a certificate or key pair. See "Known Limitations" in
  `docs/DEVICE_PAIRING.md` for why a symmetric shared-secret credential model
  was used instead of asymmetric keys in this milestone.

## No Hardcoded Identity

Prior to Milestone 2, `WindowsDeviceAgent` hardcoded `device_id="windows-agent"`.
This has been replaced: the manifest's `device_id` now comes from
`IdentityStore.load_or_create(...).device_id`, which is unique per install and
persists only via the identity file above.
