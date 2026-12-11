import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path

import server


class WebFlows(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.app = server.make_server(0, Path(self.tmp.name) / "accounts.sqlite3")
        self.addCleanup(self.app.server_close)
        self.thread = threading.Thread(target=self.app.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self.app.shutdown)
        self.cookie = self.csrf = ""

    def call(self, path, data=None, **headers):
        client = http.client.HTTPConnection("127.0.0.1", self.app.server_port)
        try:
            client.request("GET" if data is None else "POST", path,
                           None if data is None else json.dumps(data),
                           {"Cookie": self.cookie, "X-CSRF": self.csrf,
                            "Content-Type": "application/json", **headers})
            response = client.getresponse()
            if response.getheader("Set-Cookie"):
                self.cookie = response.getheader("Set-Cookie").split(";")[0]
            body = json.loads(response.read())
            self.csrf = body.get("csrf", self.csrf)
            return response.status, body
        finally:
            client.close()

    def test_session_and_role(self):
        self.assertIsNone(self.call("/api/me")[1]["user"])
        credentials = {"name": "Reader", "password": "a private test password"}
        original_cookie = self.cookie
        self.assertEqual(self.call("/api/register", credentials, **{"X-CSRF":"wrong"})[0], 403)
        self.assertEqual(self.call("/api/register", credentials)[1]["user"]["name"], "Reader")
        self.assertNotEqual(self.cookie, original_cookie)
        self.assertEqual(self.call("/api/admin")[0], 403)
        self.assertIsNone(self.call("/api/logout", {})[1]["user"])
        self.assertEqual(self.call("/api/work/state")[0], 401)
        self.assertEqual(self.call("/api/login", credentials)[0], 200)
        self.assertEqual(self.call("/api/me", Host="public.invalid")[0], 403)

    def test_invalid_requests(self):
        self.call("/api/me")
        self.assertEqual(self.call("/api/login", [1])[0], 400)
        self.assertEqual(self.call("/api/search?page=oops")[0], 400)
        self.assertEqual(self.call("/api/missing")[0], 404)

    def test_password_change_revokes_older_sessions(self):
        self.call("/api/me")
        original = {"name":"Member", "password":"original-password"}
        self.call("/api/register", original)
        old_cookie = self.cookie
        self.call("/api/login", original)
        self.assertEqual(self.call("/api/password", {"current":"wrong", "password":"updated-password"})[0],403)
        self.assertEqual(self.call("/api/password", {"current":original["password"], "password":"updated-password"})[0],200)
        self.cookie = old_cookie
        self.assertIsNone(self.call("/api/me")[1]["user"])
        self.assertEqual(self.call("/api/login", original)[0],401)
        self.assertEqual(self.call("/api/login", {**original,"password":"updated-password"})[0],200)

