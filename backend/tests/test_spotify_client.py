import json

import httpx
import pytest

from app.fake_spotify import FakeSpotify
from app.mock_data import build_library
from app.models import parse_playlist_item
from app.spotify_client import RateLimitedError, SpotifyAPIError, SpotifyClient


@pytest.fixture
def fake():
    return FakeSpotify(build_library())


def client_for(fake, sleeps=None, token_calls=None):
    def token(force):
        if token_calls is not None:
            token_calls.append(force)
        return "tok"

    return SpotifyClient(token, transport=fake.transport(), sleep=(sleeps.append if sleeps is not None else lambda s: None))


def test_paginates_playlist_items_across_pages(fake):
    c = client_for(fake)
    rows = c.get_playlist_items("demoBigLibrary0001")
    assert len(rows) == len(fake.playlists["demoBigLibrary0001"]["rows"]) > 1000
    gets = [p for m, p in fake.calls if m == "GET" and p.endswith("/items")]
    assert len(gets) == -(-len(rows) // 50)  # ceil(n / 50) pages at the documented max limit


def test_progress_callback_reports_totals(fake):
    seen = []
    client_for(fake).get_playlist_items("demoSundayWorship01", on_progress=lambda n, t: seen.append((n, t)))
    assert seen[-1][0] == seen[-1][1] == len(fake.playlists["demoSundayWorship01"]["rows"])


def test_lists_all_playlists(fake):
    assert len(client_for(fake).get_my_playlists()) == len(fake.playlists)


def test_not_owned_playlist_items_forbidden(fake):
    with pytest.raises(SpotifyAPIError) as exc:
        client_for(fake).get_playlist_items("demoFollowedEditor")
    assert exc.value.status == 403


def test_retries_after_429_using_retry_after(fake):
    sleeps = []
    fake.inject_failure("GET", r"^/me$", 429, {"Retry-After": "3"})
    me = client_for(fake, sleeps=sleeps).get_me()
    assert me["id"] == "demo-user"
    assert sleeps == [3.0]


def test_429_quota_exceeded_is_not_retried():
    def handler(request):
        return httpx.Response(429, json={"status": 429, "message": "Too many requests", "reason": "QUOTA_EXCEEDED"},
                              headers={"Retry-After": "5"})

    c = SpotifyClient(lambda f: "t", transport=httpx.MockTransport(handler), sleep=lambda s: None)
    with pytest.raises(RateLimitedError) as exc:
        c.get_me()
    assert exc.value.reason == "QUOTA_EXCEEDED"


def test_429_with_long_retry_after_surfaces_error(fake):
    fake.inject_failure("GET", r"^/me$", 429, {"Retry-After": "3600"})
    with pytest.raises(RateLimitedError) as exc:
        client_for(fake).get_me()
    assert exc.value.retry_after == 3600


def test_persistent_429_gives_up_after_max_retries():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(429, json={"error": {"status": 429, "message": "slow down"}}, headers={"Retry-After": "1"})

    c = SpotifyClient(lambda f: "t", transport=httpx.MockTransport(handler), sleep=lambda s: None, max_retries=2)
    with pytest.raises(RateLimitedError):
        c.get_me()
    assert len(calls) == 3


def test_401_triggers_single_token_refresh(fake):
    token_calls = []
    fake.inject_failure("GET", r"^/me$", 401)
    client_for(fake, token_calls=token_calls).get_me()
    assert True in token_calls


def test_repeated_401_raises(fake):
    fake.inject_failure("GET", r"^/me$", 401)
    fake.inject_failure("GET", r"^/me$", 401)
    with pytest.raises(SpotifyAPIError) as exc:
        client_for(fake).get_me()
    assert exc.value.status == 401


def test_retries_transient_5xx(fake):
    sleeps = []
    fake.inject_failure("GET", r"^/me$", 503)
    assert client_for(fake, sleeps=sleeps).get_me()["id"] == "demo-user"
    assert len(sleeps) == 1


def test_network_errors_retried_then_raised():
    def handler(request):
        raise httpx.ConnectError("boom")

    c = SpotifyClient(lambda f: "t", transport=httpx.MockTransport(handler), sleep=lambda s: None, max_retries=1)
    with pytest.raises(SpotifyAPIError) as exc:
        c.get_me()
    assert exc.value.status == 0


def test_remove_items_removes_all_occurrences_and_chunks(fake):
    c = client_for(fake)
    pid = "demoBigLibrary0001"
    uris = [r["item"]["uri"] for r in fake.playlists[pid]["rows"]][:150]
    c.remove_items(pid, uris)
    deletes = [p for m, p in fake.calls if m == "DELETE"]
    assert len(deletes) == 2  # 100 + remaining unique URIs
    remaining = {r["item"]["uri"] for r in fake.playlists[pid]["rows"]}
    assert not remaining & set(uris)


def test_add_items_with_position_and_chunking(fake):
    c = client_for(fake)
    pid = "demoSundayWorship01"
    uri = fake.playlists[pid]["rows"][0]["item"]["uri"]
    c.add_items(pid, [uri] * 120, position=1)
    rows = fake.playlists[pid]["rows"]
    assert all(r["item"]["uri"] == uri for r in rows[:121])


def test_replace_items_over_100(fake):
    c = client_for(fake)
    pid = "demoSundayWorship01"
    uri = fake.playlists[pid]["rows"][1]["item"]["uri"]
    c.replace_items(pid, [uri] * 130)
    assert len(fake.playlists[pid]["rows"]) == 130


def test_request_body_for_delete_uses_items_field():
    bodies = []

    def handler(request):
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"snapshot_id": "s2"})

    c = SpotifyClient(lambda f: "t", transport=httpx.MockTransport(handler))
    c.remove_items("p", ["spotify:track:a", "spotify:track:a", "spotify:track:b"], snapshot_id="s1")
    assert bodies == [{"items": [{"uri": "spotify:track:a"}, {"uri": "spotify:track:b"}], "snapshot_id": "s1"}]


# ------------------------------------------------------------ item parsing


def _track_obj(**kw):
    base = {"id": "abc", "uri": "spotify:track:abc", "name": "Song", "type": "track",
            "artists": [{"id": "a1", "name": "Artist"}, {"id": "a2", "name": "Guest"}],
            "album": {"id": "al", "name": "Album", "album_type": "album", "release_date": "2020",
                      "images": [{"url": "big", "width": 640}, {"url": "mid", "width": 300}]},
            "duration_ms": 1000, "explicit": True, "external_ids": {"isrc": "usabc1234567"}}
    base.update(kw)
    return base


def test_parse_new_item_field_with_boolean_track():
    t, added = parse_playlist_item({"added_at": "2024-01-01T00:00:00Z", "is_local": False,
                                    "item": _track_obj(), "track": True})
    assert t.id == "abc" and t.isrc == "USABC1234567" and t.album_image == "mid"
    assert [a.name for a in t.artists] == ["Artist", "Guest"]
    assert added == "2024-01-01T00:00:00Z"


def test_parse_legacy_track_field():
    t, _ = parse_playlist_item({"added_at": None, "track": _track_obj()})
    assert t.id == "abc"


def test_parse_missing_item_returns_none():
    assert parse_playlist_item({"added_at": "x", "item": None, "track": True})[0] is None


def test_parse_missing_metadata():
    t, _ = parse_playlist_item({"item": {"id": "x", "uri": "spotify:track:x", "name": "", "type": "track",
                                         "artists": [], "album": None, "duration_ms": 0}})
    assert t.name == "(untitled)" and t.artists == [] and t.album_name is None
    assert t.duration_ms is None and t.isrc is None and t.album_image is None


def test_parse_local_file_gets_stable_key():
    raw = {"is_local": True, "item": {"id": None, "uri": "spotify:local:A:B:C:100", "name": "C", "type": "track",
                                      "artists": [{"name": "A"}], "album": {"name": "B"}, "duration_ms": 100000}}
    t1, _ = parse_playlist_item(raw)
    t2, _ = parse_playlist_item(raw)
    assert t1.is_local and t1.key == t2.key and t1.key.startswith("local:")


def test_parse_unavailable_track():
    t, _ = parse_playlist_item({"item": _track_obj(is_playable=False, restrictions={"reason": "market"})})
    assert t.is_playable is False and t.unavailable_reason == "market"


def test_parse_episode():
    t, _ = parse_playlist_item({"item": {"id": "e1", "uri": "spotify:episode:e1", "name": "Ep", "type": "episode",
                                         "show": {"name": "Show"}, "duration_ms": 5000}})
    assert t.item_type == "episode" and t.primary_artist == "Show"


def test_reorder_does_not_retry_ambiguous_server_failure():
    calls = []
    def transport(request):
        calls.append(request)
        return httpx.Response(502, json={"error": {"message": "Upstream error"}})
    client = SpotifyClient(lambda _: "token", transport=httpx.MockTransport(transport))
    with pytest.raises(SpotifyAPIError):
        client.reorder_item("playlist", 0, 9, "snapshot")
    assert len(calls) == 1
    assert json.loads(calls[0].content) == {"range_start": 0, "range_length": 1,
                                          "insert_before": 10, "snapshot_id": "snapshot"}
