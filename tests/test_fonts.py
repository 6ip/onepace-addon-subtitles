import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convert import fonts

TREE = [{"path": p} for p in [
    "main/Other/Common Fonts/Impress BT.TTF",
    "main/Other/Common Fonts/Impress_BT_Pace_Regular.ttf",
    "main/Other/Common Fonts/ImpressBT-Pace-Italics.ttf",
    "main/Other/Common Fonts/FOT_Greco_Std_DB_Strp.otf",
    "main/Other/Common Fonts/M+1c.ttf",
    "main/Other/Common Fonts/Duality.ttf",
    "main/Other/Arabic Fonts/Bahij Nassim.ttf",
    "main/Other/Arabic Fonts/Bahij Nassim Bold.ttf",
    "main/Other/Arabic Fonts/Dubai Bold.ttf",
    "main/Other/Arabic Fonts/Dubai Medium.ttf",
    "main/Other/Chinese Fonts/迷你简粗圆.ttf",
    "main/01 Romance Dawn/01/romancedawn 01 en.ass",
]]


def setup():
    fonts.build_index(TREE)


def name(path):
    return path.rsplit("/", 1)[-1] if path else None


def test_index_skips_non_fonts():
    setup()
    assert fonts.resolve("romancedawn 01 en") is None


def test_exact_match_wins_for_regular():
    setup()
    assert name(fonts.resolve("Bahij Nassim")) == "Bahij Nassim.ttf"


def test_bold_prefers_the_bold_file():
    setup()
    assert name(fonts.resolve("Bahij Nassim", bold=True)) == "Bahij Nassim Bold.ttf"


def test_a_longer_family_is_not_truncated_to_a_shorter_file():
    setup()
    assert name(fonts.resolve("Impress BT Pace")) == "Impress_BT_Pace_Regular.ttf"
    assert name(fonts.resolve("Impress BT")) == "Impress BT.TTF"


def test_italic_flag_picks_the_italic_file():
    setup()
    assert name(fonts.resolve("Impress BT Pace", italic=True)) == "ImpressBT-Pace-Italics.ttf"


def test_weight_requested_but_absent_falls_back():
    setup()
    assert name(fonts.resolve("M+ 1c", bold=True)) == "M+1c.ttf"


def test_weight_chosen_among_siblings():
    setup()
    assert name(fonts.resolve("Dubai", bold=True)) == "Dubai Bold.ttf"


def test_non_ascii_filenames_do_not_match_everything():
    setup()
    assert fonts.resolve("Arabic Style") is None


def test_urls_are_quoted_and_baseline_appended():
    setup()
    urls, missing = fonts.urls_for([("Dubai", True, False)])
    assert urls[0].endswith("/main/Other/Arabic%20Fonts/Dubai%20Bold.ttf")
    assert any(u.endswith("Duality.ttf") for u in urls)
    assert any(u.endswith("FOT_Greco_Std_DB_Strp.otf") for u in urls)


def test_urls_deduplicate():
    setup()
    urls, _ = fonts.urls_for([("Duality", False, False), ("Duality", True, False)])
    assert len([u for u in urls if u.endswith("Duality.ttf")]) == 1


def test_unresolved_is_reported():
    setup()
    _, missing = fonts.urls_for([("Arabic Style", False, False)])
    assert missing == ["Arabic Style"]


# --- the offline internal-name map ---------------------------------------

def _with_names(names, tree=None):
    """Run with a given internal-name map in place, then restore."""
    import contextlib

    @contextlib.contextmanager
    def ctx():
        saved_names = dict(fonts._NAMES)
        saved_index = dict(fonts._INDEX)
        try:
            fonts.build_index(tree if tree is not None else TREE)
            fonts._NAMES.clear()
            fonts._NAMES.update(names)
            yield
        finally:
            fonts._NAMES.clear()
            fonts._NAMES.update(saved_names)
            fonts._INDEX.clear()
            fonts._INDEX.update(saved_index)
    return ctx()


def test_internal_name_resolves_an_8_3_filename():
    # SHOWG.TTF carries no hint of the family it declares.
    tree = TREE + [{"path": "main/Other/Spanish Fonts/SHOWG.TTF"}]
    with _with_names({"showcardgothic": ["main/Other/Spanish Fonts/SHOWG.TTF"]}, tree):
        assert name(fonts.resolve("Showcard Gothic")) == "SHOWG.TTF"


def test_filename_still_wins_over_the_name_map():
    # The filename index is exact; the map must not override it.
    with _with_names({"impressbtpace": ["main/Other/Common Fonts/Duality.ttf"]}):
        assert name(fonts.resolve("Impress BT Pace")) == "Impress_BT_Pace_Regular.ttf"


def test_name_map_does_not_invent_a_font():
    with _with_names({"showcardgothic": ["main/Other/Spanish Fonts/SHOWG.TTF"]}):
        assert fonts.resolve("Candara") is None


def test_a_moved_font_is_dropped_from_the_map():
    # The map is committed, so an upstream move must not leave a dead URL behind.
    import io, json, tempfile, os as _os
    payload = {"names": {"gone": ["main/Other/Common Fonts/NotHere.ttf"],
                         "duality": ["main/Other/Common Fonts/Duality.ttf"]}}
    fd, tmp = tempfile.mkstemp(suffix=".json")
    with io.open(fd, "w", encoding="utf-8") as fh:
        json.dump(payload, fh)
    saved = fonts.FONT_NAMES_FILE
    try:
        fonts.FONT_NAMES_FILE = tmp
        fonts.build_index(TREE)
        assert "gone" not in fonts._NAMES
        assert "duality" in fonts._NAMES
    finally:
        fonts.FONT_NAMES_FILE = saved
        _os.unlink(tmp)
        fonts.build_index(TREE)


def test_missing_map_is_not_an_error():
    import os as _os
    saved = fonts.FONT_NAMES_FILE
    try:
        fonts.FONT_NAMES_FILE = _os.path.join(_os.path.dirname(__file__), "nope.json")
        fonts.build_index(TREE)
        assert fonts.index_names() == 0
        assert name(fonts.resolve("Impress BT Pace")) == "Impress_BT_Pace_Regular.ttf"
    finally:
        fonts.FONT_NAMES_FILE = saved
        fonts.build_index(TREE)
