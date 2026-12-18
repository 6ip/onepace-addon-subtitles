"""Shrink the fonts in meta/fonts to the glyphs our tracks actually draw.

Dev-only, like build_font_names.py: CI serves whatever is committed, so this
never runs there. Originals are kept in meta/fonts/_full (gitignored) and every
run re-subsets from them, so running twice does not compound.

    python tools/subset_fonts.py            # subset, report before/after
    python tools/subset_fonts.py --check    # verify, change nothing
    python tools/subset_fonts.py --min-size 0   # include the small faces too
"""
import io
import json
import os
import re
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.paths import LOCAL_FONTS_DIR, OUTPUT_SUBS_DIR  # noqa: E402
from src.convert import fonts as F  # noqa: E402

FULL_DIR = os.path.join(LOCAL_FONTS_DIR, "_full")
FONT_EXT = (".ttf", ".otf", ".ttc")
TAGS = re.compile(r"\{[^}]*\}")
INLINE_FN = re.compile(r"\\fn([^\\}]+)")

# Headroom, so an upstream edit cannot turn a line into boxes.
FLOOR = (
    list(range(0x0020, 0x0100))   # Latin-1: ASCII plus accents
    + list(range(0x2000, 0x2070))  # general punctuation: quotes, dashes, ellipsis
    + [0x20AC, 0x2122, 0x00A0]
    + list(range(0x3000, 0x3100))  # CJK punctuation, hiragana, katakana
    + list(range(0x31F0, 0x3200))  # katakana phonetic extensions
    + list(range(0xFF00, 0xFF70))  # fullwidth forms
)


def needed_by_track():
    """family key -> set of characters, read off the tracks we publish."""
    want = {}
    for dirpath, _dirs, files in os.walk(OUTPUT_SUBS_DIR):
        for name in files:
            if not name.lower().endswith(".ass"):
                continue
            try:
                text = io.open(os.path.join(dirpath, name), encoding="utf-8-sig").read()
            except OSError:
                continue
            styles, section = {}, None
            for raw in text.splitlines():
                line = raw.strip()
                low = line.lower()
                if line.startswith("[") and line.endswith("]"):
                    section = low
                    continue
                if section == "[v4+ styles]" and line.startswith("Style:"):
                    parts = line.split(":", 1)[1].split(",")
                    if len(parts) > 1:
                        styles[parts[0].strip()] = parts[1].strip().lstrip("@")
                elif section == "[events]" and low.startswith("dialogue:"):
                    parts = line.split(":", 1)[1].split(",", 9)
                    if len(parts) < 10:
                        continue
                    body = parts[9]
                    if "\\p1" in body:
                        continue
                    family = styles.get(parts[3].strip(), "")
                    override = INLINE_FN.search(body)
                    if override:
                        family = override.group(1).strip().lstrip("@")
                    key = F._norm(family)
                    if not key:
                        continue
                    visible = TAGS.sub("", body)
                    for esc in ("\\N", "\\n", "\\h"):
                        visible = visible.replace(esc, " ")
                    want.setdefault(key, set()).update(visible)
    return want


def served_files():
    """local filename -> every normalised key that resolves to it."""
    keys = {}
    try:
        payload = json.load(io.open(F.FONT_NAMES_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        payload = {"names": {}}
    for key, paths in (payload.get("names") or {}).items():
        for path in paths:
            if path.startswith("meta/fonts/"):
                keys.setdefault(path.split("/", 2)[2], set()).add(key)
    for name in os.listdir(LOCAL_FONTS_DIR):
        if name.lower().endswith(FONT_EXT):
            keys.setdefault(name, set()).add(F._norm(name))
    for asked, target in F._ALIAS.items():
        for name, ks in keys.items():
            if target in ks:
                ks.add(asked)
    return keys


def coverage(path):
    """Every codepoint the font file can draw."""
    from fontTools.ttLib import TTFont
    font = TTFont(path, fontNumber=0, lazy=True)
    try:
        return set(font.getBestCmap())
    finally:
        font.close()


def subset(src, dst, codepoints):
    from fontTools import subset as ftsubset
    options = ftsubset.Options()
    options.layout_features = ["*"]
    options.name_IDs = ["*"]  # libass matches on the name table
    options.name_legacy = True
    options.name_languages = ["*"]
    options.notdef_outline = True
    options.recalc_bounds = True
    options.drop_tables = []
    font = ftsubset.load_font(src, options)
    subsetter = ftsubset.Subsetter(options=options)
    subsetter.populate(unicodes=codepoints)
    subsetter.subset(font)
    ftsubset.save_font(font, dst, options)
    font.close()


def main(argv):
    check = "--check" in argv
    min_size = 1_000_000
    if "--min-size" in argv:
        min_size = int(argv[argv.index("--min-size") + 1])

    F.build_index([])
    want = needed_by_track()
    keys = served_files()

    rows, missing = [], []
    for name in sorted(keys):
        served = os.path.join(LOCAL_FONTS_DIR, name)
        stored = os.path.join(FULL_DIR, name)
        source = stored if os.path.exists(stored) else served
        if not os.path.exists(source):
            continue
        chars = set()
        for key in keys[name]:
            chars |= want.get(key, set())
        if not chars:
            rows.append((name, 0, os.path.getsize(served), None, 0))
            continue
        if check:
            have = coverage(served)
            gap = sorted(ord(c) for c in chars if ord(c) not in have and c.strip())
            if gap:
                missing.append((name, gap))
            rows.append((name, len(chars), os.path.getsize(served), None, len(gap)))
            continue
        if os.path.getsize(source) < min_size:
            rows.append((name, len(chars), os.path.getsize(served), None, 0))
            continue
        if not os.path.exists(stored):
            os.path.isdir(FULL_DIR) or os.makedirs(FULL_DIR)
            os.replace(served, stored)
            source = stored
        before = os.path.getsize(source)
        codes = set(FLOOR) | {ord(c) for c in chars}
        subset(source, served, codes)
        rows.append((name, len(chars), before, os.path.getsize(served), 0))

    width = max((len(n) for n, *_ in rows), default=20)
    print("%-*s %7s %10s %10s" % (width, "font", "chars", "before", "after"))
    print("-" * (width + 31))
    total_before = total_after = 0
    for name, nchars, before, after, gap in rows:
        if after is None:
            note = "%d uncovered" % gap if gap else ("unused" if not nchars else "kept")
            print("%-*s %7s %9.1fK %10s" % (width, name, nchars or "-", before / 1024.0, note))
            total_before += before
            total_after += before
            continue
        total_before += before
        total_after += after
        print("%-*s %7d %9.1fK %9.1fK  %.0fx"
              % (width, name, nchars, before / 1024.0, after / 1024.0,
                 before / after if after else 0))
    print("-" * (width + 31))
    print("%-*s %7s %9.1fK %9.1fK  %.1fx"
          % (width, "TOTAL", "", total_before / 1024.0, total_after / 1024.0,
             total_before / total_after if total_after else 0))

    if missing:
        print("\n[-] %d font(s) cannot draw a character a track asks for:" % len(missing))
        for name, gap in missing:
            shown = " ".join("U+%04X" % c for c in gap[:12])
            print("      %s: %d missing (%s)" % (name, len(gap), shown))
        return 1
    if check:
        print("\n[+] every served font covers the characters its tracks use.")
    elif total_after < total_before:
        print("\n[+] originals kept in meta/fonts/_full; rerun after a rebuild.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
