from src import opening
from src.properties import parse_properties_rules

RULES = parse_properties_rules("""
zou_*.OP=Other/Opening/A/A.ass
zou_*.OP_endub=Other/Opening/A/A en dub.ass
wci_*.OP=Other/Opening/B/B.ass
zou_*.OP_ar=Other/Opening/A/a AR.ass
""")


def test_a_dub_takes_its_own_theme_where_there_is_one():
    assert opening.get_op_ed_paths("zou", 1, "eng", RULES)[0].endswith("A.ass")
    assert opening.get_op_ed_paths("zou", 1, "eng", RULES, True)[0].endswith("A en dub.ass")
    assert opening.get_op_ed_paths("wci", 1, "eng", RULES, True)[0].endswith("B.ass")


def _with_tree(paths, read):
    saved = dict(opening._ASS_PATH_INDEX), opening.fetch_op_ed, dict(opening._THEMES)
    opening._ASS_PATH_INDEX.clear()
    opening._ASS_PATH_INDEX.update({p.lower(): p for p in paths})
    opening._THEMES.clear()
    opening.fetch_op_ed = read
    return saved


def _restore(saved):
    opening._ASS_PATH_INDEX.clear(); opening._ASS_PATH_INDEX.update(saved[0])
    opening.fetch_op_ed = saved[1]
    opening._THEMES.clear(); opening._THEMES.update(saved[2])


def test_a_theme_is_found_whatever_its_case_and_absent_ones_are_none():
    saved = _with_tree(["Other/Opening/A/A ar.ass"], lambda p: "[Events]\n")
    try:
        assert opening.theme_path("Other/Opening/A/a AR.ass") == "main/Other/Opening/A/A ar.ass"
        assert opening.load_theme("Other/Opening/A/a AR.ass", "ara") is not None
        assert opening.load_theme("Other/Opening/Z/Z.ass", "ara") is None
        assert opening.load_theme(None, "ara") is None
    finally:
        _restore(saved)


def test_a_theme_that_exists_but_cannot_be_read_is_an_error():
    saved = _with_tree(["Other/Opening/A/A ar.ass"], lambda p: None)
    try:
        opening.load_theme("Other/Opening/A/A ar.ass", "ara")
    except RuntimeError:
        return
    finally:
        _restore(saved)
    assert False, "a failed read must not pass for a missing theme"
