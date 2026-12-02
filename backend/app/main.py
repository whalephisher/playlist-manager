from __future__ import annotations

import logging
import time
import threading
from typing import Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .auth import SESSION_COOKIE, AuthError, AuthService, ReauthRequired, Session
from .backups import LOCAL_LIMITATION, BackupService
from .cleanup import CleanupError, CleanupService
from .config import PROJECT_ROOT, SPOTIFY_SCOPES, Settings, settings as default_settings
from .db import Database
from .fake_spotify import FakeSpotify
from .library import Library
from .mock_data import DEMO_USER, build_library
from .scanning import AnalysisService, ScanManager
from .spotify_client import RateLimitedError, SpotifyAPIError, SpotifyClient

log = logging.getLogger("playlist_manager")

API_LIMITATIONS = [
    "Spotify only returns playlist contents for playlists you own or collaborate on. Followed playlists are "
    "listed but cannot be scanned or modified.",
    "Removing a track removes every copy of it from a playlist (the API takes no positions). To remove a single "
    "copy, the app removes all copies and re-adds the ones you keep at their original positions; those copies "
    "get a new 'date added'.",
    LOCAL_LIMITATION + " Local files are shown but can't be removed by this app.",
    "Restored tracks show the restore date as 'date added'; the original dates can't be written back.",
    "Development-mode apps require the app owner to have Spotify Premium and allow at most 5 authorized users.",
    "Refresh tokens expire six months after you authorize the app; you'll need to log in again after that.",
    "Tracks unavailable in your market are still listed and matched, but may be greyed out in Spotify.",
]


class ReorderRequest(BaseModel):
    source: int = Field(ge=0, strict=True)
    destination: int = Field(ge=0, strict=True)
    snapshot_id: str = Field(min_length=1)


class SaveOrderRequest(BaseModel):
    order: list[int] = Field(min_length=1)
    snapshot_id: str = Field(min_length=1)


class DeleteItemsRequest(BaseModel):
    positions: list[int] = Field(min_length=1)
    snapshot_id: str = Field(min_length=1)
    confirm: bool = False


class ScanRequest(BaseModel):
    playlist_ids: list[str] | None = None
    force: bool = False


class GroupStateRequest(BaseModel):
    signature: str
    status: str | None = None


class IgnorePairRequest(BaseModel):
    key_a: str
    key_b: str


class Removal(BaseModel):
    playlist_id: str
    position: int
    uri: str
    added_at: str | None = None


class PreviewRequest(BaseModel):
    removals: list[Removal]


class ApplyRequest(BaseModel):
    plan_id: str
    confirm: bool = False


class RestoreRequest(BaseModel):
    mode: str
    confirm: bool = False


class AppServices:
    def __init__(self, cfg: Settings, db: Database, spotify_transport: httpx.BaseTransport | None = None,
                 auth_transport: httpx.BaseTransport | None = None):
        self.reorder_lock = threading.Lock()
        self.settings = cfg
        self.db = db
        self.auth = AuthService(db, cfg, transport=auth_transport)
        self.library = Library(db)
        self.analysis = AnalysisService(db, self.library)
        self.scans = ScanManager(db, self.library, self.analysis)
        self.backups = BackupService(db, self.library)
        self.cleanup = CleanupService(self.library, self.backups)
        self.fake = FakeSpotify(build_library())
        self.spotify_transport = spotify_transport

    def client_for(self, session: Session) -> SpotifyClient:
        if session.mode == "demo":
            return SpotifyClient(lambda _force: "demo-token", transport=self.fake.transport())
        uid = session.user_id
        return SpotifyClient(lambda force: self.auth.get_access_token(uid, force), transport=self.spotify_transport)

    def reset_demo(self) -> None:
        self.fake.reset()
        uid = DEMO_USER["id"]
        for table in ("playlists", "playlist_items", "scans", "group_state", "ignored_pairs", "backups", "changes",
                      "settings"):
            self.db.execute(f"DELETE FROM {table} WHERE user_id=?", (uid,))
        self.analysis.invalidate(uid)


def create_app(cfg: Settings | None = None, db: Database | None = None,
               spotify_transport: httpx.BaseTransport | None = None,
               auth_transport: httpx.BaseTransport | None = None) -> FastAPI:
    cfg = cfg or default_settings
    db = db or Database(cfg.database_path)
    services = AppServices(cfg, db, spotify_transport, auth_transport)
    app = FastAPI(title="Playlist Manager", docs_url="/api/docs", openapi_url="/api/openapi.json")
    app.state.services = services

    # ----------------------------------------------------------- errors

    @app.exception_handler(ReauthRequired)
    async def _reauth(_: Request, exc: ReauthRequired):
        resp = JSONResponse({"detail": str(exc), "reauth": True}, status_code=401)
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    @app.exception_handler(RateLimitedError)
    async def _ratelimited(_: Request, exc: RateLimitedError):
        return JSONResponse({"detail": exc.message, "retry_after": exc.retry_after}, status_code=429)

    @app.exception_handler(SpotifyAPIError)
    async def _spotify(_: Request, exc: SpotifyAPIError):
        status = exc.status if exc.status in (400, 403, 404) else 502
        return JSONResponse({"detail": f"Spotify: {exc.message}", "spotify_status": exc.status}, status_code=status)

    @app.exception_handler(CleanupError)
    async def _cleanup(_: Request, exc: CleanupError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    # ------------------------------------------------------ dependencies

    def get_session(request: Request) -> Session:
        session = services.auth.get_session(request.cookies.get(SESSION_COOKIE))
        if not session:
            raise HTTPException(status_code=401, detail="Not logged in")
        return session

    def set_cookie(resp: Response, sid: str) -> None:
        resp.set_cookie(SESSION_COOKIE, sid, httponly=True, samesite="lax", secure=False, path="/",
                        max_age=60 * 60 * 24 * 180)

    # -------------------------------------------------------------- auth

    @app.get("/api/auth/status")
    def auth_status(request: Request) -> dict[str, Any]:
        session = services.auth.get_session(request.cookies.get(SESSION_COOKIE))
        user = None
        token = None
        if session:
            user = services.db.query_one("SELECT id, display_name, image_url FROM users WHERE id=?",
                                         (session.user_id,))
            if session.mode == "spotify":
                token = services.auth.token_info(session.user_id)
        return {
            "spotify_configured": cfg.spotify_configured,
            "redirect_uri": cfg.redirect_uri,
            "scopes": SPOTIFY_SCOPES,
            "authenticated": bool(session),
            "mode": session.mode if session else None,
            "user": user,
            "token": token,
        }

    @app.get("/api/auth/login")
    def login():
        try:
            return RedirectResponse(services.auth.build_authorize_url(), status_code=302)
        except AuthError as exc:
            return RedirectResponse(f"{cfg.frontend_url}/?auth_error={_q(str(exc))}", status_code=302)

    @app.get("/api/auth/callback")
    def callback(code: str | None = None, state: str | None = None, error: str | None = None):
        if error or not code or not state:
            return RedirectResponse(f"{cfg.frontend_url}/?auth_error={_q(error or 'Login was cancelled')}")
        try:
            token = services.auth.complete_login(code, state)
            client = SpotifyClient(lambda _f: token["access_token"], transport=services.spotify_transport)
            me = client.get_me()
            client.close()
        except (AuthError, SpotifyAPIError) as exc:
            msg = exc.message if isinstance(exc, SpotifyAPIError) else str(exc)
            if isinstance(exc, SpotifyAPIError) and exc.status == 403:
                msg = ("Spotify refused access (403). In development mode your Spotify account must be added "
                       "under 'User Management' in the developer dashboard, and the app owner needs Premium.")
            return RedirectResponse(f"{cfg.frontend_url}/?auth_error={_q(msg)}")
        uid = me["id"]
        images = me.get("images") or []
        services.db.execute(
            """INSERT INTO users (id, display_name, image_url, is_demo) VALUES (?,?,?,0)
               ON CONFLICT(id) DO UPDATE SET display_name=excluded.display_name, image_url=excluded.image_url""",
            (uid, me.get("display_name") or uid, images[0]["url"] if images else None),
        )
        services.auth.store_tokens(uid, token)
        sid = services.auth.create_session(uid, "spotify")
        resp = RedirectResponse(f"{cfg.frontend_url}/", status_code=302)
        set_cookie(resp, sid)
        return resp

    @app.post("/api/auth/demo")
    def start_demo():
        uid = DEMO_USER["id"]
        services.db.execute(
            "INSERT OR IGNORE INTO users (id, display_name, image_url, is_demo) VALUES (?,?,NULL,1)",
            (uid, DEMO_USER["display_name"]),
        )
        sid = services.auth.create_session(uid, "demo")
        resp = JSONResponse({"ok": True})
        set_cookie(resp, sid)
        return resp

    @app.post("/api/auth/logout")
    def logout(request: Request):
        sid = request.cookies.get(SESSION_COOKIE)
        if sid:
            services.auth.logout(sid)
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(SESSION_COOKIE, path="/")
        return resp

    # -------------------------------------------------------- dashboard

    @app.get("/api/dashboard")
    def dashboard(session: Session = Depends(get_session)) -> dict[str, Any]:
        uid = session.user_id
        playlists = services.library.list_playlists(uid)
        result = services.analysis.get(uid)
        scope, scan = services.analysis.scan_scope(uid)
        return {
            "playlists_total": len(playlists),
            "playlists_readable": sum(1 for p in playlists if p["access_status"] != "not_owned"),
            "playlists_scanned": len(scope or []),
            "last_scan_at": scan["finished_at"] if scan else None,
            "stats": result.stats if result else None,
            "limitations": API_LIMITATIONS,
        }

    # -------------------------------------------------------- playlists

    @app.get("/api/playlists")
    def playlists(refresh: bool = False, session: Session = Depends(get_session)) -> dict[str, Any]:
        uid = session.user_id
        items = services.library.list_playlists(uid)
        if refresh or not items:
            client = services.client_for(session)
            try:
                items = services.library.refresh_playlists(uid, client)
            finally:
                client.close()
        result = services.analysis.get(uid)
        scope, _ = services.analysis.scan_scope(uid)
        counts = result.playlist_counts if result else {}
        for p in items:
            p["scanned"] = bool(scope and p["id"] in scope)
            p["duplicate_count"] = counts.get(p["id"], 0) if p["scanned"] else None
        return {"playlists": items}

    def read_playlist(
        session: Session,
        playlist_id: str,
        client: SpotifyClient,
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        """Load playlist items. Uses SQLite when snapshot matches unless force=True.

        Always checks playlist meta (one Spotify request) for access + freshness.
        Full item download only when cache is missing/stale or refresh is requested.
        """
        uid = session.user_id
        cached = services.library.get_playlist(uid, playlist_id)
        if not cached:
            raise HTTPException(404, "Playlist not found; refresh the playlist list")
        meta = client.get_playlist_meta(playlist_id)
        if (meta.get("owner") or {}).get("id") != uid and not meta.get("collaborative"):
            raise HTTPException(403, "You must own or collaborate on this playlist")
        snapshot = meta["snapshot_id"]
        if not force and cached.get("items_snapshot_id") == snapshot:
            return {
                "items": services.library.playlist_rows(uid, playlist_id),
                "snapshot_id": snapshot,
                "from_cache": True,
            }
        rows = client.get_playlist_items(playlist_id)
        if client.get_playlist_meta(playlist_id)["snapshot_id"] != snapshot:
            raise HTTPException(409, "Playlist changed while loading. Refresh and try again.")
        services.library.store_items(uid, playlist_id, rows, snapshot)
        services.analysis.invalidate(uid)
        return {
            "items": services.library.playlist_rows(uid, playlist_id),
            "snapshot_id": snapshot,
            "from_cache": False,
        }

    @app.get("/api/playlists/{playlist_id}/items")
    def playlist_items(
        playlist_id: str,
        refresh: bool = False,
        session: Session = Depends(get_session),
    ) -> dict[str, Any]:
        client = services.client_for(session)
        try:
            return read_playlist(session, playlist_id, client, force=refresh)
        finally:
            client.close()

    @app.post("/api/playlists/{playlist_id}/reorder")
    def reorder_playlist(playlist_id: str, body: ReorderRequest,
                         session: Session = Depends(get_session)) -> dict[str, Any]:
        with services.reorder_lock:
            if services.scans.active_job(session.user_id):
                raise HTTPException(409, "Wait for the scan to finish before moving tracks")
            client = services.client_for(session)
            try:
                current = read_playlist(session, playlist_id, client)
                if current["snapshot_id"] != body.snapshot_id:
                    raise HTTPException(409, "Playlist changed. Refresh the tracks before moving them.")
                if max(body.source, body.destination) >= len(current["items"]):
                    raise HTTPException(400, "Track position is out of range")
                if body.source != body.destination:
                    client.reorder_item(playlist_id, body.source, body.destination, body.snapshot_id)
                return read_playlist(session, playlist_id, client, force=True)
            finally:
                services.analysis.invalidate(session.user_id)
                client.close()

    @app.put("/api/playlists/{playlist_id}/order")
    def save_playlist_order(playlist_id: str, body: SaveOrderRequest,
                            session: Session = Depends(get_session)) -> dict[str, Any]:
        """Replace playlist order with a permutation of the current items."""
        with services.reorder_lock:
            if services.scans.active_job(session.user_id):
                raise HTTPException(409, "Wait for the scan to finish before rearranging tracks")
            client = services.client_for(session)
            try:
                current = read_playlist(session, playlist_id, client)
                if current["snapshot_id"] != body.snapshot_id:
                    raise HTTPException(409, "Playlist changed. Refresh the tracks before saving order.")
                items = current["items"]
                n = len(items)
                if sorted(body.order) != list(range(n)):
                    raise HTTPException(400, "Order must be a permutation of every track position")
                if body.order != list(range(n)):
                    can_replace = all(
                        not row.get("is_local")
                        and row.get("uri")
                        and str(row["uri"]).startswith(("spotify:track:", "spotify:episode:"))
                        for row in items
                    )
                    if can_replace:
                        client.replace_items(playlist_id, [items[i]["uri"] for i in body.order])
                    else:
                        # Position moves keep local files workable; slower than replace.
                        working = list(range(n))
                        snapshot = body.snapshot_id
                        for i, want in enumerate(body.order):
                            if working[i] == want:
                                continue
                            j = working.index(want)
                            snapshot = client.reorder_item(playlist_id, j, i, snapshot)
                            working.insert(i, working.pop(j))
                return read_playlist(session, playlist_id, client, force=True)
            finally:
                services.analysis.invalidate(session.user_id)
                client.close()

    @app.post("/api/playlists/{playlist_id}/items/delete")
    def delete_playlist_items(playlist_id: str, body: DeleteItemsRequest,
                              session: Session = Depends(get_session)) -> dict[str, Any]:
        """Delete selected positions via the cleanup planner (handles repeated URIs)."""
        if services.scans.active_job(session.user_id):
            raise HTTPException(409, "Wait for the scan to finish before deleting tracks")
        client = services.client_for(session)
        try:
            current = read_playlist(session, playlist_id, client)
            if current["snapshot_id"] != body.snapshot_id:
                raise HTTPException(409, "Playlist changed. Refresh the tracks before deleting.")
            items = current["items"]
            positions = sorted(set(body.positions))
            if any(p < 0 or p >= len(items) for p in positions):
                raise HTTPException(400, "Track position is out of range")
            removals = [
                Removal(
                    playlist_id=playlist_id,
                    position=p,
                    uri=items[p]["uri"] or "",
                    added_at=items[p].get("added_at"),
                )
                for p in positions
            ]
            preview = services.cleanup.preview(session.user_id, client, [r.model_dump() for r in removals])
            public = {
                "plan_id": preview["plan_id"],
                "playlists": preview["playlists"],
                "total_removals": preview["total_removals"],
                "has_errors": preview["has_errors"],
            }
            if not body.confirm:
                return public
            if preview["has_errors"]:
                raise HTTPException(400, "Can't delete the selected tracks; fix the reported errors and try again.")
            result = services.cleanup.apply(session.user_id, client, preview["plan_id"])
            services.analysis.invalidate(session.user_id)
            refreshed = read_playlist(session, playlist_id, client, force=True)
            return {**refreshed, "cleanup": result, "preview": public}
        except CleanupError as exc:
            raise HTTPException(400, str(exc))
        finally:
            client.close()

    # ------------------------------------------------------------- scans

    @app.post("/api/scan")
    def start_scan(body: ScanRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
        job = services.scans.start(session.user_id, lambda: services.client_for(session), body.playlist_ids,
                                   body.force)
        return _job_public(job)

    @app.get("/api/scan/active")
    def active_scan(session: Session = Depends(get_session)) -> dict[str, Any]:
        job = services.scans.active_job(session.user_id)
        return {"job": _job_public(job) if job else None}

    @app.get("/api/scan/{job_id}")
    def scan_status(job_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
        job = services.scans.get(job_id)
        if not job or job["user_id"] != session.user_id:
            raise HTTPException(404, "Scan not found")
        return _job_public(job)

    # ---------------------------------------------------------- analysis

    @app.get("/api/analysis")
    def analysis(session: Session = Depends(get_session)) -> dict[str, Any]:
        uid = session.user_id
        result = services.analysis.get(uid)
        scope, scan = services.analysis.scan_scope(uid)
        settings = services.analysis.get_settings(uid)
        return {
            "available": result is not None,
            "groups": result.groups if result else [],
            "stats": result.stats if result else None,
            "scanned_playlists": scope or [],
            "last_scan_at": scan["finished_at"] if scan else None,
            "settings": settings.__dict__,
        }

    @app.get("/api/settings")
    def get_settings(session: Session = Depends(get_session)) -> dict[str, Any]:
        return services.analysis.get_settings(session.user_id).__dict__

    @app.put("/api/settings")
    def put_settings(body: dict[str, Any], session: Session = Depends(get_session)) -> dict[str, Any]:
        try:
            return services.analysis.save_settings(session.user_id, body).__dict__
        except (ValueError, TypeError) as exc:
            raise HTTPException(422, str(exc))

    @app.post("/api/groups/state")
    def group_state(body: GroupStateRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
        if body.status not in (None, "reviewed", "ignored"):
            raise HTTPException(400, "status must be reviewed, ignored or null")
        services.analysis.set_group_state(session.user_id, body.signature, body.status)
        return {"ok": True}

    @app.post("/api/ignore-pair")
    def ignore_pair(body: IgnorePairRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
        services.analysis.ignore_pair(session.user_id, body.key_a, body.key_b)
        return {"ok": True}

    @app.post("/api/ignore/reset")
    def reset_ignored(session: Session = Depends(get_session)) -> dict[str, Any]:
        services.analysis.clear_ignored(session.user_id)
        return {"ok": True}

    # ----------------------------------------------------------- cleanup

    @app.post("/api/cleanup/preview")
    def cleanup_preview(body: PreviewRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
        client = services.client_for(session)
        try:
            return services.cleanup.preview(session.user_id, client, [r.model_dump() for r in body.removals])
        finally:
            client.close()

    @app.post("/api/cleanup/apply")
    def cleanup_apply(body: ApplyRequest, session: Session = Depends(get_session)) -> dict[str, Any]:
        if not body.confirm:
            raise HTTPException(400, "Confirmation required")
        client = services.client_for(session)
        try:
            result = services.cleanup.apply(session.user_id, client, body.plan_id)
        finally:
            client.close()
            services.analysis.invalidate(session.user_id)
        return result

    # ---------------------------------------------------- history/backups

    @app.get("/api/history")
    def history(session: Session = Depends(get_session)) -> dict[str, Any]:
        return {"changes": services.backups.history(session.user_id)}

    @app.get("/api/history/export.csv")
    def history_csv(session: Session = Depends(get_session)):
        return Response(services.backups.history_csv(session.user_id), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="removal-history.csv"'})

    @app.get("/api/backups")
    def backups(session: Session = Depends(get_session)) -> dict[str, Any]:
        return {"backups": services.backups.list(session.user_id), "limitations": [LOCAL_LIMITATION]}

    @app.get("/api/backups/{backup_id}")
    def backup(backup_id: str, session: Session = Depends(get_session)) -> dict[str, Any]:
        b = services.backups.get(session.user_id, backup_id)
        if not b:
            raise HTTPException(404, "Backup not found")
        return b

    @app.get("/api/backups/{backup_id}/export")
    def backup_export(backup_id: str, format: str = "json", session: Session = Depends(get_session)):
        if format not in ("json", "csv"):
            raise HTTPException(400, "format must be json or csv")
        try:
            content, media, filename = services.backups.export(session.user_id, backup_id, format)
        except KeyError:
            raise HTTPException(404, "Backup not found")
        return Response(content, media_type=media,
                        headers={"Content-Disposition": f'attachment; filename="{filename}"'})

    @app.post("/api/backups/{backup_id}/restore/preview")
    def restore_preview(backup_id: str, body: RestoreRequest, session: Session = Depends(get_session)):
        client = services.client_for(session)
        try:
            return services.backups.restore_preview(session.user_id, backup_id, body.mode, client)
        except KeyError:
            raise HTTPException(404, "Backup not found")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        finally:
            client.close()

    @app.post("/api/backups/{backup_id}/restore")
    def restore(backup_id: str, body: RestoreRequest, session: Session = Depends(get_session)):
        if not body.confirm:
            raise HTTPException(400, "Confirmation required")
        client = services.client_for(session)
        try:
            return services.backups.restore(session.user_id, backup_id, body.mode, client)
        except KeyError:
            raise HTTPException(404, "Backup not found")
        except ValueError as exc:
            raise HTTPException(400, str(exc))
        finally:
            client.close()
            services.analysis.invalidate(session.user_id)

    # -------------------------------------------------------------- demo

    @app.post("/api/demo/reset")
    def demo_reset(session: Session = Depends(get_session)) -> dict[str, Any]:
        if session.mode != "demo":
            raise HTTPException(400, "Only available in demo mode")
        services.reset_demo()
        return {"ok": True}

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": True, "time": time.time()}

    # ------------------------------------------------- built frontend

    dist = PROJECT_ROOT / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            target = (dist / path).resolve()
            if path and target.is_file() and dist.resolve() in target.parents:
                return FileResponse(target)
            return FileResponse(dist / "index.html")

    return app


def _q(text: str) -> str:
    from urllib.parse import quote

    return quote(text[:300])


def _job_public(job: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in job.items() if k != "user_id"}
