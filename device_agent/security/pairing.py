"""Explicit controller-agent pairing flow.

Unpaired Agent -> Pairing Request -> User Approval -> Identity Verification
-> Credential Establishment -> Paired State -> Authenticated Communication

`begin_pairing()` models the "user approval" step: it must be triggered by
whoever has local access to the agent (its own console/admin action), never
by an incoming network request. The pairing code it returns is the one-time
proof that a controller completing `/pair` was authorized by that local
action. Codes are short-lived, single-use, attempt-limited, and hashed at
rest in memory so a raw code is never held longer than necessary.
"""
import hashlib
import secrets
import time
import uuid

PAIRING_TTL_SECONDS = 300
MAX_PAIRING_ATTEMPTS = 5


class PairingError(Exception):
    """Base class for all pairing failures. Never indicates success."""


class PairingNotFound(PairingError):
    pass


class PairingExpired(PairingError):
    pass


class PairingAlreadyConsumed(PairingError):
    pass


class PairingCodeInvalid(PairingError):
    pass


class PairingAttemptsExceeded(PairingError):
    pass


def _hash_code(code):
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


class _PairingSession:
    def __init__(self, pairing_id, code_hash, ttl_seconds):
        self.pairing_id = pairing_id
        self.code_hash = code_hash
        self.expires_at = time.time() + ttl_seconds
        self.attempts = 0
        self.consumed = False

    def is_expired(self):
        return time.time() > self.expires_at


class PairingManager:
    """Coordinates pairing sessions and credential establishment for one agent."""

    def __init__(self, trust_store, ttl_seconds=PAIRING_TTL_SECONDS,
                 max_attempts=MAX_PAIRING_ATTEMPTS):
        self._trust_store = trust_store
        self._ttl_seconds = ttl_seconds
        self._max_attempts = max_attempts
        self._sessions = {}

    @property
    def trust_store(self):
        return self._trust_store

    def _prune_expired(self):
        expired_ids = [pid for pid, session in self._sessions.items() if session.is_expired()]
        for pid in expired_ids:
            del self._sessions[pid]

    def begin_pairing(self):
        """Open a pairing window. Must only be invoked by local agent operation."""
        self._prune_expired()
        pairing_id = str(uuid.uuid4())
        code = secrets.token_hex(4)  # 8 hex chars, 32 bits - short-lived + attempt-limited
        session = _PairingSession(pairing_id, _hash_code(code), self._ttl_seconds)
        self._sessions[pairing_id] = session
        return {
            "pairing_id": pairing_id,
            "pairing_code": code,
            "expires_at": session.expires_at,
        }

    def complete_pairing(self, pairing_id, pairing_code, controller_id):
        """Verify a pairing code and establish a credential for controller_id.

        Raises a PairingError subtype on any failure. Never returns a
        credential unless the code was valid, unexpired, unconsumed, and
        under the attempt limit.
        """
        session = self._sessions.get(pairing_id)
        if session is None:
            raise PairingNotFound("unknown or already-cleared pairing session")
        if session.consumed:
            raise PairingAlreadyConsumed("pairing session already used")
        if session.is_expired():
            del self._sessions[pairing_id]
            raise PairingExpired("pairing code expired")

        session.attempts += 1
        code_matches = secrets.compare_digest(_hash_code(pairing_code), session.code_hash)

        if not code_matches and session.attempts >= self._max_attempts:
            del self._sessions[pairing_id]
            raise PairingAttemptsExceeded("too many invalid pairing attempts")
        if not code_matches:
            raise PairingCodeInvalid("pairing code does not match")

        session.consumed = True
        credential = self._trust_store.add(controller_id)
        return credential

    def active_session_count(self):
        return len(self._sessions)
