import random

import pytest

from app.backups import BackupService
from app.cleanup import CleanupError, CleanupService, compute_operations, simulate
from app.db import Database
from app.fake_spotify import FakeSpotify
from app.library import Library
from app.mock_data import build_library
from app.spotify_client import SpotifyClient

PID = "demoLateNightDrive"
USER = "demo-user"


def test_compute_operations_matches_expected_randomized():
    rng = random.Random(7)
    for _ in range(500):
        n = rng.randint(1, 30)
        uris = [f"spotify:track:{rng.randint(0, 8)}" for _ in range(n)]
        remove = {i for i in range(n) if rng.random() < 0.3}
        ops = compute_operations(uris, remove)
        assert simulate(uris, ops) == ops["expected"] == [u for i, u in enumerate(uris) if i not in remove]


def test_compute_operations_single_copy_of_repeat():
    uris = ["a", "b", "a", "c", "a"]
    ops = compute_operations(uris, {2})
    assert ops["delete_uris"] == ["a"]
    assert ops["reinsert"] == [(0, ["a"]), (3, ["a"])]
    assert simulate(uris, ops) == ["a", "b", "c", "a"]


def test_compute_operations_no_reinsert_when_all_removed():
    ops = compute_operations(["a", "b", "a"], {0, 2})
    assert ops["reinsert"] == [] and ops["expected"] == ["b"]


@pytest.fixture
def env():
    db = Database(":memory:")
    fake = FakeSpotify(build_library(include_big=False))
    lib = Library(db)
    backups = BackupService(db, lib)
    cleanup = CleanupService(lib, backups)
    client = SpotifyClient(lambda f: "t", transport=fake.transport(), sleep=lambda s: None)
    lib.refresh_playlists(USER, client)
    lib.sync_items(USER, client, PID)
    return {"db": db, "fake": fake, "lib": lib, "backups": backups, "cleanup": cleanup, "client": client}


def uris_of(fake, pid=PID):
    return [r["item"]["uri"] for r in fake.playlists[pid]["rows"]]


def rows_of(env, pid=PID):
    return env["lib"].playlist_rows(USER, pid)


def test_remove_one_copy_of_repeated_track_keeps_other(env):
    rows = rows_of(env)
    before = uris_of(env["fake"])
    dup_uri = rows[0]["uri"]
    second = next(r for r in rows[1:] if r["uri"] == dup_uri)
    plan = env["cleanup"].preview(USER, env["client"], [
        {"playlist_id": PID, "position": second["position"], "uri": dup_uri, "added_at": second["added_at"]}])
    p = plan["playlists"][0]
    assert p["removals"][0]["kind"] == "one_of_repeated"
    assert p["reinsert_count"] == 1
    assert any("date added" in w for w in p["warnings"])

    res = env["cleanup"].apply(USER, env["client"], plan["plan_id"])
    assert res["results"][0]["status"] == "success"
    expected = [u for i, u in enumerate(before) if i != second["position"]]
    assert uris_of(env["fake"]) == expected
    # Cache refreshed and history/backup recorded.
    assert [r["uri"] for r in rows_of(env)] == expected
    history = env["backups"].history(USER)
    assert history[0]["status"] == "success" and len(history[0]["details"]["removed"]) == 1
    backup = env["backups"].get(USER, res["results"][0]["backup_id"])
    assert [i["uri"] for i in backup["items"]] == before


def test_remove_every_occurrence(env):
    rows = rows_of(env)
    dup_uri = rows[0]["uri"]
    sel = [{"playlist_id": PID, "position": r["position"], "uri": r["uri"]} for r in rows if r["uri"] == dup_uri]
    plan = env["cleanup"].preview(USER, env["client"], sel)
    assert {r["kind"] for r in plan["playlists"][0]["removals"]} == {"all_occurrences"}
    assert plan["playlists"][0]["reinsert_count"] == 0
    env["cleanup"].apply(USER, env["client"], plan["plan_id"])
    assert dup_uri not in uris_of(env["fake"])


def test_local_files_are_rejected(env):
    local = next(r for r in rows_of(env) if r["is_local"])
    plan = env["cleanup"].preview(USER, env["client"], [
        {"playlist_id": PID, "position": local["position"], "uri": local["uri"]}])
    assert plan["has_errors"]
    res = env["cleanup"].apply(USER, env["client"], plan["plan_id"])
    assert res["results"][0]["status"] == "skipped"


def test_not_owned_playlist_rejected(env):
    plan = env["cleanup"].preview(USER, env["client"], [
        {"playlist_id": "demoFollowedEditor", "position": 0, "uri": "spotify:track:x"}])
    assert plan["has_errors"]


def test_playlist_changed_after_preview_aborts_without_changes(env):
    rows = rows_of(env)
    plan = env["cleanup"].preview(USER, env["client"], [
        {"playlist_id": PID, "position": 1, "uri": rows[1]["uri"]}])
    # Someone edits the playlist in the Spotify app before we apply.
    env["client"].add_items(PID, [rows[3]["uri"]])
    before = uris_of(env["fake"])
    res = env["cleanup"].apply(USER, env["client"], plan["plan_id"])
    assert res["results"][0]["status"] == "failed"
    assert uris_of(env["fake"]) == before


def test_preview_relocates_selection_when_playlist_changed_before_preview(env):
    rows = rows_of(env)
    target = rows[5]
    env["client"].add_items(PID, [rows[8]["uri"]], position=0)  # shifts everything by one
    plan = env["cleanup"].preview(USER, env["client"], [
        {"playlist_id": PID, "position": target["position"], "uri": target["uri"], "added_at": target["added_at"]}])
    p = plan["playlists"][0]
    assert not p["errors"]
    assert p["removals"][0]["position"] == target["position"] + 1
    assert any("changed" in w for w in p["warnings"])


def test_partial_failure_is_reported_and_backup_kept(env):
    rows = rows_of(env)
    dup_uri = rows[0]["uri"]
    second = next(r for r in rows[1:] if r["uri"] == dup_uri)
    plan = env["cleanup"].preview(USER, env["client"], [
        {"playlist_id": PID, "position": second["position"], "uri": dup_uri}])
    env["fake"].inject_failure("POST", r"/items$", 400)  # re-insert fails after delete succeeded
    res = env["cleanup"].apply(USER, env["client"], plan["plan_id"])
    r = res["results"][0]
    assert r["status"] == "partial"
    assert r["backup_id"]
    assert env["backups"].history(USER)[0]["status"] == "partial"


def test_plan_cannot_be_reused(env):
    rows = rows_of(env)
    plan = env["cleanup"].preview(USER, env["client"], [{"playlist_id": PID, "position": 1, "uri": rows[1]["uri"]}])
    env["cleanup"].apply(USER, env["client"], plan["plan_id"])
    with pytest.raises(CleanupError):
        env["cleanup"].apply(USER, env["client"], plan["plan_id"])


def test_restore_removed_tracks_to_original_positions(env):
    before = uris_of(env["fake"])
    rows = rows_of(env)
    sel = [{"playlist_id": PID, "position": p, "uri": rows[p]["uri"]} for p in (1, 4, 6)]
    plan = env["cleanup"].preview(USER, env["client"], sel)
    res = env["cleanup"].apply(USER, env["client"], plan["plan_id"])
    backup_id = res["results"][0]["backup_id"]
    preview = env["backups"].restore_preview(USER, backup_id, "removed", env["client"])
    assert len(preview["tracks"]) == 3
    out = env["backups"].restore(USER, backup_id, "removed", env["client"])
    assert out["status"] == "success"
    assert uris_of(env["fake"]) == before


def test_full_restore_skips_local_files_and_warns(env):
    before = uris_of(env["fake"])
    rows = rows_of(env)
    plan = env["cleanup"].preview(USER, env["client"], [{"playlist_id": PID, "position": 2, "uri": rows[2]["uri"]}])
    backup_id = env["cleanup"].apply(USER, env["client"], plan["plan_id"])["results"][0]["backup_id"]
    preview = env["backups"].restore_preview(USER, backup_id, "full", env["client"])
    assert any("local file" in w for w in preview["warnings"])
    out = env["backups"].restore(USER, backup_id, "full", env["client"])
    assert out["status"] == "success"
    assert uris_of(env["fake"]) == [u for u in before if not u.startswith("spotify:local:")]


def test_exports(env):
    bid = env["backups"].create(USER, PID, rows_of(env), "s", "manual")
    content, media, name = env["backups"].export(USER, bid, "csv")
    assert media == "text/csv" and content.splitlines()[0].startswith("position,uri")
    assert len(content.strip().splitlines()) == len(rows_of(env)) + 1
    content, media, name = env["backups"].export(USER, bid, "json")
    assert media == "application/json" and name.endswith(".json")
