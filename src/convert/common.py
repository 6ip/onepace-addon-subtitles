"""Pieces shared by the VTT converter and the OP/ED reader."""
import re
from ..lang import RTL_LANGS

# --- Regex Patterns ---
_KARAOKE_PATTERN = re.compile(r'(karaoke|kara|romaji|rom|kanji|furigana|credits?)')
_OP_ED_STYLE_PATTERN = re.compile(r'(op\d*|ed\d*|ending|opening|song)')
_SPA_ENGLISH_STYLE = re.compile(r'(main|flashback|thought|secondary|caption|title)')
_X_POS_PATTERN = re.compile(r'\\(?:pos|move)\(([-+]?\d*\.?\d+)')
_Y_POS_PATTERN = re.compile(r'\\(?:pos|move)\s*\([-+]?\d*\.?\d+\s*,\s*([-+]?\d*\.?\d+)')

def _sort_and_dedup_cluster(cluster: list, lang_code: str) -> list:
    """Sort a cluster by x_pos (RTL-aware) and remove duplicate layers."""
    cluster.sort(key=lambda x: x["x_pos"], reverse=(lang_code in RTL_LANGS))
    unique_parts = []
    seen_parts = []
    for x in cluster:
        is_layer_dup = False
        for seen_text, seen_x in seen_parts:
            if x["text"] == seen_text:
                if abs(x["x_pos"] - seen_x) < 20.0 or len(x["text"].strip()) > 3:
                    is_layer_dup = True
                    break
        if not is_layer_dup:
            seen_parts.append((x["text"], x["x_pos"]))
            unique_parts.append(x)
    return unique_parts

def _is_op_ed_garbage(text: str) -> bool:
    """Drop a reconstructed line that is clearly a failed char-by-char rebuild:
    a Latin vowel-soup run (consonants got filtered out) or <2 real characters.
    Kept deliberately conservative so it never drops legitimate non-Latin lyrics."""
    if re.search(r'[AaEeIiOoUuYy]{8,}', text):
        return True
    if len(re.findall(r'[^\W_]', text)) < 2:
        return True
    return False
