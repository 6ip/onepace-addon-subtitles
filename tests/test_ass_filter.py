import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convert.ass_filter import filter_ass, BRAND_FONT, BRAND_TEXT
from src.convert.theme import Theme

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


def test_nothing_drawable_is_dropped():
    lines = [
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Real line\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Karaoke,,0,0,0,,{\\k25}ka\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,fx,Effector line\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,mask,0,0,0,,Layer line\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,{\\p1}m 0 0 l 9 9\n",
    ]
    out, _, _ = run(lines)
    for line in lines:
        assert line in out


def test_comments_are_left_out():
    out, _, st = run([
        "Comment: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,a note to the editor\n",
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Real line\n",
    ])
    assert "a note to the editor" not in out
    assert st["comments"] == 1


def test_an_odd_line_separator_does_not_split_a_line():
    out, _, _ = run(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,one\u2028two\n"])
    assert "one\u2028two\n" in out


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


OP_MARKER = "Comment: 0,0:00:30.00,0:00:30.05,Main,op,0,0,0,,{OP}\n"
ED_MARKER = "Comment: 0,0:20:00.00,0:20:00.05,Main,ed,0,0,0,,{ED}\n"
HI = "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n"


def theme(events, res=("1920", "1080"), styles="", plain=None):
    """A theme whose sync line sits at ten seconds."""
    head = HEAD.replace("PlayResX: 1920", "PlayResX: " + res[0]).replace(
        "PlayResY: 1080", "PlayResY: " + res[1]).replace("[Events]", styles + "[Events]")
    return Theme(head + "Comment: 0,0:00:10.00,0:00:10.05,Main,sync,0,0,0,,\n"
                 + "".join(events), plain)


SONG = "Dialogue: 3,0:00:11.00,0:00:13.50,Karaoke,,0,0,0,fx,{\\k25}ka\n"
SHAPE = "Dialogue: 4,0:00:12.00,0:00:13.00,Karaoke,,0,0,0,fx,{\\p1}m 0 0 l 9 9\n"


def test_a_theme_needs_a_marker():
    out, _, st = filter_ass(build([HI]), op=theme([SONG]))
    assert st["merged"] == 0
    assert "}ka" not in out


def test_a_theme_is_merged_whole_at_the_marker():
    out, _, st = filter_ass(build([OP_MARKER, HI]), op=theme([SONG, SHAPE]))
    assert st["merged"] == 1
    assert "Dialogue: 3,0:00:31.00,0:00:33.50,Karaoke,,0,0,0,fx,{\\k25}ka\n" in out
    assert "Dialogue: 4,0:00:32.00,0:00:33.00,Karaoke,,0,0,0,fx,{\\p1}m 0 0 l 9 9\n" in out
    assert out.count("Style: Karaoke,") == 1


def test_an_ending_uses_its_own_marker():
    out, _, st = filter_ass(build([ED_MARKER, HI]), ed=theme([SONG]))
    assert st["merged"] == 1
    assert "Dialogue: 3,0:20:01.00,0:20:03.50,Karaoke" in out


def test_a_theme_style_that_clashes_is_renamed():
    src = build([OP_MARKER, HI,
                 "Dialogue: 0,0:02:00.00,0:02:01.00,Karaoke,,0,0,0,,sign\n"])
    clash = theme([SONG, "Dialogue: 0,0:00:11.00,0:00:12.00,Karaoke,,0,0,0,,"
                         "a{\\rKaraoke}b\n"])
    clash.styles["Karaoke"] = clash.styles["Karaoke"].replace("Duality,80", "Duality,99")
    out, _, _ = filter_ass(src, op=clash)
    assert "Style: Karaoke,Duality,80" in out
    assert "Style: Karaoke OP,Duality,99" in out
    assert "0:00:31.00,0:00:33.50,Karaoke OP," in out
    assert "a{\\rKaraoke OP}b" in out
    assert "0:02:00.00,0:02:01.00,Karaoke," in out


def test_an_episode_that_draws_its_own_song_gets_no_theme():
    own = "Dialogue: 0,0:00:32.00,0:00:33.00,Opening-Karaoke,,0,0,0,,own\n"
    out, _, st = filter_ass(build([OP_MARKER, own, HI]), op=theme([SONG]))
    assert st["merged"] == 0
    assert "own" in out and "}ka" not in out


def test_an_ending_the_episode_draws_itself_gets_no_theme():
    own = "Dialogue: 0,0:20:02.00,0:20:03.00,Ending-Fish,,0,0,0,,own\n"
    _, _, st = filter_ass(build([ED_MARKER, own, HI]), ed=theme([SONG]))
    assert st["merged"] == 0


def test_a_line_in_both_the_episode_and_the_theme_is_shown_once():
    here = "Dialogue: 0,0:00:31.10,0:00:33.50,Main,,0,0,0,,These ideals shall not vanish\n"
    line = "Dialogue: 0,0:00:11.00,0:00:13.50,Karaoke,,0,0,0,,{\\b1}These ideals shall not vanish\n"
    later = line.replace("0:00:11.00,0:00:13.50", "0:00:21.00,0:00:23.50")
    out, _, st = filter_ass(build([OP_MARKER, here, HI]), op=theme([line, SONG, later]))
    assert st["merged"] == 1
    assert out.count("These ideals shall not vanish") == 2
    assert "0:00:41.00,0:00:43.50,Karaoke" in out


def test_a_sign_during_the_opening_does_not_block_the_theme():
    sign = "Dialogue: 0,0:00:32.00,0:00:33.00,Main,,0,0,0,fx,{\\k9}credit\n"
    _, _, st = filter_ass(build([OP_MARKER, sign, HI]), op=theme([SONG]))
    assert st["merged"] == 1


def test_a_theme_drawn_for_another_canvas_falls_back_to_text():
    plain = lambda: [{"start_ms": 0, "end_ms": 2000, "text": "first\nline {x}"}]
    out, _, st = filter_ass(build([OP_MARKER, HI]),
                            op=theme([SONG], res=("640", "480"), plain=plain))
    assert st["merged"] == 0 and st["lyrics"] == 1
    assert ("Dialogue: 0,0:00:30.00,0:00:32.00,OnePaceLyrics,,0,0,0,,"
            "first\\Nline (x)\n") in out


def test_dialogue_is_raised_above_the_typesetting():
    lines = ["Dialogue: 2,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n",
             "Dialogue: 2,0:01:00.00,0:01:02.00,Karaoke,,0,0,0,,sign\n"]
    out, _, _ = filter_ass(build(lines), raise_dialogue=True)
    assert "Dialogue: 52,0:01:00.00,0:01:02.00,Main" in out
    assert "Dialogue: 2,0:01:00.00,0:01:02.00,Karaoke" in out
    out, _, _ = filter_ass(build(lines))
    assert "Dialogue: 2,0:01:00.00,0:01:02.00,Main" in out


def test_brand_steps_aside_for_a_theme_in_its_window():
    marker = "Comment: 0,0:00:02.00,0:00:02.05,Main,op,0,0,0,,{OP}\n"
    top = SONG.replace("{\\k25}", "{\\an8}")
    _, _, st = filter_ass(build([marker, HI]), op=theme([top]))
    assert st["slot"] == 9


def test_families_in_reads_a_built_file_back():
    out, fonts_before, _ = run([
        "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,{\\fnOP_SKULL}Sign\n",
    ])
    from src.convert.ass_filter import families_in
    assert families_in(out) == fonts_before


def test_build_resolves_urls_and_survives_a_round_trip():
    import io as _io
    import os as _os
    import tempfile
    from src.convert import fonts as _fonts
    from src.convert.ass_filter import build, font_urls_for_file
    _fonts.build_index([{"path": p} for p in [
        "main/Other/Common Fonts/Impress_BT_Pace_Regular.ttf",
        "main/Other/Common Fonts/Duality.ttf",
        "main/Other/Common Fonts/FOT_Greco_Std_DB_Strp.otf",
        "main/Other/Arabic Fonts/Bahij Nassim.ttf",
    ]])
    out, urls, st = build(HEAD + "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n")
    assert urls and all(u.startswith("https://raw.githubusercontent.com/") for u in urls)
    fd, path = tempfile.mkstemp(suffix=".ass")
    _os.close(fd)
    try:
        _io.open(path, "w", encoding="utf-8").write(out)
        assert font_urls_for_file(path) == urls
    finally:
        _os.remove(path)


def test_concatenated_script_emits_each_section_once():
    src = (HEAD
           + "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,First\n"
           + "\n[V4+ Styles]\n"
           + "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour,"
             " OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut,"
             " ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow,"
             " Alignment, MarginL, MarginR, MarginV, Encoding\n"
           + "Style: Main,Arial,48,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
             "0,0,0,0,100,100,0,0,1,2,0,2,10,10,10,1\n"
           + "\n[Events]\n"
           + "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV,"
             " Effect, Text\n"
           + "Dialogue: 0,0:02:00.00,0:02:02.00,Main,,0,0,0,,Second\n")
    out, _, _ = filter_ass(src)
    assert out.count("[Events]") == 1
    assert out.count("[V4+ Styles]") == 1
    for line in ("First", "Second"):
        assert sum(1 for l in out.splitlines()
                   if l.startswith("Dialogue:") and l.endswith(line)) == 1, line
    assert sum(1 for l in out.splitlines()
               if l.startswith("Dialogue:") and ",OnePaceAddon," in l) == 1
    assert sum(1 for l in out.splitlines() if l.startswith("Style: OnePaceAddon")) == 1


def test_a_repeated_section_header_is_not_emitted_twice():
    src = HEAD.replace("[V4+ Styles]\n", "[V4+ Styles]\n[V4+ Styles]\n", 1) \
              + "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Only\n"
    out, _, _ = filter_ass(src)
    assert out.count("[V4+ Styles]") == 1
    assert out.count("[Events]") == 1
    assert sum(1 for l in out.splitlines() if l.startswith("Style: Main,")) == 1
    assert sum(1 for l in out.splitlines()
               if l.startswith("Dialogue:") and l.endswith("Only")) == 1


# --- promoting the song lines upstream left as comments -----------------

PROMO_HEAD = HEAD.replace(
    "Style: Unused,Azuki",
    "Style: Translation,Duality,70,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
    "0,0,0,0,100,100,0,0,1,3,0,2,10,10,20,1\n"
    "Style: Kanji,Duality,70,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
    "0,0,0,0,100,100,0,0,1,3,0,8,10,10,20,1\n"
    "Style: OP13-Credits,Duality,28,&H00FFFFFF,&H000000FF,&H00000000,&H00000000,"
    "0,0,0,0,100,100,0,0,1,3,0,7,10,10,20,1\n"
    "Style: Unused,Azuki")


def promo(events, index=("main/Other/Common Fonts/Duality.ttf",)):
    from src.convert import fonts
    saved = dict(fonts._INDEX)
    fonts.build_index([{"path": p} for p in index])
    try:
        return filter_ass(PROMO_HEAD + "".join(events))
    finally:
        fonts._INDEX.clear(); fonts._INDEX.update(saved)


def test_a_song_comment_is_promoted():
    out, _, st = promo([
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,"
        "{\\k34}Ha{\\k11}shi{\\k48}ri{\\k16}da{\\k10}se\n",
    ])
    assert st["promoted"] == 1
    assert "Dialogue: 0,0:03:12.14,0:03:15.14,Karaoke" in out
    assert "Comment: 0,0:03:12.14" not in out


def test_a_tiled_song_comment_is_left_alone():
    # \pos means the templater split the line into per-syllable fragments
    out, _, st = promo([
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,"
        "{\\pos(940,20)}ALL\n",
    ])
    assert st["promoted"] == 0
    assert "}ALL" not in out


def test_a_line_reference_is_left_alone():
    out, _, st = promo([
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,{=97}OF\n",
    ])
    assert st["promoted"] == 0


def test_furigana_markup_is_never_promoted():
    # the Kanji track carries the templater's own furigana syntax
    out, _, st = promo([
        "Comment: 0,0:03:12.14,0:03:15.14,Kanji,,0,0,0,karaoke,"
        "{\\k34}\u8d70\uff5c\u306f{\\k48}#\uff5c\u3057\n",
    ])
    assert st["promoted"] == 0


def test_another_groups_credits_are_never_promoted():
    out, _, st = promo([
        "Comment: 0,0:00:25.37,0:00:30.41,OP13-Credits,,0,0,0,,Translation  Yibis Gaijin\n",
    ])
    assert st["promoted"] == 0
    assert "Dialogue: 0,0:00:25.37" not in out


def test_a_song_comment_under_real_dialogue_is_left_alone():
    out, _, st = promo([
        "Dialogue: 0,0:03:12.00,0:03:16.00,Main,,0,0,0,,Already on screen\n",
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,{\\k34}Ha\n",
    ])
    assert st["promoted"] == 0


def test_kept_karaoke_blocks_promotion():
    # the generated syllables are drawn now, so the whole line would double them
    out, _, st = promo([
        "Dialogue: 0,0:03:12.00,0:03:16.00,Karaoke,,0,0,0,fx,"
        "{\\pos(100,20)\\t(0,100,\\fscx120)}H\n",
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,"
        "{\\k34}Hashiridase\n",
    ])
    assert st["promoted"] == 0
    assert "Hashiridase" not in out


def test_a_repeated_song_comment_is_promoted_once():
    # concatenated Final Subs repeat whole sections
    line = ("Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,"
            "{\\k34}Hashiridase\n")
    out, _, st = promo([line, line])
    assert st["promoted"] == 1
    assert out.count("Dialogue: 0,0:03:12.14") == 1


def test_colour_layers_of_one_lyric_are_promoted_once():
    out, _, st = promo([
        "Comment: 0,0:02:13.14,0:02:23.83,Translation,,0,0,0,karaoke,grow much stronger\n",
        "Comment: 0,0:02:14.02,0:02:23.83,Translation Dark,,0,0,0,karaoke,grow much stronger\n",
        "Comment: 0,0:02:15.02,0:02:23.83,Translation Red,,0,0,0,karaoke,grow much stronger\n",
    ])
    assert st["promoted"] == 1
    assert out.count("grow much stronger") == 1
    assert out.count("Dialogue: 0,0:02:13.14") == 1


def test_a_refrain_sung_twice_is_promoted_twice():
    out, _, st = promo([
        "Comment: 0,0:02:13.14,0:02:15.00,Translation,,0,0,0,karaoke,sail on\n",
        "Comment: 0,0:03:40.00,0:03:42.00,Translation,,0,0,0,karaoke,sail on\n",
    ])
    assert st["promoted"] == 2


def test_a_merged_theme_blocks_promotion_under_it():
    out, _, st = filter_ass(build([
        OP_MARKER, HI,
        "Comment: 0,0:00:31.50,0:00:33.00,Karaoke,,0,0,0,karaoke,{\\k34}Hashiridase\n",
    ]), op=theme([SONG]))
    assert st["merged"] == 1 and st["promoted"] == 0
    assert "Hashiridase" not in out


def test_a_templater_directive_is_never_promoted():
    # Aegisub declares itself in Effect: code / template / mixin / once
    out, _, st = promo([
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,code once,"
        "{\\k34}fx12()\n",
        "Comment: 0,0:03:16.00,0:03:18.00,Karaoke,,0,0,0,mixin syl t_actor petals,"
        "{\\k34}spark\n",
    ])
    assert st["promoted"] == 0


def test_exclamation_marks_do_not_look_like_template_code():
    # "!...!" is the templater's inline Lua, but a lyric may hold two of them
    out, _, st = promo([
        "Comment: 0,0:03:12.14,0:03:15.14,Translation,,0,0,0,karaoke,"
        "grow, grow and grow much stronger! (Yeah!)\n",
    ])
    assert st["promoted"] == 1
    assert "grow much stronger! (Yeah!)" in out
