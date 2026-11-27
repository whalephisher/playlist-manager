"""Spotify OAuth 2.0 (Authorization Code with PKCE) and local sessions.

PKCE means no client secret is needed or stored. Tokens never leave the
backend: the browser only holds an opaque, httpOnly session cookie.
"""

from __future__ import annotations

import base64
import hashlib
import secrets
import threading
import time
from dataclasses import dataclass
from urllib.parse import urlencode

import httpx

from .config import SPOTIFY_SCOPES, Settings
from .db import Database

AUTHORIZE_URL = "https://accounts.spotify.com/authorize"
TOKEN_URL = "https://accounts.spotify.com/api/token"
SESSION_COOKIE = "pm_session"
PENDING_TTL = 600
# Spotify refresh tokens expire six months after the original authorization
# (since mid-2026); refreshing does not extend this.
REFRESH_TOKEN_LIFETIME = 182 * 24 * 3600


class AuthError(Exception):
    pass


class ReauthRequired(AuthError):
    pass


@dataclass
class Session:
    id: str
    user_id: str
    mode: str  # "spotify" | "demo"


def _pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)[:128]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


class AuthService:
    def __init__(self, db: Database, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.db = db
        self.settings = settings
        self._pending: dict[str, tuple[str, float]] = {}
        self._lock = threading.Lock()
        self._refresh_locks: dict[str, threading.Lock] = {}
        self._http = httpx.Client(transport=transport, timeout=20)

    # ------------------------------------------------------------- login

    def build_authorize_url(self) -> str:
        if not self.settings.spotify_configured:
            raise AuthError("SPOTIFY_CLIENT_ID is not configured")
        verifier, challenge = _pkce_pair()
        state = secrets.token_urlsafe(24)
        now = time.time()
        with self._lock:
            self._pending = {k: v for k, v in self._pending.items() if now - v[1] < PENDING_TTL}
            self._pending[state] = (verifier, now)
        params = {
            "client_id": self.settings.spotify_client_id,
            "response_type": "code",
            "redirect_uri": self.settings.redirect_uri,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
            "state": state,
            "scope": " ".join(SPOTIFY_SCOPES),
        }
        return f"{AUTHORIZE_URL}?{urlencode(params)}"

    def complete_login(self, code: str, state: str) -> dict:
        with self._lock:
            pending = self._pending.pop(state, None)
        if not pending or time.time() - pending[1] > PENDING_TTL:
            raise AuthError("Login session expired or state mismatch. Please try again.")
        verifier = pending[0]
        resp = self._http.post(
            TOKEN_URL,
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.settings.redirect_uri,
                "client_id": self.settings.spotify_client_id,
                "code_verifier": verifier,
            },
        )
        if resp.status_code != 200:
            raise AuthError(f"Token exchange failed: {_err(resp)}")
        return resp.json()

    def store_tokens(self, user_id: str, token: dict) -> None:
        now = time.time()
        self.db.execute(
            """INSERT INTO tokens (user_id, access_token, refresh_token, expires_at, scope, authorized_at)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(user_id) DO UPDATE SET access_token=excluded.access_token,
                 refresh_token=excluded.refresh_token, expires_at=excluded.expires_at,
                 scope=excluded.scope, authorized_at=excluded.authorized_at""",
            (user_id, token["access_token"], token.get("refresh_token"), now + int(token.get("expires_in", 3600)),
             token.get("scope"), now),
        )

    # ------------------------------------------------------------ tokens

    def get_access_token(self, user_id: str, force_refresh: bool = False) -> str:
        row = self.db.query_one("SELECT * FROM tokens WHERE user_id=?", (user_id,))
        if not row:
            raise ReauthRequired("Not logged in")
        if not force_refresh and row["expires_at"] - 60 > time.time():
            return row["access_token"]
        lock = self._refresh_locks.setdefault(user_id, threading.Lock())
        with lock:
            row = self.db.query_one("SELECT * FROM tokens WHERE user_id=?", (user_id,))
            if not row:
                raise ReauthRequired("Not logged in")
            if not force_refresh and row["expires_at"] - 60 > time.time():
                return row["access_token"]
            return self._refresh(row)

    def _refresh(self, row: dict) -> str:
        if not row["refresh_token"]:
            raise ReauthRequired("Session expired; please log in again")
        resp = self._http.post(
            TOKEN_URL,
            data={
                "grant_type": "refresh_token",
                "refresh_token": row["refresh_token"],
                "client_id": self.settings.spotify_client_id,
            },
        )
        if resp.status_code in (400, 401):
            self.db.execute("DELETE FROM tokens WHERE user_id=?", (row["user_id"],))
            raise ReauthRequired(f"Spotify session expired; please log in again ({_err(resp)})")
        if resp.status_code != 200:
            raise AuthError(f"Token refresh failed: {_err(resp)}")
        data = resp.json()
        # PKCE refresh responses may rotate the refresh token.
        self.db.execute(
            "UPDATE tokens SET access_token=?, refresh_token=?, expires_at=?, scope=COALESCE(?, scope) WHERE user_id=?",
            (data["access_token"], data.get("refresh_token") or row["refresh_token"],
             time.time() + int(data.get("expires_in", 3600)), data.get("scope"), row["user_id"]),
        )
        return data["access_token"]

    def token_info(self, user_id: str) -> dict | None:
        row = self.db.query_one("SELECT scope, authorized_at FROM tokens WHERE user_id=?", (user_id,))
        if not row:
            return None
        return {
            "scopes": (row["scope"] or "").split(),
            "authorized_at": row["authorized_at"],
            "refresh_token_expires_at": row["authorized_at"] + REFRESH_TOKEN_LIFETIME,
        }

    # ---------------------------------------------------------- sessions

    def create_session(self, user_id: str, mode: str) -> str:
        sid = secrets.token_urlsafe(32)
        self.db.execute(
            "INSERT INTO sessions (id, user_id, mode, created_at) VALUES (?, ?, ?, ?)",
            (sid, user_id, mode, time.time()),
        )
        return sid

    def get_session(self, sid: str | None) -> Session | None:
        if not sid:
            return None
        row = self.db.query_one("SELECT * FROM sessions WHERE id=?", (sid,))
        if not row:
            return None
        if row["mode"] == "spotify" and not self.db.query_one(
            "SELECT 1 AS ok FROM tokens WHERE user_id=?", (row["user_id"],)
        ):
            return None
        return Session(id=row["id"], user_id=row["user_id"], mode=row["mode"])

    def logout(self, sid: str) -> None:
        row = self.db.query_one("SELECT * FROM sessions WHERE id=?", (sid,))
        self.db.execute("DELETE FROM sessions WHERE id=?", (sid,))
        if row and row["mode"] == "spotify":
            # Drop tokens so nothing can act on the account until the next login.
            self.db.execute("DELETE FROM tokens WHERE user_id=?", (row["user_id"],))
            self.db.execute("DELETE FROM sessions WHERE user_id=?", (row["user_id"],))


def _err(resp: httpx.Response) -> str:
    try:
        data = resp.json()
        return data.get("error_description") or data.get("error") or resp.text
    except ValueError:
        return resp.text[:200]
