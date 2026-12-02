import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.fake_spotify import FakeSpotify
from app.main import create_app
from app.mock_data import build_library


def make_settings(client_id=""):
    return Settings(spotify_client_id=client_id, redirect_uri="http://127.0.0.1:8000/api/auth/callback",
                    frontend_url="http://127.0.0.1:5173", database_path=Path(":memory:"))


def wait_for_scan(client, job_id):
    for _ in range(200):
        job = client.get(f"/api/scan/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("scan did not finish")


@pytest.fixture
def demo():
    app = create_app(make_settings(), Database(":memory:"))
    c = TestClient(app, base_url="http://127.0.0.1:8000")
    assert c.get("/api/dashboard").status_code == 401
    assert c.post("/api/auth/demo").status_code == 200
    return c


def test_demo_end_to_end(demo):
    status = demo.get("/api/auth/status").json()
    assert status["authenticated"] and status["mode"] == "demo"

    playlists = demo.get("/api/playlists").json()["playlists"]
    assert len(playlists) == 7
    followed = next(p for p in playlists if p["id"] == "demoFollowedEditor")
    assert followed["access_status"] == "not_owned" and not followed["can_modify"]

    job = wait_for_scan(demo, demo.post("/api/scan", json={}).json()["id"])
    assert job["status"] == "completed", job
    assert any(s["id"] == "demoFollowedEditor" for s in job["skipped"])
    assert job["stats"]["tracks_scanned"] > 1000

    dash = demo.get("/api/dashboard").json()
    assert dash["stats"]["exact_duplicates"] >= 3 and dash["last_scan_at"]

    # Second scan uses the snapshot cache: no playlist items are re-downloaded.
    job2 = wait_for_scan(demo, demo.post("/api/scan", json={}).json()["id"])
    assert job2["fetched"] == 0 and job2["cached"] >= 5

    analysis = demo.get("/api/analysis").json()
    modes = {g["mode"] for g in analysis["groups"]}
    assert modes == {"within", "cross", "alternate", "similar"}

    group = next(g for g in analysis["groups"] if g["mode"] == "within" and g["playlist_id"] == "demoLateNightDrive"
                 and g["classification"] == "exact_duplicate")
    to_remove = [m for m in group["members"] if m["recommendation"] == "remove"]
    assert to_remove
    preview = demo.post("/api/cleanup/preview", json={"removals": [
        {"playlist_id": m["playlist_id"], "position": m["position"], "uri": m["track"]["uri"],
         "added_at": m["added_at"]} for m in to_remove]}).json()
    assert preview["total_removals"] == len(to_remove)
    assert demo.post("/api/cleanup/apply", json={"plan_id": preview["plan_id"]}).status_code == 400
    applied = demo.post("/api/cleanup/apply", json={"plan_id": preview["plan_id"], "confirm": True}).json()
    assert applied["results"][0]["status"] == "success", applied

    history = demo.get("/api/history").json()["changes"]
    assert history and history[0]["kind"] == "cleanup"
    assert "removed" in demo.get("/api/history/export.csv").text

    backups = demo.get("/api/backups").json()["backups"]
    bid = backups[0]["id"]
    assert demo.get(f"/api/backups/{bid}/export?format=csv").headers["content-type"].startswith("text/csv")
    assert demo.get(f"/api/backups/{bid}/export?format=json").json()["items"]

    rp = demo.post(f"/api/backups/{bid}/restore/preview", json={"mode": "removed"}).json()
    assert len(rp["tracks"]) == len(to_remove)
    restored = demo.post(f"/api/backups/{bid}/restore", json={"mode": "removed", "confirm": True}).json()
    assert restored["status"] == "success"


def test_settings_change_reanalyzes(demo):
    wait_for_scan(demo, demo.post("/api/scan", json={"playlist_ids": ["demoThrowbacks0001"]}).json()["id"])
    before = demo.get("/api/analysis").json()
    assert before["scanned_playlists"] == ["demoThrowbacks0001"]
    demo.put("/api/settings", json={"remaster_is_duplicate": False})
    after = demo.get("/api/analysis").json()
    assert after["settings"]["remaster_is_duplicate"] is False
    n_alt = lambda a: sum(1 for g in a["groups"] if g["mode"] == "alternate")  # noqa: E731
    assert n_alt(after) > n_alt(before)


def test_group_state_and_ignore(demo):
    wait_for_scan(demo, demo.post("/api/scan", json={}).json()["id"])
    g = demo.get("/api/analysis").json()["groups"][0]
    demo.post("/api/groups/state", json={"signature": g["signature"], "status": "reviewed"})
    g2 = next(x for x in demo.get("/api/analysis").json()["groups"] if x["signature"] == g["signature"])
    assert g2["state"] == "reviewed"

    pair_group = next(x for x in demo.get("/api/analysis").json()["groups"]
                      if x["mode"] == "similar" and len({m["track"]["key"] for m in x["members"]}) == 2)
    keys = sorted({m["track"]["key"] for m in pair_group["members"]})
    demo.post("/api/ignore-pair", json={"key_a": keys[0], "key_b": keys[1]})
    sigs = {x["signature"] for x in demo.get("/api/analysis").json()["groups"]}
    assert pair_group["signature"] not in sigs


def test_logout_clears_session(demo):
    assert demo.post("/api/auth/logout").status_code == 200
    assert demo.get("/api/dashboard").status_code == 401


def test_oauth_pkce_login_refresh_and_logout():
    token_requests = []

    def accounts(request: httpx.Request):
        form = parse_qs(request.content.decode())
        token_requests.append(form)
        if form["grant_type"] == ["authorization_code"]:
            assert form["code_verifier"][0] and form["client_id"] == ["cid"]
            return httpx.Response(200, json={"access_token": "A1", "refresh_token": "R1", "expires_in": 3600,
                                             "scope": "playlist-read-private"})
        if form["grant_type"] == ["refresh_token"]:
            assert form["refresh_token"] == ["R1"]
            return httpx.Response(200, json={"access_token": "A2", "refresh_token": "R2", "expires_in": 3600})
        return httpx.Response(400, json={"error": "unsupported"})

    fake = FakeSpotify(build_library(include_big=False))
    seen_tokens = []

    def api(request):
        seen_tokens.append(request.headers["authorization"])
        return fake.handle(request)

    db = Database(":memory:")
    app = create_app(make_settings("cid"), db, spotify_transport=httpx.MockTransport(api),
                     auth_transport=httpx.MockTransport(accounts))
    c = TestClient(app, base_url="http://127.0.0.1:8000", follow_redirects=False)

    login = c.get("/api/auth/login")
    assert login.status_code == 302
    q = parse_qs(urlparse(login.headers["location"]).query)
    assert q["code_challenge_method"] == ["S256"] and q["redirect_uri"] == [
        "http://127.0.0.1:8000/api/auth/callback"]
    assert "playlist-modify-private" in q["scope"][0]

    bad = c.get("/api/auth/callback", params={"code": "x", "state": "wrong"})
    assert "auth_error" in bad.headers["location"]

    cb = c.get("/api/auth/callback", params={"code": "the-code", "state": q["state"][0]})
    assert cb.status_code == 302 and cb.headers["location"] == "http://127.0.0.1:5173/"
    assert "pm_session" in cb.cookies or c.cookies.get("pm_session")

    status = c.get("/api/auth/status").json()
    assert status["authenticated"] and status["mode"] == "spotify" and status["user"]["id"] == "demo-user"

    # Expire the access token: next API call must refresh first.
    db.execute("UPDATE tokens SET expires_at=0")
    assert c.get("/api/playlists", params={"refresh": True}).status_code == 200
    assert token_requests[-1]["grant_type"] == ["refresh_token"]
    assert seen_tokens[-1] == "Bearer A2"
    assert db.query_one("SELECT refresh_token FROM tokens")["refresh_token"] == "R2"

    c.post("/api/auth/logout")
    assert db.query("SELECT * FROM tokens") == []
    assert c.get("/api/dashboard").status_code == 401


def test_revoked_refresh_token_requires_reauth():
    def accounts(request):
        form = parse_qs(request.content.decode())
        if form["grant_type"] == ["authorization_code"]:
            return httpx.Response(200, json={"access_token": "A1", "refresh_token": "R1", "expires_in": 3600})
        return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Refresh token revoked"})

    fake = FakeSpotify(build_library(include_big=False))
    db = Database(":memory:")
    app = create_app(make_settings("cid"), db, spotify_transport=fake.transport(),
                     auth_transport=httpx.MockTransport(accounts))
    c = TestClient(app, base_url="http://127.0.0.1:8000", follow_redirects=False)
    state = parse_qs(urlparse(c.get("/api/auth/login").headers["location"]).query)["state"][0]
    c.get("/api/auth/callback", params={"code": "c", "state": state})
    db.execute("UPDATE tokens SET expires_at=0")
    r = c.get("/api/playlists", params={"refresh": True})
    assert r.status_code == 401 and r.json()["reauth"] is True


def test_login_without_client_id_redirects_with_error():
    app = create_app(make_settings(""), Database(":memory:"))
    c = TestClient(app, base_url="http://127.0.0.1:8000", follow_redirects=False)
    r = c.get("/api/auth/login")
    assert "auth_error" in r.headers["location"]


def test_browse_unscanned_playlist_and_reorder_preserves_occurrences(demo):
    demo.get("/api/playlists")
    path = "/api/playlists/demoLateNightDrive"
    response = demo.get(path + "/items")
    assert response.status_code == 200
    before = response.json()
    assert before["items"]
    assert before.get("from_cache") is False
    cached = demo.get(path + "/items").json()
    assert cached.get("from_cache") is True
    assert cached["snapshot_id"] == before["snapshot_id"]
    assert len(cached["items"]) == len(before["items"])
    last = len(before["items"]) - 1
    response = demo.post(path + "/reorder", json={"source": 0, "destination": last,
                                               "snapshot_id": before["snapshot_id"]})
    assert response.status_code == 200, response.text
    after = response.json()
    expected = before["items"][1:] + before["items"][:1]
    assert [(r["track"], r["added_at"]) for r in after["items"]] == [(r["track"], r["added_at"]) for r in expected]
    assert [r["position"] for r in after["items"]] == list(range(last + 1))
    stale = demo.post(path + "/reorder", json={"source": 0, "destination": 1,
                                             "snapshot_id": before["snapshot_id"]})
    assert stale.status_code == 409
    restored = demo.post(path + "/reorder", json={"source": last, "destination": 0,
                                                "snapshot_id": after["snapshot_id"]})
    assert restored.status_code == 200
    assert restored.json()["items"] == before["items"]


def test_browse_save_order_and_delete(demo):
    demo.get("/api/playlists")
    path = "/api/playlists/demoLateNightDrive"
    before = demo.get(path + "/items").json()
    n = len(before["items"])
    assert n >= 3
    reversed_order = list(range(n - 1, -1, -1))
    saved = demo.put(path + "/order", json={"order": reversed_order, "snapshot_id": before["snapshot_id"]})
    assert saved.status_code == 200, saved.text
    after = saved.json()
    assert [r["track"]["uri"] for r in after["items"]] == [before["items"][i]["track"]["uri"] for i in reversed_order]
    bad = demo.put(path + "/order", json={"order": [0, 0, 1], "snapshot_id": after["snapshot_id"]})
    assert bad.status_code == 400
    preview = demo.post(path + "/items/delete", json={
        "positions": [0], "snapshot_id": after["snapshot_id"], "confirm": False,
    }).json()
    assert preview["total_removals"] == 1 and not preview["has_errors"]
    deleted = demo.post(path + "/items/delete", json={
        "positions": [0], "snapshot_id": after["snapshot_id"], "confirm": True,
    })
    assert deleted.status_code == 200, deleted.text
    assert len(deleted.json()["items"]) == n - 1


def test_browse_and_reorder_access_and_bounds(demo):
    demo.get("/api/playlists")
    assert demo.get("/api/playlists/unknown/items").status_code == 404
    assert demo.get("/api/playlists/demoFollowedEditor/items").status_code == 403
    body = {"source": 0, "destination": 1, "snapshot_id": "snapshot"}
    assert demo.post("/api/playlists/demoFollowedEditor/reorder", json=body).status_code == 403
    path = "/api/playlists/demoLateNightDrive"
    current = demo.get(path + "/items").json()
    body["snapshot_id"] = current["snapshot_id"]
    body["destination"] = len(current["items"])
    assert demo.post(path + "/reorder", json=body).status_code == 400
    body["destination"] = -1
    assert demo.post(path + "/reorder", json=body).status_code == 422


def test_version_settings_round_trip(demo):
    settings = {"duplicate_versions": ["acoustic"], "custom_version_phrases": ["Campfire take"]}
    assert demo.put("/api/settings", json=settings).status_code == 200
    stored = demo.get("/api/settings").json()
    assert all(stored[k] == v for k, v in settings.items())
    assert demo.put("/api/settings", json={"custom_version_phrases": "oops"}).status_code == 422
