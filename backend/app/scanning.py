"""Background scan jobs and cached duplicate analysis."""

from __future__ import annotations

import json
import logging
import threading
import time
import uuid
from dataclasses import asdict
from typing import Any, Callable

from .db import Database, dumps
from .library import Library
from .matching.engine import AnalysisResult, analyze, pair_key
from .matching.scoring import MatchSettings
from .spotify_client import SpotifyAPIError, SpotifyClient

log = logging.getLogger(__name__)


class AnalysisService:
    def __init__(self, db: Database, library: Library):
        self.db = db
        self.library = library
        self._cache: dict[str, tuple[str, AnalysisResult]] = {}
        self._lock = threading.Lock()

    # ----------------------------------------------------------- settings

    def get_settings(self, user_id: str) -> MatchSettings:
        row = self.db.query_one("SELECT json FROM settings WHERE user_id=?", (user_id,))
        return MatchSettings.from_dict(json.loads(row["json"]) if row else None)

    def save_settings(self, user_id: str, data: dict[str, Any]) -> MatchSettings:
        s = MatchSettings.from_dict(data)
        self.db.execute(
            "INSERT INTO settings (user_id, json) VALUES (?, ?) ON CONFLICT(user_id) DO UPDATE SET json=excluded.json",
            (user_id, dumps(asdict(s))),
        )
        self.invalidate(user_id)
        return s

    # -------------------------------------------------------------- state

    def set_group_state(self, user_id: str, signature: str, status: str | None) -> None:
        if status is None:
            self.db.execute("DELETE FROM group_state WHERE user_id=? AND signature=?", (user_id, signature))
        else:
            self.db.execute(
                """INSERT INTO group_state (user_id, signature, status, updated_at) VALUES (?,?,?,?)
                   ON CONFLICT(user_id, signature) DO UPDATE SET status=excluded.status, updated_at=excluded.updated_at""",
                (user_id, signature, status, time.time()),
            )
        self.invalidate(user_id)

    def ignore_pair(self, user_id: str, key_a: str, key_b: str) -> None:
        a, b = pair_key(key_a, key_b)
        self.db.execute(
            "INSERT OR IGNORE INTO ignored_pairs (user_id, key_a, key_b, created_at) VALUES (?,?,?,?)",
            (user_id, a, b, time.time()),
        )
        self.invalidate(user_id)

    def clear_ignored(self, user_id: str) -> None:
        self.db.execute("DELETE FROM ignored_pairs WHERE user_id=?", (user_id,))
        self.db.execute("DELETE FROM group_state WHERE user_id=?", (user_id,))
        self.invalidate(user_id)

    # ----------------------------------------------------------- analysis

    def scan_scope(self, user_id: str) -> tuple[list[str] | None, dict[str, Any] | None]:
        row = self.db.query_one(
            "SELECT * FROM scans WHERE user_id=? AND status='completed' ORDER BY finished_at DESC LIMIT 1", (user_id,)
        )
        if not row:
            return None, None
        return json.loads(row["playlist_ids"]), row

    def invalidate(self, user_id: str) -> None:
        with self._lock:
            self._cache.pop(user_id, None)

    def get(self, user_id: str) -> AnalysisResult | None:
        scope, _ = self.scan_scope(user_id)
        if scope is None:
            return None
        settings = self.get_settings(user_id)
        cache_key = dumps([scope, asdict(settings)])
        with self._lock:
            hit = self._cache.get(user_id)
            if hit and hit[0] == cache_key:
                return hit[1]
        entries = self.library.load_entries(user_id, scope)
        names = {p["id"]: p["name"] for p in self.library.list_playlists(user_id)}
        ignored = {(r["key_a"], r["key_b"]) for r in self.db.query(
            "SELECT key_a, key_b FROM ignored_pairs WHERE user_id=?", (user_id,))}
        states = {r["signature"]: r["status"] for r in self.db.query(
            "SELECT signature, status FROM group_state WHERE user_id=?", (user_id,))}
        result = analyze(entries, names, settings, ignored, states)
        with self._lock:
            self._cache[user_id] = (cache_key, result)
        return result


class ScanManager:
    def __init__(self, db: Database, library: Library, analysis: AnalysisService):
        self.db = db
        self.library = library
        self.analysis = analysis
        self.jobs: dict[str, dict[str, Any]] = {}
        self._lock = threading.Lock()

    def active_job(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            for job in self.jobs.values():
                if job["user_id"] == user_id and job["status"] == "running":
                    return dict(job)
        return None

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self.jobs.get(job_id)
            return dict(job) if job else None

    def start(
        self,
        user_id: str,
        client_factory: Callable[[], SpotifyClient],
        playlist_ids: list[str] | None,
        force: bool = False,
    ) -> dict[str, Any]:
        existing = self.active_job(user_id)
        if existing:
            return existing
        job = {
            "id": uuid.uuid4().hex,
            "user_id": user_id,
            "status": "running",
            "phase": "Loading playlists",
            "current_playlist": None,
            "playlists_done": 0,
            "playlists_total": 0,
            "tracks_loaded": 0,
            "current_progress": None,
            "fetched": 0,
            "cached": 0,
            "skipped": [],
            "errors": [],
            "started_at": time.time(),
            "finished_at": None,
            "stats": None,
        }
        with self._lock:
            self.jobs[job["id"]] = job
        threading.Thread(
            target=self._run, args=(job, client_factory, playlist_ids, force), daemon=True
        ).start()
        return dict(job)

    def _update(self, job: dict[str, Any], **fields: Any) -> None:
        with self._lock:
            job.update(fields)

    def _run(self, job, client_factory, playlist_ids, force) -> None:
        user_id = job["user_id"]
        client = client_factory()
        try:
            playlists = self.library.refresh_playlists(user_id, client)
            targets = [p for p in playlists if playlist_ids is None or p["id"] in playlist_ids]
            self._update(job, playlists_total=len(targets), phase="Downloading playlist contents")
            scanned: list[str] = []
            for p in targets:
                if p["access_status"] == "not_owned":
                    with self._lock:
                        job["skipped"].append({"id": p["id"], "name": p["name"],
                                               "reason": "Not owned or collaborative; Spotify does not return its items"})
                        job["playlists_done"] += 1
                    continue
                self._update(job, current_playlist=p["name"], current_progress=None)

                def progress(n: int, total: int | None, _p=p) -> None:
                    self._update(job, current_progress={"loaded": n, "total": total})

                try:
                    res = self.library.sync_items(user_id, client, p["id"], force=force, on_progress=progress)
                except SpotifyAPIError as exc:
                    with self._lock:
                        job["errors"].append({"id": p["id"], "name": p["name"], "error": exc.message})
                        job["playlists_done"] += 1
                    if exc.status == 429:
                        break
                    continue
                with self._lock:
                    job["playlists_done"] += 1
                    if res["status"] in ("fetched", "cached"):
                        scanned.append(p["id"])
                        job["tracks_loaded"] += res["count"]
                        job["fetched" if res["fetched"] else "cached"] += 1
                    else:
                        job["skipped"].append({"id": p["id"], "name": p["name"],
                                               "reason": res.get("error") or "Items not accessible"})
            self._update(job, phase="Analyzing duplicates", current_playlist=None, current_progress=None)
            now = time.time()
            self.db.execute(
                "INSERT INTO scans (id, user_id, started_at, finished_at, status, playlist_ids, stats) "
                "VALUES (?,?,?,?,?,?,?)",
                (job["id"], user_id, job["started_at"], now, "completed", dumps(scanned), None),
            )
            self.analysis.invalidate(user_id)
            result = self.analysis.get(user_id)
            stats = {**(result.stats if result else {}), "api_requests": client.request_count}
            self.db.execute("UPDATE scans SET stats=? WHERE id=?", (dumps(stats), job["id"]))
            self._update(job, status="completed", phase="Done", finished_at=time.time(), stats=stats)
        except Exception as exc:  # noqa: BLE001 - surface any failure to the UI
            log.exception("Scan failed")
            message = exc.message if isinstance(exc, SpotifyAPIError) else str(exc)
            self._update(job, status="failed", phase="Failed", finished_at=time.time(),
                         errors=job["errors"] + [{"id": None, "name": None, "error": message}])
        finally:
            client.close()
