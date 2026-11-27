"""Normalized track records parsed from Spotify playlist item objects.

Every field except `key` and `name` may be missing: local files have no ID or
ISRC, unavailable tracks may lack album data, and episodes have no artists.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Artist:
    name: str
    id: str | None = None


@dataclass
class Track:
    key: str
    name: str
    id: str | None = None
    uri: str | None = None
    artists: list[Artist] = field(default_factory=list)
    album_name: str | None = None
    album_id: str | None = None
    album_type: str | None = None
    album_image: str | None = None
    release_date: str | None = None
    duration_ms: int | None = None
    isrc: str | None = None
    explicit: bool | None = None
    is_local: bool = False
    is_playable: bool | None = None
    unavailable_reason: str | None = None
    item_type: str = "track"
    external_url: str | None = None

    @property
    def primary_artist(self) -> str | None:
        return self.artists[0].name if self.artists else None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Track":
        data = dict(data)
        data["artists"] = [Artist(**a) for a in data.get("artists") or []]
        known = cls.__dataclass_fields__.keys()
        return cls(**{k: v for k, v in data.items() if k in known})


@dataclass
class PlaylistEntry:
    playlist_id: str
    position: int
    added_at: str | None
    track: Track

    @property
    def occurrence_id(self) -> str:
        return f"{self.playlist_id}:{self.position}"


def _local_key(name: str, artist: str | None, album: str | None, duration: int | None) -> str:
    raw = f"{name}|{artist}|{album}|{duration}".lower()
    return "local:" + hashlib.sha1(raw.encode()).hexdigest()[:16]


def parse_playlist_item(raw: dict[str, Any]) -> tuple[Track | None, str | None]:
    """Parse one element of GET /playlists/{id}/items.

    Since February 2026 the track object lives under `item` and `track` became
    a boolean. Older responses (extended quota apps) still use `track` as the
    object, so both are accepted. Returns (track, added_at); track is None
    when the row has no usable item (e.g. a removed episode).
    """
    obj = raw.get("item")
    if not isinstance(obj, dict):
        obj = raw.get("track")
    if not isinstance(obj, dict):
        return None, raw.get("added_at")
    return parse_track_object(obj, is_local=bool(raw.get("is_local") or obj.get("is_local"))), raw.get(
        "added_at"
    )


def parse_track_object(obj: dict[str, Any], is_local: bool = False) -> Track:
    item_type = obj.get("type") or "track"
    name = (obj.get("name") or "").strip() or "(untitled)"
    track_id = obj.get("id") or None
    uri = obj.get("uri") or None

    if item_type == "episode":
        show = obj.get("show") or {}
        artists = [Artist(name=show["name"], id=show.get("id"))] if show.get("name") else []
        album = {"name": show.get("name"), "images": obj.get("images") or show.get("images") or []}
    else:
        artists = [
            Artist(name=a.get("name") or "", id=a.get("id"))
            for a in (obj.get("artists") or [])
            if isinstance(a, dict) and (a.get("name") or "").strip()
        ]
        album = obj.get("album") or {}

    images = album.get("images") or []
    image = None
    if images:
        # Prefer a mid-sized image (~300px) for list rows.
        sized = sorted(
            (i for i in images if isinstance(i, dict) and i.get("url")),
            key=lambda i: abs((i.get("width") or 300) - 300),
        )
        image = sized[0]["url"] if sized else None

    duration = obj.get("duration_ms")
    isrc = (obj.get("external_ids") or {}).get("isrc")
    restrictions = obj.get("restrictions") or {}

    if track_id:
        key = track_id
    elif uri and not is_local:
        key = uri
    else:
        key = _local_key(name, artists[0].name if artists else None, album.get("name"), duration)

    return Track(
        key=key,
        name=name,
        id=track_id,
        uri=uri,
        artists=artists,
        album_name=album.get("name") or None,
        album_id=album.get("id"),
        album_type=album.get("album_type"),
        album_image=image,
        release_date=album.get("release_date"),
        duration_ms=int(duration) if isinstance(duration, (int, float)) and duration > 0 else None,
        isrc=isrc.strip().upper() if isinstance(isrc, str) and isrc.strip() else None,
        explicit=obj.get("explicit"),
        is_local=is_local,
        is_playable=obj.get("is_playable"),
        unavailable_reason=restrictions.get("reason"),
        item_type=item_type,
        external_url=(obj.get("external_urls") or {}).get("spotify"),
    )
