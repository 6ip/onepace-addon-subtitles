"""The legacy VTT converter."""
import re
import pysubs2
from .common import _KARAOKE_PATTERN, _OP_ED_STYLE_PATTERN, _SPA_ENGLISH_STYLE, _X_POS_PATTERN, _Y_POS_PATTERN, _sort_and_dedup_cluster
from ..lang import BIDI_MARKS_RE, RTL_LANGS, RTL_SCRIPT_RE, fix_rtl_visual_typing

def _spa_styles_hold_dialogue(subs) -> bool:
    """False when Main/Caption hold the Spanish itself (dropping them would empty the episode)."""
    survive = blocked = 0
    for line in subs:
        if line.is_comment:
            continue
        style = line.style.lower()
        if _KARAOKE_PATTERN.search(style) or r"\k" in line.text.lower():
            continue
        if _SPA_ENGLISH_STYLE.search(style):
            blocked += 1
        else:
            survive += 1
    return not (survive < 60 and blocked > 100)


def ms_to_vtt_time(ms: int) -> str:
    """Helper to convert integer milliseconds back to WEBVTT timestamp formatting."""
    h = ms // 3600000
    ms %= 3600000
    m = ms // 60000
    ms %= 60000
    s = ms // 1000
    ms %= 1000
    return f"{h:02d}:{m:02d}:{s:02d}.{ms:03d}"

def ass_to_vtt(ass_content: str, op_dialogues: list = None, ed_dialogues: list = None,
               lang_code: str = "eng", spa_style_filter: bool = True) -> str:
    # Strip invisible typesetter spacers ({...alphaFF...}word{...alpha00...}) on a SINGLE line.
    # The \n exclusions keep this from crossing line boundaries and eating real title-card
    # text that uses fade-in animations (e.g. \1a&HFF&\t(...,\1a&H00&)).
    ass_content = re.sub(r'(\{[^}\n]*\\(?:alpha|[1-4]a)&HFF&[^}\n]*\})[^{\n]+(\{[^}\n]*\\(?:alpha|[1-4]a)&H00&[^}\n]*\})', r'\1\2', ass_content)
    subs = pysubs2.SSAFile.from_string(ass_content)
    
    op_start_ms = None
    ed_start_ms = None
    dialogues = []

    # Only the subs repo hides English in Main/Caption on a Spanish track; our own
    # files are a different production, so they are converted as they are.
    skip_spa_styles = (spa_style_filter and lang_code == "spa"
                       and _spa_styles_hold_dialogue(subs))

    for line in subs:
        name = line.name.lower()
        style = line.style.lower()
        effect = line.effect.lower()
        text_raw = line.text

        if line.is_comment:
            if name == "op":
                op_start_ms = line.start
            elif name in ["ed", "ending"] or "ending" in style:
                ed_start_ms = line.start
            
            if not _OP_ED_STYLE_PATTERN.search(style):
                continue

        if _KARAOKE_PATTERN.search(style):
            continue
            
        if r"\k" in text_raw.lower() or name in ["lead-in", "hi-light", "verse", "karaoke", "mask", "glow", "shape", "gradient", "dust", "petals", "border clip", "move", "circle", "cross"]:
            continue

        if lang_code != "ara" and ("fx" in effect or "effector" in effect or "kara effector" in text_raw.lower()):
            continue
            
        if skip_spa_styles and _SPA_ENGLISH_STYLE.search(style):
            continue

        x_pos = 0.0
        pos_match_x = _X_POS_PATTERN.search(text_raw)
        if pos_match_x:
            try: x_pos = float(pos_match_x.group(1))
            except ValueError: pass

        y_pos = 1000.0
        pos_match_y = _Y_POS_PATTERN.search(text_raw)
        if pos_match_y:
            try: y_pos = float(pos_match_y.group(1))
            except ValueError: pass
                
        dialogues.append((line, x_pos, y_pos))

    processed_dialogues = []
    
    for line, x_pos, y_pos in dialogues:
        text_raw = line.text
        
        if re.search(r'\\p[1-9]\d*', text_raw):
            continue

        text = line.plaintext.replace(r"\h", " ").replace("\\h", " ")
        
        text = text.replace("\\N", "\n").replace("\\n", "\n")
        text = BIDI_MARKS_RE.sub('', text).strip('\r\n\t')

        if text == "" or "mpv.io" in text.lower() or "mpvio" in text.lower():
            continue
          
        test_text = re.sub(r'[\u0640\u064B-\u065F\u0670]', '', text)
        if not re.search(r'[^\W_]', test_text):
            continue
            
        if "code" in line.effect.lower() or "template" in line.effect.lower() or "fxgroup" in text_raw.lower() or "_g." in text_raw.lower() or "retime" in text_raw.lower():
            continue
            
        clean_lower = text.strip().lower()
        if clean_lower == line.style.lower() or clean_lower == "roger monologue":
            continue
        if re.fullmatch(r"(op|ed)[ -][a-z]+", clean_lower) or re.fullmatch(r"[a-z]+[ -](op|ed)", clean_lower):
            continue
        if re.search(r'^[-=]{3,}.*[-=]{3,}$', clean_lower) or re.fullmatch(r'[-=\s]+', clean_lower):
            continue
        if clean_lower.strip(' -=_') in ["ending", "opening", "op", "ed", "dialogue", "credits", "title", "signs"]:
            continue

        processed_dialogues.append({
            "start_ms": line.start,
            "end_ms": line.end,
            "text": text.strip(),
            "style": line.style.lower(),
            "x_pos": x_pos,
            "y_pos": y_pos,
            "effect": line.effect.lower()
        })

    active_clusters = []
    for d in processed_dialogues:
        placed = False
        for cluster in active_clusters:
            prev = cluster[0]
            time_match = abs(d["start_ms"] - prev["start_ms"]) < 200 and abs(d["end_ms"] - prev["end_ms"]) < 200
            
            # 5px tolerance: tilted multi-layer signs have slightly different y_pos values per layer
            if d["style"] == prev["style"] and time_match and abs(d["y_pos"] - prev["y_pos"]) < 5:
                cluster.append(d)
                placed = True
                break
        if not placed:
            active_clusters.append([d])

    clustered_dialogues = []
    for cluster in active_clusters:
        unique_parts = _sort_and_dedup_cluster(cluster, lang_code)

        parts = [x["text"] for x in unique_parts]
        valid_parts = [p for p in parts if p.strip()]
        if not valid_parts:
            continue

        avg_len = sum(len(re.sub(r'[\u0640\u064B-\u065F\u0670]', '', p)) for p in valid_parts) / len(valid_parts)
        separator = "" if avg_len <= 3.0 else " "
        
        merged_text = separator.join(parts)
        merged_text = re.sub(r'[ \t]+', ' ', merged_text).strip()
        
        clean_no_marks = re.sub(r'[\u0640\u064B-\u065F\u0670]', '', merged_text).strip().lower()
        if len(clean_no_marks) == 1:
            valid_singles = "aioyeuàôو"
            style = cluster[0]["style"]
            effect = cluster[0]["effect"]
            if clean_no_marks not in valid_singles and not clean_no_marks.isdigit():
                continue
            if clean_no_marks.isdigit() and ("fx" in effect or "kara" in style or "title" in style or "sign" in style):
                continue
                
        if lang_code in RTL_LANGS:
            if RTL_SCRIPT_RE.search(merged_text):
                merged_text = fix_rtl_visual_typing(merged_text)

        style = cluster[0]["style"]
        if re.search(r'(title|caption|sign)', style):
            merged_text = f"<b>{merged_text}</b>"

        clustered_dialogues.append({
            "start_ms": min(x["start_ms"] for x in cluster),
            "end_ms": max(x["end_ms"] for x in cluster),
            "text": merged_text,
            "style": style,
            "y_pos": sum(x["y_pos"] for x in cluster) / len(cluster)
        })

    if op_dialogues and op_start_ms is not None:
        for op_line in op_dialogues:
            clustered_dialogues.append({
                "start_ms": op_line["start_ms"] + op_start_ms,
                "end_ms": op_line["end_ms"] + op_start_ms,
                "text": op_line["text"],
                "style": "op",
                "y_pos": 1000.0
            })
            
    if ed_dialogues and ed_start_ms is not None:
        for ed_line in ed_dialogues:
            clustered_dialogues.append({
                "start_ms": ed_line["start_ms"] + ed_start_ms,
                "end_ms": ed_line["end_ms"] + ed_start_ms,
                "text": ed_line["text"],
                "style": "ed",
                "y_pos": 1000.0
            })

    clustered_dialogues.sort(key=lambda x: (x["start_ms"], x["text"]))
    
    merged_dialogues = []
    for d in clustered_dialogues:
        placed = False
        for m in reversed(merged_dialogues):
            if d["start_ms"] - m["end_ms"] > 1500:
                break
                
            if d["text"] == m["text"] and d["start_ms"] <= m["end_ms"] + 500:
                m["end_ms"] = max(m["end_ms"], d["end_ms"])
                m["start_ms"] = min(m["start_ms"], d["start_ms"])
                placed = True
                break
                
        if not placed:
            merged_dialogues.append(d)

    processed_dialogues = merged_dialogues

    vtt_lines = [
        "WEBVTT",
        "",
        "STYLE",
        "::cue(c.color9CD5FF) { color: #9CD5FF; }",
        "",
        "1",
        "00:00:01.000 --> 00:00:07.000 line:5% align:center",
        "<b><c.color9CD5FF>One Pace Addon</c></b>",
        ""
    ]
    
    grouped_dialogues = {}
    for d in processed_dialogues:
        time_key = (d["start_ms"], d["end_ms"])
        if time_key not in grouped_dialogues:
            grouped_dialogues[time_key] = []
            
        if not any(item["text"] == d["text"] for item in grouped_dialogues[time_key]):
            grouped_dialogues[time_key].append(d)

    counter = 2
    for (start, end), items in grouped_dialogues.items():
        # Push top-positioned items last so they don't bury main dialogue (< 150 = extreme top edge)
        items.sort(key=lambda x: (
            x.get("y_pos", 1000) < 150 or bool(re.search(r'(note|top)', x.get("style", "").lower())),
            x.get("y_pos", 1000)
        ))
        
        texts = [x["text"] for x in items]
        
        vtt_lines.append(str(counter))
        vtt_lines.append(f"{ms_to_vtt_time(start)} --> {ms_to_vtt_time(end)}")
        vtt_lines.append("\n".join(texts))
        vtt_lines.append("")
        counter += 1

    return "\n".join(vtt_lines)
