"""Duplicate detection: candidate generation, pairwise scoring and grouping.

Pipeline:
1. Collapse playlist entries into unique tracks (keyed by Spotify ID).
   Repeated occurrences of one key are exact duplicates.
2. Generate candidate pairs from indexes instead of comparing everything:
   same ISRC, same normalized title, same main title, and fuzzy title search
   restricted to tracks by the same primary artist.
3. Score each candidate pair (scoring.compare).
4. Cluster with complete linkage: two clusters merge only if every track in
   one matches every track in the other. This prevents chaining where A~B
   and B~C would otherwise pull unrelated A and C together. Tracks left out
   by this rule keep their best match as a separate two-track group.
5. Project clusters into review modes (within playlist, across playlists,
   alternate versions, similar songs).
"""

from __future__ import annotations

import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable

from rapidfuzz import fuzz, process

from ..models import PlaylistEntry, Track
from .scoring import (
    CLASS_RANK,
    DUPLICATE_CLASSES,
    Match,
    MatchClass,
    MatchSettings,
    Prepared,
    compare,
)

MODES = ("within", "cross", "alternate", "similar")
ARTIST_BUCKET_FULL_LIMIT = 4000


@dataclass
class AnalysisResult:
    groups: list[dict[str, Any]]
    stats: dict[str, Any]
    playlist_counts: dict[str, int] = field(default_factory=dict)


def pair_key(a: str, b: str) -> tuple[str, str]:
    return (a, b) if a <= b else (b, a)


def generate_candidates(prepared: list[Prepared], settings: MatchSettings) -> set[tuple[int, int]]:
    by_isrc: dict[str, list[int]] = defaultdict(list)
    by_core: dict[str, list[int]] = defaultdict(list)
    by_main: dict[str, list[int]] = defaultdict(list)
    by_artist: dict[str, list[int]] = defaultdict(list)
    for i, p in enumerate(prepared):
        if p.track.isrc:
            by_isrc[p.track.isrc].append(i)
        by_core[p.title.core].append(i)
        if p.title.main and p.title.main != p.title.core:
            by_main[p.title.main].append(i)
        if p.primary:
            by_artist[p.primary].append(i)

    pairs: set[tuple[int, int]] = set()

    def add_bucket(indices: list[int]) -> None:
        for x in range(len(indices)):
            for y in range(x + 1, len(indices)):
                i, j = indices[x], indices[y]
                pairs.add((i, j) if i < j else (j, i))

    for bucket in by_isrc.values():
        add_bucket(bucket)
    for bucket in by_core.values():
        add_bucket(bucket)
    for main, bucket in by_main.items():
        # Link "Oceans (Where Feet May Fail)" to plain "Oceans".
        add_bucket(bucket + by_core.get(main, []))

    cutoff = max(0, settings.title_threshold - 5)
    for bucket in by_artist.values():
        if len(bucket) < 2:
            continue
        if len(bucket) > ARTIST_BUCKET_FULL_LIMIT:
            bucket = bucket[:ARTIST_BUCKET_FULL_LIMIT]
        titles = [prepared[i].title.core for i in bucket]
        for x, i in enumerate(bucket):
            hits = process.extract(
                titles[x], titles, scorer=fuzz.token_sort_ratio, score_cutoff=cutoff, limit=None
            )
            for _, _, y in hits:
                if y != x:
                    j = bucket[y]
                    pairs.add((i, j) if i < j else (j, i))
    return pairs


def _cluster(n: int, edges: dict[tuple[int, int], Match]) -> tuple[list[set[int]], list[tuple[int, int]]]:
    cluster_of = list(range(n))
    members: dict[int, set[int]] = {i: {i} for i in range(n)}

    def has_edge(x: int, y: int) -> bool:
        return ((x, y) if x < y else (y, x)) in edges

    ordered = sorted(edges.items(), key=lambda kv: (-CLASS_RANK[kv[1].classification], -kv[1].score, kv[0]))
    for (i, j), _ in ordered:
        ci, cj = cluster_of[i], cluster_of[j]
        if ci == cj:
            continue
        a, b = members[ci], members[cj]
        if all(has_edge(x, y) for x in a for y in b):
            if len(a) < len(b):
                ci, cj, a, b = cj, ci, b, a
            a |= b
            for x in b:
                cluster_of[x] = ci
            del members[cj]

    clusters = [m for m in members.values() if len(m) > 1]

    # Tracks that could not join a cluster keep their strongest match as a pair group.
    best_for_singleton: dict[int, tuple[int, int]] = {}
    for (i, j), _ in ordered:
        if cluster_of[i] == cluster_of[j]:
            continue
        for node in (i, j):
            if len(members[cluster_of[node]]) == 1 and node not in best_for_singleton:
                best_for_singleton[node] = (i, j)
    secondary = sorted(set(best_for_singleton.values()))
    return clusters, secondary


def _keeper_rank(entry: PlaylistEntry, prep: Prepared | None) -> tuple:
    t = entry.track
    return (
        1 if t.is_playable is False else 0,
        1 if t.is_local else 0,
        1 if t.album_type == "compilation" else 0,
        0 if t.isrc else 1,
        len(prep.title.variant_labels) if prep else 0,
        entry.added_at or "9999",
        entry.position,
    )


def _keeper_reason(anchor: PlaylistEntry, others: list[PlaylistEntry]) -> str:
    t = anchor.track
    parts = []
    if t.is_playable is not False and any(o.track.is_playable is False for o in others):
        parts.append("playable in your market")
    if not t.is_local and any(o.track.is_local for o in others):
        parts.append("streams from Spotify (not a local file)")
    if t.album_type != "compilation" and any(o.track.album_type == "compilation" for o in others):
        parts.append("from the original release rather than a compilation")
    if t.isrc and any(not o.track.isrc for o in others):
        parts.append("has complete metadata")
    if anchor.added_at and all((o.added_at or "9999") >= anchor.added_at for o in others):
        parts.append("added earliest")
    if not parts:
        parts.append("first in playlist order")
    return "Suggested keeper: " + ", ".join(parts)


def track_payload(t: Track) -> dict[str, Any]:
    return {
        "key": t.key,
        "id": t.id,
        "uri": t.uri,
        "name": t.name,
        "artists": [a.name for a in t.artists],
        "album": t.album_name,
        "album_type": t.album_type,
        "image": t.album_image,
        "duration_ms": t.duration_ms,
        "isrc": t.isrc,
        "explicit": t.explicit,
        "release_date": t.release_date,
        "is_local": t.is_local,
        "is_playable": t.is_playable,
        "unavailable_reason": t.unavailable_reason,
        "url": t.external_url,
    }


def analyze(
    entries: Iterable[PlaylistEntry],
    playlist_names: dict[str, str],
    settings: MatchSettings | None = None,
    ignored_pairs: set[tuple[str, str]] | None = None,
    group_states: dict[str, str] | None = None,
) -> AnalysisResult:
    started = time.perf_counter()
    settings = settings or MatchSettings()
    ignored_pairs = ignored_pairs or set()
    group_states = group_states or {}
    entries = list(entries)

    occurrences: dict[str, list[PlaylistEntry]] = defaultdict(list)
    tracks: dict[str, Track] = {}
    for e in entries:
        occurrences[e.track.key].append(e)
        tracks.setdefault(e.track.key, e.track)

    keys = list(tracks)
    index_of = {k: i for i, k in enumerate(keys)}
    prepared_all = [Prepared.from_track(tracks[k], settings) for k in keys]
    fuzzy_idx = [i for i, p in enumerate(prepared_all) if p.track.item_type == "track"]
    fuzzy_prepared = [prepared_all[i] for i in fuzzy_idx]

    candidates = generate_candidates(fuzzy_prepared, settings)
    edges: dict[tuple[int, int], Match] = {}
    for li, lj in candidates:
        i, j = fuzzy_idx[li], fuzzy_idx[lj]
        if pair_key(keys[i], keys[j]) in ignored_pairs:
            continue
        m = compare(prepared_all[i], prepared_all[j], settings)
        if m and m.score >= settings.min_score:
            edges[(i, j) if i < j else (j, i)] = m

    clusters, secondary = _cluster(len(keys), edges)
    in_cluster = {i for c in clusters for i in c}
    # Every track is at least a cluster of itself so repeated occurrences and
    # cross-playlist overlap of a single track are reported too.
    all_clusters: list[tuple[set[int], bool]] = [(c, False) for c in clusters]
    all_clusters += [({i}, False) for i in range(len(keys)) if i not in in_cluster]
    all_clusters += [({i, j}, True) for i, j in secondary]

    def relation(anchor_key: str, key: str) -> Match:
        if anchor_key == key:
            return Match(MatchClass.EXACT, 100, ["Identical Spotify track ID" if tracks[key].id else "Identical track"])
        i, j = index_of[anchor_key], index_of[key]
        return edges[(i, j) if i < j else (j, i)]

    groups: list[dict[str, Any]] = []
    playlist_counts: dict[str, int] = defaultdict(int)
    stats = defaultdict(int)

    def build_group(mode: str, cluster_keys: list[str], occs: list[PlaylistEntry], playlist_id: str | None,
                    secondary_flag: bool) -> dict[str, Any] | None:
        occs = sorted(occs, key=lambda e: (e.playlist_id, e.position))
        anchor = min(occs, key=lambda e: _keeper_rank(e, prepared_all[index_of[e.track.key]]))
        members = []
        strongest = MatchClass.POSSIBLE
        best_score = 0
        for e in occs:
            is_anchor = e is anchor
            if is_anchor:
                m = Match(MatchClass.EXACT, 100, ["Reference track for this group"])
            else:
                m = relation(anchor.track.key, e.track.key)
                if e.track.key == anchor.track.key:
                    if e.playlist_id == anchor.playlist_id:
                        m = Match(MatchClass.EXACT, 100, [
                            "Identical Spotify track ID" if e.track.id else "Identical local file",
                            f"Repeated in this playlist (positions {anchor.position + 1} and {e.position + 1})",
                        ])
                    else:
                        m = Match(MatchClass.EXACT, 100, ["Same track in another playlist"])
                if CLASS_RANK[m.classification] > CLASS_RANK[strongest]:
                    strongest = m.classification
                best_score = max(best_score, m.score)
            recommendation = None
            note = None
            if mode == "within":
                if is_anchor:
                    recommendation = "keep"
                elif m.classification in DUPLICATE_CLASSES:
                    recommendation = "remove"
                else:
                    recommendation = "keep"
            if e.track.is_local:
                note = "Local files can't be removed or re-added through the Spotify Web API"
                if recommendation == "remove":
                    recommendation = None
            members.append({
                "occurrence_id": e.occurrence_id,
                "playlist_id": e.playlist_id,
                "playlist_name": playlist_names.get(e.playlist_id, e.playlist_id),
                "position": e.position,
                "added_at": e.added_at,
                "track": track_payload(e.track),
                "version_labels": sorted(prepared_all[index_of[e.track.key]].title.labels),
                "classification": m.classification.value,
                "score": m.score,
                "reasons": m.reasons,
                "is_anchor": is_anchor,
                "recommendation": recommendation,
                "removable": not e.track.is_local and bool(e.track.uri),
                "note": note,
            })
        if len(members) < 2:
            return None
        if mode == "within" and strongest not in DUPLICATE_CLASSES:
            return None
        if mode == "cross":
            if len({e.playlist_id for e in occs}) < 2 or strongest not in DUPLICATE_CLASSES:
                return None
        if mode == "alternate" and not any(mb["classification"] == MatchClass.ALTERNATE.value for mb in members):
            return None
        if mode == "similar" and not any(mb["classification"] == MatchClass.POSSIBLE.value for mb in members):
            return None

        group_class = strongest
        if mode in ("alternate", "similar"):
            group_class = MatchClass.ALTERNATE if mode == "alternate" else MatchClass.POSSIBLE
            best_score = max(mb["score"] for mb in members if mb["classification"] == group_class.value)

        signature = f"{mode}|{playlist_id or '*'}|{','.join(sorted(set(cluster_keys)))}"
        anchor_prep = prepared_all[index_of[anchor.track.key]]
        return {
            "id": signature,
            "signature": signature,
            "mode": mode,
            "playlist_id": playlist_id,
            "playlist_name": playlist_names.get(playlist_id) if playlist_id else None,
            "classification": group_class.value,
            "score": best_score,
            "title": anchor_prep.title.display_base,
            "artist": anchor.track.primary_artist or "Unknown artist",
            "image": anchor.track.album_image,
            "keeper_reason": _keeper_reason(anchor, [o for o in occs if o is not anchor])
            if mode == "within" else None,
            "secondary": secondary_flag,
            "playlist_count": len({e.playlist_id for e in occs}),
            "members": members,
            "state": group_states.get(signature),
        }

    for cluster, secondary_flag in all_clusters:
        ckeys = [keys[i] for i in cluster]
        occs = [e for k in ckeys for e in occurrences[k]]

        # Within each playlist.
        by_playlist: dict[str, list[PlaylistEntry]] = defaultdict(list)
        for e in occs:
            by_playlist[e.playlist_id].append(e)
        for pid, poccs in by_playlist.items():
            if len(poccs) < 2:
                continue
            g = build_group("within", ckeys, poccs, pid, secondary_flag)
            if g:
                groups.append(g)
                if g["state"] != "ignored" and not secondary_flag:
                    for mb in g["members"]:
                        if mb["is_anchor"]:
                            continue
                        c = mb["classification"]
                        if c == MatchClass.EXACT.value:
                            stats["exact_duplicates"] += 1
                        elif c in (MatchClass.SAME_RECORDING.value, MatchClass.LIKELY.value):
                            stats["likely_duplicates"] += 1
                        if c in {x.value for x in DUPLICATE_CLASSES}:
                            playlist_counts[pid] += 1

        if len({e.playlist_id for e in occs}) >= 2:
            g = build_group("cross", ckeys, occs, None, secondary_flag)
            if g:
                groups.append(g)
                if not secondary_flag:
                    stats["cross_playlist_groups"] += 1

        if len(cluster) >= 2:
            for mode in ("alternate", "similar"):
                g = build_group(mode, ckeys, occs, None, secondary_flag)
                if g:
                    groups.append(g)
                    if not secondary_flag:
                        stats["alternate_version_groups" if mode == "alternate" else "similar_groups"] += 1

    elapsed = (time.perf_counter() - started) * 1000
    result_stats = {
        "tracks_scanned": len(entries),
        "unique_tracks": len(keys),
        "playlists": len({e.playlist_id for e in entries}),
        "candidate_pairs": len(candidates),
        "matched_pairs": len(edges),
        "exact_duplicates": stats["exact_duplicates"],
        "likely_duplicates": stats["likely_duplicates"],
        "alternate_version_groups": stats["alternate_version_groups"],
        "similar_groups": stats["similar_groups"],
        "cross_playlist_groups": stats["cross_playlist_groups"],
        "elapsed_ms": round(elapsed, 1),
    }
    groups.sort(key=lambda g: (MODES.index(g["mode"]), -CLASS_RANK[MatchClass(g["classification"])], -g["score"],
                               g["title"].lower()))
    return AnalysisResult(groups=groups, stats=result_stats, playlist_counts=dict(playlist_counts))
