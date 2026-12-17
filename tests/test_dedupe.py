import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.dedupe import subtitle_sort_key


def track(label, lang="eng"):
    return {"id": "x", "lang": lang, "label": label}


def order(labels, lang="eng"):
    return [t["label"] for t in sorted((track(l, lang) for l in labels),
                                       key=subtitle_sort_key)]


def test_collision_suffix_keeps_the_extended_cut():
    assert subtitle_sort_key(track("English (EXT, CC) (2)"))[1] == 1
    assert subtitle_sort_key(track("Polish (EXT) (2)"))[1] == 1


def test_collision_suffix_keeps_the_variant_rank():
    plain = subtitle_sort_key(track("English (CC)"))[2]
    assert subtitle_sort_key(track("English (CC) (2)"))[2] == plain
    assert subtitle_sort_key(track("English (DUB) (2)"))[2] == \
        subtitle_sort_key(track("English (DUB)"))[2]


def test_a_bare_collision_suffix_is_still_a_plain_track():
    assert subtitle_sort_key(track("English (2)"))[1:3] == (0, -1)


def test_an_unknown_marker_still_sorts_last():
    assert subtitle_sort_key(track("English (Whatever)"))[2] == \
        subtitle_sort_key(track("English (Nonsense)"))[2]
    assert subtitle_sort_key(track("English (Whatever)"))[2] > \
        subtitle_sort_key(track("English (Signs)"))[2]


def test_the_label_stays_the_tiebreak():
    assert subtitle_sort_key(track("English (CC) (2)"))[3] == "English (CC) (2)"


def test_extended_tracks_group_below_the_normal_cut():
    assert order([
        "English (EXT, CC) (2)",
        "English (EXT)",
        "English (CC)",
        "English (CC) (2)",
        "English (EXT, CC)",
    ]) == [
        "English (CC)",
        "English (CC) (2)",
        "English (EXT)",
        "English (EXT, CC)",
        "English (EXT, CC) (2)",
    ]


def test_language_still_outranks_everything():
    out = [t["label"] for t in sorted(
        [track("English (EXT)", "eng"), track("Arabic", "ara")],
        key=subtitle_sort_key)]
    assert out == ["Arabic", "English (EXT)"]
