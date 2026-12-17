"""Language codes, display names, and right-to-left handling."""
import re
import time

LANG_MAP = {
    "ar": "ara", "cs": "cze", "cz": "cze", "de": "ger", "en": "eng", 
    "en cc": "eng", "en-cc": "eng", "en_cc": "eng",
    "es": "spa", "fi": "fin", "fr": "fre", "he": "heb", "iw": "heb", "it": "ita", "pl": "pol",
    "pt": "por", "ptbr": "por", "pt-br": "por", "pt_br": "por",
    "es-419": "spa", "es419": "spa", "es_419": "spa",
    "zh": "chi", "zh-hans": "chi", "zhhans": "chi", "zh_hans": "chi",
    "ru": "rus", "tr": "tur", "id": "ind", "nl": "dut", "vi": "vie",
    "ja": "jpn", "typesetting": "eng"
}

# Display names for the ISO 639-2/B codes LANG_MAP produces.
LANG_NAMES = {
    "ara": "Arabic",  "chi": "Chinese",   "cze": "Czech",   "dut": "Dutch",
    "eng": "English",
    "fin": "Finnish", "fre": "French",    "ger": "German",  "heb": "Hebrew",
    "ind": "Indonesian", "ita": "Italian", "jpn": "Japanese", "pol": "Polish",
    "por": "Portuguese", "rus": "Russian", "spa": "Spanish", "tur": "Turkish",
    "vie": "Vietnamese",
}

# Right-to-left scripts. Presentation forms (U+FB50.., U+FE70..) are left out on
# purpose - those are pre-shaped artefacts we drop, not text to show.
HEBREW_SCRIPT_RE = re.compile(r'[\u0590-\u05FF]')
ARABIC_SCRIPT_RE = re.compile(r'[\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]')
RTL_SCRIPT_RE = re.compile(r'[\u0590-\u05FF\u0600-\u06FF\u0750-\u077F\u08A0-\u08FF]')
SCRIPT_RE_FOR_LANG = {"ara": ARABIC_SCRIPT_RE, "heb": HEBREW_SCRIPT_RE}
RTL_LANGS = frozenset(SCRIPT_RE_FOR_LANG)
BIDI_MARKS_RE = re.compile(r'[\u200e\u200f\u202a\u202b\u202c\u202d\u202e]')

# Short suffix used in a track id, e.g. RO_1_ar.
LANG_SHORT = {
    "ara": "ar", "chi": "zh", "cze": "cs", "dut": "nl", "eng": "en", "fin": "fi",
    "fre": "fr", "ger": "de", "heb": "he", "ind": "id", "ita": "it",
    "jpn": "ja", "pol": "pl", "por": "pt", "rus": "ru", "spa": "es",
    "tur": "tr", "vie": "vi",
}

def wrap_rtl(text: str) -> str:
    """Force an RTL base direction, one line at a time."""
    lines = []
    for line in text.split('\n'):
        line = BIDI_MARKS_RE.sub('', line)
        lines.append(line if not line.strip() else "\u202B%s\u202C" % line)
    return '\n'.join(lines)

def fix_rtl_visual_typing(text: str) -> str:
    """
    Fixes RTL punctuation typed visually and enforces RTL per line.
    Correctly maps Aegisub's visual left (index 0) to the script's logical end.
    Arabic and Hebrew One Pace subs are both typed this way.
    """
    flip_map = str.maketrans('«»()[]{}', '»«)(][}{')
    enclosing_chars = r'"\'«»()[]{}'
    terminal_chars = r'!؟?.,،؛:'
    
    fixed_lines = []
    for line in text.split('\n'):
        # 1. Clean existing BiDi markers
        line = BIDI_MARKS_RE.sub('', line)
        
        if not line.strip():
            fixed_lines.append(line)
            continue
            
        core_text = line.strip()
        
        # 2. Extract ALL punctuation from the LEFT side.
        # In Aegisub, the left side is the visual left. For Arabic, this is the logical END.
        left_enc = ""
        left_term = ""
        while core_text and core_text[0] in enclosing_chars + terminal_chars:
            if core_text[0] in terminal_chars:
                left_term += core_text[0]
            else:
                left_enc += core_text[0]
            core_text = core_text[1:].lstrip()
            
        # 3. Extract ONLY enclosures from the RIGHT side.
        # In Aegisub, the right side is the visual right (logical START).
        # Terminals are purposely ignored here to fix inline typos correctly.
        end_enc = ""
        while core_text and core_text[-1] in enclosing_chars:
            end_enc = core_text[-1] + end_enc
            core_text = core_text[:-1].rstrip()
            
        # 4. Smart Swap Logic
        needs_swap = False
        if left_enc and end_enc:
            # Both sides have quotes -> Typical LTR backward typing.
            needs_swap = True
        elif end_enc and not left_enc:
            # Only end quote. Is it an orphan?
            for char in end_enc:
                if char in core_text:
                    needs_swap = True
                    break
        elif left_enc and not end_enc:
            needs_swap = True
            
        if needs_swap:
            new_start_enc = end_enc.translate(flip_map)
            new_end_enc = left_enc.translate(flip_map)
        else:
            new_start_enc = left_enc
            new_end_enc = end_enc
            
        # 5. Fix inline visual typos
        # Require at least one alphanumeric character inside enclosures to avoid matching
        # the space/punctuation between two separate valid quotes.
        core_text = re.sub(r'»([^«»]*[^\W_][^«»]*)«', r'«\1»', core_text) # Fixes »word«
        core_text = re.sub(r'\)([^()]*[^\W_][^()]*)\(', r'(\1)', core_text) # Fixes )word(
        core_text = re.sub(r'\]([^\[\]]*[^\W_][^\[\]]*)\[', r'[\1]', core_text) # Fixes ]word[
        core_text = re.sub(r'\}([^{}]*[^\W_][^{}]*)\{', r'{\1}', core_text) # Fixes }word{
        
        # 6. Reconstruct line securely
        fixed_line = f"{new_start_enc}{core_text}{left_term}{new_end_enc}"
        fixed_lines.append(f"\u202B{fixed_line}\u202C")
        
    return '\n'.join(fixed_lines)
