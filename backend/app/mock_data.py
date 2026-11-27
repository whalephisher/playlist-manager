"""Realistic mock library for demo mode and tests.

Track IDs, ISRCs and artwork are synthetic. The titles and metadata are
modelled on how real Spotify releases are labelled, and deliberately cover
the hard cases: remasters, live versions, featured artists, compilations,
repeated occurrences, local files, unavailable tracks, missing ISRCs and
generic titles by unrelated artists.
"""

from __future__ import annotations

import hashlib
import random
from datetime import datetime, timedelta, timezone
from typing import Any

_B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

DEMO_USER = {
    "id": "demo-user",
    "display_name": "Demo Listener",
    "type": "user",
    "uri": "spotify:user:demo-user",
    "images": [],
}


def _b62(seed: str, length: int = 22) -> str:
    n = int(hashlib.sha256(seed.encode()).hexdigest(), 16)
    out = []
    for _ in range(length):
        n, r = divmod(n, 62)
        out.append(_B62[r])
    return "".join(out)


def _dur(text: str) -> int:
    m, s = text.split(":")
    return (int(m) * 60 + int(s)) * 1000


def track(
    name: str,
    artists: str | list[str],
    album: str,
    duration: str,
    isrc: str | None = None,
    explicit: bool = False,
    album_type: str = "album",
    release: str = "2015-01-01",
    playable: bool = True,
    restriction: str | None = None,
    variant: str = "",
) -> dict[str, Any]:
    artist_list = [artists] if isinstance(artists, str) else artists
    tid = _b62(f"{name}|{'/'.join(artist_list)}|{album}|{variant}")
    obj: dict[str, Any] = {
        "id": tid,
        "uri": f"spotify:track:{tid}",
        "name": name,
        "type": "track",
        "artists": [{"id": _b62("artist:" + a), "name": a, "type": "artist"} for a in artist_list],
        "album": {
            "id": _b62("album:" + album + artist_list[0]),
            "name": album,
            "album_type": album_type,
            "release_date": release,
            "images": [],
        },
        "duration_ms": _dur(duration),
        "explicit": explicit,
        "is_local": False,
        "is_playable": playable,
        "external_urls": {"spotify": f"https://open.spotify.com/track/{tid}"},
    }
    if isrc:
        obj["external_ids"] = {"isrc": isrc}
    if restriction:
        obj["restrictions"] = {"reason": restriction}
    return obj


def local_track(name: str, artist: str, album: str, duration: str) -> dict[str, Any]:
    secs = _dur(duration) // 1000
    return {
        "id": None,
        "uri": f"spotify:local:{artist.replace(' ', '+')}:{album.replace(' ', '+')}:{name.replace(' ', '+')}:{secs}",
        "name": name,
        "type": "track",
        "artists": [{"id": None, "name": artist, "type": "artist"}],
        "album": {"id": None, "name": album, "images": []},
        "duration_ms": _dur(duration),
        "explicit": False,
        "is_local": True,
    }


# --------------------------------------------------------------- catalogue
T = {
    # Frank Ocean: '+' vs '&', second copy from a different release without ISRC.
    "pink_white": track("Pink + White", "Frank Ocean", "Blonde", "3:04", "USUM71611001", release="2016-08-20"),
    "pink_white_2": track("Pink & White", "Frank Ocean", "Blonde (Collector's Edition)", "3:05", None,
                          release="2016-08-20", variant="ce"),
    # John Mayer studio vs live; Sara Bareilles shares a generic title.
    "gravity": track("Gravity", "John Mayer", "Continuum", "4:05", "USSM10603618", release="2006-09-12"),
    "gravity_live": track("Gravity - Live", "John Mayer", "Where the Light Is: John Mayer Live in Los Angeles",
                          "7:24", "USSM10800321", release="2008-07-01"),
    "gravity_sara": track("Gravity", "Sara Bareilles", "Little Voice", "3:52", "USAT20700123", release="2007-07-03"),
    # Worship: studio, live by same artist, live cover by another artist.
    "holy_spirit": track("Holy Spirit", "Francesca Battistelli", "If We're Honest", "3:45", "USWR11400118",
                         release="2014-04-29"),
    "holy_spirit_live": track("Holy Spirit (Live)", "Francesca Battistelli", "Holy Spirit (Live Sessions)",
                              "4:12", "USWR11500221", album_type="single", release="2015-03-10"),
    "holy_spirit_jc": track("Holy Spirit (Live)", ["Jesus Culture", "Kim Walker-Smith"], "Live Forever", "6:58",
                            "USJC11100045", release="2011-04-12"),
    "oceans": track("Oceans (Where Feet May Fail)", "Hillsong UNITED", "Zion", "8:56", "AUHI11200103",
                    release="2013-02-22"),
    "oceans_inst": track("Oceans (Where Feet May Fail) - Instrumental", "Hillsong UNITED", "Zion (Instrumental)",
                         "8:56", "AUHI11300410", release="2013-09-01"),
    "goodness": track("Goodness of God", ["Bethel Music", "Jenn Johnson"], "Victory", "4:56", "USBE11900021",
                      release="2019-01-25"),
    # Fleetwood Mac: remaster label vs plain title, same recording on compilation.
    "dreams_remaster": track("Dreams - 2004 Remaster", "Fleetwood Mac", "Rumours (Super Deluxe)", "4:17",
                             "USWB10400051", release="1977-02-04"),
    "dreams": track("Dreams", "Fleetwood Mac", "Rumours", "4:14", "USWB19900123", release="1977-02-04"),
    "go_your_own_way": track("Go Your Own Way - 2004 Remaster", "Fleetwood Mac", "Rumours (Super Deluxe)",
                             "3:38", "USWB10400049", release="1977-02-04"),
    "go_your_own_way_best": track("Go Your Own Way", "Fleetwood Mac", "50 Years - Don't Stop", "3:38",
                                  "USWB10400049", album_type="compilation", release="2018-11-16"),
    # Featured artist formatting.
    "rain_on_me": track("Rain On Me (with Ariana Grande)", ["Lady Gaga", "Ariana Grande"], "Chromatica", "3:02",
                        "USUM72005901", release="2020-05-29"),
    "rain_on_me_single": track("Rain On Me", ["Lady Gaga", "Ariana Grande"], "Rain On Me", "3:02",
                               None, album_type="single", release="2020-05-22"),
    # Bowie: single version is much shorter, so not a likely duplicate.
    "heroes": track("\"Heroes\" - 2017 Remaster", "David Bowie", "\"Heroes\" (2017 Remaster)", "6:11",
                    "USJT11700012", release="1977-10-14"),
    "heroes_single": track("\"Heroes\" - Single Version; 2017 Remaster", "David Bowie",
                           "Legacy (The Very Best of David Bowie)", "3:33", "USJT11700099",
                           album_type="compilation", release="2016-11-11"),
    # Queen: apostrophe dropped + remaster label.
    "dont_stop": track("Don't Stop Me Now - Remastered 2011", "Queen", "Jazz (2011 Remaster)", "3:29",
                       "GBUM71029604", release="1978-11-10"),
    "dont_stop_2": track("Dont Stop Me Now", "Queen", "Greatest Hits", "3:30", None, album_type="compilation",
                         release="1981-10-26"),
    "somebody_queen": track("Somebody To Love - Remastered 2011", "Queen", "A Day At The Races (2011 Remaster)",
                            "4:56", "GBUM71029607", release="1976-12-10"),
    "somebody_ja": track("Somebody to Love", "Jefferson Airplane", "Surrealistic Pillow", "2:58",
                         "USRC16700101", release="1967-02-01"),
    # Killers: same ISRC on a compilation, artist name without "The".
    "brightside": track("Mr. Brightside", "The Killers", "Hot Fuss", "3:42", "USIR20400274", release="2004-06-07"),
    "brightside_comp": track("Mr. Brightside", "Killers", "Indie Anthems 2000s", "3:42", "USIR20400274",
                             album_type="compilation", release="2019-05-01"),
    "brightside_remix": track("Mr. Brightside - Jacques Lu Cont's Thin White Duke Mix", "The Killers",
                              "Sawdust", "8:51", "USIR20700102", release="2007-11-12"),
    # Accents in artist names.
    "halo": track("Halo", "Beyoncé", "I AM...SASHA FIERCE", "4:21", "USSM10804554", release="2008-11-14"),
    "halo_2": track("Halo", "Beyonce", "I Am... Sasha Fierce (Deluxe Edition)", "4:21", None,
                    release="2008-11-14", variant="deluxe"),
    # Explicit vs clean.
    "humble": track("HUMBLE.", "Kendrick Lamar", "DAMN.", "2:57", "USUM71703082", explicit=True,
                    release="2017-04-14"),
    "humble_clean": track("HUMBLE.", "Kendrick Lamar", "DAMN.", "2:57", "USUM71703095", explicit=False,
                          release="2017-04-14", variant="clean"),
    # Covers and generic titles.
    "hallelujah_buckley": track("Hallelujah", "Jeff Buckley", "Grace", "6:53", "USSM19400322",
                                release="1994-08-23"),
    "hallelujah_cohen": track("Hallelujah", "Leonard Cohen", "Various Positions", "4:39", "USSM18400404",
                              release="1984-12-01"),
    "hello_adele": track("Hello", "Adele", "25", "4:55", "GBBKS1500214", release="2015-11-20"),
    "hello_lionel": track("Hello", "Lionel Richie", "Can't Slow Down", "4:08", "USMO18300091",
                          release="1983-10-14"),
    "intro_xx": track("Intro", "The xx", "xx", "2:07", "GBBKS0900101", release="2009-08-14"),
    "intro_m83": track("Intro", ["M83", "Zola Jesus"], "Hurry Up, We're Dreaming", "5:22", "FRZ181100101",
                       release="2011-10-18"),
    # Re-recording, sped up, slowed, acoustic, remix.
    "love_story": track("Love Story", "Taylor Swift", "Fearless", "3:55", "USCJY0803275", release="2008-11-11"),
    "love_story_tv": track("Love Story (Taylor's Version)", "Taylor Swift", "Fearless (Taylor's Version)", "3:55",
                           "USUG12100409", release="2021-04-09"),
    "heat_waves": track("Heat Waves", "Glass Animals", "Dreamland", "3:58", "GBUM72000433", release="2020-08-07"),
    "heat_waves_sped": track("Heat Waves - Sped Up", "Glass Animals", "Heat Waves (Sped Up)", "3:11",
                             "GBUM72201234", album_type="single", release="2022-01-14"),
    "heat_waves_slowed": track("Heat Waves (Slowed + Reverb)", "Glass Animals", "Heat Waves (Slowed)", "4:41",
                               "GBUM72201235", album_type="single", release="2022-01-14"),
    "heat_waves_remix": track("Heat Waves (Diplo Remix)", ["Glass Animals", "Diplo"], "Heat Waves (Remixes)",
                              "3:11", "GBUM72100876", album_type="single", release="2021-03-05"),
    "perfect": track("Perfect", "Ed Sheeran", "÷ (Deluxe)", "4:23", "GBAHS1700024", release="2017-03-03"),
    "perfect_acoustic": track("Perfect - Acoustic", "Ed Sheeran", "Perfect (Acoustic)", "4:20", "GBAHS1700311",
                              album_type="single", release="2017-11-10"),
    # Abbreviation and word-order differences.
    "father_1": track("Father Stretch My Hands Pt. 1", "Kanye West", "The Life Of Pablo", "2:15",
                      "USUM71603531", explicit=True, release="2016-02-14"),
    "father_1b": track("Father Stretch My Hands, Part 1", "Kanye West", "The Life Of Pablo (Alt)", "2:15", None,
                       explicit=True, release="2016-02-14", variant="alt"),
    # Unavailable track and missing metadata.
    "unavailable": track("Blue World", "Mac Miller", "Circles", "3:29", "USWB12000001", playable=False,
                         restriction="market", release="2020-01-17"),
    "no_isrc": track("Nights", "Frank Ocean", "Blonde", "5:07", None, explicit=True, release="2016-08-20"),
    "ivy": track("Ivy", "Frank Ocean", "Blonde", "4:09", "USUM71611003", explicit=True, release="2016-08-20"),
    "self_control": track("Self Control", "Frank Ocean", "Blonde", "4:09", "USUM71611008", release="2016-08-20"),
    "midnight_city": track("Midnight City", "M83", "Hurry Up, We're Dreaming", "4:03", "FRZ181100102",
                           release="2011-10-18"),
    "redbone": track("Redbone", "Childish Gambino", "\"Awaken, My Love!\"", "5:26", "USYAH1600107",
                     explicit=True, release="2016-12-02"),
    "electric_feel": track("Electric Feel", "MGMT", "Oracular Spectacular", "3:49", "USSM10706221",
                           release="2007-10-02"),
    "everlong": track("Everlong", "Foo Fighters", "The Colour And The Shape", "4:10", "USRW29600011",
                      release="1997-05-20"),
    "everlong_acoustic": track("Everlong - Acoustic Version", "Foo Fighters", "Skin And Bones (Live)",
                               "4:49", "USRW30600123", release="2006-11-07"),
    "way_maker": track("Way Maker", ["Leeland"], "Better Word", "6:23", "USAT21901010", release="2019-03-01"),
    "way_maker_live": track("Way Maker - Live", ["Michael W. Smith"], "Awaken: The Surrounded Experience",
                            "5:46", "USM5S2000002", release="2019-08-30"),
}

LOCAL = {
    "local_demo": local_track("Bedroom Demo 3", "Me", "Voice Memos", "2:41"),
    "local_gravity": local_track("Gravity", "John Mayer", "Continuum", "4:05"),
}


def _rows(keys: list[str], start: datetime, rng: random.Random) -> list[dict[str, Any]]:
    rows = []
    when = start
    for k in keys:
        when += timedelta(days=rng.randint(1, 20), minutes=rng.randint(0, 600))
        obj = LOCAL[k] if k in LOCAL else T[k]
        rows.append(
            {
                "added_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "added_by": {"id": DEMO_USER["id"], "type": "user"},
                "is_local": bool(obj.get("is_local")),
                "item": obj,
                "track": True,
            }
        )
    return rows


_WORDS_A = ["Midnight", "Golden", "Silver", "Electric", "Velvet", "Neon", "Paper", "Crystal", "Hollow", "Wild",
            "Quiet", "Burning", "Distant", "Broken", "Summer", "Winter", "Faded", "Lucky", "Northern", "Sacred"]
_WORDS_B = ["Echoes", "Highway", "Hearts", "Lights", "River", "Gardens", "Signals", "Shadows", "Waves", "Skies",
            "Roads", "Machines", "Letters", "Mirrors", "Fires", "Horizons", "Streets", "Dreams", "Stars", "Bones"]
_BANDS = ["The Velvet Harbor", "Neon Parish", "Lake Ardent", "Copper Thieves", "Maya Lin Orchestra", "Sundial",
          "Glass Cathedral", "Northbound Trains", "Ivory Coastline", "Static Bloom", "June Avenue", "Kite Theory"]


def _big_playlist(rng: random.Random, size: int = 1200) -> list[dict[str, Any]]:
    """Large synthetic playlist with a handful of planted duplicates."""
    objs = []
    for i in range(size):
        band = _BANDS[i % len(_BANDS)]
        title = f"{_WORDS_A[(i * 7) % 20]} {_WORDS_B[(i * 3 + i // 20) % 20]}"
        if i >= 400:
            title += f" {['Part', 'No.', 'Song', 'Theme', 'Interlude'][i % 5]} {i // 100}"
        objs.append(
            track(title, band, f"{band} Vol. {i % 9 + 1}", f"{2 + i % 4}:{(i * 13) % 60:02d}",
                  f"QZ{_b62('isrc' + str(i), 3).upper()}{24000 + i:05d}", variant=str(i))
        )
    # Planted duplicates: exact repeats, remaster labels and a live version.
    objs.insert(50, objs[10])
    objs.insert(300, objs[200])
    remaster = dict(objs[120])
    remaster.update(
        id=_b62("big-remaster"), uri=f"spotify:track:{_b62('big-remaster')}", name=objs[120]["name"] + " - Remastered",
        external_ids={"isrc": "QZBIG2400001"},
    )
    objs.insert(700, remaster)
    live = dict(objs[450])
    live.update(id=_b62("big-live"), uri=f"spotify:track:{_b62('big-live')}", name=objs[450]["name"] + " (Live)",
                duration_ms=objs[450]["duration_ms"] + 40_000, external_ids={"isrc": "QZBIG2400002"})
    objs.insert(900, live)
    rows = []
    when = datetime(2021, 1, 1, tzinfo=timezone.utc)
    for obj in objs:
        when += timedelta(hours=rng.randint(1, 30))
        rows.append({"added_at": when.strftime("%Y-%m-%dT%H:%M:%SZ"), "added_by": {"id": DEMO_USER["id"]},
                     "is_local": False, "item": obj, "track": True})
    return rows


def build_library(include_big: bool = True) -> dict[str, Any]:
    rng = random.Random(42)
    me = {"id": DEMO_USER["id"], "display_name": DEMO_USER["display_name"], "type": "user"}
    other = {"id": "sam-k", "display_name": "Sam K.", "type": "user"}
    spotify = {"id": "spotify", "display_name": "Spotify", "type": "user"}

    playlists = [
        {
            "id": "demoSundayWorship01",
            "name": "Sunday Worship",
            "description": "Setlist ideas",
            "owner": me,
            "public": False,
            "rows": _rows(
                ["holy_spirit", "goodness", "oceans", "holy_spirit_live", "way_maker", "holy_spirit_jc",
                 "oceans_inst", "goodness", "way_maker_live"],
                datetime(2022, 3, 1, tzinfo=timezone.utc), rng),
        },
        {
            "id": "demoLateNightDrive",
            "name": "Late Night Drive",
            "description": "",
            "owner": me,
            "public": True,
            "rows": _rows(
                ["pink_white", "no_isrc", "gravity", "midnight_city", "pink_white_2", "redbone", "gravity_live",
                 "ivy", "self_control", "pink_white", "electric_feel", "brightside", "unavailable",
                 "local_gravity", "heat_waves", "heat_waves_sped", "halo", "halo_2", "intro_m83"],
                datetime(2021, 6, 1, tzinfo=timezone.utc), rng),
        },
        {
            "id": "demoThrowbacks0001",
            "name": "Throwbacks",
            "description": "Classics",
            "owner": me,
            "public": True,
            "rows": _rows(
                ["dreams_remaster", "go_your_own_way", "dont_stop", "somebody_queen", "heroes", "dreams",
                 "brightside_comp", "hallelujah_buckley", "somebody_ja", "go_your_own_way_best", "dont_stop_2",
                 "heroes_single", "hello_lionel", "love_story", "everlong", "hallelujah_cohen", "brightside",
                 "brightside_remix", "everlong_acoustic"],
                datetime(2019, 2, 1, tzinfo=timezone.utc), rng),
        },
        {
            "id": "demoPopMix00000001",
            "name": "Pop Mix",
            "description": "",
            "owner": me,
            "public": False,
            "rows": _rows(
                ["rain_on_me", "humble", "hello_adele", "love_story_tv", "perfect", "heat_waves_remix",
                 "rain_on_me_single", "humble_clean", "perfect_acoustic", "heat_waves_slowed", "halo",
                 "father_1", "father_1b", "intro_xx", "gravity_sara", "local_demo", "rain_on_me"],
                datetime(2023, 1, 10, tzinfo=timezone.utc), rng),
        },
        {
            "id": "demoCollabSam00001",
            "name": "Road Trip (with Sam)",
            "description": "Collaborative",
            "owner": other,
            "collaborative": True,
            "public": False,
            "rows": _rows(["brightside", "heat_waves", "electric_feel", "everlong", "pink_white", "dreams"],
                          datetime(2024, 5, 1, tzinfo=timezone.utc), rng),
        },
        {
            "id": "demoFollowedEditor",
            "name": "Today's Top Hits",
            "description": "Followed playlist owned by someone else",
            "owner": spotify,
            "public": True,
            "rows": _rows(["humble", "heat_waves", "perfect"], datetime(2025, 1, 1, tzinfo=timezone.utc), rng),
        },
    ]
    if include_big:
        playlists.append(
            {
                "id": "demoBigLibrary0001",
                "name": "Everything (Large)",
                "description": "1,200+ tracks to exercise pagination",
                "owner": me,
                "public": False,
                "rows": _big_playlist(rng),
            }
        )
    return {"user": {**DEMO_USER}, "playlists": playlists}
