import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from triage_pilot.sandbox import Run, Sandbox, SandboxError

EXAMPLES = Path(__file__).parent.parent / "examples"


@pytest.fixture(scope="session")
def docker():
    """The real sandbox. These tests are skipped on computers without it."""
    try:
        Sandbox().check()
    except SandboxError as exc:
        if os.environ.get("TRIAGE_PILOT_TEST_SANDBOX") == "must work":
            raise
        pytest.skip(str(exc))
    return Sandbox


class PretendSandbox:
    """Hands out prepared results and remembers what it was asked to run."""

    def __init__(self, *runs: Run):
        self.runs = list(runs)
        self.changes = []

    def run(self, project, changes=None):
        self.changes.append(changes)
        return self.runs.pop(0)


class ModelServer(BaseHTTPRequestHandler):
    """Stands in for a model. Sends prepared replies and remembers what it was sent."""

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.seen.append((self.path, self.headers["Authorization"], body))
        text = self.server.replies.pop(0) if self.server.replies else "hello"
        status, headers, answer = self.server.raw or (200, {}, json.dumps({"choices": [{"message": {"content": text}}]}))
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(answer.encode())

    do_GET = do_POST

    def log_message(self, *args):
        pass


@pytest.fixture()
def server():
    s = ThreadingHTTPServer(("127.0.0.1", 0), ModelServer)
    s.seen, s.replies, s.raw = [], [], None
    threading.Thread(target=s.serve_forever, args=(0.02,), daemon=True).start()
    s.url = f"http://127.0.0.1:{s.server_port}/v1"
    yield s
    s.shutdown()
    s.server_close()
