"""Shrink a One Pace .ass to what libass needs, keeping the typesetting."""
import io
import re

from . import fonts

EFFECT_NAMES = frozenset((
    "lead-in", "hi-light", "lead-out", "verse", "karaoke", "mask", "glow", "shape",
    "gradient", "dust", "petals", "border clip", "move", "circle", "cross", "translation"))

K_TAG     = re.compile(r"\\k[fo]?\d")
DRAWING   = re.compile(r"\\p[1-9]")
RESET     = re.compile(r"\\r([^\\}]+)")
INLINE_FN = re.compile(r"\\fn([^\\}]+)")
AN_TAG    = re.compile(r"\\an([1-9])")
POS_TAG   = re.compile(r"\\(?:pos|move)\(\s*([-+]?[\d.]+)\s*,\s*([-+]?[\d.]+)")
MPV_WARN  = re.compile(r"mpv\.?io", re.I)
TIME      = re.compile(r"^(\d+):(\d\d):(\d\d)\.(\d\d)$")

TAG_BLOCK     = re.compile(r"\{[^}]*\}")
TEMPLATE_CODE = re.compile(r"(^\s*(code|template|mixin|once)\b)|(\$[a-z]+)", re.I)
# the templater declares itself in Effect; a lyric there says only karaoke or kara
TEMPLATE_EFFECT = re.compile(r"code|template|mixin|once|retime|fx", re.I)
TILED         = re.compile(r"\\(?:pos|move|clip|iclip|org)\b|\{\s*=\s*\d+\s*\}", re.I)
SONG_STYLE    = re.compile(r"karaoke|romaji|lyric|translation", re.I)
NOT_SONG      = re.compile(
    r"kanji|credit|caption|sign|note|title|main|default|staff|furigana", re.I)

HIDE_TAGS = r"{\org(0,0)\fscx0\fscy0\clip(0,0,0,0)\b1}"
WARN_TEXT = r'One Pace Addon\NEnable "Style ASS subtitles" in the settings!'

BRAND_TEXT   = "One Pace Addon"
BRAND_FONT   = "Duality"
BRAND_COLOUR = "&H00FFD59C"
BRAND_HOLD   = 6.0
BRAND_SLOTS  = (8, 9, 7, 6, 4, 3, 1)
BRAND_TRIES  = (1.0, 7.5, 14.0, 20.5)

LYRICS_STYLE = "OnePaceLyrics"
ED_NAMES     = ("ed", "ending")


def _ms(stamp):
    m = TIME.match(stamp.strip())
    if not m:
        return None
    h, mi, s, cs = (int(x) for x in m.groups())
    return ((h * 60 + mi) * 60 + s) * 1000 + cs * 10


def _stamp(ms):
    cs = int(round(ms / 10.0))
    s, cs = divmod(cs, 100)
    mi, s = divmod(s, 60)
    h, mi = divmod(mi, 60)
    return "%d:%02d:%02d.%02d" % (h, mi, s, cs)


def _classify(name, effect, text):
    low = text.lower()
    if K_TAG.search(text):
        return "k-tag"
    if ("fx" in effect or "effector" in effect or "template" in effect
            or "code" in effect or "retime" in effect
            or "fxgroup" in low or "_g." in low):
        return "effector"
    if name in EFFECT_NAMES:
        return "effect-layer"
    if DRAWING.search(text):
        return "drawing"
    return None


def _slot(text, style_align, play_x, play_y):
    """Where this line actually lands: \\pos wins over \\an wins over the style."""
    pos = POS_TAG.search(text)
    if pos:
        x, y = float(pos.group(1)), float(pos.group(2))
        col = 0 if x < play_x / 3.0 else (1 if x < 2 * play_x / 3.0 else 2)
        base = 7 if y < play_y / 3.0 else (4 if y < 2 * play_y / 3.0 else 1)
        return base + col
    an = AN_TAG.search(text)
    if an:
        return int(an.group(1))
    return style_align


def _place_brand(events, aligns, play_x, play_y):
    for start in BRAND_TRIES:
        lo, hi = start * 1000, (start + BRAND_HOLD) * 1000
        busy = set()
        for e in events:
            if not e.startswith("Dialogue:"):
                continue
            f = e.split(",", 9)
            a, b = _ms(f[1]), _ms(f[2])
            if a is None or b is None or b <= lo or a >= hi:
                continue
            busy.add(_slot(f[9], aligns.get(f[3].strip().lower(), 2), play_x, play_y))
        for slot in BRAND_SLOTS:
            if slot not in busy:
                return start, slot
    return BRAND_TRIES[0], 9


def _brand(events, kept_styles, aligns, play_x, play_y, taken):
    start, slot = _place_brand(events, aligns, play_x, play_y)
    size = max(24, int(round(46 * (play_y or 1080) / 1080.0)))
    marg = max(16, int(round(32 * (play_y or 1080) / 1080.0)))
    name = "OnePaceAddon"
    while name.lower() in taken:
        name += "X"
    style = ("Style: %s,%s,%d,%s,&H000000FF,&H00141414,&H64000000,-1,0,0,0,"
             "100,100,0.4,0,1,2.8,1.8,%d,40,46,%d,1\n"
             % (name, BRAND_FONT, size, BRAND_COLOUR, slot, marg))
    line = ("Dialogue: 100,%s,%s,%s,,0,0,0,,{\\fad(450,550)}%s\n"
            % (_stamp(start * 1000), _stamp((start + BRAND_HOLD) * 1000), name, BRAND_TEXT))
    return style, line, slot


def _dialogue_font(events, kept_styles):
    counts = {}
    for e in events:
        if e.startswith("Dialogue:"):
            k = e.split(",", 9)[3].strip()
            counts[k] = counts.get(k, 0) + 1
    by_name = {st.split(":", 1)[1].split(",")[0].strip(): st for st in kept_styles}
    for n, _ in sorted(counts.items(), key=lambda kv: -kv[1]):
        if n in by_name:
            return by_name[n].split(",")[1].strip()
    return BRAND_FONT


def _lyric_lines(dialogues, offset_ms, style_name):
    out = []
    for d in dialogues or ():
        text = (d.get("text") or "").strip()
        if not text:
            continue
        start, end = d["start_ms"] + offset_ms, d["end_ms"] + offset_ms
        if end <= start or start < 0:
            continue
        text = text.replace("{", "(").replace("}", ")")
        text = re.sub(r"[\r\n]+", r"\\N", text)
        out.append("Dialogue: 0,%s,%s,%s,,0,0,0,,%s\n"
                   % (_stamp(start), _stamp(end), style_name, text))
    return out


def _servable_styles(src):
    """Style -> True when its font is published upstream. Per-syllable karaoke is
    positioned for one specific face, so a substituted font renders it overlapping."""
    out, section = {}, None
    for line in src.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s.lower()
        elif section == "[v4+ styles]" and s.startswith("Style:"):
            parts = s.split(":", 1)[1].split(",")
            if len(parts) > 7:
                bold = parts[7].strip() not in ("0", "")
                out[parts[0].strip().lower()] = bool(
                    fonts.resolve(parts[1].strip(), bold, False))
    return out


def _promotable(src, servable):
    """Comment lines that are a whole song line nothing draws, by (start, style, text).

    Upstream writes the lyric as a Comment for the karaoke templater and ships only
    the per-character Dialogue it generated, which we drop as effector bulk. The
    Comment survives with the words intact, inert in every player."""
    dialogue, song = [], []
    section = None
    for line in src.splitlines():
        s = line.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s.lower()
            continue
        if section != "[events]":
            continue
        f = s.split(",", 9)
        if len(f) < 10:
            continue
        start, end = _ms(f[1]), _ms(f[2])
        if start is None or end is None or end <= start:
            continue
        style, name, text = f[3].strip(), f[4], f[9]
        visible = TAG_BLOCK.sub("", text).replace("\\N", " ").replace("\\h", " ").strip()
        if s.startswith("Dialogue:"):
            # only what survives the filter counts: the templater's per-character
            # Dialogue covers the whole song and is dropped a moment later
            cat = _classify(name.strip().lower(), f[8].strip().lower(), text)
            if cat == "k-tag" and servable.get(style.lower()):
                cat = None
            if visible and not cat:
                dialogue.append((start, end))
        elif s.startswith("Comment:"):
            if not visible or DRAWING.search(text):
                continue
            if TEMPLATE_CODE.search(text) or TEMPLATE_CODE.search(name):
                continue
            if TEMPLATE_EFFECT.search(f[8]):
                continue
            # \pos on a lyric means the templater split it into per-syllable tiles
            if TILED.search(text):
                continue
            if SONG_STYLE.search(style) and not NOT_SONG.search(style):
                song.append((start, end, style, text))

    keep, taken = set(), []
    for start, end, style, text in sorted(song):
        if any(b > start and a < end for a, b in dialogue):
            continue
        words = TAG_BLOCK.sub("", text).replace("\\N", " ").strip()
        # one lyric is written once per colour layer; drawing them all stacks copies
        if any(w == words and b > start and a < end for a, b, w in taken):
            continue
        taken.append((start, end, words))
        keep.add((start, style, text.rstrip()))
    return keep


def filter_ass(src, op_dialogues=None, ed_dialogues=None):
    """Return (text, font_families, stats). Drops animation bulk, keeps typesetting."""
    head, events, styles = [], [], []
    aligns, section = {}, None
    play_x, play_y = 1920, 1080
    op_start_ms = ed_start_ms = None
    stats = {"dropped": {}, "bytes": {}, "warning": None, "slot": None, "lyrics": 0,
             "promoted": 0}
    rewritten = 0
    servable = _servable_styles(src)
    promote = _promotable(src, servable)
    seen_promoted = set()
    kara_times = []

    for raw in src.splitlines(True):
        s = raw.strip()
        low = s.lower()
        if low.startswith("playresx:"):
            try:
                play_x = int(float(s.split(":", 1)[1]))
            except ValueError:
                pass
        elif low.startswith("playresy:"):
            try:
                play_y = int(float(s.split(":", 1)[1]))
            except ValueError:
                pass
        if s.startswith("[") and s.endswith("]"):
            section = low

        if section == "[events]" and s.startswith(("Dialogue:", "Comment:")):
            f = raw.split(",", 9)
            if len(f) < 10:
                events.append(raw)
                continue
            name, effect, text = f[4].strip().lower(), f[8].strip().lower(), f[9]
            promoted_here = False
            if s.startswith("Comment:"):
                style_l = f[3].strip().lower()
                if name == "op" and op_start_ms is None:
                    op_start_ms = _ms(f[1])
                elif (name in ED_NAMES or "ending" in style_l) and ed_start_ms is None:
                    ed_start_ms = _ms(f[1])
                key = (_ms(f[1]), f[3].strip(), text.rstrip())
                if key in promote and key not in seen_promoted:
                    seen_promoted.add(key)
                    f[0] = "Dialogue:" + f[0].split(":", 1)[1]
                    raw = ",".join(f)
                    s = raw.strip()
                    promoted_here = True
            cat = _classify(name, effect, text)
            if cat == "k-tag" and servable.get(f[3].strip().lower()):
                cat = None                      # we can serve its font, so it renders
                kara_times.append(_ms(f[1]))
            if cat:
                stats["dropped"][cat] = stats["dropped"].get(cat, 0) + 1
                stats["bytes"][cat] = stats["bytes"].get(cat, 0) + len(raw.encode("utf-8"))
                continue
            if promoted_here:
                stats["promoted"] += 1
            if MPV_WARN.search(text):
                m = re.match(r"\{[^}]*\}", text)
                block = m.group(0) if m else ""
                if block and r"\b1" not in block:
                    block = block[:-1] + r"\b1}"
                f[9] = (block or HIDE_TAGS) + WARN_TEXT + "\n"
                raw = ",".join(f)
                rewritten += 1
            events.append(raw)
        elif section == "[v4+ styles]" and s.startswith("Style:"):
            parts = s.split(":", 1)[1].split(",")
            try:
                aligns[parts[0].strip().lower()] = int(parts[18])
            except (IndexError, ValueError):
                aligns[parts[0].strip().lower()] = 2
            styles.append(raw)
        else:
            head.append(raw)

    used = set()
    for e in events:
        if e.startswith(("Dialogue:", "Comment:")):
            used.add(e.split(",", 9)[3].strip().lower())
        for m in RESET.finditer(e):
            used.add(m.group(1).strip().lower())
    used.add("default")

    kept_styles = [st for st in styles
                   if st.split(":", 1)[1].split(",")[0].strip().lower() in used]
    stats["styles_kept"] = len(kept_styles)
    stats["styles_pruned"] = len(styles) - len(kept_styles)

    if rewritten:
        stats["warning"] = "rewritten"
    elif kept_styles:
        counts = {}
        for e in events:
            if e.startswith("Dialogue:"):
                k = e.split(",", 9)[3].strip()
                counts[k] = counts.get(k, 0) + 1
        by_name = {st.split(":", 1)[1].split(",")[0].strip(): st for st in kept_styles}
        pick = next((n for n in by_name if "warning" in n.lower()), None)
        if pick is None:
            pick = next((n for n, _ in sorted(counts.items(), key=lambda kv: -kv[1])
                         if n in by_name), next(iter(by_name)))
        events.insert(0, "Dialogue: 0,0:00:00.00,0:00:10.00,%s,,0,0,0,,%s%s\n"
                      % (pick, HIDE_TAGS, WARN_TEXT))
        stats["warning"] = "injected"

    def _own_karaoke(start):
        # a theme that kept its own karaoke must not also get template lyrics
        return start is not None and any(
            start - 5000 <= k <= start + 180000 for k in kara_times)

    stats["karaoke"] = len(kara_times)
    lyrics = []
    if op_dialogues and op_start_ms is not None and not _own_karaoke(op_start_ms):
        lyrics += _lyric_lines(op_dialogues, op_start_ms, LYRICS_STYLE)
    if ed_dialogues and ed_start_ms is not None and not _own_karaoke(ed_start_ms):
        lyrics += _lyric_lines(ed_dialogues, ed_start_ms, LYRICS_STYLE)
    if lyrics:
        size = max(26, int(round(62 * (play_y or 1080) / 1080.0)))
        marg = max(16, int(round(34 * (play_y or 1080) / 1080.0)))
        kept_styles.append(
            "Style: %s,%s,%d,&H00FFFFFF,&H000000FF,&H00101010,&H78000000,0,0,0,0,"
            "100,100,0,0,1,3.0,1.6,8,60,60,%d,1\n"
            % (LYRICS_STYLE, _dialogue_font(events, kept_styles), size, marg))
        aligns[LYRICS_STYLE.lower()] = 8
        events.extend(lyrics)
        stats["lyrics"] = len(lyrics)

    taken = {st.split(":", 1)[1].split(",")[0].strip().lower() for st in kept_styles}
    bstyle, bline, slot = _brand(events, kept_styles, aligns, play_x, play_y, taken)
    kept_styles.append(bstyle)
    events.insert(0, bline)
    stats["slot"] = slot

    # Some Final Subs files are two scripts concatenated, so a section can repeat;
    # the content was merged on the way in and must be emitted exactly once.
    out, section, done = [], None, set()
    for line in head:
        low = line.strip().lower()
        if low in ("[v4+ styles]", "[events]"):
            nxt = "styles" if low == "[v4+ styles]" else "events"
            if nxt in done:
                section = "skip"          # a repeat after the section was written
            elif nxt != section:
                section = nxt
                out.append(line)          # a repeat before it keeps the open section
            continue
        if section == "skip":
            if line.strip().startswith("Format:"):
                section = None
            continue
        out.append(line)
        if line.strip().startswith("Format:") and section in ("styles", "events"):
            out.extend(kept_styles if section == "styles" else events)
            done.add(section)
            section = None

    result = "".join(out)
    stats["events_kept"] = len(events)
    return result, families_in(result), stats


def families_in(text):
    """(family, bold, italic) for every face a built file asks for. Reading this
    back off disk is what lets a cached episode still emit its font list."""
    fams = set()
    section = None
    for raw in text.splitlines():
        s = raw.strip()
        low = s.lower()
        if s.startswith("[") and s.endswith("]"):
            section = low
            continue
        if section == "[v4+ styles]" and s.startswith("Style:"):
            p = s.split(":", 1)[1].split(",")
            if len(p) > 1:
                fams.add((p[1].strip(),
                          len(p) > 7 and p[7].strip() not in ("0", ""),
                          len(p) > 8 and p[8].strip() not in ("0", "")))
        elif section == "[events]":
            for x in INLINE_FN.findall(raw):
                fams.add((x.strip(), False, False))
    return sorted(fams)


def build(src, op_dialogues=None, ed_dialogues=None):
    """Filtered ASS plus the font URLs its styles ask for."""
    out, families, stats = filter_ass(src, op_dialogues, ed_dialogues)
    urls, missing = fonts.urls_for(families)
    stats["fonts_missing"] = missing
    return out, urls, stats


def font_urls_for_file(path):
    """The same list for a file already on disk, without rebuilding it."""
    with io.open(path, encoding="utf-8-sig", errors="replace") as fh:
        urls, _ = fonts.urls_for(families_in(fh.read()))
    return urls
