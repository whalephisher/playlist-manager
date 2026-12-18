"""In-process emulation of the Spotify Web API endpoints this app uses.

Used for demo mode and tests via `httpx.MockTransport`, so the real
`SpotifyClient` code paths (pagination, error handling, writes) are exercised
without credentials. Behaviour mirrors the documented post-February-2026 API:

- `/me/playlists` returns playlist objects with `items.total` (renamed from `tracks`).
- `GET /playlists/{id}/items` returns 403 unless the user owns or collaborates.
- Rows carry the track under `item`; `track` is a boolean.
- `DELETE /playlists/{id}/items` removes every occurrence of each URI.
- Local file URIs cannot be added through the API.
"""

from __future__ import annotations

import copy
import json
import re
import threading
from datetime import datetime, timezone
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx

BASE = "https://api.spotify.com/v1"


class FakeSpotify:
    def __init__(self, library: dict[str, Any]):
        self._initial = copy.deepcopy(library)
        self._lock = threading.Lock()
        self.failures: list[tuple[str, str, int, dict[str, str]]] = []
        self.calls: list[tuple[str, str]] = []
        self.reset()

    def reset(self) -> None:
        with self._lock:
            lib = copy.deepcopy(self._initial)
            self.user = lib["user"]
            self.playlists: dict[str, dict[str, Any]] = {p["id"]: p for p in lib["playlists"]}
            self._version = {pid: 1 for pid in self.playlists}

    def inject_failure(self, method: str, path_regex: str, status: int, headers: dict[str, str] | None = None):
        """Make the next matching request fail once with `status`."""
        self.failures.append((method, path_regex, status, headers or {}))

    # ----------------------------------------------------------------- utils

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def _snapshot(self, pid: str) -> str:
        return f"snap-{pid}-{self._version[pid]}"

    def _bump(self, pid: str) -> None:
        self._version[pid] += 1

    def _can_read_items(self, p: dict[str, Any]) -> bool:
        return p["owner"]["id"] == self.user["id"] or bool(p.get("collaborative"))

    def _playlist_summary(self, p: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": p["id"],
            "name": p["name"],
            "description": p.get("description", ""),
            "collaborative": bool(p.get("collaborative")),
            "public": p.get("public", False),
            "owner": p["owner"],
            "images": p.get("images") or [],
            "snapshot_id": self._snapshot(p["id"]),
            "type": "playlist",
            "uri": f"spotify:playlist:{p['id']}",
            "items": {"href": f"{BASE}/playlists/{p['id']}/items", "total": len(p["rows"])},
        }

    @staticmethod
    def _json(status: int, body: Any = None, headers: dict[str, str] | None = None) -> httpx.Response:
        content = b"" if body is None else json.dumps(body).encode()
        hdrs = {"content-type": "application/json", **(headers or {})}
        return httpx.Response(status, content=content, headers=hdrs)

    @staticmethod
    def _error(status: int, message: str) -> httpx.Response:
        return FakeSpotify._json(status, {"error": {"status": status, "message": message}})

    # ---------------------------------------------------------------- router

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = urlparse(str(request.url)).path.removeprefix("/v1")
        self.calls.append((request.method, path))
        for i, (method, regex, status, headers) in enumerate(self.failures):
            if method == request.method and re.search(regex, path):
                del self.failures[i]
                if status == 429:
                    return self._json(429, {"error": {"status": 429, "message": "Too many requests"}}, headers)
                return self._error(status, "Injected failure")

        qs = {k: v[0] for k, v in parse_qs(urlparse(str(request.url)).query).items()}
        body = json.loads(request.content) if request.content else {}

        with self._lock:
            if request.method == "GET" and path == "/me":
                return self._json(200, self.user)
            if request.method == "GET" and path == "/me/playlists":
                return self._page(
                    [self._playlist_summary(p) for p in self.playlists.values()], qs, "/me/playlists", 50
                )
            m = re.fullmatch(r"/playlists/([^/]+)", path)
            if m and request.method == "GET":
                p = self.playlists.get(m.group(1))
                if not p:
                    return self._error(404, "Not found.")
                summary = self._playlist_summary(p)
                summary.pop("items")
                return self._json(200, summary)
            m = re.fullmatch(r"/playlists/([^/]+)/items", path)
            if m:
                p = self.playlists.get(m.group(1))
                if not p:
                    return self._error(404, "Not found.")
                if request.method == "GET":
                    if not self._can_read_items(p):
                        return self._error(403, "Forbidden")
                    return self._page(p["rows"], qs, f"/playlists/{p['id']}/items", 50, max_limit=50)
                if not self._can_read_items(p):
                    return self._error(403, "Forbidden")
                if request.method == "DELETE":
                    return self._delete(p, body)
                if request.method == "POST":
                    return self._add(p, body)
                if request.method == "PUT":
                    return self._replace(p, body)
        return self._error(404, f"Unknown endpoint {request.method} {path}")

    def _page(
        self, items: list[Any], qs: dict[str, str], path: str, default_limit: int, max_limit: int = 50
    ) -> httpx.Response:
        try:
            limit = int(qs.get("limit", default_limit))
            offset = int(qs.get("offset", 0))
        except ValueError:
            return self._error(400, "Invalid limit")
        if limit < 1 or limit > max_limit:
            return self._error(400, "Invalid limit")
        chunk = items[offset : offset + limit]
        extra = "".join(f"&{k}={v}" for k, v in qs.items() if k not in ("limit", "offset"))
        nxt = (
            f"{BASE}{path}?offset={offset + limit}&limit={limit}{extra}"
            if offset + limit < len(items)
            else None
        )
        return self._json(
            200,
            {
                "href": f"{BASE}{path}?offset={offset}&limit={limit}",
                "items": copy.deepcopy(chunk),
                "limit": limit,
                "offset": offset,
                "total": len(items),
                "next": nxt,
                "previous": None,
            },
        )

    def _delete(self, p: dict[str, Any], body: dict[str, Any]) -> httpx.Response:
        items = body.get("items")
        if not isinstance(items, list) or not items or len(items) > 100:
            return self._error(400, "Missing or too many items")
        uris = {i.get("uri") for i in items if isinstance(i, dict)}
        p["rows"] = [r for r in p["rows"] if r["item"].get("uri") not in uris]
        self._bump(p["id"])
        return self._json(200, {"snapshot_id": self._snapshot(p["id"])})

    def _add(self, p: dict[str, Any], body: dict[str, Any]) -> httpx.Response:
        uris = body.get("uris")
        if not isinstance(uris, list) or not uris or len(uris) > 100:
            return self._error(400, "Missing or too many uris")
        rows = []
        for uri in uris:
            if not isinstance(uri, str) or not re.fullmatch(r"spotify:(track|episode):[A-Za-z0-9]+", uri):
                return self._error(400, f"Invalid base62 id / unsupported uri: {uri}")
            rows.append(self._new_row(uri))
        pos = body.get("position")
        if pos is None:
            p["rows"].extend(rows)
        else:
            if not isinstance(pos, int) or pos < 0 or pos > len(p["rows"]):
                return self._error(400, "Index out of bounds")
            p["rows"][pos:pos] = rows
        self._bump(p["id"])
        return self._json(201, {"snapshot_id": self._snapshot(p["id"])})

    def _replace(self, p: dict[str, Any], body: dict[str, Any]) -> httpx.Response:
        if "range_start" in body:
            if body.get("snapshot_id") != self._snapshot(p["id"]):
                return self._error(400, "Snapshot mismatch")
            start, before = body["range_start"], body["insert_before"]
            if not 0 <= start < len(p["rows"]) or not 0 <= before <= len(p["rows"]):
                return self._error(400, "Index out of bounds")
            row = p["rows"].pop(start)
            p["rows"].insert(before - 1 if before > start else before, row)
            self._bump(p["id"])
            return self._json(200, {"snapshot_id": self._snapshot(p["id"])})
        uris = body.get("uris")
        if not isinstance(uris, list) or len(uris) > 100:
            return self._error(400, "Too many uris")
        rows = []
        for uri in uris:
            if not re.fullmatch(r"spotify:(track|episode):[A-Za-z0-9]+", uri or ""):
                return self._error(400, f"Invalid uri: {uri}")
            rows.append(self._new_row(uri))
        p["rows"] = rows
        self._bump(p["id"])
        return self._json(200, {"snapshot_id": self._snapshot(p["id"])})

    def _new_row(self, uri: str) -> dict[str, Any]:
        obj = self._lookup_track(uri) or {
            "id": uri.rsplit(":", 1)[-1],
            "uri": uri,
            "name": "Unknown track",
            "type": "track",
            "artists": [],
            "album": {"name": None, "images": []},
            "duration_ms": None,
            "is_local": False,
        }
        return {
            "added_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "added_by": {"id": self.user["id"], "type": "user"},
            "is_local": False,
            "item": copy.deepcopy(obj),
            "track": True,
        }

    def _lookup_track(self, uri: str) -> dict[str, Any] | None:
        for source in (self.playlists.values(), self._initial["playlists"]):
            for p in source:
                for r in p["rows"]:
                    if r["item"].get("uri") == uri:
                        return r["item"]
        return None
