"""Track labels, ordering, and dropping identical duplicates."""
import re
from .external import EXTERNAL_TAGS, _subtitle_digest
from .lang import LANG_MAP, LANG_NAMES

# {derived id: {marker in the language words: the id it really belongs to}}
VARIANT_ID = {}   # e.g. {"RO_1": {"alternate": "special_RO"}}

# A trailing "_2", "_3"... on an id is the collision counter for a second file
# that mapped to the same (episode, language).
_NUMBERED_TOKEN = re.compile(r'^[a-z]{2,4}_(\d+)$')

_EXTENDED = "EXT"

# Order of the remaining markers once the cut has been accounted for.
_VARIANT_RANK = ("DUB", "Brazil", "Latin America", "Simplified",
                 "CC", "ALT", "Signs")

# A regional variant shares its language's code, so it needs a note to tell it
# apart. The id spells them with a hyphen, which is why testing token == "ptbr"
# never fired.
_REGION_NOTES = {
    "ptbr": "Brazil", "pt-br": "Brazil",
    "es419": "Latin America", "es-419": "Latin America",
    "zhhans": "Simplified", "zh-hans": "Simplified",
}

_LABEL_MARKERS = re.compile(r'\(([^)]*)\)\s*$')

# "English (EXT, CC) (2)" - the trailing count is a collision counter, not a marker.
_LABEL_COLLISION = re.compile(r'\s*\(\s*\d+\s*\)\s*$')


def subtitle_sort_key(entry: dict):
    """Sort by language, then cut (normal before EXT), plain track leading each."""
    label = entry.get("label") or ""
    m = _LABEL_MARKERS.search(_LABEL_COLLISION.sub("", label))
    markers = [part.strip() for part in m.group(1).split(",")] if m else []

    is_extended = 1 if _EXTENDED in markers else 0
    others = [mk for mk in markers if mk != _EXTENDED]

    known = [_VARIANT_RANK.index(mk) for mk in others if mk in _VARIANT_RANK]
    if known:
        rank = min(known)
    elif others:
        rank = len(_VARIANT_RANK)       # a genuinely unrecognised marker sorts last
    else:
        rank = -1                       # unmarked track leads its cut

    return (entry.get("lang", ""), is_extended, rank, label)


def build_subtitle_label(unique_sub_id: str, stremio_id: str, lang_code: str):
    """Label for a variant track, or None for a plain one (client shows its own name)."""
    token = unique_sub_id[len(stremio_id):] if unique_sub_id.startswith(stremio_id) else ""
    token = token.strip("_").lower()
    if not token:
        return None

    notes = []
    if "extended" in token:
        notes.append(_EXTENDED)
    if "dub" in token:
        notes.append("DUB")                   # matches both "_dub_es" and "_es_dub"
    if "alternate" in token:
        notes.append("ALT")
    if "typesetting" in token:
        notes.append("Signs")
    # Upstream ships "en cc" and "en SDH" byte-identical, so they are one track
    # under two names and share a label. Without this, "sdh" matched nothing,
    # returned None, and took the plain English slot off the real subtitle.
    # Whole parts, so a collision suffix like "en_cc_2" still matches.
    if {"cc", "sdh"} & set(token.split("_")):
        notes.append("CC")
    for part in token.split("_"):
        if part in _REGION_NOTES:
            notes.append(_REGION_NOTES[part])
            break
    parts = set(token.split("_"))          # whole words, so "ext" cannot hit "extended"
    for tag in sorted(EXTERNAL_TAGS):
        if tag in parts:
            notes.append(EXTERNAL_TAGS[tag])
    m = _NUMBERED_TOKEN.match(token)
    if m:
        notes.append(m.group(1))

    if not notes:
        # A token is normally just the language suffix, which needs no label. If
        # anything else is left over it is a variant nobody taught us yet, and
        # returning None would hand it the plain track's slot -- which is how
        # "sdh" displaced the real English subtitle on 101 episodes. Name it
        # instead, so a new upstream variant shows up as itself.
        # LANG_MAP holds the filename suffixes; LANG_NAMES the 639-2 codes it
        # produces, which is what a file with no language word is named after.
        unknown = [p for p in token.split("_")
                   if p and p not in LANG_MAP and p not in LANG_NAMES]
        if not unknown:
            return None
        notes = [p.upper() for p in unknown]

    return f"{LANG_NAMES.get(lang_code, lang_code.upper())} ({', '.join(notes)})"

def dedup_and_label(subtitles_dict: dict) -> dict:
    """Drop byte-identical same-language duplicates, then label the variants."""
    dropped = labeled = 0
    for ep_id, subs in subtitles_dict.items():
        seen, kept = {}, []
        for s in subs:
            s.pop("label", None)   # recompute from scratch; never carry a stale label
            digest = _subtitle_digest(s.get("url", ""))
            key = (s.get("lang"), digest)
            if digest and key in seen:
                print(f"    [dup] {ep_id}: dropped '{s.get('id')}' (identical to '{seen[key]}')")
                dropped += 1
                continue
            if digest:
                seen[key] = s.get("id")
            label = build_subtitle_label(s.get("id", ""), ep_id, s.get("lang", ""))
            if label:
                s["label"] = label
                labeled += 1
            kept.append(s)

        # Tracks still sharing a language and label would look identical — number them.
        groups = {}
        for s in kept:
            groups.setdefault((s.get("lang"), s.get("label")), []).append(s)
        for (lang, label), members in groups.items():
            if len(members) < 2:
                continue
            base = label or LANG_NAMES.get(lang, str(lang).upper())
            for n, s in enumerate(members[1:], start=2):
                s["label"] = f"{base} ({n})"
                labeled += 1

        subtitles_dict[ep_id] = kept

    print(f"[+] Variant labels added: {labeled} | identical duplicates dropped: {dropped}")
    return subtitles_dict
