import os
import sys
import urllib.error
from unittest import mock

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
        with _bare_local():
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


def _bare_local():
    """Point the self-hosted font folder and alias file at empty temporaries."""
    import contextlib, io as _io, os as _os, shutil, tempfile

    @contextlib.contextmanager
    def ctx():
        tmpdir = tempfile.mkdtemp()
        fd, tmpalias = tempfile.mkstemp(suffix=".json")
        saved = (fonts.LOCAL_FONTS_DIR, fonts.FONT_ALIASES_FILE)
        try:
            with _io.open(fd, "w", encoding="utf-8") as fh:
                fh.write("{}")
            fonts.LOCAL_FONTS_DIR = tmpdir
            fonts.FONT_ALIASES_FILE = tmpalias
            yield
        finally:
            fonts.LOCAL_FONTS_DIR, fonts.FONT_ALIASES_FILE = saved
            shutil.rmtree(tmpdir, ignore_errors=True)
            _os.unlink(tmpalias)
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


# --- self-hosted fonts and substitutions --------------------------------

def _with_local(files=(), aliases=None, tree=None):
    """Run against a temporary meta/fonts and alias file, then restore."""
    import contextlib, io as _io, json as _json, os as _os, shutil, tempfile

    @contextlib.contextmanager
    def ctx():
        tmpdir = tempfile.mkdtemp()
        fd, tmpalias = tempfile.mkstemp(suffix=".json")
        saved = (fonts.LOCAL_FONTS_DIR, fonts.FONT_ALIASES_FILE,
                 fonts.FONT_NAMES_FILE,
                 dict(fonts._INDEX), dict(fonts._NAMES), dict(fonts._LOCAL),
                 dict(fonts._ALIAS))
        try:
            for name in files:
                with _io.open(_os.path.join(tmpdir, name), "wb") as fh:
                    fh.write(b"\x00")
            with _io.open(fd, "w", encoding="utf-8") as fh:
                _json.dump(aliases or {}, fh)
            fonts.LOCAL_FONTS_DIR = tmpdir
            fonts.FONT_ALIASES_FILE = tmpalias
            # the committed map names the real files and is checked first
            fonts.FONT_NAMES_FILE = _os.path.join(tmpdir, "no-such-map.json")
            fonts.build_index(tree if tree is not None else TREE)
            yield
        finally:
            (fonts.LOCAL_FONTS_DIR, fonts.FONT_ALIASES_FILE,
             fonts.FONT_NAMES_FILE,
             idx, nms, loc, als) = saved
            for store, old in ((fonts._INDEX, idx), (fonts._NAMES, nms),
                               (fonts._LOCAL, loc), (fonts._ALIAS, als)):
                store.clear()
                store.update(old)
            shutil.rmtree(tmpdir, ignore_errors=True)
            _os.unlink(tmpalias)
    return ctx()


def test_a_local_font_resolves_when_upstream_has_none():
    with _with_local(["Open Sans Semibold.ttf"]):
        assert fonts.resolve("Open Sans Semibold") == "meta/fonts/Open Sans Semibold.ttf"


def test_upstream_wins_over_a_local_copy():
    # a local file must never shadow a font One Pace already publishes
    with _with_local(["Impress BT Pace.ttf"]):
        assert name(fonts.resolve("Impress BT Pace")) == "Impress_BT_Pace_Regular.ttf"


def test_a_local_font_gets_the_pages_url():
    with _with_local(["#44 Font.ttf"]):
        url = fonts.url_for(fonts.resolve("#44 Font"))
    assert url.startswith(fonts.LOCAL_FONTS_URL)
    assert url.endswith("%2344%20Font.ttf")


def test_an_alias_serves_a_substitute():
    with _with_local(["Carlito.ttf"], {"Calibri": "Carlito"}):
        assert fonts.resolve("Calibri") == "meta/fonts/Carlito.ttf"


def test_an_alias_to_something_absent_still_fails():
    with _with_local([], {"Calibri": "Carlito"}):
        assert fonts.resolve("Calibri") is None


def test_an_alias_cannot_point_at_itself():
    with _with_local(["Carlito.ttf"], {"Carlito": "Carlito"}):
        assert fonts.index_aliases() == 0


def test_check_reads_local_fonts_off_disk():
    # over HTTP they 404 until the push, so the build must not fail on them
    with _with_local(["Open Sans Semibold.ttf"]):
        good = fonts.url_for("meta/fonts/Open Sans Semibold.ttf")
        gone = fonts.url_for("meta/fonts/Nope.ttf")
        assert fonts.check([good], pauses=(0,)) == ([], [])
        assert fonts.check([gone], pauses=(0,)) == ([(gone, 404)], [])


def _check(answers, tries=3, **kw):
    """Run check() on one URL against scripted answers: a status or an exception."""
    url, calls = fonts.RAW_BASE + "a.ttf", iter(answers)

    def urlopen(req, timeout):
        answer = next(calls)
        if isinstance(answer, Exception):
            raise answer
        if answer >= 400:
            raise urllib.error.HTTPError(url, answer, "", {}, None)
        return mock.MagicMock(__enter__=lambda s: mock.Mock(status=answer))

    with mock.patch.object(fonts.urllib.request, "urlopen", urlopen):
        gone, unanswered = fonts.check([url], pauses=(0,) * tries, **kw)
    return [w for _, w in gone], [w for _, w in unanswered], list(calls)


def test_check_forgives_a_link_that_recovers():
    assert _check([TimeoutError("timed out"), 200]) == ([], [], [])


def test_check_only_warns_when_a_link_never_answers():
    assert _check([TimeoutError("timed out")] * 3) == ([], ["timed out"], [])
    assert _check([429, 503, 503]) == ([], [503], [])


def test_check_reports_a_404_as_gone():
    assert _check([404] * 3) == ([404], [], [])


def test_check_out_of_time_is_not_gone():
    gone, unanswered, unused = _check([200], budget=-1)
    assert gone == [] and len(unanswered) == 1 and unused == [200]


def test_check_keeps_a_404_when_time_runs_out():
    clock = mock.Mock(side_effect=[0, 0, 0, 0, 999])
    with mock.patch.object(fonts.time, "monotonic", clock):
        assert _check([404, 200], tries=2) == ([404], [], [200])
