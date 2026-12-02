from app.matching.engine import analyze
from app.matching.scoring import MatchClass, MatchSettings, Prepared, compare
from helpers import entries_for, make_track


def cmp(a, b, **settings):
    return compare(Prepared.from_track(a), Prepared.from_track(b), MatchSettings(**settings))


def groups(entries, mode=None, **settings):
    result = analyze(entries, {"p1": "Playlist 1", "p2": "Playlist 2"}, MatchSettings(**settings))
    return [g for g in result.groups if mode is None or g["mode"] == mode]


# ---------------------------------------------------------------- exact


def test_repeated_track_in_playlist_is_exact_duplicate():
    t = make_track("Song", "Artist")
    other = make_track("Different", "Artist")
    gs = groups(entries_for("p1", [t, other, t]), "within")
    assert len(gs) == 1
    g = gs[0]
    assert g["classification"] == MatchClass.EXACT.value
    positions = sorted(m["position"] for m in g["members"])
    assert positions == [0, 2]
    removed = [m for m in g["members"] if m["recommendation"] == "remove"]
    assert len(removed) == 1 and removed[0]["position"] == 2
    assert any("Identical Spotify track ID" in r for r in removed[0]["reasons"])


def test_track_repeated_three_times_reports_each_occurrence():
    t = make_track("Song", "Artist")
    gs = groups(entries_for("p1", [t, t, t]), "within")
    assert len(gs) == 1
    assert len(gs[0]["members"]) == 3
    assert sum(m["recommendation"] == "remove" for m in gs[0]["members"]) == 2


def test_same_track_across_playlists_is_overlap_not_within_duplicate():
    t = make_track("Song", "Artist")
    entries = entries_for("p1", [t]) + entries_for("p2", [t])
    assert groups(entries, "within") == []
    cross = groups(entries, "cross")
    assert len(cross) == 1
    assert all(m["recommendation"] is None for m in cross[0]["members"])


# ----------------------------------------------------------------- ISRC


def test_matching_isrc_is_same_recording_even_with_different_album():
    a = make_track("Mr. Brightside", "The Killers", 222, isrc="USIR20400274", album="Hot Fuss")
    b = make_track("Mr. Brightside", "Killers", 222, isrc="USIR20400274", album="Hits", album_type="compilation")
    m = cmp(a, b)
    assert m.classification == MatchClass.SAME_RECORDING
    assert m.score >= 95
    assert any("Matching ISRC" in r for r in m.reasons)
    assert any("compilation" in r for r in m.reasons)


def test_different_isrcs_otherwise_identical_is_likely_not_same_recording():
    a = make_track("Song", "Artist", 200, isrc="AAA111")
    b = make_track("Song", "Artist", 200, isrc="BBB222", album="Other")
    m = cmp(a, b)
    assert m.classification == MatchClass.LIKELY
    assert any("Different ISRCs" in r for r in m.reasons)


# --------------------------------------------------------------- artists


def test_artist_formatting_differences_match():
    a = make_track("Halo", "Beyoncé", 261)
    b = make_track("Halo", "Beyonce", 261, album="Deluxe")
    m = cmp(a, b)
    assert m is not None and m.classification in (MatchClass.SAME_RECORDING, MatchClass.LIKELY)


def test_featured_artist_in_title_matches_plain_title():
    a = make_track("Song Name (feat. Guest)", ["Main", "Guest"], 200)
    b = make_track("Song Name", ["Main", "Guest"], 200, album="Single")
    m = cmp(a, b)
    assert m is not None and m.classification in (MatchClass.SAME_RECORDING, MatchClass.LIKELY)


def test_shared_artist_counts_as_same_artist():
    a = make_track("Song", ["Main Artist", "Guest"], 200)
    b = make_track("Song", ["Guest", "Main Artist"], 200, album="Other")
    m = cmp(a, b)
    assert m is not None and m.classification in (MatchClass.SAME_RECORDING, MatchClass.LIKELY)


def test_similar_artist_names_threshold():
    a = make_track("Song Title", "Hillsong United", 200)
    b = make_track("Song Title", "Hilsong United", 200, album="X")
    assert cmp(a, b).classification in (MatchClass.LIKELY, MatchClass.SAME_RECORDING)


# ---------------------------------------------------------- fuzzy titles


def test_minor_spelling_difference_matches():
    a = make_track("Gravity", "John Mayer", 245)
    b = make_track("Gravitty", "John Mayer", 245, album="Other")
    m = cmp(a, b)
    assert m is not None and m.classification == MatchClass.LIKELY


def test_word_order_difference_matches():
    a = make_track("Love Me Tender Now", "Artist", 200)
    b = make_track("Now Love Me Tender", "Artist", 200, album="Other")
    assert cmp(a, b) is not None


def test_ampersand_and_plus_match():
    a = make_track("Pink + White", "Frank Ocean", 184)
    b = make_track("Pink & White", "Frank Ocean", 185, album="Other")
    m = cmp(a, b)
    assert m.classification in (MatchClass.SAME_RECORDING, MatchClass.LIKELY)
    assert any("Identical normalized title" in r for r in m.reasons)


def test_abbreviation_part_matches():
    a = make_track("Father Stretch My Hands Pt. 1", "Kanye West", 135)
    b = make_track("Father Stretch My Hands, Part 1", "Kanye West", 135, album="Other")
    assert cmp(a, b) is not None


def test_subtitle_in_brackets_matches_main_title():
    a = make_track("Oceans (Where Feet May Fail)", "Hillsong UNITED", 536)
    b = make_track("Oceans", "Hillsong UNITED", 536, album="Other")
    m = cmp(a, b)
    assert m is not None and m.classification == MatchClass.LIKELY


# -------------------------------------------------------------- duration


def test_duration_within_tolerance_is_likely_duplicate():
    a = make_track("Song Title", "Artist", 200, album="A")
    b = make_track("Song Title", "Artist", 202, album="B")
    m = cmp(a, b)
    assert m.classification == MatchClass.LIKELY
    assert any("differ by 2 seconds" in r for r in m.reasons)


def test_duration_beyond_tolerance_is_alternate_version():
    a = make_track('"Heroes" - 2017 Remaster', "David Bowie", 371)
    b = make_track('"Heroes" - Single Version; 2017 Remaster', "David Bowie", 213, album="Legacy")
    m = cmp(a, b)
    assert m.classification == MatchClass.ALTERNATE


def test_duration_tolerance_is_configurable():
    a = make_track("Song Title", "Artist", 200, album="A")
    b = make_track("Song Title", "Artist", 208, album="B")
    assert cmp(a, b, duration_tolerance_s=3).classification == MatchClass.ALTERNATE
    assert cmp(a, b, duration_tolerance_s=10).classification == MatchClass.LIKELY


def test_scores_decrease_with_duration_difference():
    a = make_track("Song Title", "Artist", 200, album="A")
    close = make_track("Song Title", "Artist", 201, album="B")
    far = make_track("Song Title", "Artist", 203, album="B")
    assert cmp(a, close).score > cmp(a, far).score


# -------------------------------------------------------------- versions


def test_live_version_is_alternate_not_duplicate():
    a = make_track("Gravity", "John Mayer", 245)
    b = make_track("Gravity - Live", "John Mayer", 444, album="Live")
    m = cmp(a, b)
    assert m.classification == MatchClass.ALTERNATE
    assert m.reasons[0] == "Live version of a matching song"


def test_live_in_parentheses_is_alternate():
    a = make_track("Holy Spirit", "Francesca Battistelli", 225)
    b = make_track("Holy Spirit (Live)", "Francesca Battistelli", 252, album="Live")
    assert cmp(a, b).classification == MatchClass.ALTERNATE


def test_remaster_is_likely_duplicate_by_default_and_configurable():
    a = make_track("Song Name", "Artist", 254)
    b = make_track("Song Name - 2011 Remaster", "Artist", 255, album="Remastered")
    m = cmp(a, b)
    assert m.classification == MatchClass.LIKELY
    assert any("Remastered" in r for r in m.reasons)
    assert cmp(a, b, remaster_is_duplicate=False).classification == MatchClass.ALTERNATE


def test_single_version_with_same_length_is_likely_duplicate():
    a = make_track("Song Name - Single Version", "Artist", 200)
    b = make_track("Song Name", "Artist", 200, album="LP")
    assert cmp(a, b).classification == MatchClass.LIKELY


def test_each_variant_type_is_alternate():
    base = make_track("Song Name", "Artist", 200)
    for suffix in ["Acoustic", "Radio Edit", "Extended Mix", "Instrumental", "Remix", "Sped Up", "Slowed",
                   "Demo"]:
        v = make_track(f"Song Name - {suffix}", "Artist", 200, album="V")
        assert cmp(base, v).classification == MatchClass.ALTERNATE, suffix
    rr = make_track("Song Name (Taylor's Version)", "Artist", 200, album="TV")
    assert cmp(base, rr).classification == MatchClass.ALTERNATE


def test_two_different_variants_are_alternates_of_each_other():
    a = make_track("Song Name - Live", "Artist", 260)
    b = make_track("Song Name - Acoustic", "Artist", 230, album="X")
    assert cmp(a, b).classification == MatchClass.ALTERNATE


def test_cover_by_other_artist_is_possible_related():
    a = make_track("Hallelujah", "Jeff Buckley", 413)
    b = make_track("Hallelujah", "Leonard Cohen", 279, album="Various Positions")
    m = cmp(a, b)
    assert m.classification == MatchClass.POSSIBLE
    assert m.score <= 65


def test_cross_artist_matching_can_be_disabled():
    a = make_track("Hallelujah", "Jeff Buckley", 413)
    b = make_track("Hallelujah", "Leonard Cohen", 279)
    assert cmp(a, b, include_cross_artist=False) is None


# ------------------------------------------------------ false positives


def test_generic_title_different_artists_not_matched():
    assert cmp(make_track("Hello", "Adele", 295), make_track("Hello", "Lionel Richie", 248)) is None
    assert cmp(make_track("Gravity", "John Mayer", 245), make_track("Gravity", "Sara Bareilles", 232)) is None
    assert cmp(make_track("Intro", "The xx", 127), make_track("Intro", "M83", 322)) is None


def test_same_artist_intro_tracks_with_different_lengths_not_matched():
    a = make_track("Intro", "Artist", 60, album="Album One")
    b = make_track("Intro", "Artist", 95, album="Album Two")
    assert cmp(a, b) is None


def test_similar_titles_differing_by_a_word_not_matched():
    assert cmp(make_track("Golden Fires", "Band", 200), make_track("Golden Dreams", "Band", 200)) is None
    assert cmp(make_track("Broken Shadows", "Band", 200), make_track("Broken Roads", "Band", 200)) is None


def test_numbered_parts_not_matched():
    a = make_track("Father Stretch My Hands Pt. 1", "Kanye West", 135)
    b = make_track("Father Stretch My Hands Pt. 2", "Kanye West", 135)
    assert cmp(a, b) is None


def test_extra_word_title_not_matched():
    assert cmp(make_track("Hold On", "Artist", 200), make_track("Hold On Tight", "Artist", 200)) is None


def test_completely_different_songs_not_matched():
    assert cmp(make_track("Yellow", "Coldplay"), make_track("Fix You", "Coldplay")) is None


# --------------------------------------------------------------- grouping


def test_complete_linkage_prevents_transitive_chaining():
    # A~B (same artist, typo) and B~C (B and C share artist "Guest") but A and C are unrelated.
    a = make_track("Sunrise Avenue", "Solo Artist", 200, album="One")
    b = make_track("Sunrise Avenue", ["Solo Artist", "Guest"], 200, album="Two")
    c = make_track("Sunrise Avenue", ["Guest"], 320, album="Three")
    pa, pb, pc = (Prepared.from_track(t) for t in (a, b, c))
    s = MatchSettings(include_cross_artist=False)
    assert compare(pa, pb, s) is not None
    assert compare(pb, pc, s) is not None
    assert compare(pa, pc, s) is None

    result = analyze(entries_for("p1", [a, b, c]), {"p1": "P"}, s)
    for g in result.groups:
        keys = {m["track"]["key"] for m in g["members"]}
        assert not {a.key, c.key} <= keys, "A and C must never share a group"
    # C still keeps its relation to B in a separate pair group.
    assert any({b.key, c.key} == {m["track"]["key"] for m in g["members"]} for g in result.groups)


def test_group_with_original_live_and_remaster():
    orig = make_track("Song Name", "Artist", 200, isrc="X1")
    rem = make_track("Song Name - 2011 Remaster", "Artist", 201, isrc="X2", album="Remaster")
    live = make_track("Song Name - Live", "Artist", 260, isrc="X3", album="Live")
    result = analyze(entries_for("p1", [orig, rem, live]), {"p1": "P"})
    within = [g for g in result.groups if g["mode"] == "within"]
    assert len(within) == 1
    by_name = {m["track"]["name"]: m for m in within[0]["members"]}
    assert by_name["Song Name"]["is_anchor"]
    assert by_name["Song Name - 2011 Remaster"]["recommendation"] == "remove"
    assert by_name["Song Name - Live"]["classification"] == MatchClass.ALTERNATE.value
    assert by_name["Song Name - Live"]["recommendation"] == "keep"
    alt = [g for g in result.groups if g["mode"] == "alternate"]
    assert len(alt) == 1


def test_ignored_pair_excluded():
    a = make_track("Song Name", "Artist", 200)
    b = make_track("Song Name", "Artist", 200, album="Other")
    entries = entries_for("p1", [a, b])
    assert analyze(entries, {"p1": "P"}).groups
    key = (a.key, b.key) if a.key <= b.key else (b.key, a.key)
    assert analyze(entries, {"p1": "P"}, ignored_pairs={key}).groups == []


def test_min_score_filters_weak_matches():
    a = make_track("Hallelujah", "Jeff Buckley", 413)
    b = make_track("Hallelujah", "Leonard Cohen", 279)
    entries = entries_for("p1", [a, b])
    assert [g for g in analyze(entries, {"p1": "P"}).groups if g["mode"] == "similar"]
    assert analyze(entries, {"p1": "P"}, MatchSettings(min_score=80)).groups == []


def test_keeper_prefers_playable_original_release():
    comp = make_track("Song", "Artist", 200, isrc="SAME", album="Hits", album_type="compilation")
    orig = make_track("Song", "Artist", 200, isrc="SAME", album="Original")
    gs = groups(entries_for("p1", [comp, orig]), "within")
    anchor = next(m for m in gs[0]["members"] if m["is_anchor"])
    assert anchor["track"]["album"] == "Original"
    assert "compilation" in gs[0]["keeper_reason"]

    dead = make_track("Song2", "Artist", 200, isrc="S2", is_playable=False)
    alive = make_track("Song2", "Artist", 200, isrc="S2", album="B")
    gs = groups(entries_for("p1", [dead, alive]), "within")
    anchor = next(m for m in gs[0]["members"] if m["is_anchor"])
    assert anchor["track"]["is_playable"] is True


# -------------------------------------------------------- missing metadata


def test_missing_duration_and_isrc_still_matches_conservatively():
    a = make_track("Song Title", "Artist", None, isrc=None)
    b = make_track("Song Title", "Artist", None, isrc=None, album=None)
    m = cmp(a, b)
    assert m.classification == MatchClass.LIKELY
    assert any("Duration unavailable" in r for r in m.reasons)


def test_missing_artist_does_not_crash_or_match_cross_artist_generic():
    a = make_track("Hello", [], 200)
    b = make_track("Hello", "Adele", 200)
    assert cmp(a, b) is None


def test_local_files_are_never_recommended_for_removal():
    t = make_track("Bedroom Demo", "Me", 160, is_local=True)
    gs = groups(entries_for("p1", [t, t]), "within")
    assert len(gs) == 1
    for m in gs[0]["members"]:
        assert m["recommendation"] != "remove"
        assert m["removable"] is False


def test_empty_input():
    result = analyze([], {})
    assert result.groups == [] and result.stats["tracks_scanned"] == 0


# ------------------------------------------------------------ performance


def test_large_library_uses_candidate_filtering():
    tracks = [make_track(f"Unique Song {i} Title", f"Artist {i % 50}", 180 + i % 60) for i in range(3000)]
    result = analyze(entries_for("p1", tracks), {"p1": "Big"})
    n = len(tracks)
    assert result.stats["candidate_pairs"] < n * (n - 1) / 2 / 10
    assert result.stats["elapsed_ms"] < 20000


def test_acoustic_opt_in_ignores_duration_but_not_other_version_differences():
    original = make_track("Golden Horizon", duration_s=200)
    acoustic = make_track("Golden Horizon - Acoustic", duration_s=270)
    assert cmp(original, acoustic).classification == MatchClass.ALTERNATE
    match = cmp(original, acoustic, duplicate_versions=["acoustic"])
    assert match.classification == MatchClass.LIKELY
    assert any("your version rules" in reason for reason in match.reasons)
    live = make_track("Golden Horizon - Live Acoustic", duration_s=270)
    assert cmp(original, live, duplicate_versions=["acoustic"]).classification == MatchClass.ALTERNATE
    assert cmp(original, make_track("Another Song - Acoustic"), duplicate_versions=["acoustic"]) is None


def test_custom_phrases_participate_in_candidate_generation():
    tracks = [make_track("Golden Horizon"), make_track("Golden Horizon - Campfire take", duration_s=250)]
    settings = dict(custom_version_phrases=["campfire take"], duplicate_versions=["custom_version"])
    gs = groups(entries_for("p1", tracks), "within", **settings)
    assert len(gs) == 1
    assert gs[0]["classification"] == MatchClass.LIKELY.value
    # Custom phrases never strip ordinary words from a song's main title.
    prepared = Prepared.from_track(make_track("Campfire Take Me Home"), MatchSettings(**settings))
    assert prepared.title.core == "campfire take me home"
    assert not prepared.title.variant_labels


def test_custom_rules_are_normalized_and_bounded():
    import pytest
    settings = MatchSettings.from_dict({"custom_version_phrases": ["  campfire take ", "", "campfire take"],
                                       "duplicate_versions": ["acoustic", "unknown"]})
    assert settings.custom_version_phrases == ["campfire take"]
    assert settings.duplicate_versions == ["acoustic"]
    with pytest.raises(ValueError):
        MatchSettings.from_dict({"custom_version_phrases": "not a list"})
