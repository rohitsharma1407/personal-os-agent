import logging
import hashlib
import json
import os
import time

_LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "logs")
os.makedirs(_LOG_DIR, exist_ok=True)
_perm_log = logging.getLogger("permissions")
if not _perm_log.handlers:
    _h = logging.FileHandler(os.path.join(_LOG_DIR, "permissions.log"), encoding="utf-8")
    _h.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    _perm_log.addHandler(_h)
    try:
        if os.name == "posix":
            os.chmod(_h.baseFilename, 0o600)
    except OSError:
        pass
    _perm_log.setLevel(logging.INFO)

# When True, auto-denies all confirmations (for tests / non-interactive environments).
NON_INTERACTIVE = False

# Approved actions are cached for this many seconds. 0 = no caching (always re-ask).
SESSION_EXPIRY_SECONDS = int(os.getenv("PERMISSION_SESSION_EXPIRY", "300"))  # 5 min default

# Internal session cache: permission key -> approval timestamp
_session: dict[str, float] = {}


def build_permission_key(device, action, parameters=None):
    """Build a stable, target-specific key without storing raw parameters."""
    payload = json.dumps(
        {
            "device": device,
            "action": action,
            "parameters": parameters or {},
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _audit(action_name, risk_level, allowed, cached=False):
    _perm_log.info(
        "action=%r risk=%s allowed=%s cached=%s",
        action_name, risk_level, allowed, cached,
    )


def _is_session_valid(permission_key):
    if SESSION_EXPIRY_SECONDS <= 0:
        return False
    ts = _session.get(permission_key)
    return ts is not None and (time.monotonic() - ts) < SESSION_EXPIRY_SECONDS


def clear_session():
    """Expire all cached approvals immediately."""
    _session.clear()


def request_confirmation(action_name, risk_level="LOW", permission_key=None):
    permission_key = permission_key or action_name
    if NON_INTERACTIVE:
        _audit(action_name, risk_level, False)
        return False

    # Return cached approval if still within session window
    if _is_session_valid(permission_key):
        _audit(action_name, risk_level, True, cached=True)
        return True

    print()
    print("=" * 50)
    print("ACTION PERMISSION REQUIRED")
    print("=" * 50)
    print(f"Action : {action_name}")
    print(f"Risk   : {risk_level}")
    print()

    if risk_level == "HIGH":
        print("WARNING: This action can significantly affect the system.")

    answer = input("Allow this action? [y/N]: ").strip().lower()
    allowed = answer in ("y", "yes")
    _audit(action_name, risk_level, allowed)

    if allowed and SESSION_EXPIRY_SECONDS > 0:
        _session[permission_key] = time.monotonic()

    return allowed
