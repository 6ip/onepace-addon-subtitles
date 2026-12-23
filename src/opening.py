"""Locating and reading the OP/ED themes."""
import re
import time
import pysubs2
import urllib.request
import urllib.parse
from .convert.theme import Theme
from .convert.common import _KARAOKE_PATTERN, _X_POS_PATTERN, _Y_POS_PATTERN, _is_op_ed_garbage
from .lang import BIDI_MARKS_RE, RTL_LANGS, RTL_SCRIPT_RE, SCRIPT_RE_FOR_LANG, fix_rtl_visual_typing, wrap_rtl
from .paths import RAW_ASS_BASE_URL
from .properties import match_rule
from .source import local_text

def process_op_ed_file(ass_content: str, offset_ms: int, lang_code: str,
                       visual_rtl: bool = True) -> list:
    # visual_rtl is a VTT-only hack; libass reorders RTL itself.
    # Strip invisible typesetter spacers ({...alphaFF...}word{...alpha00...}) on a SINGLE line.
    # The \n exclusions keep this from crossing line boundaries and eating real title-card
    # text that uses fade-in animations (e.g. \1a&HFF&\t(...,\1a&H00&)).
    ass_content = re.sub(r'(\{[^}\n]*\\(?:alpha|[1-4]a)&HFF&[^}\n]*\})[^{\n]+(\{[^}\n]*\\(?:alpha|[1-4]a)&H00&[^}\n]*\})', r'\1\2', ass_content)
    subs = pysubs2.SSAFile.from_string(ass_content)

    sync_ms = None
    for line in subs:
        if line.name.lower() == "sync":
            sync_ms = line.start
            break

    # --- 1. Collect candidate items ---
    # OP/ED themes come either as full-line lyrics OR as karaoke "char-by-char" animation
    # (each character is its own \pos-positioned line). We keep BOTH, including positioned
    # space-characters (empty visible text), so that sorting a row by x-position rebuilds
    # the original line - spaces included.
    raw = []
    for line in subs:
        name = line.name.lower()
        effect = line.effect.lower()
        style = line.style.lower()
        text_raw = line.text

        if name == "sync":
            continue
        pre = line.plaintext.lower()
        if "scene ends" in pre or name in ["op", "ed", "ending"]:
            continue

        # --- Structural filters (karaoke layers / drawings / effector templates) ---
        if _KARAOKE_PATTERN.search(style):
            continue
        if re.search(r'\\p[1-9]\d*', text_raw):
            continue
        if not line.is_comment:
            if r"\k" in text_raw.lower() or name in ["lead-in", "hi-light", "verse", "karaoke", "mask", "glow", "shape", "gradient", "dust", "petals", "border clip", "move", "circle", "cross"]:
                continue
            if lang_code != "ara" and ("fx" in effect or "effector" in effect or "kara effector" in text_raw.lower()):
                continue
        if "code" in effect or "template" in effect or "fxgroup" in text_raw.lower() or "_g." in text_raw.lower() or "retime" in text_raw.lower():
            continue

        # --- Position ---
        x_pos = 0.0
        y_pos = 1000.0
        pos_x = _X_POS_PATTERN.search(text_raw)
        pos_y = _Y_POS_PATTERN.search(text_raw)
        if pos_x:
            try: x_pos = float(pos_x.group(1))
            except ValueError: pass
        if pos_y:
            try: y_pos = float(pos_y.group(1))
            except ValueError: pass

        # --- Clean text ---
        clean_text = line.plaintext.replace(r"\h", " ").replace("\\h", " ").replace("\n", " ")
        clean_text = re.sub(r'[‎‏‪‫‬‭‮]', '', clean_text)
        # A positioned line whose visible text is empty is a char-by-char SPACE marker.
        is_space = (pos_x is not None) and (clean_text.strip() == "")

        # Per-line noise filters (style names, op/ed labels, divider rows)
        clean_lower = clean_text.strip().lower()
        if clean_lower == style or clean_lower == "roger monologue":
            continue
        # Effect-template marker lines (e.g. "VORONOI START", "EFFECT VORONOI END")
        if "voronoi" in clean_lower:
            continue
        if re.fullmatch(r"(op|ed)[ -][a-z]+", clean_lower) or re.fullmatch(r"[a-z]+[ -](op|ed)", clean_lower):
            continue
        if re.search(r'^[-=]{3,}.*[-=]{3,}$', clean_lower) or re.fullmatch(r'[-=\s]+', clean_lower):
            continue
        if clean_lower.strip(' -=_') in ["ending", "opening", "op", "ed", "dialogue", "credits", "title", "signs"]:
            continue

        # Keep real text, or a positioned space-marker (needed for reconstruction).
        if not is_space:
            test_text = re.sub(r'[ـً-ٰٟ]', '', clean_text)
            if not re.search(r'[^\W_]', test_text):
                continue

        raw.append({
            "raw_start": line.start, "raw_end": line.end,
            "text": clean_text, "style": style,
            "x_pos": x_pos, "y_pos": y_pos, "is_space": is_space,
        })

    if not raw:
        return []

    base_ms = sync_ms if sync_ms is not None else min(d["raw_start"] for d in raw)
    for d in raw:
        d["start_ms"] = (d["raw_start"] - base_ms) + offset_ms
        d["end_ms"] = (d["raw_end"] - base_ms) + offset_ms

    # --- 2. Cluster into rows: same style, same time window, same vertical line (y) ---
    active_clusters = []
    for d in sorted(raw, key=lambda z: (z["start_ms"], z["x_pos"])):
        placed = False
        for cluster in active_clusters:
            prev = cluster[0]
            if (d["style"] == prev["style"]
                    and abs(d["start_ms"] - prev["start_ms"]) < 1500
                    and abs(d["end_ms"] - prev["end_ms"]) < 1500
                    and abs(d["y_pos"] - prev["y_pos"]) < 5):
                cluster.append(d)
                placed = True
                break
        if not placed:
            active_clusters.append([d])

    # --- 3. Rebuild each row by x-position; space-markers become spaces ---
    clustered_dialogues = []
    for cluster in active_clusters:
        # Sort by x (RTL-aware) and drop ONLY true overlapping layers (same glyph at
        # near-identical x, e.g. border+fill). The 4px threshold is deliberately tight so
        # legitimate adjacent repeats ("ll", "ss") survive — a 20px threshold would eat them.
        cluster.sort(key=lambda z: z["x_pos"], reverse=(lang_code in RTL_LANGS))
        unique_parts = []
        seen_parts = []
        for x in cluster:
            is_dup = False
            xl = x["text"].lower()
            for seen_text, seen_x in seen_parts:
                # Case-insensitive: a line shown in normal case AND ALL-CAPS (emphasis
                # animation) is one lyric, not two — keep the first (normal) occurrence.
                if xl == seen_text and (abs(x["x_pos"] - seen_x) < 4.0 or len(x["text"].strip()) > 3):
                    is_dup = True
                    break
            if not is_dup:
                seen_parts.append((xl, x["x_pos"]))
                unique_parts.append(x)
        # Tiles can be single characters (char-by-char: word boundaries come from positioned
        # space-markers) OR whole words (word-by-word: each tile is a word, so join with a
        # space). Decide by the average tile length, like the original converter did.
        parts = [" " if x["is_space"] else x["text"] for x in unique_parts]
        real_parts = [p for p in parts if p.strip()]
        if not real_parts:
            continue
        avg_len = sum(len(p) for p in real_parts) / len(real_parts)
        separator = "" if avg_len <= 1.5 else " "
        merged_text = separator.join(parts)
        merged_text = re.sub(r'[ \t]+', ' ', merged_text).strip()
        if not merged_text or _is_op_ed_garbage(merged_text):
            continue
        # RTL tracks keep only lines written in their own script — this drops the
        # English/romaji reference lyrics and presentation-form (pre-shaped) artefacts that
        # the subtitle should not display.
        own_script = SCRIPT_RE_FOR_LANG.get(lang_code)
        if own_script and not own_script.search(merged_text):
            continue
        clustered_dialogues.append({
            "start_ms": min(x["start_ms"] for x in cluster),
            "end_ms": max(x["end_ms"] for x in cluster),
            "text": merged_text,
        })

    # --- 4. Dedup + Arabic RTL normalisation ---
    final_dialogues = []
    for d in sorted(clustered_dialogues, key=lambda z: z["start_ms"]):
        if not d["text"]: continue
        is_dup = False
        clean_d = re.sub(r'[^\w]', '', d["text"])
        for f in final_dialogues:
            clean_f = re.sub(r'[^\w]', '', f["text"])
            if clean_d and clean_d == clean_f and abs(f["start_ms"] - d["start_ms"]) < 4000:
                is_dup = True
                f["end_ms"] = max(f["end_ms"], d["end_ms"])
                f["start_ms"] = min(f["start_ms"], d["start_ms"])
                break
        if not is_dup:
            if visual_rtl and RTL_SCRIPT_RE.search(d["text"]):
                clean_d_text = BIDI_MARKS_RE.sub('', d["text"]).strip()
                if lang_code in RTL_LANGS:
                    d["text"] = fix_rtl_visual_typing(clean_d_text)
                else:
                    d["text"] = wrap_rtl(clean_d_text)
            final_dialogues.append(d)

    return final_dialogues

def get_op_ed_paths(arc_key: str, ep_num: int, lang_code: str, rules: list,
                    dub: bool = False):
    op_path, ed_path = None, None
    # a dubbed track has its own themes where upstream made them
    wanted = ["endub", lang_code] if dub and lang_code == "eng" else [lang_code]
    for op_type in ["OP", "ED"]:
        best_path = None
        for lang in wanted:
            for rule in rules:
                if rule["type"] == op_type and rule["lang"] == lang:
                    if match_rule(arc_key, ep_num, rule["pattern"]):
                        best_path = rule["path"]
                        break
            if best_path:
                break
        if op_type == "OP": op_path = best_path
        else: ed_path = best_path
    return op_path, ed_path

# --- In-Memory Cache for Themes ---
_OP_ED_CACHE = {}
# Case-insensitive index of every .ass path in the repo tree (lowercase -> real path).
# sub.properties occasionally has the wrong case (e.g. "We can ar.ass" vs the real
# "We Can ar.ass"); GitHub raw is case-sensitive, so we correct the case before fetching.
_ASS_PATH_INDEX = {}

def theme_path(path: str):
    """The theme's real path in the upstream tree, or None if it is not there."""
    real = _ASS_PATH_INDEX.get((path or "").lower())
    return "main/" + real if real else None


_THEMES = {}

def load_theme(path: str, lang_code: str):
    """The parsed theme, or None if upstream has no such file. Raises if it exists
    but could not be read, so the episode is retried rather than built without it."""
    if not theme_path(path):
        return None
    key = (path.lower(), lang_code)
    if key not in _THEMES:
        content = fetch_op_ed(path)
        if not content:
            raise RuntimeError(f"theme {path} could not be read")
        _THEMES[key] = Theme(
            content, lambda: process_op_ed_file(content, 0, lang_code, False))
    return _THEMES[key]


def fetch_op_ed(path: str):
    """Fetches the OP/ED template directly into memory and caches it."""
    if not path: return None

    # Correct the case against the real repo tree (no-op if the path is already right
    # or if the file genuinely doesn't exist, which stays a real 404).
    path = _ASS_PATH_INDEX.get(path.lower(), path)

    # 1. Check if we already downloaded this theme into RAM
    if path in _OP_ED_CACHE:
        return _OP_ED_CACHE[path]

    parts = path.split('/')
    filename = parts[-1]
    
    print(f"    [+] Fetching Theme into memory: {filename}")
    download_url = RAW_ASS_BASE_URL + "main/" + urllib.parse.quote(path)
    try:
        content = local_text("main/" + path)
        if content is None:
            req = urllib.request.Request(download_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req) as resp:
                content = resp.read().decode('utf-8-sig', errors='ignore')
            time.sleep(0.5)  # Be nice to GitHub's rate limits
            
        # 2. Save the text directly to our RAM cache for the next episode
        _OP_ED_CACHE[path] = content
        return content
    except Exception as e:
        print(f"    [-] Failed to fetch theme {path}: {e}")
        # Cache the miss too, so a genuinely-absent file (e.g. a theme that
        # sub.properties references but was never uploaded) isn't re-requested
        # for every episode that uses it.
        _OP_ED_CACHE[path] = None
        return None
