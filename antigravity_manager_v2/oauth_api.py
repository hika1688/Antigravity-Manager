from __future__ import annotations

import os
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import requests


OAUTH_AUTHORIZE_URL = "https://accounts.google.com/o/oauth2/v2/auth"
OAUTH_TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"
DEFAULT_SCOPES = [
    "openid",
    "email",
    "profile",
]


class OAuthServer:
    def __init__(self, host: str = "localhost", port: int = 10101) -> None:
        self.host = host
        self.port = port
        self.code: str | None = None
        self.error: str | None = None
        self._event = threading.Event()
        self._server: HTTPServer | None = None

    def start(self) -> None:
        server = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                params = urllib.parse.parse_qs(parsed.query)
                server.code = params.get("code", [None])[0]
                server.error = params.get("error", [None])[0]
                server._event.set()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(b"<h2>Authorization received. You can close this window.</h2>")

            def log_message(self, format: str, *args: object) -> None:  # noqa: A003
                return

        self._server = HTTPServer((self.host, self.port), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def wait_for_code(self, timeout: int = 300) -> str:
        if not self._event.wait(timeout=timeout):
            raise TimeoutError("等待授权超时")
        if self.error:
            raise RuntimeError(f"授权失败: {self.error}")
        if not self.code:
            raise RuntimeError("未获取到授权码")
        return self.code

    def shutdown(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()


def build_auth_url(client_id: str, redirect_uri: str, scopes: list[str] | None = None) -> str:
    if scopes is None:
        env_scopes = os.getenv("ANTIGRAVITY_OAUTH_SCOPES", "").strip()
        if env_scopes:
            scopes = [item for item in env_scopes.replace(",", " ").split() if item]
        else:
            scopes = DEFAULT_SCOPES
    params = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(scopes),
        "access_type": "offline",
        "prompt": "consent",
    }
    return f"{OAUTH_AUTHORIZE_URL}?{urllib.parse.urlencode(params)}"


def exchange_code_for_token(
    code: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    proxies: dict[str, str] | None = None,
) -> dict:
    payload = {
        "code": code,
        "client_id": client_id,
        "client_secret": client_secret,
        "redirect_uri": redirect_uri,
        "grant_type": "authorization_code",
    }
    response = requests.post(OAUTH_TOKEN_URL, data=payload, proxies=proxies, timeout=20)
    response.raise_for_status()
    return response.json()


def refresh_access_token(
    refresh_token: str,
    client_id: str,
    client_secret: str,
    proxies: dict[str, str] | None = None,
) -> dict:
    payload = {
        "client_id": client_id,
        "client_secret": client_secret,
        "refresh_token": refresh_token,
        "grant_type": "refresh_token",
    }
    response = requests.post(OAUTH_TOKEN_URL, data=payload, proxies=proxies, timeout=20)
    response.raise_for_status()
    return response.json()


def fetch_user_info(access_token: str, proxies: dict[str, str] | None = None) -> dict:
    headers = {"Authorization": f"Bearer {access_token}"}
    response = requests.get(USERINFO_URL, headers=headers, proxies=proxies, timeout=20)
    response.raise_for_status()
    return response.json()


def fetch_quota(access_token: str, proxies: dict[str, str] | None = None) -> int | None:
    endpoint = os.getenv("ANTIGRAVITY_QUOTA_ENDPOINT", "")
    if not endpoint:
        return None
    headers = {"Authorization": f"Bearer {access_token}"}
    response = requests.get(endpoint, headers=headers, proxies=proxies, timeout=20)
    response.raise_for_status()
    payload = response.json()
    quota = payload.get("quota")
    if isinstance(quota, (int, float)):
        return int(quota)
    return None
