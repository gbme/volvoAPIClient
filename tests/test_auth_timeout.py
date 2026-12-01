"""A token endpoint that accepts the connection but never answers must not hang the client."""

import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path

from volvo_api.auth import VolvoAuth
from volvo_api.exceptions import AuthenticationError


class SilentServer:
    """TCP server that accepts connections and never sends a byte."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.port = self.sock.getsockname()[1]
        self.conns = []
        self.thread = threading.Thread(target=self._accept, daemon=True)
        self.thread.start()

    def _accept(self):
        while True:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            self.conns.append(conn)

    def close(self):
        for c in self.conns:
            c.close()
        self.sock.close()


class TokenTimeoutTest(unittest.TestCase):
    def setUp(self):
        self.server = SilentServer()
        self.tmp = tempfile.TemporaryDirectory()
        self.auth = VolvoAuth(
            client_id="id",
            client_secret="secret",
            redirect_uri="http://localhost/callback",
            use_pkce=False,
            token_storage_path=str(Path(self.tmp.name) / "tokens.json"),
        )
        self.auth.TOKEN_ENDPOINT = f"http://127.0.0.1:{self.server.port}/token"
        self.auth.TOKEN_TIMEOUT = 1

    def tearDown(self):
        self.server.close()
        self.tmp.cleanup()

    def _assert_times_out(self, call):
        result = {}

        def run():
            start = time.monotonic()
            try:
                call()
            except AuthenticationError as e:
                result["error"] = e
            result["elapsed"] = time.monotonic() - start

        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(5)
        self.assertFalse(t.is_alive(), "request still hanging after 5 s (no timeout)")
        self.assertIn("error", result)
        self.assertLess(result["elapsed"], 3)

    def test_exchange_code_times_out(self):
        self._assert_times_out(lambda: self.auth.exchange_code_for_tokens("code"))

    def test_refresh_times_out(self):
        self.auth._refresh_token = "refresh"
        self._assert_times_out(self.auth.refresh_access_token)


if __name__ == "__main__":
    unittest.main()
