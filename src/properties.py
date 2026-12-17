"""Reading upstream's sub.properties."""
import re
from .lang import LANG_MAP

EP_NUMBER = re.compile(r'^\d+(?:\.\d+)?$')


def episode_token(value):
    """'01' -> '1', '01.5' -> '1.5'. A half episode keeps it: LO_1.5, never LO_5."""
    number = float(value)
    return str(int(number)) if number.is_integer() else str(number)


def pad_episode(token):
    """'1' -> '01', '1.5' -> '01.5'. Only the whole part is padded."""
    whole, _, frac = str(token).partition(".")
    return whole.zfill(2) + ("." + frac if frac else "")



def clean_string(s):
    return re.sub(r'[\d\s\-]', '', s).lower()

def parse_properties_rules(prop_text: str) -> list:
    """Parses the sub.properties file into a queryable list of rules."""
    rules = []
    for line in prop_text.split('\n'):
        line = line.strip()
        if not line or line.startswith('#'): continue
        if '.OP' not in line and '.ED' not in line: continue
        
        left, _, path = line.partition('=')
        if not path: continue
        
        # sub.properties has a typo in the Davy Back Fight arc: '{01.06}' should be '{01..06}'
        left = left.replace('{01.06}', '{01..06}')
        
        key_part, op_ed_part = left.rsplit('.', 1)
        is_op = op_ed_part.startswith('OP')
        op_type = "OP" if is_op else "ED"
        
        lang_suffix = op_ed_part[2:].strip('_') # e.g. "de", "ar"
        if lang_suffix in LANG_MAP:
            lang_suffix = LANG_MAP[lang_suffix]
        elif not lang_suffix: 
            lang_suffix = "eng"
            
        rules.append({
            "pattern": key_part, 
            "type": op_type, 
            "lang": lang_suffix, 
            "path": path.strip()
        })
    return rules

def parse_folder_prefixes(prop_text: str) -> dict:
    """Map clean_string(folder name) -> sub.properties prefix, from the '.folder=' lines.

    OP/ED rules key off sub.properties' own prefix (e.g. 'wci', 'fi', 'rts',
    'specials'), which differs from the cleaned folder name for some arcs. The
    '.folder=' lines (e.g. 'wci_*.folder=30 Whole Cake Island') give the exact
    mapping, so we use them to translate a folder into the right OP/ED key.
    """
    out = {}
    for line in prop_text.split('\n'):
        line = line.strip()
        if not line or line.startswith('#') or '.folder=' not in line:
            continue
        left, _, folder = line.partition('=')
        m = re.match(r'^([A-Za-z0-9]+)_\*\.folder$', left.strip())
        if m and folder.strip():
            out[clean_string(folder.strip())] = m.group(1)
    return out

def parse_arc_folders(prop_text: str) -> dict:
    """Map clean_string(folder name) -> the real folder name, from the '.folder=' lines
    (e.g. 'fishmanisland' -> '26 Fishman Island'). Used to place fallback subs in the
    same folder the normal pass uses."""
    out = {}
    for line in prop_text.split('\n'):
        line = line.strip()
        if not line or line.startswith('#') or '.folder=' not in line:
            continue
        _, _, folder = line.partition('=')
        folder = folder.strip()
        if folder:
            out[clean_string(folder)] = folder
    return out

def match_rule(arc: str, ep: int, pattern: str) -> bool:
    """Uses Regex to match an arc and episode number against bash-style brace expansion."""
    def expand_brace(m):
        parts = m.group(1).split(',')
        expanded = []
        for part in parts:
            part = part.strip()
            range_match = re.match(r'^(\d+)\.\.(\d+)$', part)
            if range_match:
                start, end = int(range_match.group(1)), int(range_match.group(2))
                width = len(range_match.group(1)) # Keep zero padding (e.g. 01)
                expanded.append("(?:" + "|".join(f"{i:0{width}d}" for i in range(start, end + 1)) + ")")
            else:
                expanded.append(part)
        return "(?:" + "|".join(expanded) + ")"

    regex = re.sub(r'\{([^}]+)\}', expand_brace, pattern)
    regex = regex.replace('*', '.*')

    target = f"{arc}_{ep:02d}"
    return re.fullmatch(regex, target) is not None
