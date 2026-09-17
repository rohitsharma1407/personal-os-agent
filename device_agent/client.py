"""Controller-side client for the Windows Device Agent transport."""
from device_agent.transport.base import TransportError
from device_agent.transport.local_http import LocalAgentClient


class WindowsAgentClient:
    """Calls the Windows Device Agent over its local transport.

    Returns the same structured result shape as tools.executor.execute_action.
    Transport-level failures (agent unreachable, auth failure, timeout) are
    surfaced as an explicit failed result rather than raised, so callers
    never need to special-case connectivity errors.
    """

    def __init__(self, host, port, token, controller_id=None, timeout=10):
        self._transport = LocalAgentClient(host, port, token, controller_id=controller_id, timeout=timeout)

    def execute_action(self, action_id, **kwargs):
        try:
            return self._transport.send(action_id, kwargs)
        except TransportError as error:
            return {"success": False, "message": f"Windows device agent unreachable: {error}"}

    def rotate_credential(self):
        try:
            return self._transport.rotate()
        except TransportError as error:
            return {"success": False, "message": f"Windows device agent unreachable: {error}"}
