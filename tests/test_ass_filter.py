import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convert.ass_filter import filter_ass, BRAND_FONT, BRAND_TEXT

HEAD = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Main,Impress BT Pace,80,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,10,10,20,1
Style: Narrator,Impress BT Pace,80,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,8,10,10,20,1
Style: Karaoke,Duality,80,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,10,10,20,1
Style: Unused,Azuki,80,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,3,0,2,10,10,20,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""


def build(events):
    return HEAD + "".join(events)


def run(events):
    return filter_ass(build(events))


def families(fonts):
    return {f for f, _, _ in fonts}


def test_drops_the_bulk_keeps_dialogue():
    out, fonts, st = run([
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Real line\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Karaoke,,0,0,0,,{\\k25}ka\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,fx,Effector junk\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,mask,0,0,0,,Layer junk\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,{\\p1}m 0 0 l 9 9\n",
    ])
    assert "Real line" in out
    assert "{\\k25}ka" not in out
    assert "Effector junk" not in out
    assert "Layer junk" not in out
    assert "m 0 0 l 9 9" not in out
    assert st["dropped"] == {"k-tag": 1, "effector": 1, "effect-layer": 1, "drawing": 1}


def test_prunes_unused_styles_and_their_fonts():
    out, fonts, st = run(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hello\n"])
    assert "Style: Unused," not in out
    assert "Azuki" not in families(fonts)
    assert "Impress BT Pace" in families(fonts)
    assert st["styles_pruned"] >= 2


def test_brand_font_is_always_listed():
    _, fonts, _ = run(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hello\n"])
    assert BRAND_FONT in families(fonts)


def test_brand_takes_top_centre_when_free():
    _, _, st = run(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hello\n"])
    assert st["slot"] == 8


def test_brand_avoids_an8_dialogue():
    _, _, st = run(["Dialogue: 0,0:00:02.00,0:00:05.00,Narrator,,0,0,0,,Top line\n"])
    assert st["slot"] == 9


def test_brand_respects_pos_over_alignment():
    # Main is alignment 2, but \pos puts this line top-centre
    _, _, st = run(["Dialogue: 0,0:00:02.00,0:00:05.00,Main,,0,0,0,,{\\pos(960,80)}Sign\n"])
    assert st["slot"] == 9


def test_warning_is_rewritten_not_duplicated():
    out, _, st = run([
        "Dialogue: 0,0:00:00.00,0:00:09.99,Main,,0,0,0,,"
        "{\\org(0,0)\\fscx0\\fscy0\\clip(0,0,0,0)}Please use mpv: https://mpv.io\n",
    ])
    assert st["warning"] == "rewritten"
    assert "mpv.io" not in out
    assert "Style ASS subtitles" in out
    assert out.count("Style ASS subtitles") == 1


def test_warning_is_injected_when_absent():
    out, _, st = run(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hello\n"])
    assert st["warning"] == "injected"
    assert "\\clip(0,0,0,0)" in out
    assert "Style ASS subtitles" in out


def test_brand_line_is_present_once():
    out, _, _ = run(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hello\n"])
    assert out.count(BRAND_TEXT) == 2  # the marker, plus the injected warning


def test_output_keeps_the_script_header():
    out, _, _ = run(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hello\n"])
    assert "PlayResX: 1920" in out
    assert "[V4+ Styles]" in out
    assert "[Events]" in out
    assert out.index("[V4+ Styles]") < out.index("[Events]")


def test_style_weight_flags_reach_the_font_list():
    _, fonts, _ = run([
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hello\n",
    ])
    byname = {f: (b, i) for f, b, i in fonts}
    assert byname["Impress BT Pace"] == (False, False)
    assert byname[BRAND_FONT][0] is True


def test_inline_fn_is_collected():
    _, fonts, _ = run([
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,{\\fnOP_SKULL}Sign\n",
    ])
    assert "OP_SKULL" in families(fonts)
