"""Safe playlist cleanup: preview, revalidate, back up, apply, verify.

Spotify's DELETE /playlists/{id}/items accepts URIs only (no positions), so
it removes every occurrence of a URI. To remove just one copy of a repeated
track we remove the URI and then re-insert the copies being kept at their
original positions. Re-inserted copies get a new "date added"; the preview
says so explicitly.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import defaultdict
from typing import Any

from .backups import BackupService, _slim, plural
from .library import Library
from .spotify_client import SpotifyAPIError, SpotifyClient

PLAN_TTL = 1800


class CleanupError(Exception):
    pass


def compute_operations(uris: list[str], remove_positions: set[int]) -> dict[str, Any]:
    """Plan Spotify calls that turn `uris` into `uris` minus `remove_positions`.

    Returns delete_uris, reinsert runs [(position, [uris])] and the expected result.
    """
    expected = [u for i, u in enumerate(uris) if i not in remove_positions]
    affected = {uris[i] for i in remove_positions}
    delete_uris = sorted(affected)
    runs: list[tuple[int, list[str]]] = []
    for idx, uri in enumerate(expected):
        if uri in affected:
            if runs and runs[-1][0] + len(runs[-1][1]) == idx:
                runs[-1][1].append(uri)
            else:
                runs.append((idx, [uri]))
    return {"delete_uris": delete_uris, "reinsert": runs, "expected": expected}


def simulate(uris: list[str], ops: dict[str, Any]) -> list[str]:
    """Apply planned operations with Spotify's semantics (used for self-checks and tests)."""
    deleted = set(ops["delete_uris"])
    result = [u for u in uris if u not in deleted]
    for pos, run in ops["reinsert"]:
        result[pos:pos] = run
    return result


class CleanupService:
    def __init__(self, library: Library, backups: BackupService):
        self.library = library
        self.backups = backups
        self._plans: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    # ------------------------------------------------------------ preview

    def preview(self, user_id: str, client: SpotifyClient, removals: list[dict[str, Any]]) -> dict[str, Any]:
        if not removals:
            raise CleanupError("No tracks selected")
        by_playlist: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in removals:
            by_playlist[r["playlist_id"]].append(r)

        playlists_out = []
        for pid, sel in by_playlist.items():
            playlists_out.append(self._preview_playlist(user_id, client, pid, sel))

        plan_id = uuid.uuid4().hex
        with self._lock:
            now = time.time()
            self._plans = {k: v for k, v in self._plans.items() if now - v["created_at"] < PLAN_TTL}
            self._plans[plan_id] = {"user_id": user_id, "created_at": now, "playlists": playlists_out}
        return {
            "plan_id": plan_id,
            "playlists": [self._public(p) for p in playlists_out],
            "total_removals": sum(len(p["removals"]) for p in playlists_out if not p["errors"]),
            "has_errors": any(p["errors"] for p in playlists_out),
        }

    @staticmethod
    def _public(p: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in p.items() if k not in ("uris", "ops", "rows")}

    def _preview_playlist(self, user_id: str, client: SpotifyClient, pid: str,
                          selections: list[dict[str, Any]]) -> dict[str, Any]:
        cached = self.library.get_playlist(user_id, pid)
        name = cached["name"] if cached else pid
        out: dict[str, Any] = {"playlist_id": pid, "playlist_name": name, "errors": [], "warnings": [],
                               "removals": [], "reinsert_count": 0}
        if not cached or cached["access_status"] == "not_owned":
            out["errors"].append("This playlist can't be modified: you don't own or collaborate on it.")
            return out
        try:
            meta = client.get_playlist_meta(pid)
            snapshot = meta.get("snapshot_id")
            changed = snapshot != cached["items_snapshot_id"]
            if changed:
                self.library.sync_items(user_id, client, pid, force=True, snapshot_id=snapshot)
                out["warnings"].append("The playlist changed on Spotify since the last scan; selections were rechecked "
                                       "against the current contents.")
        except SpotifyAPIError as exc:
            out["errors"].append(f"Could not revalidate playlist: {exc.message}")
            return out

        rows = self.library.playlist_rows(user_id, pid)
        uris = [r["uri"] for r in rows]
        positions: set[int] = set()
        for s in selections:
            pos = s.get("position")
            uri = s.get("uri")
            row = rows[pos] if isinstance(pos, int) and 0 <= pos < len(rows) else None
            if row is None or row["uri"] != uri or (s.get("added_at") and row["added_at"] != s.get("added_at")):
                # Position moved: relocate by URI + date added if unambiguous.
                matches = [r for r in rows if r["uri"] == uri and (not s.get("added_at") or r["added_at"] == s["added_at"])]
                if len(matches) == 1:
                    row = matches[0]
                else:
                    out["errors"].append(f"Selected track at position {(pos or 0) + 1} is no longer where it was; "
                                         "re-scan and select again.")
                    continue
            if row["is_local"] or not row["uri"] or not row["uri"].startswith(("spotify:track:", "spotify:episode:")):
                out["errors"].append(f"'{row['track'].get('name')}' is a local file or has no Spotify URI; "
                                     "the Web API can't remove it.")
                continue
            positions.add(row["position"])

        occurrences: dict[str, list[int]] = defaultdict(list)
        for r in rows:
            occurrences[r["uri"]].append(r["position"])
        for pos in sorted(positions):
            row = rows[pos]
            total = len(occurrences[row["uri"]])
            removing = sum(1 for p in occurrences[row["uri"]] if p in positions)
            if total == 1:
                kind = "only_occurrence"
            elif removing == total:
                kind = "all_occurrences"
            else:
                kind = "one_of_repeated"
            out["removals"].append({**_slim(row), "kind": kind, "occurrences_in_playlist": total,
                                    "occurrences_removed": removing})

        ops = compute_operations(uris, positions)
        if simulate(uris, ops) != ops["expected"]:
            out["errors"].append("Internal planning check failed; no changes will be made.")
        reinserts = sum(len(run) for _, run in ops["reinsert"])
        out["reinsert_count"] = reinserts
        if reinserts:
            out["warnings"].append(
                "Spotify can only remove every copy of a track at once. "
                f"{plural(reinserts, 'kept copy', 'kept copies')} of repeated tracks will be removed and re-added "
                "at the same position, and will show today's date as 'date added'."
            )
        out.update(
            snapshot_id=self.library.get_playlist(user_id, pid)["items_snapshot_id"],
            before_count=len(uris),
            after_count=len(ops["expected"]),
            api_calls=len(ops["delete_uris"]) // 100 + 1 + len(ops["reinsert"]),
            uris=uris,
            ops=ops,
            rows=rows,
        )
        return out

    # -------------------------------------------------------------- apply

    def apply(self, user_id: str, client: SpotifyClient, plan_id: str) -> dict[str, Any]:
        with self._lock:
            plan = self._plans.pop(plan_id, None)
        if not plan or plan["user_id"] != user_id:
            raise CleanupError("Preview expired or not found. Review the changes again.")
        results = []
        for p in plan["playlists"]:
            if p["errors"] or not p["removals"]:
                results.append({"playlist_id": p["playlist_id"], "playlist_name": p["playlist_name"],
                                "status": "skipped", "message": "; ".join(p["errors"]) or "Nothing to remove"})
                continue
            results.append(self._apply_playlist(user_id, client, p))
        return {"results": results}

    def _apply_playlist(self, user_id: str, client: SpotifyClient, p: dict[str, Any]) -> dict[str, Any]:
        pid, name = p["playlist_id"], p["playlist_name"]
        base = {"playlist_id": pid, "playlist_name": name}
        try:
            meta = client.get_playlist_meta(pid)
        except SpotifyAPIError as exc:
            return {**base, "status": "failed", "message": f"Could not revalidate: {exc.message}"}
        if meta.get("snapshot_id") != p["snapshot_id"]:
            return {**base, "status": "failed",
                    "message": "Playlist changed on Spotify after the preview. No changes made; review again."}

        backup_id = self.backups.create(user_id, pid, p["rows"], p["snapshot_id"], "Before duplicate cleanup")
        ops = p["ops"]
        error = None
        writes = 0
        try:
            snapshot = client.remove_items(pid, ops["delete_uris"], snapshot_id=p["snapshot_id"])
            writes += 1
            for pos, run in ops["reinsert"]:
                snapshot = client.add_items(pid, run, position=pos) or snapshot
                writes += 1
        except SpotifyAPIError as exc:
            error = exc.message

        # Always re-read so the cache and history reflect what actually happened.
        verify_error = None
        after_uris: list[str] | None = None
        try:
            fresh = client.get_playlist_meta(pid)
            self.library.sync_items(user_id, client, pid, force=True, snapshot_id=fresh.get("snapshot_id"))
            after_uris = [r["uri"] for r in self.library.playlist_rows(user_id, pid)]
        except SpotifyAPIError as exc:
            verify_error = exc.message

        verified = after_uris == ops["expected"]
        if verified and not error:
            status = "success"
        elif writes == 0 and after_uris == p["uris"]:
            status = "failed"
        else:
            status = "partial"

        message_parts = []
        if error:
            message_parts.append(f"Spotify error: {error}")
        if verify_error:
            message_parts.append(f"Could not verify result: {verify_error}")
        elif not verified:
            message_parts.append("Playlist contents after the change don't match the expected result. "
                                 "Use the backup to restore if needed.")
        summary = (f"Removed {plural(len(p['removals']), 'track')}" if status == "success"
                   else f"Cleanup {status}: {' '.join(message_parts)}")

        self.backups.record_change(user_id, pid, name, backup_id, "cleanup", status, summary, {
            "removed": p["removals"],
            "reinserted": [{"position": pos, "uris": run} for pos, run in ops["reinsert"]],
            "before_count": p["before_count"],
            "expected_count": len(ops["expected"]),
            "after_count": len(after_uris) if after_uris is not None else None,
            "error": error,
            "verify_error": verify_error,
        })
        return {**base, "status": status, "message": summary, "backup_id": backup_id,
                "removed": len(p["removals"]) if status == "success" else None}
