# Professional Device Agent Architecture

**Status:** Phase 0 architecture document. No source code has been changed as part of this document.
**Baseline:** Builds on the existing repository (`devices/`, `security/permissions.py`, `memory/shared_memory.py`, `planner/task_planner.py`) and the prior audits (`docs/PRODUCTION_READINESS_AUDIT.md`, `docs/DUAL_HUMAN_AGENT_ARCHITECTURE_REVIEW.md`, `docs/DUAL_HUMAN_AGENT_FOUNDATION.md`). Those audits are treated as ground truth for what exists today; this document does not re-claim anything they marked "not implemented" as implemented.

---

## 0. What This Document Is and Is Not

This document is a **feasibility and architecture analysis**, followed by a **package design**, for turning the current process-local, single-machine prototype into a controller/device-agent system with authenticated pairing, capability negotiation, and verified execution.

It does **not** claim:

- That Android allows arbitrary background daemons, silent installs, or system-level access without user consent.
- That any code in this document has been run against a real Android device.
- That "production-oriented" means "feature-complete." It means: no fabricated success, no hidden capability claims, explicit status for every unverified path.

Every capability below is labeled with one of:

- **Implemented** — exists in source today.
- **Planned/Buildable** — technically possible, not yet built, no platform blocker.
- **Constrained** — possible only with reduced scope (e.g. foreground-only, user-driven).
- **Not possible** — blocked by platform security model; will not be attempted.

---

## 1. Current State Recap (from existing audits)

| Capability | State |
|---|---|
| Windows read-only diagnostics | Implemented, `psutil`-based |
| Windows allowlisted actions (Task Manager, Settings, 7 apps) | Implemented, launch-only, not completion-verified |
| Android via ADB (USB) | Implemented: device info, battery, storage, app launch, text input |
| Device registry | Implemented, in-memory, process-local, not persisted |
| Shared memory | Implemented, SQLite, single-process, no cross-machine transport |
| Permission confirmation | Implemented, interactive `input()`, session cache, audit log |
| Cross-device secure pairing | **Not implemented** |
| Network transport between controller and a separate device process | **Not implemented** — today "device" means "same machine ADB/OS calls", not a remote agent process |
| Capability-based device selection | **Not implemented** — registry stores capabilities but nothing consumes them for selection |
| Task queue / pause-resume / retry | **Not implemented** |

The single biggest architectural gap for this project's stated objective is: **there is currently no device agent process at all**. `laptop_node.py` and `phone_node.py` are libraries called in-process by the controller; the "phone" is only reachable because the controller machine has ADB and a USB-connected phone. There is no Windows Device Agent Package running as an independent, pairable service, and no Android app or on-device runtime. This document designs both.

---

## 2. Platform Feasibility Analysis

### 2.1 Windows Device Agent

Fully possible as a **local Windows service or user-session process** with:

- A long-running Python (or compiled) process exposing a local/loopback or LAN API (e.g. HTTPS + mutual auth, or a named pipe for same-machine, or a WebSocket/gRPC channel for LAN).
- Explicit allowlisted actions (already the pattern in `tools/safe_actions.py`).
- No elevation required for the current allowlisted action set (opening apps, settings, Task Manager). Any future action requiring elevation must show a UAC-style consent path and cannot be silently granted.

**Constraints:**
- Running as a Windows Service (LocalSystem) is possible but increases risk surface (SYSTEM-level process reachable from network). Recommended default: run as a per-user process (Startup folder / Task Scheduler at logon), not a SYSTEM service, so actions execute in the user's own session with the user's own privileges — this avoids privilege escalation and session-0 isolation problems (a SYSTEM service cannot interact with the desktop UI in modern Windows).
- Arbitrary shell execution remains explicitly out of scope (per existing security posture and this task's constraints).

**Verdict: Planned/Buildable**, no platform blocker.

### 2.2 Android Device Agent

This is the phase where most projects overclaim. Facts:

| Deployment option | Package format | Runtime | Install | Background execution | Silent install | System permissions | Verdict |
|---|---|---|---|---|---|---|---|
| Native Android app (APK/AAB) | APK, signed | Android Runtime (ART) | User taps install, or `adb install` (dev/sideload) | Foreground service with visible notification; background is throttled by Doze/App Standby/battery optimizations; cannot run truly hidden | **Not possible** without device owner/MDM enrollment (out of scope for a personal single-user device) | Runtime permissions only, requested per-feature (e.g. `POST_NOTIFICATIONS`, accessibility) | **Constrained** — legitimate, but requires visible foreground service + user-granted permissions |
| ADB-based control from a host machine (current approach) | N/A — host-side `adb` client | Host OS + Android's built-in `adbd` | One-time USB debugging authorization (RSA key prompt) | No independent background execution on the phone; every action is initiated by the host and only runs while USB (or `adb tcpip`) is connected | N/A | Whatever `adbd`'s shell user can do (non-root shell UID unless device is rooted) | **Implemented today** — best fit for "no APK, no store listing, fastest to ship" |
| Termux / on-device terminal runtime | User-installed app (F-Droid/GitHub) + shell scripts | Linux userland inside Android's app sandbox | User installs Termux, grants storage permission, runs scripts manually or via Termux:Boot/Termux:API add-ons | Foreground-ish; Termux:Boot can start scripts at boot but is still governed by battery optimization | Not possible | Whatever Termux:API exposes (battery, notifications, clipboard, sensors) via broadcast intents, still no system-level access | **Constrained** — viable as an *alternative* to ADB when USB is not available, but adds another trusted, user-installed third-party runtime dependency |
| Accessibility-Service-based control app | APK using `AccessibilityService` | ART | User installs APK, then manually enables the specific Accessibility Service in Settings (multi-step, Android actively discourages this for non-accessibility use) | Runs while enabled; Play Store policy restricts this to genuine accessibility use cases; Google increasingly requires a declared form + review for non-accessibility use | Not possible | Reads/simulates UI events — powerful but heavily scrutinized; Play Store distribution is restricted, sideload is fine | **Constrained**, higher capability but higher user-friction and policy risk. Recommended only as an optional advanced capability, never as the default. |
| MDM / Device Owner enrollment | Enterprise provisioning | Android Enterprise APIs | Requires factory reset provisioning or company-owned device enrollment | Full device policy control | N/A | Extensive (device admin) | **Not possible / out of scope** for a personal, non-enterprise, single-owner phone without deliberately converting it into a managed device — this is a significant, disruptive step the user did not ask for and is excluded by default |

**Recommendation:** Ship two supported Android deployment tiers, both explicit about their limits:

1. **Tier A (default): ADB-based Device Agent Bridge.** No APK. The "Android Device Agent" is a host-side capability adapter (as today) plus a **paired transport layer** so the *controller* can be on a different machine than the ADB host. This is what is already implemented and can be hardened, not replaced.
2. **Tier B (optional, explicit opt-in): Minimal companion APK.** A small foreground-service Android app that:
   - Shows a persistent notification while active (Android requirement for foreground services).
   - Opens a local HTTPS/WebSocket server or connects out to the controller's pairing service.
   - Exposes only read-only device state (battery, connectivity, storage) and a small set of `Intent`-based actions (open app via `PackageManager` query + `startActivity`, share text via `ACTION_SEND`) — everything a foreground app is already allowed to do without special permissions.
   - Requires the user to install the APK (sideload — no Play Store dependency required) and explicitly enable it. No accessibility service, no device admin, no silent background persistence beyond what a foreground service notification allows.

Tier B is **not required** for the objective and is **not implemented in Phase 1**; it's documented here so the architecture has a real answer to "how would an Android *app* fit in" without pretending accessibility-service or device-owner control is a lightweight default.

### 2.3 Controller Communication Layer

Two distinct transport scenarios must be supported by the same abstract interface:

1. **Same-machine** (today's case: controller and Windows agent on one PC, phone attached via USB): local loopback transport (e.g. Unix domain socket / named pipe / localhost HTTPS). Lowest latency, smallest attack surface (not exposed to LAN).
2. **Cross-machine** (controller on one device, Windows agent on another PC, or a future Tier B Android app on the phone's own network stack): mutually authenticated TLS over LAN/Wi-Fi, with the pairing system in Phase 2 providing the trust anchor.

Both must go through the same `Transport` interface (see Phase 1 package layout) so device adapters do not know or care whether they're talking over a pipe or a socket.

---

## 3. Recommended Architecture Diagram

```mermaid
flowchart TD
    U[User] --> C[Controller: PersonalAIAgent brain]
    C --> PS[Pairing Service]
    PS -->|approve/revoke| CR[(Credential Store)]
    C --> CAP[Capability Registry]
    C --> PL[Task Planner]
    PL --> EX[Execution Coordinator]
    EX --> TR[Transport Layer: local pipe or mTLS]
    TR --> WA[Windows Device Agent]
    TR --> AA[Android Device Agent - ADB Bridge / optional Tier B APK]
    WA --> OBS1[Observation]
    AA --> OBS2[Observation]
    OBS1 --> VER[Verification]
    OBS2 --> VER
    VER --> SM[(Shared Memory / Task Store)]
    SM --> C
```

Controller and device agents are **separate processes** with a defined wire protocol, even when co-located on one machine. This is what makes "device agent package" a real, independently deployable and revocable unit instead of an import.

---

## 4. Package Structure (Phase 1 preview — implemented in a later milestone, not this document)

```
device-agent/
    agent_manifest.json        # version, device id, platform, capabilities, min controller version
    agent_runtime/              # process entrypoint, lifecycle (start/stop/health), platform bootstrap
    capabilities/                # capability declarations + platform-specific capability providers
    transport/                   # Transport ABC + LocalPipeTransport + MutualTLSTransport implementations
    security/                    # pairing, credential storage, encryption, revocation, replay protection
    execution/                   # command dispatch, allowlist enforcement, idempotency
    observation/                 # pre/post state snapshots
    verification/                # per-capability verification adapters
    storage/                     # local agent-side task/audit persistence
    configuration/               # schema-validated config load/merge
    tests/
    docs/
```

Windows and Android each get a platform adapter implementing the same `PlatformAdapter` interface (device info, execute, observe, verify, shutdown) — no shared fake cross-platform code path.

---

## 5. Security Non-Negotiables (carried into every later phase)

- No hardcoded secrets; pairing keys generated per-device, stored via OS credential store (`Windows DPAPI`) or file with `0600`-equivalent ACL, never logged.
- Every command must be signed/authenticated against the calling controller's paired identity; no anonymous/unauthenticated command path.
- Device identity is a cryptographic key pair, never just a human-readable name.
- Replay protection via monotonic nonce/timestamp windows on every message.
- Revocation must take effect immediately (checked per-request, not cached indefinitely).
- No unrestricted remote shell — every executable command must map to a pre-declared, allowlisted capability with a fixed argument schema (same discipline as the existing `tools/action_registry.py` allowlist, extended to the wire protocol).

---

## 6. Implementation Blockers Identified

1. **No existing transport/process boundary.** Today's "device agent" code runs in the controller's own process. Introducing a real separate agent process (even same-machine) is the largest structural change and should be milestone 1.
2. **No persistent device identity / credential storage.** `device_registry.py` is in-memory and has no keys. Needed before any pairing work.
3. **No task/step data model with IDs.** The existing `DUAL_HUMAN_AGENT_ARCHITECTURE_REVIEW.md` already documents this gap; execution/observation/verification (Phase 4) depends on it.
4. **Android Tier B (APK) is out of scope for now** — no Android toolchain/emulator confirmed available in this workspace; Tier A (ADB bridge) is the only Android path that can be built and regression-tested here.

## 7. Proposed Milestones (for approval before implementation starts)

1. **M1 — Local Transport + Windows Agent Process.** Extract Windows execution into a standalone local-process agent speaking a defined protocol over a local pipe/loopback HTTPS to the existing controller. No new capabilities; behavior-equivalent to today, but now a real "package" boundary exists. Regression tests: all current Windows-action tests must still pass through the new transport.
2. **M2 — Device Identity + Pairing (local-trust model first).** Add persistent per-device key pairs, a pairing approval flow (even if initially only local-machine, "approve on this console"), and revocation, replacing the unauthenticated in-process call path from M1.
3. **M3 — Capability Registry v2 + Capability-Based Selection.** Replace "select device by name" with a query API: `select_device(capability, constraints)`. Update planner to use it.
4. **M4 — Structured Execution Lifecycle.** Task/step IDs, explicit status enum (`success/failure/verification_failed/permission_required/unsupported/timeout/cancelled`), persisted transitions.
5. **M5 — Android Transport Bridge.** Wrap existing ADB adapter behind the same `Transport`/`PlatformAdapter` interfaces used by Windows, so the controller talks to "an Android device agent" uniformly, without pretending ADB is a persistent daemon.
6. **M6 — Reliability layer.** Timeouts, retries with an explicit no-auto-retry-for-dangerous-actions policy, idempotency keys, crash-safe persistence.
7. **M7 — Test suite expansion.** Add the six-tier test taxonomy from Phase 8 of the request (unit / integration / mocked-device / real-Windows / real-Android / live-provider), clearly labeled and never conflated.

Each milestone will be implemented individually, with its own regression tests run against the full existing suite before moving to the next, per the user's explicit instruction not to change the whole repository at once.
