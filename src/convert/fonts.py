"""Turn a style's font family into an upstream font URL."""
import re
import urllib.parse
import urllib.request

RAW_BASE = "https://raw.githubusercontent.com/one-pace/one-pace-public-subtitles/refs/heads/main/"
FONT_EXT = (".ttf", ".otf", ".ttc")

# Shipped on every track so an unmatched family lands on a face with the right
# coverage instead of boxes. Latin, then Arabic, then the marker's own.
BASELINE = (
    ("FOT-Greco Std DB Strp", False, False),
    ("Impress BT Pace", False, False),
    ("Bahij Nassim", False, False),
    ("Duality", False, False),
)

_INDEX = {}

_STRIP_BRACKET = re.compile(r"\[[^\]]*\]")
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_EXT = re.compile(r"\.(ttf|otf|ttc)$")


def _norm(name):
    s = _EXT.sub("", name.lower())
    s = _STRIP_BRACKET.sub("", s)
    return _NON_ALNUM.sub("", s)


def build_index(tree_items):
    """Index every upstream font by its normalised filename. Safe to call twice."""
    _INDEX.clear()
    for item in tree_items:
        path = item.get("path", "") if isinstance(item, dict) else str(item)
        if not path.lower().endswith(FONT_EXT):
            continue
        key = _norm(path.rsplit("/", 1)[-1])
        if key:
            _INDEX.setdefault(key, []).append(path)
    return len(_INDEX)


def resolve(family, bold=False, italic=False):
    """The upstream path for a family, or None. A file may add a weight suffix,
    never drop one - letting a shorter name win maps 'Impress BT Pace' onto
    'Impress BT'."""
    key = _norm(family)
    if not key:
        return None
    cands = [k for k in _INDEX if k == key or k.startswith(key)]
    if not cands:
        return None

    def rank(k):
        tail = k[len(key):]
        return (0 if ("bold" in tail) == bool(bold) else 1,
                0 if ("italic" in tail) == bool(italic) else 1,
                len(tail), k)

    return sorted(_INDEX[sorted(cands, key=rank)[0]])[0]


def url_for(path):
    return RAW_BASE + urllib.parse.quote(path)


def urls_for(families, baseline=True):
    """(urls, unresolved) for an iterable of (family, bold, italic)."""
    urls, seen, unresolved = [], set(), []
    wanted = list(families) + (list(BASELINE) if baseline else [])
    for entry in wanted:
        family, bold, italic = entry if isinstance(entry, (tuple, list)) else (entry, False, False)
        path = resolve(family, bold, italic)
        if path is None:
            if family not in unresolved:
                unresolved.append(family)
            continue
        url = url_for(path)
        if url not in seen:
            seen.add(url)
            urls.append(url)
    return urls, unresolved


def check(urls, timeout=20):
    """Font URLs that do not answer 200. An upstream move fails silently in a
    player, so the build should notice it instead."""
    bad = []
    for url in urls:
        req = urllib.request.Request(url, method="HEAD",
                                     headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                if resp.status != 200:
                    bad.append((url, resp.status))
        except Exception as exc:
            bad.append((url, str(exc)))
    return bad
