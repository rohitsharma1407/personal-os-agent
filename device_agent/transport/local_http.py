"""Loopback HTTP transport for a same-machine device agent process.

Binds to 127.0.0.1 only. Every request must pass authentication (a static
token in Milestone 1, or a paired controller credential in Milestone 2) and
a fresh (nonce, timestamp) pair before dispatch is ever called. `/pair` is
the sole exception: it is reachable without prior credentials by design
(an unpaired agent cannot authenticate a controller it does not yet trust),
but it is still replay-guarded and bound to a short-lived, attempt-limited
pairing code created by a local, out-of-band action on the agent itself.

This is a same-machine transport only - it is not exposed to the LAN and is
not the mutual-TLS transport planned for a later milestone.
"""
import json
import threading
import time
import urllib.error
import urllib.request
from abc import ABC, abstractmethod
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from device_agent.security.pairing import (
    PairingAlreadyConsumed,
    PairingAttemptsExceeded,
    PairingCodeInvalid,
    PairingError,
    PairingExpired,
    PairingNotFound,
)
from device_agent.security.tokens import ReplayGuard, constant_time_equals, new_nonce
from device_agent.transport.base import TransportClient, TransportError, TransportServer

_MAX_BODY_BYTES = 64 * 1024

_PAIRING_ERROR_STATUS = {
    PairingNotFound: 404,
    PairingExpired: 410,
    PairingAlreadyConsumed: 409,
    PairingCodeInvalid: 403,
    PairingAttemptsExceeded: 429,
}


# ── authentication strategies ────────────────────────────────────────────────

class Authenticator(ABC):
    @abstractmethod
    def authenticate(self, headers):
        """Return (ok: bool, principal_id: str|None, error_reason: str|None)."""


class StaticTokenAuthenticator(Authenticator):
    """Milestone 1 compatibility: a single shared process token."""

    def __init__(self, token):
        self.token = token

    def authenticate(self, headers):
        presented = _bearer(headers)
        if constant_time_equals(presented, self.token):
            return True, "static", None
        return False, None, "unauthorized"


class CredentialAuthenticator(Authenticator):
    """Milestone 2: per-controller paired credential, checked against the trust store."""

    def __init__(self, trust_store):
        self.trust_store = trust_store

    def authenticate(self, headers):
        controller_id = headers.get("X-Controller-Id", "")
        presented = _bearer(headers)
        if not controller_id or not presented:
            return False, None, "missing credentials"
        ok, reason = self.trust_store.is_valid(controller_id, presented)
        if not ok:
            return False, None, reason
        return True, controller_id, None


def _bearer(headers):
    auth = headers.get("Authorization", "")
    return auth[len("Bearer "):] if auth.startswith("Bearer ") else ""


# ── request handler ──────────────────────────────────────────────────────────

def _make_handler(authenticator, dispatch, replay_guard, pairing_manager):
    class Handler(BaseHTTPRequestHandler):
        server_version = "DeviceAgent/1.0"

        def log_message(self, fmt, *args):
            pass  # dispatch/pairing layers own audit logging, not stdout

        def _send_json(self, status, payload):
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self):
            length = int(self.headers.get("Content-Length", 0))
            if length <= 0 or length > _MAX_BODY_BYTES:
                return None, {"success": False, "error": "invalid request size"}
            raw = self.rfile.read(length)
            try:
                return json.loads(raw.decode("utf-8")), None
            except (json.JSONDecodeError, UnicodeDecodeError):
                return None, {"success": False, "error": "malformed JSON"}

        def _check_replay(self, request):
            nonce = request.get("nonce")
            timestamp = request.get("timestamp")
            if not isinstance(nonce, str) or not isinstance(timestamp, (int, float)):
                return False, "nonce and timestamp are required"
            return replay_guard.check(nonce, timestamp)

        def do_POST(self):
            if self.path == "/execute":
                self._handle_execute()
            elif self.path == "/pair":
                self._handle_pair()
            elif self.path == "/rotate":
                self._handle_rotate()
            else:
                self._send_json(404, {"success": False, "error": "unknown endpoint"})

        def _handle_execute(self):
            ok, _principal, reason = authenticator.authenticate(self.headers)
            if not ok:
                self._send_json(401, {"success": False, "error": reason or "unauthorized"})
                return

            request, error = self._read_json_body()
            if error:
                self._send_json(400, error)
                return

            action_id = request.get("action_id")
            arguments = request.get("arguments") or {}
            if not isinstance(action_id, str) or not action_id:
                self._send_json(400, {"success": False, "error": "action_id is required"})
                return
            if not isinstance(arguments, dict):
                self._send_json(400, {"success": False, "error": "arguments must be an object"})
                return

            ok, reason = self._check_replay(request)
            if not ok:
                self._send_json(409, {"success": False, "error": f"replay rejected: {reason}"})
                return

            try:
                result = dispatch(action_id, arguments)
            except Exception as error:  # an agent-side crash must never look like success
                self._send_json(200, {"success": False, "error": f"agent execution error: {error}"})
                return

            if not isinstance(result, dict):
                result = {"success": False, "error": "agent returned a non-object result"}
            self._send_json(200, result)

        def _handle_pair(self):
            if pairing_manager is None:
                self._send_json(404, {"success": False, "error": "pairing not supported"})
                return

            request, error = self._read_json_body()
            if error:
                self._send_json(400, error)
                return

            pairing_id = request.get("pairing_id")
            pairing_code = request.get("pairing_code")
            controller_id = request.get("controller_id")
            if not all(isinstance(v, str) and v for v in (pairing_id, pairing_code, controller_id)):
                self._send_json(400, {
                    "success": False,
                    "error": "pairing_id, pairing_code, and controller_id are required",
                })
                return

            ok, reason = self._check_replay(request)
            if not ok:
                self._send_json(409, {"success": False, "error": f"replay rejected: {reason}"})
                return

            try:
                credential = pairing_manager.complete_pairing(pairing_id, pairing_code, controller_id)
            except PairingError as error:
                status = _PAIRING_ERROR_STATUS.get(type(error), 403)
                self._send_json(status, {"success": False, "error": str(error)})
                return

            self._send_json(200, {"success": True, "credential": credential})

        def _handle_rotate(self):
            ok, principal, reason = authenticator.authenticate(self.headers)
            if not ok:
                self._send_json(401, {"success": False, "error": reason or "unauthorized"})
                return
            if pairing_manager is None:
                self._send_json(404, {"success": False, "error": "rotation not supported"})
                return

            request, error = self._read_json_body()
            if error:
                self._send_json(400, error)
                return

            ok, reason = self._check_replay(request)
            if not ok:
                self._send_json(409, {"success": False, "error": f"replay rejected: {reason}"})
                return

            try:
                new_credential = pairing_manager.trust_store.rotate(principal)
            except (KeyError, PermissionError, AttributeError) as error:
                self._send_json(403, {"success": False, "error": str(error)})
                return

            self._send_json(200, {"success": True, "credential": new_credential})

    return Handler


class LocalAgentServer(TransportServer):
    """Loopback HTTP transport server that dispatches to a local device agent."""

    def __init__(self, dispatch, host="127.0.0.1", port=0, token=None,
                 authenticator=None, pairing_manager=None):
        if authenticator is None:
            if token is None:
                raise ValueError("either token or authenticator must be provided")
            authenticator = StaticTokenAuthenticator(token)
        self.host = host
        self.token = token
        self.authenticator = authenticator
        self.dispatch = dispatch
        self.pairing_manager = pairing_manager
        self._replay_guard = ReplayGuard()
        self._httpd = None
        self._thread = None
        self._requested_port = port

    def start(self):
        handler_cls = _make_handler(self.authenticator, self.dispatch, self._replay_guard, self.pairing_manager)
        self._httpd = ThreadingHTTPServer((self.host, self._requested_port), handler_cls)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        return self

    @property
    def port(self):
        if not self._httpd:
            raise TransportError("server has not been started")
        return self._httpd.server_address[1]

    def stop(self):
        if self._httpd:
            self._httpd.shutdown()
            self._httpd.server_close()
        if self._thread:
            self._thread.join(timeout=5)
        self._httpd = None
        self._thread = None


class LocalAgentClient(TransportClient):
    """Client for LocalAgentServer. 127.0.0.1 only - not a LAN/remote transport."""

    def __init__(self, host, port, token, controller_id=None, timeout=10):
        self.host = host
        self.port = port
        self.token = token
        self.controller_id = controller_id
        self.timeout = timeout

    def _headers(self):
        headers = {"Content-Type": "application/json"}
        if self.token is not None:
            headers["Authorization"] = f"Bearer {self.token}"
        if self.controller_id:
            headers["X-Controller-Id"] = self.controller_id
        return headers

    def _post(self, path, payload, timeout=None):
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"http://{self.host}:{self.port}{path}",
            data=body,
            method="POST",
            headers=self._headers(),
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout or self.timeout) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            if error.code == 401:
                raise TransportError("authentication rejected by device agent") from error
            try:
                return json.loads(error.read().decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                raise TransportError(f"agent returned HTTP {error.code}") from error
        except urllib.error.URLError as error:
            raise TransportError(f"unable to reach device agent: {error.reason}") from error
        except TimeoutError as error:
            raise TransportError("device agent request timed out") from error

    def send(self, action_id, arguments, timeout=None):
        payload = {
            "action_id": action_id,
            "arguments": arguments or {},
            "nonce": new_nonce(),
            "timestamp": time.time(),
        }
        return self._post("/execute", payload, timeout=timeout)

    def pair(self, pairing_id, pairing_code, controller_id, timeout=None):
        payload = {
            "pairing_id": pairing_id,
            "pairing_code": pairing_code,
            "controller_id": controller_id,
            "nonce": new_nonce(),
            "timestamp": time.time(),
        }
        return self._post("/pair", payload, timeout=timeout)

    def rotate(self, timeout=None):
        payload = {"nonce": new_nonce(), "timestamp": time.time()}
        return self._post("/rotate", payload, timeout=timeout)
