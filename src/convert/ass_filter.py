"""Build the served .ass: the whole episode script plus its opening and ending."""
import io
import re

from . import fonts
from .theme import style_body, style_name, to_ms as _ms, to_stamp as _stamp, words

DRAWING   = re.compile(r"\\p[1-9]")
RESET     = re.compile(r"\\r([^\\}]+)")
INLINE_FN = re.compile(r"\\fn([^\\}\r\n]+)")
AN_TAG    = re.compile(r"\\an([1-9])")
POS_TAG   = re.compile(r"\\(?:pos|move)\(\s*([-+]?[\d.]+)\s*,\s*([-+]?[\d.]+)")
MPV_WARN  = re.compile(r"mpv\.?io", re.I)

TAG_BLOCK     = re.compile(r"\{[^}]*\}")
TEMPLATE_CODE = re.compile(r"(^\s*(code|template|mixin|once)\b)|(\$[a-z]+)", re.I)
# the templater declares itself in Effect; a lyric there says only karaoke or kara
TEMPLATE_EFFECT = re.compile(r"code|template|mixin|once|retime|fx", re.I)
TILED         = re.compile(r"\\(?:pos|move|clip|iclip|org)\b|\{\s*=\s*\d+\s*\}", re.I)
SONG_STYLE    = re.compile(r"karaoke|romaji|lyric|translation", re.I)
NOT_SONG      = re.compile(
    r"kanji|credit|caption|sign|note|title|main|default|staff|furigana", re.I)
OWN_ENDING    = re.compile(r"ending(?!.*(credit|sign|note|title))", re.I)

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

# upstream lifts these above the typesetting when it builds a release
RAISED_STYLES = ("Main", "Thoughts", "Flashback", "Secondary", "Narrator", "Note")
RAISED_BY     = 50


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


def _is_song(style):
    return bool(SONG_STYLE.search(style)) and not NOT_SONG.search(style)


def _visible(text):
    return TAG_BLOCK.sub("", text).replace("\\N", " ").replace("\\h", " ").strip()


def _promotable(comments, drawn):
    """Indexes of Comment lines that are a whole song line nothing draws."""
    song = []
    for i, f in comments:
        start, end, style, text = _ms(f[1]), _ms(f[2]), f[3].strip(), f[9]
        if start is None or end is None or end <= start:
            continue
        if not _visible(text) or DRAWING.search(text):
            continue
        if TEMPLATE_CODE.search(text) or TEMPLATE_CODE.search(f[4]):
            continue
        if TEMPLATE_EFFECT.search(f[8]):
            continue
        # \pos on a lyric means the templater split it into per-syllable tiles
        if TILED.search(text):
            continue
        if _is_song(style):
            song.append((start, end, style, text, i))

    keep, taken = set(), []
    for start, end, style, text, i in sorted(song):
        if any(b > start and a < end for a, b in drawn):
            continue
        words = TAG_BLOCK.sub("", text).replace("\\N", " ").strip()
        # one lyric is written once per colour layer; drawing them all stacks copies
        if any(w == words and b > start and a < end for a, b, w in taken):
            continue
        taken.append((start, end, words))
        keep.add(i)
    return keep


def _raise(f):
    if any(w in f[3] for w in RAISED_STYLES):
        kind, _, layer = f[0].partition(":")
        try:
            f[0] = "%s: %d" % (kind, int(layer) + RAISED_BY)
        except ValueError:
            pass


def filter_ass(src, op=None, ed=None, raise_dialogue=False):
    """Return (text, font_families, stats). Every line that can be drawn is kept;
    only comments and the styles nothing uses are left out."""
    head, styles, lines = [], [], []
    aligns, section = {}, None
    play_x, play_y = 1920, 1080
    markers = {}
    stats = {"warning": None, "slot": None, "lyrics": 0, "promoted": 0,
             "merged": 0, "comments": 0}

    # not splitlines(): that also breaks on U+2028 and friends inside a line
    for raw in src.replace("\r\n", "\n").rstrip("\n").split("\n"):
        s = raw.strip()
        low = s[:16].lower()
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
            section = s.lower()

        if section == "[events]" and s.startswith(("Dialogue:", "Comment:")):
            f = raw.split(",", 9)
            lines.append(f)
            if len(f) == 10 and s.startswith("Comment:"):
                name = f[4].strip().lower()
                if name == "op":
                    markers.setdefault("op", _ms(f[1]))
                elif name in ED_NAMES or "ending" in f[3].lower():
                    markers.setdefault("ed", _ms(f[1]))
        elif section == "[v4+ styles]" and s.startswith("Style:"):
            parts = s.split(":", 1)[1].split(",")
            try:
                aligns[parts[0].strip().lower()] = int(parts[18])
            except (IndexError, ValueError):
                aligns[parts[0].strip().lower()] = 2
            styles.append(s + "\n")
        else:
            head.append(raw + "\n")

    drawn, songs, comments, said = [], [], [], {}
    for i, f in enumerate(lines):
        if len(f) < 10:
            continue
        if f[0].startswith("Comment"):
            comments.append((i, f))
            continue
        start, end = _ms(f[1]), _ms(f[2])
        if start is None or end is None or end <= start or not _visible(f[9]):
            continue
        drawn.append((start, end))
        if words(f[9]):
            said.setdefault(words(f[9]), []).append((start, end))
        if _is_song(f[3]) or OWN_ENDING.match(f[3].strip()):
            songs.append((start, end))

    # --- the opening and ending ---
    known = {style_name(st): style_body(st) for st in styles}
    theme_styles, theme_events, lyrics = [], [], []
    for theme, marker in ((op, markers.get("op")), (ed, markers.get("ed"))):
        if theme is None or marker is None:
            continue
        span = theme.window(marker)
        if span is None:
            continue
        if any(b > span[0] and a < span[1] for a, b in songs):
            continue                      # this episode already draws its own song
        drawn.append(span)
        if theme.fits(play_x, play_y):
            new_styles, new_events = theme.merged(marker, known, said)
            known.update((style_name(st), style_body(st)) for st in new_styles)
            theme_styles += new_styles
            theme_events += new_events
            stats["merged"] += 1
        elif theme.plain:
            lyrics += _lyric_lines(theme.plain(), marker, LYRICS_STYLE)

    promote = _promotable(comments, drawn)
    events, rewritten = [], 0
    for i, f in enumerate(lines):
        if len(f) < 10:
            events.append(",".join(f) + "\n")
            continue
        if f[0].startswith("Comment"):
            if i not in promote:
                stats["comments"] += 1
                continue
            f[0] = "Dialogue:" + f[0].split(":", 1)[1]
            stats["promoted"] += 1
        if MPV_WARN.search(f[9]):
            m = re.match(r"\{[^}]*\}", f[9])
            block = m.group(0) if m else ""
            if block and r"\b1" not in block:
                block = block[:-1] + r"\b1}"
            f[9] = (block or HIDE_TAGS) + WARN_TEXT
            rewritten += 1
        if raise_dialogue:
            _raise(f)
        events.append(",".join(f) + "\n")
    events += theme_events

    used = {"default"}
    for e in events:
        f = e.split(",", 4)
        if len(f) > 3:
            used.add(f[3].strip().lower())
        if "\\r" in e:
            for m in RESET.finditer(e):
                used.add(m.group(1).strip().lower())

    kept_styles = [st for st in styles if style_name(st).lower() in used]
    stats["styles_kept"] = len(kept_styles)
    stats["styles_pruned"] = len(styles) - len(kept_styles)
    kept_styles += theme_styles

    if rewritten:
        stats["warning"] = "rewritten"
    elif kept_styles:
        counts = {}
        for e in events:
            if e.startswith("Dialogue:"):
                k = e.split(",", 4)[3].strip()
                counts[k] = counts.get(k, 0) + 1
        by_name = {style_name(st): st for st in kept_styles}
        pick = next((n for n in by_name if "warning" in n.lower()), None)
        if pick is None:
            pick = next((n for n, _ in sorted(counts.items(), key=lambda kv: -kv[1])
                         if n in by_name), next(iter(by_name)))
        events.insert(0, "Dialogue: 0,0:00:00.00,0:00:10.00,%s,,0,0,0,,%s%s\n"
                      % (pick, HIDE_TAGS, WARN_TEXT))
        stats["warning"] = "injected"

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

    taken = {style_name(st).lower() for st in kept_styles}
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
    at = text.find("[Events]")
    for raw in (text if at < 0 else text[:at]).splitlines():
        s = raw.strip()
        if s.startswith("[") and s.endswith("]"):
            section = s.lower()
        elif section == "[v4+ styles]" and s.startswith("Style:"):
            p = s.split(":", 1)[1].split(",")
            if len(p) > 1:
                fams.add((p[1].strip(),
                          len(p) > 7 and p[7].strip() not in ("0", ""),
                          len(p) > 8 and p[8].strip() not in ("0", "")))
    if at >= 0:
        fams.update((x.strip(), False, False) for x in set(INLINE_FN.findall(text, at)))
    return sorted(fams)


def build(src, op=None, ed=None, raise_dialogue=False):
    """The served ASS plus the font URLs its styles ask for."""
    out, families, stats = filter_ass(src, op, ed, raise_dialogue)
    urls, missing = fonts.urls_for(families)
    stats["fonts_missing"] = missing
    return out, urls, stats


def font_urls_for_file(path):
    """The same list for a file already on disk, without rebuilding it."""
    with io.open(path, encoding="utf-8-sig", errors="replace") as fh:
        urls, _ = fonts.urls_for(families_in(fh.read()))
    return urls
