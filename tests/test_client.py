import contextlib
import io
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from notifier.cli import main
from notifier.client import Notification, NtfyClient, NtfyError, parse_priority


class FakeNtfy(BaseHTTPRequestHandler):
    """Records published messages; replies with a configurable status."""

    received: list[dict] = []
    status = 200

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        type(self).received.append({"body": body, "auth": self.headers.get("Authorization")})
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        reply = {"id": "abc"} if self.status == 200 else {"error": "nope"}
        self.wfile.write(json.dumps(reply).encode())

    def log_message(self, *args):
        pass


class ClientTests(unittest.TestCase):
    def setUp(self):
        FakeNtfy.received = []
        FakeNtfy.status = 200
        # Keep the user's real config (and any token in it) out of the tests.
        env = mock.patch.dict(os.environ, {"NOTIFIER_CONFIG": os.devnull + ".missing"})
        env.start()
        self.addCleanup(env.stop)
        for var in ("NTFY_SERVER", "NTFY_TOPIC", "NTFY_TOKEN", "NTFY_USER", "NTFY_PASSWORD"):
            os.environ.pop(var, None)
        self.server = HTTPServer(("127.0.0.1", 0), FakeNtfy)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()

    def test_publishes_json(self):
        client = NtfyClient(self.url, "my-topic", token="tk_123")
        result = client.publish(Notification("Olá, café ☕", title="Título", priority=4, tags=["tada"]))
        self.assertEqual(result, {"id": "abc"})
        sent = FakeNtfy.received[0]
        self.assertEqual(sent["auth"], "Bearer tk_123")
        self.assertEqual(sent["body"], {"topic": "my-topic", "message": "Olá, café ☕", "title": "Título",
                                        "priority": 4, "tags": ["tada"]})

    def test_client_errors_are_not_retried(self):
        FakeNtfy.status = 400
        with self.assertRaisesRegex(NtfyError, "nope"):
            NtfyClient(self.url, "t").publish(Notification("x"))
        self.assertEqual(len(FakeNtfy.received), 1)

    def test_requires_topic(self):
        with self.assertRaises(NtfyError):
            NtfyClient(self.url, None)

    def test_priority_names(self):
        self.assertEqual(parse_priority("urgent"), 5)
        self.assertEqual(parse_priority("2"), 2)
        with self.assertRaises(ValueError):
            parse_priority("6")

    def test_cli_send_and_run(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(["send", "--server", self.url, "--topic", "t", "-p", "high", "hello", "world"]), 0)
            code = main(["run", "--server", self.url, "--topic", "t", "--tail", "2", "--",
                         sys.executable, "-c", "print('a'); print('b'); print('c'); raise SystemExit(3)"])
        self.assertEqual(code, 3)
        first, second = (r["body"] for r in FakeNtfy.received)
        self.assertEqual((first["message"], first["priority"]), ("hello world", 4))
        self.assertEqual(second["title"], "Command failed (exit 3)")
        self.assertTrue(second["message"].endswith("b\nc"))

    def test_cli_remote_timer_sets_delay(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(["timer", "--server", self.url, "--topic", "t", "--remote", "-w", "5m",
                                   "20m", "Tea"]), 0)
        warn, done = (r["body"] for r in FakeNtfy.received)
        self.assertEqual(int(done["delay"]) - int(warn["delay"]), 300)
        self.assertEqual(done["message"], "Tea")


if __name__ == "__main__":
    unittest.main()
