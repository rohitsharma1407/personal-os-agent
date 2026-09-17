"""Explicit device execution mode configuration.

Milestone 3 never silently falls back from REMOTE_AGENT to IN_PROCESS: the
mode is read once from configuration (env var) and used as-is by
agent.device_dispatch. Changing modes is an explicit, operator-driven
configuration change, not automatic behavior.
"""
import os
from enum import Enum

_ENV_VAR = "DEVICE_EXECUTION_MODE"


class ExecutionMode(str, Enum):
    IN_PROCESS = "in_process"
    REMOTE_AGENT = "remote_agent"


def get_execution_mode():
    """Read the configured execution mode. Defaults to IN_PROCESS, which is
    the pre-Milestone-3 behavior, so existing deployments are unaffected
    unless DEVICE_EXECUTION_MODE is explicitly set."""
    raw = os.getenv(_ENV_VAR, ExecutionMode.IN_PROCESS.value).strip().lower()
    try:
        return ExecutionMode(raw)
    except ValueError:
        valid = ", ".join(m.value for m in ExecutionMode)
        raise ValueError(f"Invalid {_ENV_VAR}={raw!r}. Must be one of: {valid}") from None
