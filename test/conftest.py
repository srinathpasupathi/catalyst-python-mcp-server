import hashlib
import os
import pathlib
import socket
import subprocess
import sys
import time

import httpx2
import pytest

from fake_catalyst import FakeCatalyst, request_headers

TOKEN = "test-token-" + "a1" * 26
APP = pathlib.Path(__file__).parent.parent / "mcp_app"

# The SDK reads this address once, when it is imported. So the fake starts first.
fake_server = FakeCatalyst()
os.environ["X_ZOHO_CATALYST_CONSOLE_URL"] = fake_server.url


@pytest.fixture
def fake():
    fake_server.reset()
    fake_server.add("BRG-6204", "Ball bearing 6204, 20 mm", "A-03", 14)
    fake_server.add("BLT-M8X30", "Hex bolt M8x30, stainless", "B-11")
    fake_server.add("BLT-M8X50", "Hex bolt M8x50, stainless", "B-12", 0)
    fake_server.add("HSE-10", "Schlauch für Kühlwasser, 10 mm")
    return fake_server


class Server:
    """main.py as its own process, started the way AppSail starts it."""

    def __init__(self, log_path, **settings):
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        self.url = f"http://127.0.0.1:{port}"
        self.log_path = log_path
        env = {
            **os.environ,
            "X_ZOHO_CATALYST_LISTEN_PORT": str(port),
            "MCP_TOKEN_SHA256": hashlib.sha256(TOKEN.encode()).hexdigest(),
            **settings,
        }
        with open(log_path, "w") as log:
            self.process = subprocess.Popen(
                [sys.executable, "-u", "main.py"], cwd=APP, env=env, stdout=log, stderr=log
            )
        # The first start after an install can be slow, so wait long, but notice a crash at once.
        deadline = time.monotonic() + 60
        while True:
            assert self.process.poll() is None, self.log()
            try:
                httpx2.get(f"{self.url}/health", timeout=5)
                return
            except httpx2.TransportError:
                assert time.monotonic() < deadline, "main.py did not answer within 60 seconds"
                time.sleep(0.1)

    def log(self):
        return pathlib.Path(self.log_path).read_text()

    def stop(self):
        self.process.terminate()
        self.process.wait(10)


@pytest.fixture(scope="session")
def start(tmp_path_factory):
    servers = []

    def run(**settings):
        servers.append(Server(tmp_path_factory.mktemp("log") / "main.log", **settings))
        return servers[-1]

    yield run
    for server in servers:
        server.stop()


@pytest.fixture(scope="session")
def server(start):
    return start()


@pytest.fixture
def headers():
    return {
        "Authorization": f"Bearer {TOKEN}",
        "Accept": "application/json, text/event-stream",
        **request_headers(),
    }
