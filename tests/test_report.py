import copy
import os
import sys
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import report

BASE = "https://raw.githubusercontent.com/6ip/onepace-addon-subtitles/main/"


def track(tid, lang, folder, label=None):
    path = f"meta/subs/{folder}/{tid}.ass"
    entry = {"id": tid, "url": BASE + quote(path), "lang": lang, "fonts": ["a.ttf"]}
    if label:
        entry["label"] = label
    return entry


BEFORE = {
    "WA_1": [track("WA_1_en", "eng", "32 Wano/01"), track("WA_1_de", "ger", "32 Wano/01")],
    "WA_2": [track("WA_2_en", "eng", "32 Wano/02"), track("WA_2_de", "ger", "32 Wano/02")],
    "LO_1.5": [track("LO_1.5_en", "eng", "07 Loguetown/01.5")],
}


def say(change=None, modified=(), renamed=(), deleted=(), versions=(13, 13), hidden=(), added=()):
    after = copy.deepcopy(BEFORE)
    if change:
        change(after)
    paths = {e["id"]: p for p, e in report.path_tracks(BEFORE, after).items()}
    files = (list(added), [paths[m] for m in modified] + list(hidden), list(renamed), list(deleted))
    return report.describe(files, BEFORE, after, versions).splitlines()


def test_one_new_track_is_named():
    out = say(lambda ix: ix["WA_1"].append(track("WA_1_it", "ita", "32 Wano/01")))
    assert out == ["[auto] Italian added for Wano 1", "", "New:         Wano 1 (Italian)"]


def test_a_dub_is_not_called_plain_english():
    out = say(lambda ix: ix["WA_1"].append(
        track("WA_1_en_dub", "eng", "32 Wano/01", "English (DUB) (2)")))
    assert out[0] == "[auto] English (DUB) added for Wano 1"


def test_new_episodes_do_not_hide_the_other_tracks():
    def change(ix):
        ix["WA_64"] = [track("WA_64_en", "eng", "32 Wano/64")]
        ix["WA_1"].append(track("WA_1_it", "ita", "32 Wano/01"))
        ix["WA_2"].append(track("WA_2_it", "ita", "32 Wano/02"))
    assert say(change)[0] == "[auto] 3 subtitles added (1 new episode)"


def test_updates_count_episodes_only_when_there_are_several():
    assert say(modified=["WA_1_en"])[0] == "[auto] 1 English subtitle updated"
    assert say(modified=["WA_1_en", "WA_1_de"])[0] == "[auto] 2 subtitles updated for Wano 1"
    assert say(modified=["WA_1_en", "WA_1_de", "WA_2_en"])[0] == (
        "[auto] 3 subtitles updated across 2 episodes")


def test_a_removal_is_never_hidden():
    out = say(lambda ix: ix["WA_2"].pop(), modified=["WA_1_en"])
    assert out[0] == "[auto] 1 English subtitle updated, 1 removed"
    assert say(lambda ix: ix["WA_2"].pop())[0] == "[auto] 1 subtitle removed"


def test_a_removed_episode_keeps_its_name():
    out = say(lambda ix: ix.pop("WA_2"))
    assert out[-1] == "Removed:     Wano 2 (English, German)"


def test_half_episodes_keep_their_number():
    assert say(modified=["LO_1.5_en"])[-1] == "Updated:     Loguetown 1.5 (English)"


def test_font_links_are_reported():
    def change(ix):
        ix["WA_1"][0]["fonts"] = ["a.ttf", "b.ttf"]
    assert say(change) == ["[auto] font links updated for 1 track"]
    assert say(change, modified=["WA_2_en"])[-1] == "Font links:  1 track"
    assert "Font links" not in say(change, modified=["WA_1_en"])[-1]


def test_nothing_visible_is_a_hash_refresh():
    assert say() == ["[auto] refreshed source hashes"]
    assert say(deleted=["meta/subs/x.ass"]) == ["[auto] removed stale files"]


def test_hidden_duplicates_are_not_called_updates():
    twin = "meta/subs/32 Wano/01/WA_1_en_dub.ass"
    assert say(added=[twin]) == ["[auto] 1 hidden duplicate saved"]
    assert say(hidden=[twin]) == ["[auto] 1 hidden duplicate saved"]
    assert say(modified=["WA_1_en"], hidden=[twin])[0] == "[auto] 1 English subtitle updated"


def test_a_duplicate_that_changed_is_only_called_added():
    out = say(lambda ix: ix["WA_1"].append(
        track("WA_1_en_dub", "eng", "32 Wano/01", "English (DUB)")), modified=["WA_1_en_dub"])
    assert out[0] == "[auto] English (DUB) added for Wano 1"
    assert len(out) == 3


def test_a_rebuild_does_not_name_every_file():
    out = say(modified=["WA_1_en", "WA_2_en"], versions=(13, 14))
    assert out == ["[auto] converter rebuild - 2 subtitles rewritten", "",
                   "Converter:   version 14"]


def test_an_arc_rename():
    assert say(renamed=["a.ass", "b.ass"]) == ["[auto] renamed 2 subtitle files"]


def test_every_published_language_has_a_name():
    from src.lang import LANG_MAP
    assert set(LANG_MAP.values()) - set(report.LANG_NAMES) == set()
