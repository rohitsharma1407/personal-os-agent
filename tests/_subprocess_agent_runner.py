"""Standalone entry point for a WindowsDeviceAgent, spawned via subprocess.Popen.

Not a test itself. Its only job is to run a real WindowsDeviceAgent HTTP
server in a genuinely separate OS process from the test/controller process,
so tests can prove the transport crosses a real process boundary rather
than a background thread of the same process.

Prints two single-line, prefixed status lines to stdout as soon as they are
available, then blocks forever serving requests until the parent process
terminates it:

    READY host=<host> port=<port> device_id=<device_id>
    PAIRING pairing_id=<id> pairing_code=<code>

stdin is not read: the only action this process is expected to execute in
tests (agent_health_check) is READ_ONLY and never prompts for confirmation,
so there is nothing for this process to read from stdin.
"""
import argparse
import threading

from device_agent.windows_agent import WindowsDeviceAgent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--storage-dir", required=True)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()

    agent = WindowsDeviceAgent(host=args.host, port=args.port, storage_dir=args.storage_dir).start()
    host, port = agent.address
    print(f"READY host={host} port={port} device_id={agent.device_id}", flush=True)

    session = agent.begin_pairing()
    print(f"PAIRING pairing_id={session['pairing_id']} pairing_code={session['pairing_code']}", flush=True)

    try:
        threading.Event().wait()  # serve forever; parent process terminates us
    finally:
        agent.stop()


if __name__ == "__main__":
    main()
