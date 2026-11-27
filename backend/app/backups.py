"""Local playlist backups, exports, change history and restoration."""

from __future__ import annotations

import csv
import io
import json
import time
import uuid
from typing import Any

from .db import Database, dumps
from .library import Library
from .spotify_client import SpotifyAPIError, SpotifyClient

CSV_FIELDS = ["position", "uri", "track_id", "name", "artists", "album", "duration_ms", "isrc", "explicit",
              "added_at", "is_local", "is_playable"]

LOCAL_LIMITATION = (
    "Local files cannot be added to playlists through the Spotify Web API, so they are skipped when restoring."
)


def plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _slim(row: dict[str, Any]) -> dict[str, Any]:
    t = row["track"]
    return {
        "position": row["position"],
        "uri": row.get("uri") or t.get("uri"),
        "track_id": t.get("id"),
        "name": t.get("name"),
        "artists": [a["name"] for a in t.get("artists") or []],
        "album": t.get("album_name"),
        "duration_ms": t.get("duration_ms"),
        "isrc": t.get("isrc"),
        "explicit": t.get("explicit"),
        "added_at": row.get("added_at"),
        "is_local": bool(row.get("is_local") or t.get("is_local")),
        "is_playable": t.get("is_playable"),
        "image": t.get("album_image"),
    }


def restorable(uri: str | None) -> bool:
    return bool(uri) and (uri.startswith("spotify:track:") or uri.startswith("spotify:episode:"))


class BackupService:
    def __init__(self, db: Database, library: Library):
        self.db = db
        self.library = library

    # ------------------------------------------------------------ backups

    def create(self, user_id: str, playlist_id: str, rows: list[dict[str, Any]], snapshot_id: str | None,
               reason: str) -> str:
        p = self.library.get_playlist(user_id, playlist_id)
        bid = uuid.uuid4().hex
        items = [_slim(r) for r in rows]
        self.db.execute(
            """INSERT INTO backups (id, user_id, playlist_id, playlist_name, snapshot_id, created_at, reason,
                 item_count, items_json) VALUES (?,?,?,?,?,?,?,?,?)""",
            (bid, user_id, playlist_id, p["name"] if p else playlist_id, snapshot_id, time.time(), reason,
             len(items), dumps(items)),
        )
        return bid

    def list(self, user_id: str) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT id, playlist_id, playlist_name, snapshot_id, created_at, reason, item_count FROM backups "
            "WHERE user_id=? ORDER BY created_at DESC",
            (user_id,),
        )

    def get(self, user_id: str, backup_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM backups WHERE user_id=? AND id=?", (user_id, backup_id))
        if row:
            row["items"] = json.loads(row.pop("items_json"))
        return row

    def export(self, user_id: str, backup_id: str, fmt: str) -> tuple[str, str, str]:
        b = self.get(user_id, backup_id)
        if not b:
            raise KeyError(backup_id)
        stamp = time.strftime("%Y%m%d-%H%M%S", time.localtime(b["created_at"]))
        safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in b["playlist_name"])[:60]
        if fmt == "csv":
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=CSV_FIELDS, extrasaction="ignore")
            w.writeheader()
            for item in b["items"]:
                w.writerow({**item, "artists": "; ".join(item["artists"])})
            return buf.getvalue(), "text/csv", f"{safe}-{stamp}.csv"
        payload = {
            "playlist_id": b["playlist_id"],
            "playlist_name": b["playlist_name"],
            "snapshot_id": b["snapshot_id"],
            "created_at": b["created_at"],
            "reason": b["reason"],
            "items": b["items"],
        }
        return json.dumps(payload, indent=2, ensure_ascii=False), "application/json", f"{safe}-{stamp}.json"

    # ------------------------------------------------------------ history

    def record_change(self, user_id: str, playlist_id: str, playlist_name: str, backup_id: str | None, kind: str,
                      status: str, summary: str, details: dict[str, Any]) -> str:
        cid = uuid.uuid4().hex
        self.db.execute(
            """INSERT INTO changes (id, user_id, playlist_id, playlist_name, backup_id, kind, created_at, status,
                 summary, details_json) VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (cid, user_id, playlist_id, playlist_name, backup_id, kind, time.time(), status, summary, dumps(details)),
        )
        return cid

    def history(self, user_id: str) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM changes WHERE user_id=? ORDER BY created_at DESC", (user_id,))
        for r in rows:
            r["details"] = json.loads(r.pop("details_json"))
        return rows

    def history_csv(self, user_id: str) -> str:
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(["changed_at", "playlist", "action", "status", "position", "name", "artists", "album", "uri",
                    "originally_added_at"])
        for c in self.history(user_id):
            when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(c["created_at"]))
            for item in c["details"].get("removed", []):
                w.writerow([when, c["playlist_name"], "removed", c["status"], item["position"], item["name"],
                            "; ".join(item["artists"]), item.get("album"), item["uri"], item.get("added_at")])
            for item in c["details"].get("restored", []):
                w.writerow([when, c["playlist_name"], "restored", c["status"], item["position"], item["name"],
                            "; ".join(item["artists"]), item.get("album"), item["uri"], item.get("added_at")])
        return buf.getvalue()

    # ------------------------------------------------------------ restore

    def _removed_for_backup(self, user_id: str, backup_id: str) -> list[dict[str, Any]]:
        change = self.db.query_one(
            "SELECT details_json FROM changes WHERE user_id=? AND backup_id=? AND kind='cleanup'", (user_id, backup_id)
        )
        return json.loads(change["details_json"]).get("removed", []) if change else []

    def restore_preview(self, user_id: str, backup_id: str, mode: str, client: SpotifyClient) -> dict[str, Any]:
        b = self.get(user_id, backup_id)
        if not b:
            raise KeyError(backup_id)
        meta = client.get_playlist_meta(b["playlist_id"])
        self.library.sync_items(user_id, client, b["playlist_id"], snapshot_id=meta.get("snapshot_id"))
        current = self.library.playlist_rows(user_id, b["playlist_id"])
        warnings = []
        if mode == "removed":
            items = self._removed_for_backup(user_id, backup_id)
            if not items:
                warnings.append("No removals are linked to this backup. Use a full restore instead.")
            current_uris = {r["uri"] for r in current}
            already = [i for i in items if i["uri"] in current_uris]
            if already:
                warnings.append(
                    f"{plural(len(already), 'of these tracks is', 'of these tracks are')} still in the playlist, "
                    "so restoring adds another copy."
                )
            to_add = [i for i in items if restorable(i["uri"])]
            result_count = len(current) + len(to_add)
            description = (
                f"Re-add {plural(len(to_add), 'removed track')} at the original positions. "
                "Re-added tracks show today's date as 'date added'."
            )
        elif mode == "full":
            to_add = [i for i in b["items"] if restorable(i["uri"])]
            result_count = len(to_add)
            description = (
                f"Replace all {len(current)} current items with the {len(to_add)} items from this backup. "
                "Tracks added after the backup will be removed. All items will show today's date as 'date added'. "
                "A backup of the current state is taken first."
            )
            if current and len(current) != b["item_count"]:
                warnings.append("The playlist has changed since this backup was taken.")
        else:
            raise ValueError("mode must be 'removed' or 'full'")
        skipped = [i for i in (items if mode == "removed" else b["items"]) if not restorable(i["uri"])]
        if skipped:
            warnings.append(f"{plural(len(skipped), 'local file')} will be skipped. {LOCAL_LIMITATION}")
        unplayable = [i for i in to_add if i.get("is_playable") is False]
        if unplayable:
            warnings.append(f"{plural(len(unplayable), 'track is', 'tracks are')} currently unavailable in your "
                            "market. They will be re-added but may stay greyed out.")
        return {
            "backup_id": backup_id,
            "playlist_id": b["playlist_id"],
            "playlist_name": b["playlist_name"],
            "mode": mode,
            "current_count": len(current),
            "result_count": result_count,
            "tracks": to_add,
            "skipped": skipped,
            "description": description,
            "warnings": warnings,
        }

    def restore(self, user_id: str, backup_id: str, mode: str, client: SpotifyClient) -> dict[str, Any]:
        preview = self.restore_preview(user_id, backup_id, mode, client)
        pid = preview["playlist_id"]
        meta = client.get_playlist_meta(pid)
        current = self.library.playlist_rows(user_id, pid)
        pre_backup = self.create(user_id, pid, current, meta.get("snapshot_id"), f"Before restore ({mode})")
        tracks = preview["tracks"]
        error = None
        try:
            if mode == "full":
                client.replace_items(pid, [t["uri"] for t in tracks])
            else:
                # Ascending original positions; each insert shifts later ones as in the original order.
                for t in sorted(tracks, key=lambda x: x["position"]):
                    n_now = len(current) + sum(1 for x in tracks if x["position"] < t["position"])
                    client.add_items(pid, [t["uri"]], position=min(t["position"], n_now))
        except SpotifyAPIError as exc:
            error = exc.message
        fresh_meta = client.get_playlist_meta(pid)
        self.library.sync_items(user_id, client, pid, force=True, snapshot_id=fresh_meta.get("snapshot_id"))
        after = self.library.playlist_rows(user_id, pid)
        after_uris = [r["uri"] for r in after]
        if mode == "full":
            ok = after_uris == [t["uri"] for t in tracks]
        else:
            ok = all(after_uris.count(t["uri"]) >= 1 for t in tracks)
        status = "success" if ok and not error else ("failed" if after_uris == [r["uri"] for r in current] else "partial")
        summary = (
            f"Restored {plural(len(tracks), 'track')} ({'full restore' if mode == 'full' else 'removed tracks'})"
            if status == "success" else f"Restore {status}: {error or 'playlist contents did not match expected result'}"
        )
        self.record_change(user_id, pid, preview["playlist_name"], pre_backup, "restore", status, summary, {
            "mode": mode,
            "source_backup_id": backup_id,
            "restored": tracks,
            "skipped": preview["skipped"],
            "error": error,
        })
        return {"status": status, "summary": summary, "pre_restore_backup_id": pre_backup,
                "item_count": len(after)}
