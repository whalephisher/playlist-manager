"""Title and artist normalization.

The original title is never modified. `parse_title` separates a title into:
- `core`: normalized comparison key (lowercase, no accents/punctuation, no
  version or featured-artist annotations)
- `main`: like core but also without non-version bracket text, so
  "Oceans (Where Feet May Fail)" can match "Oceans"
- `labels`: canonical version labels found in bracket or " - " segments
- `details`: the raw version text that was removed, for display
- `featured`: featured artist names found in the title
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from functools import lru_cache

# Labels that describe a release/edition of the same recording.
EDITION_LABELS = {
    "remaster", "deluxe", "single_version", "album_version", "mono", "stereo",
    "soundtrack", "year", "explicit_label", "clean_label", "original_mix",
}
# Labels that describe a materially different recording or arrangement.
# These appear in Matching rules → "Which versions count as duplicates?"
VARIANT_LABELS = {
    "studio", "live", "acoustic", "radio_edit", "edit", "extended", "instrumental", "remix",
    "sped_up", "slowed", "lofi", "re_recording", "cover", "demo", "acapella", "karaoke",
    "orchestral", "piano", "electric", "reprise", "alternate_take", "rehearsal", "rough_mix",
    "cutdown", "tiktok", "spontaneous", "mashup", "medley", "duet", "solo", "quiet",
    "genre_version", "language_version", "commentary", "incomplete", "breakdown",
    "other_version", "custom_version",
}

LABEL_NAMES = {
    "remaster": "Remastered", "deluxe": "Deluxe/expanded edition", "single_version": "Single version",
    "album_version": "Album version", "mono": "Mono", "stereo": "Stereo", "soundtrack": "Soundtrack",
    "year": "Year-labelled release", "explicit_label": "Explicit", "clean_label": "Clean",
    "original_mix": "Original mix", "studio": "Studio", "live": "Live", "acoustic": "Acoustic",
    "radio_edit": "Radio edit", "edit": "Edit", "extended": "Extended", "instrumental": "Instrumental",
    "remix": "Remix", "sped_up": "Sped-up", "slowed": "Slowed", "lofi": "Lo-fi",
    "re_recording": "Re-recorded", "cover": "Cover", "demo": "Demo", "acapella": "A cappella",
    "karaoke": "Karaoke", "orchestral": "Orchestral", "piano": "Piano", "electric": "Electric",
    "reprise": "Reprise", "alternate_take": "Alternate take", "rehearsal": "Rehearsal",
    "rough_mix": "Rough mix", "cutdown": "Cutdown / short", "tiktok": "TikTok",
    "spontaneous": "Spontaneous", "mashup": "Mashup", "medley": "Medley", "duet": "Duet",
    "solo": "Solo", "quiet": "Quiet / soft", "genre_version": "Genre arrangement",
    "language_version": "Language version", "commentary": "Commentary", "incomplete": "Incomplete",
    "breakdown": "Breakdown", "other_version": "Other version", "custom_version": "Custom version",
}

# Ordered: specific patterns first. Applied to accent-stripped lowercase text.
_LABEL_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("re_recording", re.compile(r"taylor'?s version|re-?record(ed|ing)?")),
    ("remaster", re.compile(r"\bremaster(ed)?\b|\bremasterizado\b")),
    ("radio_edit", re.compile(r"\bradio (edit|version|mix)\b|\bsingle edit\b")),
    ("single_version", re.compile(r"\bsingle (version|mix)\b|\b7(\"|''| ?inch) (version|mix)\b")),
    ("album_version", re.compile(r"\balbum (version|mix)\b|\blp version\b")),
    ("original_mix", re.compile(r"\boriginal (mix|version)\b")),
    ("studio", re.compile(r"\bstudio (version|mix|recording|ver)\b|\bstudio\b")),
    ("extended", re.compile(r"\bextended\b|\b12(\"|''| ?inch) (version|mix)\b|\bclub mix\b")),
    ("sped_up", re.compile(r"\bsped up\b|\bspeed up\b|\bspeeded up\b|\bnightcore\b")),
    ("slowed", re.compile(r"\bslowed( down)?\b|\breverb\b|\bchopped\b")),
    ("lofi", re.compile(r"\blo-?fi\b")),
    ("live", re.compile(
        r"\blive\b|\ben vivo\b|\ben directo\b|\bao vivo\b|\bspotify (sessions?|singles)\b|"
        r"\bin concert\b|\blive (version|ver|recording|audio)\b"
    )),
    ("acoustic", re.compile(r"\bacoustic\b|\bunplugged\b|\bstripped\b")),
    ("electric", re.compile(r"\belectric (version|ver|mix)\b")),
    ("instrumental", re.compile(r"\binstrumental\b")),
    ("karaoke", re.compile(r"\bkaraoke\b|\bbacking track\b")),
    ("acapella", re.compile(r"\ba ?cappella\b|\bacapella\b")),
    ("orchestral", re.compile(r"\borchestral\b|\bsymphonic\b")),
    ("piano", re.compile(r"\bpiano (version|ver|mix)\b")),
    ("demo", re.compile(r"\bdemo\b")),
    ("cover", re.compile(r"\bcover( version|ver)?\b")),
    ("reprise", re.compile(r"\breprise\b")),
    ("alternate_take", re.compile(r"\balternate takes?\b|\balt\.? takes?\b|\btake [1-9]\d*\b")),
    ("rehearsal", re.compile(r"\brehearsal\b")),
    ("rough_mix", re.compile(r"\brough mix\b")),
    ("cutdown", re.compile(r"\bcut-?downs?\b|\bshort(ened)? (version|edit|mix)\b")),
    ("tiktok", re.compile(r"\btik\s?toks?\b")),
    ("spontaneous", re.compile(r"\bspontaneous\b")),
    ("mashup", re.compile(r"\bmash-?ups?\b")),
    ("medley", re.compile(r"\bmedleys?\b")),
    ("duet", re.compile(r"\bduet( version|ver)?\b")),
    ("solo", re.compile(r"\bsolo (version|ver)\b")),
    ("quiet", re.compile(r"\b(quiet|soft) (version|ver|mix)\b")),
    ("genre_version", re.compile(
        r"\b(pop|rock|folk|jazz|blues|country|gospel|worship|metal|punk|soul|dance|r&b|rnb|"
        r"hip hop|trap|edm|classical) (version|ver|mix|arrangement)\b"
    )),
    ("language_version", re.compile(
        r"\b(english|spanish|french|german|japanese|korean|portuguese|italian|mandarin|"
        r"cantonese|latin|hindi) (version|ver)\b"
    )),
    ("commentary", re.compile(r"\bcommentary\b")),
    ("incomplete", re.compile(r"\bincomplete\b")),
    ("breakdown", re.compile(r"\bbreakdown\b")),
    ("remix", re.compile(r"\bre-?mix(ed)?\b|\brmx\b|\brework\b|\bbootleg\b|\bvip\b|\bflip\b|\bdub\b")),
    ("mono", re.compile(r"\bmono\b")),
    ("stereo", re.compile(r"\bstereo\b")),
    ("deluxe", re.compile(r"\bdeluxe\b|\bexpanded\b|\banniversary\b|\bbonus track\b|\bcollector'?s edition\b")),
    ("soundtrack", re.compile(r"\bfrom (the )?[\"'“]|\bmotion picture\b|\bsoundtrack\b|\bfrom the (film|series|movie)\b")),
    ("explicit_label", re.compile(r"\bexplicit( version)?\b")),
    ("clean_label", re.compile(r"\bclean( version)?\b|\bradio clean\b")),
]
_GENERIC_MIX = re.compile(r"\bmix\b")
_GENERIC_EDIT = re.compile(r"\bedit\b")
_GENERIC_VERSION = re.compile(r"\bversion\b")
_YEAR_ONLY = re.compile(r"^\s*(19|20)\d{2}\s*$")
_YEAR = re.compile(r"\b(19|20)\d{2}\b")

_FEAT_SEGMENT = re.compile(r"^\s*(feat\.?|ft\.?|featuring|with|w/)\s+(.+)$", re.I)
_FEAT_INLINE = re.compile(r"\s+(?:feat\.?|ft\.?|featuring)\s+(.+)$", re.I)
_BRACKETS = re.compile(r"[\(\[\{]([^\(\)\[\]\{\}]*)[\)\]\}]")
_DASH_SPLIT = re.compile(r"\s+[-–—]\s+")
_ARTIST_SPLIT = re.compile(r"\s*(?:,|&|\band\b|\bx\b|\+)\s*", re.I)

STOPWORDS = {
    "a", "an", "the", "and", "or", "of", "to", "in", "on", "at", "for", "my", "me", "i", "you", "your",
    "is", "it", "we", "be", "de", "la", "el", "le", "y", "o", "so", "no", "oh",
}
GENERIC_TITLES = {
    "intro", "outro", "interlude", "prelude", "untitled", "skit", "home", "love", "hello", "sorry",
    "stay", "run", "alive", "forever", "beautiful", "gravity", "halo", "heaven", "dreams", "angel",
    "fire", "breathe", "hold on", "let go", "goodbye", "tonight", "summer", "closer", "faded", "lost",
    "free", "you", "me", "us", "hurt", "crazy", "falling", "intro outro", "theme", "overture", "finale",
}
_ROMAN = {"ii", "iii", "iv", "v", "vi", "vii", "viii", "ix", "x", "xi", "xii"}


def strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def _prepare(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    return strip_accents(text).casefold()


@lru_cache(maxsize=50_000)
def normalize_text(text: str) -> str:
    """Comparison form: lowercase, no accents, '&'/'+' -> 'and', no punctuation."""
    t = _prepare(text)
    t = re.sub(r"\bw/\s*", "with ", t)
    t = re.sub(r"\s*[&+]\s*", " and ", t)
    t = re.sub(r"\s'n'?\s|\sn'\s", " and ", t)
    t = t.replace("'", "")
    t = re.sub(r"[^\w\s]", " ", t)
    t = t.replace("_", " ")
    tokens = t.split()
    out = []
    for tok in tokens:
        if tok in ("pt", "prt"):
            tok = "part"
        elif tok == "vol":
            tok = "volume"
        elif tok == "versus":
            tok = "vs"
        out.append(tok)
    return " ".join(out)


@lru_cache(maxsize=50_000)
def normalize_artist(name: str) -> str:
    n = normalize_text(name)
    if n.startswith("the ") and len(n) > 4:
        n = n[4:]
    return n


def split_artist_names(text: str) -> list[str]:
    return [p for p in (normalize_artist(x) for x in _ARTIST_SPLIT.split(text)) if p]


def detect_labels(segment: str) -> set[str]:
    s = _prepare(segment)
    labels: set[str] = set()
    for label, pattern in _LABEL_PATTERNS:
        if pattern.search(s):
            labels.add(label)
    if _GENERIC_MIX.search(s) and not labels & {
        "radio_edit", "single_version", "album_version", "original_mix", "extended", "mono", "stereo",
        "remix", "rough_mix", "studio", "quiet", "electric", "piano", "genre_version",
    }:
        labels.add("remix")
    if _GENERIC_EDIT.search(s) and not labels & {"radio_edit", "single_version", "cutdown"}:
        labels.add("edit")
    if _GENERIC_VERSION.search(s) and not labels:
        labels.add("other_version")
    if _YEAR_ONLY.match(s):
        labels.add("year")
    return labels


@dataclass(frozen=True)
class TitleInfo:
    original: str
    display_base: str
    core: str
    main: str
    labels: frozenset[str] = field(default_factory=frozenset)
    details: tuple[str, ...] = ()
    featured: tuple[str, ...] = ()
    year: int | None = None

    @property
    def variant_labels(self) -> frozenset[str]:
        return frozenset(self.labels & VARIANT_LABELS)

    @property
    def edition_labels(self) -> frozenset[str]:
        return frozenset(self.labels & EDITION_LABELS)


@lru_cache(maxsize=50_000)
def parse_title(title: str, custom_phrases: tuple[str, ...] = ()) -> TitleInfo:
    original = title or ""
    working = unicodedata.normalize("NFKC", original).strip()
    labels: set[str] = set()
    details: list[str] = []
    featured: list[str] = []
    kept_brackets: list[str] = []

    def classify_segment(seg: str) -> bool:
        """Return True if the segment is annotation (version/feat) and should be removed."""
        seg = seg.strip()
        if not seg:
            return True
        m = _FEAT_SEGMENT.match(seg)
        if m:
            featured.extend(split_artist_names(m.group(2)))
            return True
        found = detect_labels(seg)
        normalized = normalize_text(seg)
        if any(f" {normalize_text(phrase)} " in f" {normalized} " for phrase in custom_phrases):
            found.add("custom_version")
        if found:
            labels.update(found)
            details.append(seg)
            return True
        return False

    # Bracketed segments, innermost first.
    def bracket_sub(m: re.Match[str]) -> str:
        inner = m.group(1)
        if classify_segment(inner):
            return " "
        kept_brackets.append(inner)
        return f" \x00{len(kept_brackets) - 1}\x00 "

    prev = None
    while prev != working:
        prev = working
        working = _BRACKETS.sub(bracket_sub, working)

    # " - Live", " - 2011 Remaster", " - Single Version; 2017 Remaster"
    parts = _DASH_SPLIT.split(working)
    if len(parts) > 1:
        base_parts = [parts[0]]
        for seg in parts[1:]:
            if not classify_segment(seg):
                base_parts.append(seg)
        working = " - ".join(base_parts)

    m = _FEAT_INLINE.search(working)
    if m:
        featured.extend(split_artist_names(m.group(1)))
        working = working[: m.start()]

    main_text = re.sub(r"\x00\d+\x00", " ", working)
    full_text = re.sub(r"\x00(\d+)\x00", lambda mm: kept_brackets[int(mm.group(1))], working)
    display_base = re.sub(r"\s+", " ", re.sub(r"\x00(\d+)\x00", lambda mm: f"({kept_brackets[int(mm.group(1))]})",
                                              working)).strip(" -")

    core = normalize_text(full_text)
    main = normalize_text(main_text) or core
    if not core:
        # Title was nothing but annotations, e.g. "(Intro)". Fall back to the full text.
        core = normalize_text(original)
        main = core

    year = None
    for d in details:
        ym = _YEAR.search(d)
        if ym:
            year = int(ym.group(0))
            break

    return TitleInfo(
        original=original,
        display_base=display_base or original,
        core=core,
        main=main,
        labels=frozenset(labels),
        details=tuple(details),
        featured=tuple(dict.fromkeys(featured)),
        year=year,
    )


def significant_tokens(core: str) -> list[str]:
    return [t for t in core.split() if t not in STOPWORDS]


STRUCTURAL_TITLES = {
    "intro", "outro", "interlude", "prelude", "untitled", "skit", "overture", "finale", "theme",
    "reprise", "bonus track", "hidden track", "intro outro", "segue", "coda", "instrumental",
}


def is_structural_title(core: str) -> bool:
    """Titles an artist reuses for different songs (album intros, interludes, ...)."""
    if core in STRUCTURAL_TITLES:
        return True
    tokens = core.split()
    return bool(tokens) and tokens[0] in STRUCTURAL_TITLES and all(t.isdigit() for t in tokens[1:])


def is_generic_title(core: str) -> bool:
    """Titles too common to link songs by different artists without stronger evidence."""
    if core in GENERIC_TITLES or is_structural_title(core):
        return True
    sig = significant_tokens(core)
    if not sig:
        return True
    return len(sig) == 1 and len(core) <= 8


def number_tokens(core: str) -> frozenset[str]:
    return frozenset(t for t in core.split() if t.isdigit() or t in _ROMAN)


def describe_labels(labels: frozenset[str] | set[str]) -> str:
    names = [LABEL_NAMES.get(l, l) for l in sorted(labels)]
    return ", ".join(names)
