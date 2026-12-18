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
    assert "Effector junk" not in out
    assert "Layer junk" not in out
    assert "m 0 0 l 9 9" not in out
    assert st["dropped"]["effector"] == 1
    assert st["dropped"]["effect-layer"] == 1
    assert st["dropped"]["drawing"] == 1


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
LYR = [{"start_ms": 0, "end_ms": 2000, "text": "first line"},
       {"start_ms": 2000, "end_ms": 4000, "text": "second\nline"}]


def test_lyrics_need_a_marker():
    out, _, st = filter_ass(build(["Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n"]),
                            op_dialogues=LYR)
    assert st["lyrics"] == 0
    assert "OnePaceLyrics" not in out


def test_lyrics_are_offset_from_the_marker():
    out, _, st = filter_ass(build([OP_MARKER,
                                   "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n"]),
                            op_dialogues=LYR)
    assert st["lyrics"] == 2
    assert "Style: OnePaceLyrics," in out
    assert "Dialogue: 0,0:00:30.00,0:00:32.00,OnePaceLyrics,,0,0,0,,first line" in out


def test_ed_marker_offsets_the_ending():
    out, _, st = filter_ass(build([ED_MARKER,
                                   "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n"]),
                            ed_dialogues=LYR)
    assert st["lyrics"] == 2
    assert "0:20:00.00,0:20:02.00,OnePaceLyrics" in out


def test_lyric_newlines_become_ass_breaks():
    out, _, _ = filter_ass(build([OP_MARKER,
                                  "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n"]),
                           op_dialogues=LYR)
    assert "second\\Nline" in out
    assert "second\nline" not in out


def test_lyric_braces_cannot_become_override_tags():
    out, _, _ = filter_ass(build([OP_MARKER,
                                  "Dialogue: 0,0:01:00.00,0:01:02.00,Main,,0,0,0,,Hi\n"]),
                           op_dialogues=[{"start_ms": 0, "end_ms": 1000, "text": "{\\fs200}big"}])
    assert "{\\fs200}big" not in out
    assert "(\\fs200)big" in out


def test_brand_steps_aside_for_lyrics_in_its_window():
    early = [{"start_ms": 0, "end_ms": 4000, "text": "sings"}]
    marker = "Comment: 0,0:00:02.00,0:00:02.05,Main,op,0,0,0,,{OP}\n"
    _, _, st = filter_ass(build([marker,
                                 "Dialogue: 0,0:05:00.00,0:05:02.00,Main,,0,0,0,,Hi\n"]),
                          op_dialogues=early)
    assert st["lyrics"] == 1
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


def _with_font_index(entries):
    """Point the shared font index at a known set, and restore it afterwards."""
    from src.convert import fonts
    saved = dict(fonts._INDEX)
    fonts._INDEX.clear()
    fonts.build_index([{"type": "blob", "path": e, "sha": "x"} for e in entries])
    return fonts, saved


def test_karaoke_is_kept_when_its_font_is_published():
    fonts, saved = _with_font_index(["main/Other/Common Fonts/Duality.ttf"])
    try:
        out, _, st = run([
            "Dialogue: 0,0:01:00.00,0:01:02.00,Karaoke,,0,0,0,,{\\k25}ka\n",
        ])
        assert "{\\k25}ka" in out
        assert "k-tag" not in st["dropped"]
        assert st["karaoke"] == 1
    finally:
        fonts._INDEX.clear(); fonts._INDEX.update(saved)


def test_karaoke_is_dropped_when_its_font_is_missing():
    fonts, saved = _with_font_index(["main/Other/Common Fonts/Something Else.ttf"])
    try:
        out, _, st = run([
            "Dialogue: 0,0:01:00.00,0:01:02.00,Karaoke,,0,0,0,,{\\k25}ka\n",
        ])
        assert "{\\k25}ka" not in out
        assert st["dropped"]["k-tag"] == 1
        assert st["karaoke"] == 0
    finally:
        fonts._INDEX.clear(); fonts._INDEX.update(saved)


def test_kept_karaoke_suppresses_the_template_lyrics():
    fonts, saved = _with_font_index(["main/Other/Common Fonts/Duality.ttf"])
    try:
        src = (HEAD
               + "Comment: 0,0:01:00.00,0:01:00.00,Main,op,0,0,0,,\n"
               + "Dialogue: 0,0:01:01.00,0:01:03.00,Karaoke,,0,0,0,,{\\k25}ka\n")
        out, _, st = filter_ass(src, op_dialogues=[{"text": "Template lyric",
                                                   "start": 0, "end": 2000}])
        assert st["karaoke"] == 1
        assert st["lyrics"] == 0
        assert "Template lyric" not in out
    finally:
        fonts._INDEX.clear(); fonts._INDEX.update(saved)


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
    assert "Comment: 0,0:03:12.14" in out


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


def test_the_templaters_own_dialogue_does_not_block_promotion():
    # the per-character fx covers the whole song but is dropped a moment later
    out, _, st = promo([
        "Dialogue: 0,0:03:12.00,0:03:16.00,Karaoke,,0,0,0,fx,"
        "{\\pos(100,20)\\t(0,100,\\fscx120)}H\n",
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,"
        "{\\k34}Hashiridase\n",
    ])
    assert st["promoted"] == 1
    assert "Hashiridase" in out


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
    assert out.count("grow much stronger") == 3
    assert out.count("Dialogue: 0,0:02:13.14") == 1


def test_a_refrain_sung_twice_is_promoted_twice():
    out, _, st = promo([
        "Comment: 0,0:02:13.14,0:02:15.00,Translation,,0,0,0,karaoke,sail on\n",
        "Comment: 0,0:03:40.00,0:03:42.00,Translation,,0,0,0,karaoke,sail on\n",
    ])
    assert st["promoted"] == 2


def test_promotion_is_skipped_when_the_font_is_unservable():
    out, _, st = promo([
        "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,{\\k34}Ha\n",
    ], index=("main/Other/Common Fonts/Something Else.ttf",))
    assert st["promoted"] == 0
    assert "Dialogue: 0,0:03:12.14" not in out


def test_a_promoted_line_suppresses_the_template_lyrics():
    from src.convert import fonts
    saved = dict(fonts._INDEX)
    fonts.build_index([{"path": "main/Other/Common Fonts/Duality.ttf"}])
    try:
        src = (PROMO_HEAD
               + "Comment: 0,0:03:10.00,0:03:10.00,Main,op,0,0,0,,\n"
               + "Comment: 0,0:03:12.14,0:03:15.14,Karaoke,,0,0,0,karaoke,"
                 "{\\k34}Hashiridase\n")
        out, _, st = filter_ass(src, op_dialogues=[{"text": "Template lyric",
                                                   "start": 0, "end": 2000}])
        assert st["promoted"] == 1
        assert st["lyrics"] == 0
        assert "Template lyric" not in out
    finally:
        fonts._INDEX.clear(); fonts._INDEX.update(saved)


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
