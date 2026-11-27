import itertools

from app.models import Artist, PlaylistEntry, Track

_ids = itertools.count(1)


def make_track(
    name: str,
    artists: str | list[str] = "Artist",
    duration_s: float | None = 200,
    isrc: str | None = None,
    album: str | None = "Album",
    track_id: str | None = None,
    album_type: str | None = "album",
    explicit: bool | None = False,
    is_local: bool = False,
    is_playable: bool | None = True,
) -> Track:
    artist_list = [artists] if isinstance(artists, str) else artists
    tid = track_id or (None if is_local else f"id{next(_ids):06d}")
    return Track(
        key=tid or f"local:{name}",
        name=name,
        id=tid,
        uri=f"spotify:track:{tid}" if tid else f"spotify:local:{name}",
        artists=[Artist(name=a) for a in artist_list],
        album_name=album,
        album_type=album_type,
        duration_ms=int(duration_s * 1000) if duration_s else None,
        isrc=isrc,
        explicit=explicit,
        is_local=is_local,
        is_playable=is_playable,
    )


def entries_for(playlist_id: str, tracks: list[Track]) -> list[PlaylistEntry]:
    return [
        PlaylistEntry(playlist_id=playlist_id, position=i, added_at=f"2024-01-{i + 1:02d}T00:00:00Z", track=t)
        for i, t in enumerate(tracks)
    ]
