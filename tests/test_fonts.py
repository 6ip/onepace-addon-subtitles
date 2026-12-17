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
