"""Pairwise comparison of two distinct tracks.

Scores are deterministic heuristics on a 0-100 scale. They rank matches by
strength of evidence; they are not calibrated probabilities.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from rapidfuzz import fuzz

from ..models import Track
from .normalize import (
    LABEL_NAMES,
    VARIANT_LABELS,
    STOPWORDS,
    TitleInfo,
    describe_labels,
    is_generic_title,
    is_structural_title,
    normalize_artist,
    normalize_text,
    number_tokens,
    parse_title,
)


class MatchClass(str, Enum):
    EXACT = "exact_duplicate"
    SAME_RECORDING = "same_recording"
    LIKELY = "likely_duplicate"
    ALTERNATE = "alternate_version"
    POSSIBLE = "possible_related"


CLASS_RANK = {
    MatchClass.EXACT: 5,
    MatchClass.SAME_RECORDING: 4,
    MatchClass.LIKELY: 3,
    MatchClass.ALTERNATE: 2,
    MatchClass.POSSIBLE: 1,
}
DUPLICATE_CLASSES = {MatchClass.EXACT, MatchClass.SAME_RECORDING, MatchClass.LIKELY}


@dataclass
class MatchSettings:
    title_threshold: int = 85
    artist_threshold: int = 85
    duration_tolerance_s: int = 3
    min_score: int = 50
    cross_artist_title_threshold: int = 95
    remaster_is_duplicate: bool = True
    include_cross_artist: bool = True
    duplicate_versions: list[str] = field(default_factory=list)
    custom_version_phrases: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, data: dict | None) -> "MatchSettings":
        s = cls()
        for k, v in (data or {}).items():
            if k in cls.__dataclass_fields__ and k not in ("duplicate_versions", "custom_version_phrases") and v is not None:
                setattr(s, k, type(getattr(s, k))(v))
        source = data or {}
        versions = source.get("duplicate_versions", [])
        phrases = source.get("custom_version_phrases", [])
        if not isinstance(versions, list) or not isinstance(phrases, list):
            raise ValueError("Version rules must be lists")
        s.duplicate_versions = sorted({v for v in versions if isinstance(v, str) and v in VARIANT_LABELS})
        if len(phrases) > 50 or any(not isinstance(v, str) or len(v) > 80 for v in phrases):
            raise ValueError("Use at most 50 custom phrases, each up to 80 characters")
        s.custom_version_phrases = list(dict.fromkeys(v.strip() for v in phrases if normalize_text(v)))
        s.title_threshold = min(100, max(50, s.title_threshold))
        s.artist_threshold = min(100, max(50, s.artist_threshold))
        s.duration_tolerance_s = min(60, max(0, s.duration_tolerance_s))
        s.min_score = min(100, max(0, s.min_score))
        s.cross_artist_title_threshold = min(100, max(70, s.cross_artist_title_threshold))
        return s


@dataclass
class Prepared:
    """Per-track features computed once before pairwise comparison."""

    track: Track
    title: TitleInfo
    primary: str
    artists: frozenset[str]
    generic: bool
    structural: bool
    numbers: frozenset[str]
    album_norm: str

    @classmethod
    def from_track(cls, track: Track, settings: MatchSettings | None = None) -> "Prepared":
        title = parse_title(track.name, tuple(settings.custom_version_phrases) if settings else ())
        names = [normalize_artist(a.name) for a in track.artists if a.name]
        artist_set = frozenset(n for n in names + list(title.featured) if n)
        return cls(
            track=track,
            title=title,
            primary=names[0] if names else "",
            artists=artist_set,
            generic=is_generic_title(title.core),
            structural=is_structural_title(title.core),
            numbers=number_tokens(title.core),
            album_norm=normalize_text(track.album_name or ""),
        )

    def variant_labels(self, settings: MatchSettings) -> frozenset[str]:
        labels = set(self.title.variant_labels)
        if not settings.remaster_is_duplicate and "remaster" in self.title.labels:
            labels.add("remaster")
        return frozenset(labels)


@dataclass
class Match:
    classification: MatchClass
    score: int
    reasons: list[str] = field(default_factory=list)


SUBSTANTIVE_DIFF_CAP = 70.0


def has_substantive_word_difference(core_a: str, core_b: str) -> bool:
    """True when titles differ by real words, not spelling or word order.

    "Golden Fires" vs "Golden Dreams" scores ~87 on character similarity but
    differs by a whole word. "Gravity" vs "Gravitty" differs by a typo.
    """
    if core_a.replace(" ", "") == core_b.replace(" ", ""):
        return False
    ta, tb = core_a.split(), core_b.split()
    ua, ub = list(ta), list(tb)
    for t in ta:
        if t in ub:
            ub.remove(t)
            ua.remove(t)
    ua = [t for t in ua if t not in STOPWORDS]
    ub = [t for t in ub if t not in STOPWORDS]
    if not ua and not ub:
        return False
    if len(ua) != len(ub):
        return True
    for t in ua:
        best = max(ub, key=lambda u: fuzz.ratio(t, u))
        if fuzz.ratio(t, best) < 75:
            return True
        ub.remove(best)
    return False


def title_similarity(a: Prepared, b: Prepared) -> float:
    if a.title.core == b.title.core:
        return 100.0
    sim = float(max(fuzz.ratio(a.title.core, b.title.core), fuzz.token_sort_ratio(a.title.core, b.title.core)))
    if has_substantive_word_difference(a.title.core, b.title.core):
        sim = min(sim, SUBSTANTIVE_DIFF_CAP)
    if a.title.main == b.title.main and (a.title.main != a.title.core or b.title.main != b.title.core):
        # "Oceans (Where Feet May Fail)" vs "Oceans": same main title, extra subtitle.
        sim = max(sim, 92.0)
    return sim


@dataclass
class ArtistRelation:
    score: float
    same: bool
    reason: str


def artist_relation(a: Prepared, b: Prepared, settings: MatchSettings) -> ArtistRelation:
    pa, pb = a.primary, b.primary
    if not pa or not pb:
        return ArtistRelation(50.0, False, "Artist information missing")
    name_a = a.track.primary_artist or pa
    name_b = b.track.primary_artist or pb
    if pa == pb:
        if name_a == name_b:
            return ArtistRelation(100.0, True, "Same primary artist")
        return ArtistRelation(98.0, True, f"Same artist with different formatting ({name_a} / {name_b})")
    sim = float(fuzz.ratio(pa, pb))
    if sim >= settings.artist_threshold:
        return ArtistRelation(sim, True, f"Similar artist names ({name_a} / {name_b})")
    shared = a.artists & b.artists
    if shared:
        return ArtistRelation(85.0, True, f"Shared artist: {', '.join(sorted(shared))}")
    overlap = float(fuzz.token_set_ratio(pa, pb))
    if overlap >= 95 and min(len(pa), len(pb)) >= 5:
        return ArtistRelation(80.0, True, f"Overlapping artist names ({name_a} / {name_b})")
    return ArtistRelation(max(sim, overlap * 0.8), False, f"Different artists ({name_a} / {name_b})")


def _fmt_seconds(diff: float) -> str:
    secs = int(round(diff))
    if secs < 60:
        return f"{secs} second{'s' if secs != 1 else ''}"
    return f"{secs // 60}m {secs % 60:02d}s"


def _clamp(v: float, lo: float, hi: float) -> int:
    return int(round(min(hi, max(lo, v))))


def _variant_phrase(diff_labels: frozenset[str]) -> str:
    names = [LABEL_NAMES.get(l, l) for l in sorted(diff_labels)]
    return " / ".join(names)


def compare(a: Prepared, b: Prepared, settings: MatchSettings) -> Match | None:
    """Compare two different tracks (different keys). Returns None if unrelated."""
    ta, tb = a.track, b.track
    reasons: list[str] = []

    isrc_match = bool(ta.isrc and tb.isrc and ta.isrc == tb.isrc)
    title_sim = title_similarity(a, b)
    artist = artist_relation(a, b, settings)
    dur_diff = abs(ta.duration_ms - tb.duration_ms) / 1000 if ta.duration_ms and tb.duration_ms else None
    va, vb = a.variant_labels(settings), b.variant_labels(settings)
    labels_differ = va != vb
    same_album = bool(a.album_norm) and a.album_norm == b.album_norm

    if isrc_match:
        reasons.append(f"Matching ISRC ({ta.isrc})")
        reasons.append(artist.reason)
        if not same_album and ta.album_name and tb.album_name:
            kinds = {x for x in (ta.album_type, tb.album_type) if x}
            if "compilation" in kinds:
                reasons.append("Same recording released on a compilation")
            else:
                reasons.append("Same recording on different releases")
        if a.title.core != b.title.core:
            reasons.append("Titles are labelled differently")
        if labels_differ:
            reasons.append(
                f"Version labels differ ({describe_labels(va ^ vb)}) but the ISRC identifies the same recording"
            )
        score = 96 + (2 if title_sim >= 95 else 0) + (1 if artist.same else 0)
        return Match(MatchClass.SAME_RECORDING, min(score, 99), reasons)

    # Numbered parts/movements must agree ("Part 1" vs "Part 2" are different songs).
    if a.numbers != b.numbers and (a.numbers or b.numbers):
        return None

    duration_score = 60.0 if dur_diff is None else max(0.0, 100.0 - max(0.0, dur_diff - 1) * (100 / 29))

    if artist.same:
        if title_sim < settings.title_threshold:
            return None
        reasons.append("Identical normalized title" if title_sim >= 100 else f"Similar title ({int(title_sim)}% similar)")
        reasons.append(artist.reason)

        meta = 50.0
        if same_album:
            meta += 30
            reasons.append("Same album")
        elif ta.album_name and tb.album_name:
            reasons.append(f"Different albums ({ta.album_name} / {tb.album_name})")
        fa, fb = set(a.title.featured), set(b.title.featured)
        if fa != fb:
            if fa & fb:
                meta += 10
            reasons.append("Featured artist credited differently")
        if ta.explicit is not None and tb.explicit is not None and ta.explicit != tb.explicit:
            meta -= 15
            reasons.append("Explicit and clean versions")

        if dur_diff is not None:
            reasons.append(
                "Identical duration" if dur_diff < 1 else f"Track durations differ by {_fmt_seconds(dur_diff)}"
            )
        else:
            reasons.append("Duration unavailable for comparison")

        raw = 0.45 * title_sim + 0.25 * artist.score + 0.20 * duration_score + 0.10 * meta

        if labels_differ:
            diff = (va - vb) | (vb - va)
            reasons.insert(0, f"{_variant_phrase(diff)} version of a matching song")
            if diff <= set(settings.duplicate_versions):
                reasons.insert(0, "Counted as a duplicate by your version rules")
                return Match(MatchClass.LIKELY, _clamp(raw - 5, 70, 85), reasons)
            return Match(MatchClass.ALTERNATE, _clamp(raw - 10, 45, 85), reasons)

        edition_diff = a.title.edition_labels ^ b.title.edition_labels
        if edition_diff:
            reasons.insert(0, f"Release labels differ: {describe_labels(edition_diff)}")
        if va and va == vb:
            reasons.append(f"Both are {describe_labels(va).lower()} versions")

        if dur_diff is None:
            if a.structural or b.structural:
                return Match(MatchClass.POSSIBLE, _clamp(raw - 15, 40, 65), reasons)
            return Match(MatchClass.LIKELY, _clamp(raw - 5, 70, 88), reasons)

        if dur_diff <= settings.duration_tolerance_s:
            different_isrcs = bool(ta.isrc and tb.isrc)
            if different_isrcs:
                reasons.append("Different ISRCs (may be a different master or release)")
            exact_meta = (
                a.title.core == b.title.core
                and a.artists == b.artists
                and dur_diff <= 1
                and not edition_diff
                and not va
                and not different_isrcs
            )
            if exact_meta:
                reasons.insert(0, "Same title, artists and duration (ISRC not available for both)")
                return Match(MatchClass.SAME_RECORDING, _clamp(raw, 90, 95), reasons)
            return Match(MatchClass.LIKELY, _clamp(raw - (3 if different_isrcs else 0), 70, 94), reasons)

        if a.structural or b.structural:
            # Same artist, structural title ("Intro"), clearly different lengths: different songs.
            return None
        reasons.insert(0, "Durations differ beyond tolerance; may be an edit or a different recording")
        return Match(MatchClass.ALTERNATE, _clamp(raw - 10, 45, 80), reasons)

    # Different artists: only near-identical, specific titles count, and only as "related".
    if not settings.include_cross_artist:
        return None
    if title_sim < settings.cross_artist_title_threshold or a.generic or b.generic:
        return None
    reasons.append("Same title by a different artist (possible cover or unrelated song with the same name)")
    reasons.append(artist.reason)
    if va or vb:
        reasons.append(f"Version labels: {describe_labels(va | vb)}")
    score = 40 + (title_sim - 95) * 2
    if len(a.title.core) >= 12:
        score += 5
    if a.artists & b.artists:
        score += 5
    if dur_diff is not None and dur_diff <= 5:
        score += 5
        reasons.append(f"Track durations differ by {_fmt_seconds(dur_diff)}")
    return Match(MatchClass.POSSIBLE, _clamp(score, 35, 65), reasons)
