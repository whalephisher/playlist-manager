"""Thin Spotify Web API client.

Uses the post-February-2026 endpoints (`/playlists/{id}/items`), which work
for both development mode and extended quota apps. Handles pagination,
429 rate limiting (Retry-After), transient 5xx errors and token refresh.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, Iterator

import httpx

log = logging.getLogger(__name__)

API_BASE = "https://api.spotify.com/v1"
PAGE_LIMIT_PLAYLISTS = 50
PAGE_LIMIT_ITEMS = 50  # documented maximum for GET /playlists/{id}/items
WRITE_CHUNK = 100  # documented maximum URIs per add/remove/replace request

TokenProvider = Callable[[bool], str]


class SpotifyAPIError(Exception):
    def __init__(self, status: int, message: str, reason: str | None = None):
        super().__init__(f"Spotify API error {status}: {message}")
        self.status = status
        self.message = message
        self.reason = reason


class RateLimitedError(SpotifyAPIError):
    def __init__(self, retry_after: float | None, reason: str | None = None):
        msg = "Rate limited by Spotify"
        if reason == "QUOTA_EXCEEDED":
            msg = "Spotify development-mode quota exceeded"
        if retry_after:
            msg += f"; retry after {int(retry_after)}s"
        super().__init__(429, msg, reason)
        self.retry_after = retry_after


class SpotifyClient:
    def __init__(
        self,
        token_provider: TokenProvider,
        transport: httpx.BaseTransport | None = None,
        base_url: str = API_BASE,
        max_retries: int = 4,
        max_wait_seconds: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self._token_provider = token_provider
        self._base_url = base_url.rstrip("/")
        self._client = httpx.Client(transport=transport, timeout=httpx.Timeout(20.0))
        self._max_retries = max_retries
        self._max_wait = max_wait_seconds
        self._sleep = sleep
        self.request_count = 0

    def close(self) -> None:
        self._client.close()

    # ------------------------------------------------------------------ core

    def request(
        self,
        method: str,
        path_or_url: str,
        params: dict[str, Any] | None = None,
        json: Any = None,
        retry_safe: bool = True,
    ) -> Any:
        url = path_or_url if path_or_url.startswith("http") else f"{self._base_url}{path_or_url}"
        refreshed = False
        attempt = 0
        while True:
            token = self._token_provider(False)
            try:
                self.request_count += 1
                resp = self._client.request(
                    method,
                    url,
                    params=params,
                    json=json,
                    headers={"Authorization": f"Bearer {token}"},
                )
            except httpx.TransportError as exc:
                if not retry_safe or attempt >= self._max_retries:
                    raise SpotifyAPIError(0, f"Network error: {exc}") from exc
                self._sleep(min(2**attempt, 8))
                attempt += 1
                continue

            if resp.status_code == 401 and not refreshed:
                self._token_provider(True)
                refreshed = True
                continue

            if resp.status_code == 429:
                retry_after = _parse_retry_after(resp.headers.get("Retry-After"))
                reason = _error_body(resp).get("reason")
                wait = retry_after if retry_after is not None else min(2**attempt, 8)
                if reason == "QUOTA_EXCEEDED" or wait > self._max_wait or attempt >= self._max_retries:
                    raise RateLimitedError(retry_after, reason)
                log.warning("Rate limited; waiting %.1fs", wait)
                self._sleep(wait)
                attempt += 1
                continue

            if retry_safe and resp.status_code in (500, 502, 503, 504) and attempt < self._max_retries:
                self._sleep(min(2**attempt, 8))
                attempt += 1
                continue

            if resp.status_code >= 400:
                body = _error_body(resp)
                raise SpotifyAPIError(
                    resp.status_code,
                    body.get("message") or resp.reason_phrase or "Request failed",
                    body.get("reason"),
                )

            if not resp.content:
                return None
            return resp.json()

    def paginate(self, path: str, params: dict[str, Any] | None = None) -> Iterator[dict[str, Any]]:
        """Yield each page object, following `next` links."""
        page = self.request("GET", path, params=params)
        while page:
            yield page
            next_url = page.get("next")
            if not next_url:
                break
            page = self.request("GET", next_url)

    # -------------------------------------------------------------- endpoints

    def get_me(self) -> dict[str, Any]:
        return self.request("GET", "/me")

    def get_my_playlists(self) -> list[dict[str, Any]]:
        result: list[dict[str, Any]] = []
        for page in self.paginate("/me/playlists", {"limit": PAGE_LIMIT_PLAYLISTS}):
            result.extend(p for p in page.get("items") or [] if isinstance(p, dict))
        return result

    def get_playlist_meta(self, playlist_id: str) -> dict[str, Any]:
        return self.request(
            "GET",
            f"/playlists/{playlist_id}",
            params={"fields": "id,name,snapshot_id,owner(id,display_name),collaborative,public"},
        )

    def get_playlist_items(
        self,
        playlist_id: str,
        on_progress: Callable[[int, int | None], None] | None = None,
    ) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        params = {
            "limit": PAGE_LIMIT_ITEMS,
            "market": "from_token",
            "additional_types": "track,episode",
        }
        for page in self.paginate(f"/playlists/{playlist_id}/items", params):
            rows.extend(page.get("items") or [])
            if on_progress:
                on_progress(len(rows), page.get("total"))
        return rows

    def remove_items(self, playlist_id: str, uris: list[str], snapshot_id: str | None = None) -> str | None:
        """Remove ALL occurrences of each URI (the API takes no positions)."""
        snapshot = snapshot_id
        unique = list(dict.fromkeys(uris))
        for i in range(0, len(unique), WRITE_CHUNK):
            body: dict[str, Any] = {"items": [{"uri": u} for u in unique[i : i + WRITE_CHUNK]]}
            if snapshot:
                body["snapshot_id"] = snapshot
            resp = self.request("DELETE", f"/playlists/{playlist_id}/items", json=body)
            snapshot = (resp or {}).get("snapshot_id", snapshot)
        return snapshot

    def add_items(self, playlist_id: str, uris: list[str], position: int | None = None) -> str | None:
        snapshot = None
        for i in range(0, len(uris), WRITE_CHUNK):
            body: dict[str, Any] = {"uris": uris[i : i + WRITE_CHUNK]}
            if position is not None:
                body["position"] = position + i
            resp = self.request("POST", f"/playlists/{playlist_id}/items", json=body)
            snapshot = (resp or {}).get("snapshot_id", snapshot)
        return snapshot

    def reorder_item(self, playlist_id: str, source: int, destination: int, snapshot_id: str) -> str:
        response = self.request("PUT", f"/playlists/{playlist_id}/items", json={
            "range_start": source, "range_length": 1,
            "insert_before": destination + 1 if destination > source else destination,
            "snapshot_id": snapshot_id,
        }, retry_safe=False)
        return response["snapshot_id"]

    def replace_items(self, playlist_id: str, uris: list[str]) -> str | None:
        resp = self.request("PUT", f"/playlists/{playlist_id}/items", json={"uris": uris[:WRITE_CHUNK]})
        snapshot = (resp or {}).get("snapshot_id")
        if len(uris) > WRITE_CHUNK:
            snapshot = self.add_items(playlist_id, uris[WRITE_CHUNK:]) or snapshot
        return snapshot


def _parse_retry_after(value: str | None) -> float | None:
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        return None


def _error_body(resp: httpx.Response) -> dict[str, Any]:
    try:
        data = resp.json()
    except ValueError:
        return {}
    if isinstance(data, dict):
        err = data.get("error")
        if isinstance(err, dict):
            return {**data, **err}
        if isinstance(err, str):
            return {**data, "message": data.get("error_description") or err}
        return data
    return {}
