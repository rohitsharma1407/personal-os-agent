"""Generic atomic JSON store with corruption quarantine.

Shared by identity, trust, and credential stores so every persisted security
record follows the same fail-closed pattern: a file that cannot be parsed or
does not match its expected schema is quarantined (never silently repaired
or discarded) and a CorruptedStoreError is raised so the caller can decide
how to respond.
"""
import json
import os
import tempfile
from datetime import datetime, timezone


class CorruptedStoreError(Exception):
    """Raised when a persisted store file fails to parse or validate."""


class AtomicJSONStore:
    def __init__(self, path):
        self.path = path
        os.makedirs(os.path.dirname(path), exist_ok=True)

    def read(self, validator=None):
        """Return parsed JSON, or None if the file does not exist yet.

        Raises CorruptedStoreError (after quarantining the file) if the
        content is not valid JSON or fails the supplied validator.
        """
        if not os.path.exists(self.path):
            return None
        try:
            with open(self.path, encoding="utf-8") as handle:
                data = json.load(handle)
        except (json.JSONDecodeError, UnicodeDecodeError, OSError) as error:
            self._quarantine()
            raise CorruptedStoreError(f"{self.path} is corrupted: {error}") from error

        if validator is not None and not validator(data):
            self._quarantine()
            raise CorruptedStoreError(f"{self.path} failed schema validation")
        return data

    def write(self, data):
        """Write data atomically (temp file + rename) with restrictive permissions."""
        directory = os.path.dirname(self.path)
        fd, tmp_path = tempfile.mkstemp(dir=directory, prefix=".tmp-", suffix=".json")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(data, handle, indent=2, sort_keys=True)
            try:
                os.chmod(tmp_path, 0o600)
            except OSError:
                pass  # best-effort on platforms without POSIX permission bits
            os.replace(tmp_path, self.path)
        except Exception:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
            raise

    def _quarantine(self):
        if not os.path.exists(self.path):
            return
        suffix = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        quarantine_path = f"{self.path}.corrupt-{suffix}"
        os.replace(self.path, quarantine_path)
