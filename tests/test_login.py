"""Check local callback validation without opening a browser or contacting RouterAI."""

from http.client import HTTPConnection
from http.server import HTTPServer
import unittest
from unittest.mock import patch

from tools import router_login


class LoginTest(unittest.TestCase):
    def setUp(self):
        self.server = self.enterContext(HTTPServer(("127.0.0.1", 0), router_login.Callback))
        self.server.host = f"127.0.0.1:{self.server.server_port}"
        self.server.callback_url = "http://" + self.server.host + "/callback"
        self.server.state = "expected"
        self.server.verifier = "test"
        self.server.timeout = 2
        self.client = self.enterContext(patch.object(router_login.httpx, "Client"))
        self.store = self.enterContext(patch.object(router_login, "store_key"))

    def visit(self, query):
        connection = HTTPConnection(self.server.host, timeout=3)
        self.addCleanup(connection.close)
        connection.request("GET", "/callback?" + query)
        self.server.handle_request()
        response = connection.getresponse()
        self.assertNotIn(b"fake-key", response.read())
        return response.status

    def test_invalid_and_denied(self):
        self.assertEqual(self.visit("state=other&code=abc"), 404)
        self.assertEqual(self.visit("state=expected&iss=https://example.org&code=abc"), 404)
        self.assertFalse(hasattr(self.server, "success"))
        self.assertEqual(self.visit("state=expected&error=access_denied"), 200)
        self.assertFalse(self.server.success)
        self.client.assert_not_called()
        self.store.assert_not_called()

    def test_success(self):
        post = self.client.return_value.__enter__.return_value.post
        post.return_value.json.return_value = {"key": "fake-key"}
        self.assertEqual(self.visit("state=expected&code=abc&iss=https://routerai.ru"), 200)
        self.assertTrue(self.server.success)
        self.store.assert_called_once_with("fake-key")
        post.assert_called_once_with("https://routerai.ru/api/v1/auth/keys", json={
            "code": "abc", "code_verifier": "test", "code_challenge_method": "S256",
            "callback_url": self.server.callback_url,
        })
