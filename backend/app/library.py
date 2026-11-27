"""Playlist and playlist-item caching.

Playlist contents are re-downloaded only when Spotify's `snapshot_id` for
that playlist differs from the snapshot we cached (or on forced refresh).
"""

from __future__ import annotations

import json
import time
from typing import Any, Callable

from .db import Database, dumps
from .models import PlaylistEntry, Track, parse_playlist_item
from .spotify_client import SpotifyAPIError, SpotifyClient


def _image(images: list[dict[str, Any]] | None) -> str | None:
    if not images:
        return None
    sized = sorted((i for i in images if i.get("url")), key=lambda i: abs((i.get("width") or 300) - 300))
    return sized[0]["url"] if sized else None


def _total(p: dict[str, Any]) -> int | None:
    # `items` since February 2026; `tracks` for extended quota apps / older responses.
    for field in ("items", "tracks"):
        v = p.get(field)
        if isinstance(v, dict) and isinstance(v.get("total"), int):
            return v["total"]
    return None


class Library:
    def __init__(self, db: Database):
        self.db = db

    # --------------------------------------------------------- playlists

    def refresh_playlists(self, user_id: str, client: SpotifyClient) -> list[dict[str, Any]]:
        raw = client.get_my_playlists()
        seen = []
        with self.db.connect() as conn:
            for order, p in enumerate(raw):
                pid = p.get("id")
                if not pid:
                    continue
                seen.append(pid)
                owner = p.get("owner") or {}
                readable = owner.get("id") == user_id or bool(p.get("collaborative"))
                conn.execute(
                    """INSERT INTO playlists (user_id, id, name, description, owner_id, owner_name, image_url,
                         snapshot_id, total_items, collaborative, public, list_order, access_status)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)
                       ON CONFLICT(user_id, id) DO UPDATE SET name=excluded.name,
                         description=excluded.description, owner_id=excluded.owner_id,
                         owner_name=excluded.owner_name, image_url=excluded.image_url,
                         snapshot_id=excluded.snapshot_id, total_items=excluded.total_items,
                         collaborative=excluded.collaborative, public=excluded.public,
                         list_order=excluded.list_order,
                         access_status=CASE WHEN playlists.access_status='forbidden' AND excluded.access_status='readable'
                                            AND playlists.snapshot_id=excluded.snapshot_id
                                       THEN 'forbidden' ELSE excluded.access_status END""",
                    (user_id, pid, p.get("name") or "(untitled)", p.get("description"), owner.get("id"),
                     owner.get("display_name") or owner.get("id"), _image(p.get("images")), p.get("snapshot_id"),
                     _total(p), 1 if p.get("collaborative") else 0,
                     None if p.get("public") is None else int(bool(p.get("public"))), order,
                     "readable" if readable else "not_owned"),
                )
            placeholders = ",".join("?" for _ in seen) or "''"
            conn.execute(f"DELETE FROM playlists WHERE user_id=? AND id NOT IN ({placeholders})", (user_id, *seen))
            conn.execute(
                f"DELETE FROM playlist_items WHERE user_id=? AND playlist_id NOT IN ({placeholders})",
                (user_id, *seen),
            )
        return self.list_playlists(user_id)

    def list_playlists(self, user_id: str) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM playlists WHERE user_id=? ORDER BY list_order", (user_id,))
        counts = {
            r["playlist_id"]: r["n"]
            for r in self.db.query(
                "SELECT playlist_id, COUNT(*) AS n FROM playlist_items WHERE user_id=? GROUP BY playlist_id",
                (user_id,),
            )
        }
        out = []
        for r in rows:
            out.append({
                "id": r["id"],
                "name": r["name"],
                "description": r["description"],
                "owner_id": r["owner_id"],
                "owner_name": r["owner_name"],
                "image": r["image_url"],
                "total_items": r["total_items"],
                "collaborative": bool(r["collaborative"]),
                "public": None if r["public"] is None else bool(r["public"]),
                "is_owner": r["owner_id"] == user_id,
                "access_status": r["access_status"],
                "can_modify": r["access_status"] == "readable",
                "cached_items": counts.get(r["id"], 0) if r["items_snapshot_id"] else None,
                "cache_fresh": bool(r["items_snapshot_id"]) and r["items_snapshot_id"] == r["snapshot_id"],
                "items_fetched_at": r["items_fetched_at"],
                "last_error": r["last_error"],
            })
        return out

    def get_playlist(self, user_id: str, playlist_id: str) -> dict[str, Any] | None:
        return self.db.query_one("SELECT * FROM playlists WHERE user_id=? AND id=?", (user_id, playlist_id))

    # ------------------------------------------------------------- items

    def sync_items(
        self,
        user_id: str,
        client: SpotifyClient,
        playlist_id: str,
        force: bool = False,
        on_progress: Callable[[int, int | None], None] | None = None,
        snapshot_id: str | None = None,
    ) -> dict[str, Any]:
        """Download items if the cached copy is stale. Returns {status, fetched, count}."""
        p = self.get_playlist(user_id, playlist_id)
        if not p:
            raise SpotifyAPIError(404, "Playlist not found in local cache; refresh the playlist list")
        if p["access_status"] == "not_owned":
            return {"status": "not_owned", "fetched": False, "count": 0}
        snapshot = snapshot_id or p["snapshot_id"]
        if not force and p["items_snapshot_id"] and p["items_snapshot_id"] == snapshot:
            n = self.db.query_one(
                "SELECT COUNT(*) AS n FROM playlist_items WHERE user_id=? AND playlist_id=?", (user_id, playlist_id)
            )["n"]
            return {"status": "cached", "fetched": False, "count": n}
        try:
            rows = client.get_playlist_items(playlist_id, on_progress=on_progress)
        except SpotifyAPIError as exc:
            if exc.status in (403, 404):
                self.db.execute(
                    "UPDATE playlists SET access_status='forbidden', last_error=? WHERE user_id=? AND id=?",
                    (exc.message, user_id, playlist_id),
                )
                return {"status": "forbidden", "fetched": False, "count": 0, "error": exc.message}
            self.db.execute(
                "UPDATE playlists SET last_error=? WHERE user_id=? AND id=?", (exc.message, user_id, playlist_id)
            )
            raise
        self.store_items(user_id, playlist_id, rows, snapshot)
        return {"status": "fetched", "fetched": True, "count": len(rows)}

    def store_items(self, user_id: str, playlist_id: str, raw_rows: list[dict[str, Any]], snapshot: str | None):
        with self.db.connect() as conn:
            conn.execute("DELETE FROM playlist_items WHERE user_id=? AND playlist_id=?", (user_id, playlist_id))
            batch = []
            for pos, raw in enumerate(raw_rows):
                track, added_at = parse_playlist_item(raw)
                if track is None:
                    # Keep the slot so positions stay aligned with Spotify's.
                    track = Track(key=f"missing:{playlist_id}:{pos}", name="(unavailable item)", item_type="unknown")
                batch.append((user_id, playlist_id, pos, track.uri, track.id, added_at, int(track.is_local),
                              dumps(track.to_dict())))
            conn.executemany(
                """INSERT INTO playlist_items (user_id, playlist_id, position, uri, track_id, added_at, is_local,
                     track_json) VALUES (?,?,?,?,?,?,?,?)""",
                batch,
            )
            conn.execute(
                """UPDATE playlists SET items_snapshot_id=?, snapshot_id=COALESCE(?, snapshot_id),
                     items_fetched_at=?, access_status='readable', last_error=NULL, total_items=?
                   WHERE user_id=? AND id=?""",
                (snapshot, snapshot, time.time(), len(raw_rows), user_id, playlist_id),
            )

    def load_entries(self, user_id: str, playlist_ids: list[str] | None = None) -> list[PlaylistEntry]:
        sql = "SELECT playlist_id, position, added_at, track_json FROM playlist_items WHERE user_id=?"
        params: list[Any] = [user_id]
        if playlist_ids is not None:
            if not playlist_ids:
                return []
            sql += f" AND playlist_id IN ({','.join('?' for _ in playlist_ids)})"
            params += playlist_ids
        sql += " ORDER BY playlist_id, position"
        out = []
        for r in self.db.query(sql, params):
            track = Track.from_dict(json.loads(r["track_json"]))
            if track.item_type == "unknown":
                continue
            out.append(PlaylistEntry(r["playlist_id"], r["position"], r["added_at"], track))
        return out

    def playlist_rows(self, user_id: str, playlist_id: str) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT position, uri, added_at, is_local, track_json FROM playlist_items "
            "WHERE user_id=? AND playlist_id=? ORDER BY position",
            (user_id, playlist_id),
        )
        for r in rows:
            r["track"] = json.loads(r.pop("track_json"))
            r["is_local"] = bool(r["is_local"])
        return rows
