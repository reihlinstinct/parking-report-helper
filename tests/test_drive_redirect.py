"""The Drive reader must not follow a redirect with the bearer token attached.

Synthetic local servers only: no network, no Google host, no real token. The
second server stands in for any host a redirect could point at, and the test
fails if it ever sees a request.
"""

from __future__ import annotations

import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from parking_report import drive


class _Recorder(BaseHTTPRequestHandler):
    """Records every request it receives, headers included."""

    def log_message(self, *args):  # quiet
        pass

    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
        self.server.seen.append((self.path, dict(self.headers)))
        payload = json.dumps({"files": []}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


class _Redirector(BaseHTTPRequestHandler):
    """Answers every GET with a redirect to the other host."""

    def log_message(self, *args):  # quiet
        pass

    def do_GET(self):  # noqa: N802 - BaseHTTPRequestHandler API
        self.send_response(302)
        self.send_header("Location", self.server.target)
        self.send_header("Content-Length", "0")
        self.end_headers()


def _serve(handler, **attrs):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    server.seen = []
    for name, value in attrs.items():
        setattr(server, name, value)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class DriveRedirectTests(unittest.TestCase):
    def setUp(self):
        self.other = _serve(_Recorder)
        target = f"http://127.0.0.1:{self.other.server_address[1]}/files?stolen=1"
        self.front = _serve(_Redirector, target=target)
        for server in (self.other, self.front):
            self.addCleanup(server.server_close)
            self.addCleanup(server.shutdown)

    def base(self):
        return f"http://127.0.0.1:{self.front.server_address[1]}"

    def test_redirect_is_refused_and_the_token_never_leaves_the_pinned_host(self):
        client = drive._Client(drive.check_api(self.base()), "test-token")
        with self.assertRaises(ValueError) as caught:
            client.children("folder12345")
        self.assertIn("redirect refused", str(caught.exception))
        self.assertEqual([], self.other.seen, "the redirect target must not be contacted")

    def test_the_redirect_handler_itself_declines(self):
        handler = drive.NoRedirect()
        self.assertIsNone(
            handler.redirect_request(None, None, 302, "Found", {}, "https://example.invalid/")
        )

    def test_a_plain_response_still_works_and_carries_the_token_to_the_pinned_host(self):
        server = _serve(_Recorder)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        client = drive._Client(drive.check_api(base), "test-token")
        self.assertEqual([], client.children("folder12345"))
        self.assertEqual(1, len(server.seen))
        path, headers = server.seen[0]
        self.assertIn("/files?", path)
        self.assertEqual("Bearer test-token", headers.get("Authorization"))


if __name__ == "__main__":
    unittest.main()
