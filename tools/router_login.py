"""Interactive RouterAI PKCE sign-in for the Windows player."""

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import os
from pathlib import Path
import secrets
import subprocess
from time import monotonic
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx


ORIGIN = "https://routerai.ru"


def key_path():
    return Path(os.environ["LOCALAPPDATA"]) / "NorthernArchive" / "routerai-user.dpapi"


def store_key(key):
    if not isinstance(key, str) or not key.startswith("sk-") or not key.isprintable() or not key.isascii():
        raise ValueError("Неожиданный ответ при входе в RouterAI")
    key_path().parent.mkdir(exist_ok=True, parents=True)
    # Use stdin rather than a command line argument. DPAPI binds the file to the Windows user.
    command = (
        "$ErrorActionPreference='Stop'; "
        "$secret=ConvertTo-SecureString ([Console]::In.ReadToEnd()) -AsPlainText -Force; "
        "$file=Join-Path $env:LOCALAPPDATA 'NorthernArchive\\routerai-user.dpapi'; "
        "$secret | ConvertFrom-SecureString | Out-File -LiteralPath $file "
        "-Encoding ASCII -NoClobber -NoNewline"
    )
    subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                   input=key.encode("ascii"), check=True, creationflags=subprocess.CREATE_NO_WINDOW)


class Callback(BaseHTTPRequestHandler):
    timeout = 5

    def log_message(self, *args):
        pass  # The callback query contains a one-time code.

    def do_GET(self):
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if (self.headers.get("Host") != self.server.host or url.path != "/callback"
                or query.get("state") != [self.server.state]
                or query.get("iss", [ORIGIN]) != [ORIGIN]):
            self.send_error(404)
            return
        self.server.success = False
        if len(query.get("code", [])) == 1 and "error" not in query:
            try:
                with httpx.Client(trust_env=False, timeout=25) as client:
                    result = client.post(ORIGIN + "/api/v1/auth/keys", json={
                        "code": query["code"][0], "code_verifier": self.server.verifier,
                        "code_challenge_method": "S256", "callback_url": self.server.callback_url,
                    })
                    result.raise_for_status()
                    store_key(result.json()["key"])
                self.server.success = True
            except (httpx.HTTPError, ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError):
                print("Не удалось получить или сохранить ключ RouterAI.")
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        message = "Доступ сохранён." if self.server.success else "Доступ не получен."
        self.wfile.write((message + " Можно закрыть вкладку.").encode())


def sign_in():
    if os.name != "nt":
        raise SystemExit("Вне Windows используйте переменную ROUTERAI_API_KEY.")
    if key_path().exists() or os.environ.get("ROUTERAI_API_KEY"):
        print("Ключ уже настроен.")
        return
    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.host = f"127.0.0.1:{server.server_port}"
        server.callback_url = f"http://{server.host}/callback"
        server.state = secrets.token_urlsafe(32)
        server.verifier = secrets.token_urlsafe(48)
        digest = hashlib.sha256(server.verifier.encode()).digest()
        params = urlencode({
            "callback_url": server.callback_url, "state": server.state,
            "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
            "code_challenge_method": "S256", "app_name": "Северный архив",
            "key_label": "NorthernArchive", "limit": 5, "limit_period": "month",
        })
        print("Подтвердите доступ в RouterAI в течение 15 минут. Проверьте лимит ключа.")
        os.startfile(ORIGIN + "/auth?" + params)
        server.timeout = 1
        deadline = monotonic() + 900
        while not hasattr(server, "success") and monotonic() < deadline:
            server.handle_request()
        if not getattr(server, "success", False):
            raise SystemExit("Вход отменён или истёк срок ожидания.")
