"""Authentication token generation and replay protection for the local transport."""
import hmac
import secrets
import time
from collections import OrderedDict

TOKEN_BYTES = 32
REPLAY_WINDOW_SECONDS = 30
_MAX_TRACKED_NONCES = 1000


def generate_token():
    return secrets.token_hex(TOKEN_BYTES)


def new_nonce():
    return secrets.token_hex(16)


def constant_time_equals(a, b):
    return hmac.compare_digest(a or "", b or "")


class ReplayGuard:
    """Rejects requests with a stale timestamp or a previously seen nonce.

    Bounded in size so a long-running agent process cannot be forced to grow
    the nonce table without limit.
    """

    def __init__(self, window_seconds=REPLAY_WINDOW_SECONDS):
        self._window = window_seconds
        self._seen = OrderedDict()

    def check(self, nonce, timestamp):
        now = time.time()
        if abs(now - timestamp) > self._window:
            return False, "timestamp outside replay window"
        if nonce in self._seen:
            return False, "nonce already used"
        self._seen[nonce] = now
        self._prune(now)
        return True, None

    def _prune(self, now):
        while self._seen and (now - next(iter(self._seen.values()))) > self._window:
            self._seen.popitem(last=False)
        while len(self._seen) > _MAX_TRACKED_NONCES:
            self._seen.popitem(last=False)
