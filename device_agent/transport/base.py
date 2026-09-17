"""Transport abstraction shared by all device agent transports.

Platform adapters and the controller only depend on these interfaces, never
on a concrete transport, so a same-machine local transport and a future
LAN mutual-TLS transport can be swapped without touching dispatch logic.
"""
from abc import ABC, abstractmethod


class TransportError(Exception):
    """Transport-level failure (network, auth, protocol).

    Never used to represent an action's own success/failure - those are
    always returned as a structured result dict, never raised.
    """


class TransportServer(ABC):
    @abstractmethod
    def start(self):
        ...

    @abstractmethod
    def stop(self):
        ...


class TransportClient(ABC):
    @abstractmethod
    def send(self, action_id, arguments, timeout=10):
        ...
