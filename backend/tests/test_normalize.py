import pytest

from app.matching.normalize import (
    is_generic_title,
    normalize_artist,
    normalize_text,
    parse_title,
)


@pytest.mark.parametrize(
    "a,b",
    [
        ("Pink + White", "Pink & White"),
        ("Don't Stop Me Now", "Dont Stop Me Now"),
        ("HELLO   World", "hello world"),
        ("Café del Mar", "Cafe Del Mar"),
        ("Father Stretch My Hands Pt. 1", "Father Stretch My Hands, Part 1"),
        ("Rock 'n' Roll", "Rock and Roll"),
        ("Song w/ Friends", "Song with Friends"),
        ("“Heroes”", '"Heroes"'),
    ],
)
def test_normalize_text_equivalences(a, b):
    assert normalize_text(a) == normalize_text(b)


def test_normalize_artist_strips_leading_the_and_accents():
    assert normalize_artist("The Killers") == normalize_artist("Killers") == "killers"
    assert normalize_artist("Beyoncé") == normalize_artist("BEYONCE")


@pytest.mark.parametrize(
    "title,core,labels",
    [
        ("Gravity - Live", "gravity", {"live"}),
        ("Holy Spirit (Live)", "holy spirit", {"live"}),
        ("Song Name - 2011 Remaster", "song name", {"remaster"}),
        ("Song Name - Single Version", "song name", {"single_version"}),
        ("Song Name (Radio Edit)", "song name", {"radio_edit"}),
        ("Song Name [Acoustic Version]", "song name", {"acoustic"}),
        ("Song Name - Extended Mix", "song name", {"extended"}),
        ("Song Name (Instrumental)", "song name", {"instrumental"}),
        ("Song Name (Diplo Remix)", "song name", {"remix"}),
        ("Song Name - Sped Up", "song name", {"sped_up"}),
        ("Song Name (Slowed + Reverb)", "song name", {"slowed"}),
        ("Love Story (Taylor's Version)", "love story", {"re_recording"}),
        ("Song Name - Deluxe Edition", "song name", {"deluxe"}),
        ("Song Name (2011)", "song name", {"year"}),
        ('"Heroes" - Single Version; 2017 Remaster', "heroes", {"single_version", "remaster"}),
        ("Song Name - Live at Wembley", "song name", {"live"}),
        ("Song Name (Demo)", "song name", {"demo"}),
        ("Awake My Soul - Studio Version", "awake my soul", {"studio"}),
        ("Awake My Soul (Studio)", "awake my soul", {"studio"}),
        ("Awake My Soul - Live Acoustic Session", "awake my soul", {"live", "acoustic"}),
        ("Nothing Else (Spontaneous) [Live]", "nothing else", {"spontaneous", "live"}),
        ("Song Name (Alternate Take)", "song name", {"alternate_take"}),
        ("Song Name - Take 2", "song name", {"alternate_take"}),
        ("Song Name (Lo-Fi Version)", "song name", {"lofi"}),
        ("Song Name - LoFi", "song name", {"lofi"}),
        ("Song Name (Pop Version)", "song name", {"genre_version"}),
        ("Song Name (Spanish Version)", "song name", {"language_version"}),
        ("Song Name - Cutdown", "song name", {"cutdown"}),
        ("Song Name (Mashup)", "song name", {"mashup"}),
        ("Song Name - Medley", "song name", {"medley"}),
        ("Song Name (TikTok Version)", "song name", {"tiktok"}),
        ("Song Name [Electric Version]", "song name", {"electric"}),
        ("Song Name (Quiet Version)", "song name", {"quiet"}),
        ("Song Name - Rehearsal", "song name", {"rehearsal"}),
        ("Song Name (Rough Mix)", "song name", {"rough_mix"}),
        ("Song Name (Duet)", "song name", {"duet"}),
        ("Song Name - Solo Version", "song name", {"solo"}),
    ],
)
def test_version_labels_extracted(title, core, labels):
    info = parse_title(title)
    assert info.core == core
    assert set(info.labels) == labels
    assert info.original == title  # original preserved for display


def test_version_details_kept_for_display():
    info = parse_title("Song Name - 2011 Remaster")
    assert info.details == ("2011 Remaster",)
    assert info.year == 2011
    assert info.display_base == "Song Name"


@pytest.mark.parametrize(
    "title,featured",
    [
        ("Song Name (feat. Artist)", ["artist"]),
        ("Song Name [ft. A & B]", ["a", "b"]),
        ("Song Name feat. Somebody", ["somebody"]),
        ("Rain On Me (with Ariana Grande)", ["ariana grande"]),
    ],
)
def test_featured_artists_extracted(title, featured):
    info = parse_title(title)
    assert info.core in ("song name", "rain on me")
    assert list(info.featured) == featured


def test_live_word_inside_title_is_not_a_label():
    assert parse_title("Live Forever").labels == frozenset()
    assert parse_title("Live Forever").core == "live forever"


def test_non_version_brackets_are_kept_in_core():
    info = parse_title("(I Can't Get No) Satisfaction")
    assert info.core == "i cant get no satisfaction"
    assert info.main == "satisfaction"


def test_title_of_only_annotations_falls_back():
    assert parse_title("(Intro)").core == "intro"


def test_generic_titles():
    assert is_generic_title("intro")
    assert is_generic_title("hello")
    assert is_generic_title("gravity")
    assert not is_generic_title("hallelujah")
    assert not is_generic_title("somebody to love")
