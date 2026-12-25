"""Turn a style's font family into an upstream font URL."""
import io
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from ..paths import (FONT_ALIASES_FILE, FONT_NAMES_FILE, LOCAL_FONTS_DIR,
                     LOCAL_FONTS_PREFIX, LOCAL_FONTS_URL)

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
# Family name as declared inside the font file. Built offline by
# tools/build_font_names.py, because reading it means opening every font.
_NAMES = {}
# Fonts we host ourselves, and deliberate substitutions for families nobody
# publishes. Both are consulted only after upstream has been tried.
_LOCAL = {}
_ALIAS = {}

_STRIP_BRACKET = re.compile(r"\[[^\]]*\]")
# Keep letters and digits in any script: stripping to [a-z0-9] turned a Japanese
# family into its Latin tail, so two unrelated faces could share a key.
_NON_ALNUM = re.compile(r"[\W_]+", re.UNICODE)
_EXT = re.compile(r"\.(ttf|otf|ttc)$", re.I)


def _norm(name):
    # NFKC folds the fullwidth forms a font table often uses, so the fullwidth
    # and ASCII spellings of the same family land on one key.
    s = unicodedata.normalize("NFKC", name)
    s = _EXT.sub("", s).lower()
    s = _STRIP_BRACKET.sub("", s)
    return _NON_ALNUM.sub("", s)


def build_index(tree_items):
    """Index every upstream font by its normalised filename. Safe to call twice."""
    _INDEX.clear()
    live = set()
    for item in tree_items:
        path = item.get("path", "") if isinstance(item, dict) else str(item)
        if not path.lower().endswith(FONT_EXT):
            continue
        live.add(path)
        key = _norm(path.rsplit("/", 1)[-1])
        if key:
            _INDEX.setdefault(key, []).append(path)
    _load_names(live)
    _load_local()
    _load_aliases()
    return len(_INDEX)


def _load_names(live):
    """Merge the offline name map, dropping entries whose file has moved away."""
    _NAMES.clear()
    try:
        with io.open(FONT_NAMES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return 0
    stale = 0
    for key, paths in (data.get("names") or {}).items():
        # our own fonts are never in the upstream tree, so they are never stale
        kept = [p for p in paths
                if p.startswith(LOCAL_FONTS_PREFIX) or not live or p in live]
        stale += len(paths) - len(kept)
        if kept:
            _NAMES[key] = kept
    # A small tree means a test fixture, not an upstream move; only a tree the
    # size of the one the map was built from can say an entry really went away.
    built_from = data.get("_font_files") or 0
    if stale and live and len(live) >= built_from / 2:
        print("[!] %d font-name entries point at files no longer upstream; "
              "rerun tools/build_font_names.py." % stale)
    return len(_NAMES)


def _load_local():
    """Index meta/fonts by filename, and by internal name where the map has it."""
    _LOCAL.clear()
    try:
        names = sorted(os.listdir(LOCAL_FONTS_DIR))
    except OSError:
        return 0
    for name in names:
        if not name.lower().endswith(FONT_EXT):
            continue
        key = _norm(name)
        if key:
            _LOCAL.setdefault(key, []).append(LOCAL_FONTS_PREFIX + name)
    # the offline map may also carry the name declared inside a local file
    for key, paths in _NAMES.items():
        local = [p for p in paths if p.startswith(LOCAL_FONTS_PREFIX)]
        if local:
            _LOCAL.setdefault(key, []).extend(local)
    return len(_LOCAL)


def _load_aliases():
    """Deliberate substitutions: serve another family in place of one nobody has."""
    _ALIAS.clear()
    try:
        with io.open(FONT_ALIASES_FILE, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return 0
    for asked, serve in data.items():
        if asked.startswith("_") or not isinstance(serve, str):
            continue
        key, target = _norm(asked), _norm(serve)
        if key and target and key != target:
            _ALIAS[key] = target
    return len(_ALIAS)


def index_names():
    """How many internal family names are known."""
    return len(_NAMES)


def index_local():
    """How many self-hosted font files are indexed."""
    return sum(len(v) for v in _LOCAL.values())


def index_aliases():
    """How many substitutions are configured."""
    return len(_ALIAS)


def local_files_uncited(cited_urls):
    """Fonts in meta/fonts that no track asked for. A file whose name and whose
    internal name both differ from the family the .ass requests is reachable by
    nothing, and that has to be loud rather than silent dead weight."""
    want = set()
    for url in cited_urls:
        if url.startswith(LOCAL_FONTS_URL):
            want.add(urllib.parse.unquote(url[len(LOCAL_FONTS_URL):]))
    try:
        on_disk = [f for f in os.listdir(LOCAL_FONTS_DIR)
                   if f.lower().endswith(FONT_EXT)]
    except OSError:
        return []
    return sorted(f for f in on_disk if f not in want)


def local_files_missing():
    """Aliases and map entries that name a meta/fonts file which is not there."""
    missing = []
    for paths in _NAMES.values():
        for p in paths:
            if p.startswith(LOCAL_FONTS_PREFIX):
                disk = os.path.join(LOCAL_FONTS_DIR, p[len(LOCAL_FONTS_PREFIX):])
                if not os.path.exists(disk):
                    missing.append(p)
    return sorted(set(missing))


def resolve(family, bold=False, italic=False):
    """The upstream path for a family, or None. A file may add a weight suffix,
    never drop one - letting a shorter name win maps 'Impress BT Pace' onto
    'Impress BT'."""
    key = _norm(family)
    if not key:
        return None
    # a substitution is deliberate, so it is honoured before anything is searched
    key = _ALIAS.get(key, key)

    def rank(k):
        tail = k[len(key):]
        return (0 if ("bold" in tail) == bool(bold) else 1,
                0 if ("italic" in tail) == bool(italic) else 1,
                len(tail), k)

    # The filename first: it is exact and needs no map. Then the name declared
    # inside the file, which is what libass actually matches on - an 8.3 name
    # like SHOWG.TTF or an edited one like playboy_edit.ttf never carries it.
    for table in (_INDEX, _NAMES, _LOCAL):
        cands = [k for k in table if k == key or k.startswith(key)]
        if cands:
            return sorted(table[sorted(cands, key=rank)[0]])[0]
    return None


def url_for(path):
    if path.startswith(LOCAL_FONTS_PREFIX):
        return LOCAL_FONTS_URL + urllib.parse.quote(path[len(LOCAL_FONTS_PREFIX):])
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


def _probe(url, timeout):
    """None when the font is there, else why not."""
    # our own fonts are checked on disk: over HTTP they 404 until the push
    if url.startswith(LOCAL_FONTS_URL):
        name = urllib.parse.unquote(url[len(LOCAL_FONTS_URL):])
        return None if os.path.exists(os.path.join(LOCAL_FONTS_DIR, name)) else 404
    req = urllib.request.Request(url, method="HEAD",
                                 headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return None if resp.status == 200 else resp.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except Exception as exc:
        return str(exc) or type(exc).__name__


def check(urls, timeout=10, pauses=(0, 5, 15), budget=180):
    """(gone, unanswered) as (url, why) lists. Only a 404 proves a font is gone;
    anything else is the network, so it is retried and never fails the build."""
    deadline = time.monotonic() + budget

    def again(url):
        return failed[url] if time.monotonic() > deadline else _probe(url, timeout)

    failed = dict.fromkeys(urls, "not checked, out of time")
    with ThreadPoolExecutor(max_workers=8) as pool:
        for pause in pauses:
            if not failed or time.monotonic() + pause > deadline:
                break
            time.sleep(pause)
            whys = list(pool.map(again, failed))
            failed = {url: why for url, why in zip(failed, whys) if why is not None}
    gone = [(u, w) for u, w in failed.items() if w in (404, 410)]
    return gone, [(u, w) for u, w in failed.items() if w not in (404, 410)]
