"""Full QC over meta/subtitles.json and the .ass files it points at.

    python tools/qc.py            # against this repo
    QC_REPO=<path> python tools/qc.py

Exits non-zero on a failure, so it can gate a push."""
import io, json, os, re, sys, collections, urllib.parse, subprocess

REPO = os.environ.get(
    "QC_REPO", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SUBS = os.path.join(REPO, "meta", "subs")
JSON = os.path.join(REPO, "meta", "subtitles.json")
sys.path.insert(0, REPO)
from src.paths import CDN_SRT_BASE_URL as PREFIX  # noqa: E402

fail, warn = [], []
def bad(msg):  fail.append(msg); print("  [FAIL]", msg)
def soft(msg): warn.append(msg); print("  [warn]", msg)
def ok(msg):   print("  [ok]  ", msg)

data = json.load(io.open(JSON, encoding="utf-8"))
entries = [(eid, e) for eid, lst in data.items() for e in lst]
print(f"\n=== subtitles.json: {len(data)} episodes, {len(entries)} tracks ===")

# 1. URL space
n_vtt = sum(1 for _, e in entries if e["url"].endswith(".vtt"))
n_ass = sum(1 for _, e in entries if e["url"].endswith(".ass"))
(ok if n_vtt == 0 else bad)(f"extensions: {n_ass} .ass, {n_vtt} .vtt")
offp = [e["url"] for _, e in entries if not e["url"].startswith(PREFIX)]
(ok if not offp else bad)(f"url prefix: {len(offp)} off-prefix" + (f" e.g. {offp[0]}" if offp else ""))

# 2. json -> disk
missing, paths = [], {}
for eid, e in entries:
    rel = urllib.parse.unquote(e["url"][len(PREFIX):])
    p = os.path.join(SUBS, *rel.split("/"))
    paths[p] = paths.get(p, 0) + 1
    if not os.path.exists(p):
        missing.append(rel)
(ok if not missing else bad)(f"referenced files on disk: {len(missing)} missing" + (f" e.g. {missing[0]}" if missing else ""))
dupe = [p for p, n in paths.items() if n > 1]
(ok if not dupe else bad)(f"one entry per file: {len(dupe)} files referenced twice")

# 3. disk -> json (orphans)
on_disk_ass, on_disk_vtt = set(), set()
for root, _, files in os.walk(SUBS):
    for f in files:
        (on_disk_ass if f.endswith(".ass") else on_disk_vtt if f.endswith(".vtt") else set()).add(os.path.join(root, f))
def is_copy(p):
    here = os.path.dirname(p)
    body = open(p, "rb").read()
    return any(os.path.dirname(q) == here and os.path.exists(q)
               and os.path.getsize(q) == len(body) and open(q, "rb").read() == body
               for q in paths)
unlisted = sorted(on_disk_ass - set(paths))
orphan = [p for p in unlisted if not is_copy(p)]
print(f"  [info]  {len(unlisted) - len(orphan)} unlisted duplicate(s) kept on disk")
(ok if not orphan else bad)(f"orphan .ass on disk: {len(orphan)}" + (f" e.g. {os.path.relpath(orphan[0], SUBS)}" if orphan else ""))
(ok if not on_disk_vtt else bad)(f"no stale .vtt left: {len(on_disk_vtt)} remain")

# 4. ids unique per episode
clash = [eid for eid, lst in data.items() if len({e['id'] for e in lst}) != len(lst)]
(ok if not clash else bad)(f"ids unique within an episode: {len(clash)} episodes clash")

# 5. fonts arrays
nofont = [e["id"] for _, e in entries if not e.get("fonts")]
(ok if not nofont else bad)(f"every track has fonts: {len(nofont)} without" + (f" e.g. {nofont[0]}" if nofont else ""))
allf = sorted({u for _, e in entries for u in e.get("fonts", [])})
print(f"  [info]  {len(allf)} distinct font URLs; "
      f"per-track min/median/max = "
      f"{min((len(e.get('fonts',[])) for _,e in entries), default=0)}/"
      f"{sorted(len(e.get('fonts',[])) for _,e in entries)[len(entries)//2]}/"
      f"{max((len(e.get('fonts',[])) for _,e in entries), default=0)}")
import src.paths as _P
OURS = _P.LOCAL_FONTS_URL
nonraw = [u for u in allf
          if not u.startswith("https://raw.githubusercontent.com/one-pace/")
          and not u.startswith(OURS)]
mine = [u for u in allf if u.startswith(OURS)]
(ok if not nonraw else bad)(f"font urls upstream or ours: {len(nonraw)} third-party")
print(f"  [info]  {len(mine)} font(s) served from meta/fonts")

# 6. file structure
HEAD_RE = re.compile(r"^\[Script Info\]", re.M)
STY_RE  = re.compile(r"^\[V4\+ Styles\]", re.M)
EVT_RE  = re.compile(r"^\[Events\]", re.M)
sizes, nobrand, multibrand, nowarn, nodlg, broken, doubled, slots, lyr = [], [], [], [], [], [], [], collections.Counter(), 0
for p in sorted(paths):
    if not os.path.exists(p):
        continue
    raw = open(p, "rb").read()
    sizes.append((len(raw), p))
    t = raw.decode("utf-8-sig", errors="replace")
    if not (HEAD_RE.search(t) and STY_RE.search(t) and EVT_RE.search(t)):
        broken.append(p)
    if t.count("[Events]") != 1 or t.count("[V4+ Styles]") != 1:
        doubled.append(p)
    if "WEBVTT" in t:
        broken.append(p)
    dlg = [l for l in t.splitlines() if l.startswith("Dialogue:")]
    if not dlg:
        nodlg.append(p)
    b = [l for l in dlg if ",OnePaceAddon," in l]
    if not b: nobrand.append(p)
    elif len(b) > 1: multibrand.append(p)
    else:
        m = re.search(r"^Style: OnePaceAddon,[^\n]*", t, re.M)
        if m: slots[m.group(0).split(",")[18]] += 1
    if "Enable \"Style ASS subtitles\"" not in t and "Enable &quot;" not in t:
        nowarn.append(p)
    if "OnePaceLyrics" in t:
        lyr += 1

(ok if not broken else bad)(f"ASS structure sound: {len(broken)} malformed" + (f" e.g. {os.path.relpath(broken[0], SUBS)}" if broken else ""))
(ok if not nodlg else bad)(f"every file has dialogue: {len(nodlg)} empty")
(ok if not doubled else bad)(f"one [Events] and one [V4+ Styles] per file: {len(doubled)} doubled" + (f" e.g. {os.path.relpath(doubled[0], SUBS)}" if doubled else ""))
(ok if not nobrand else bad)(f"brand marker present: {len(nobrand)} without")
(ok if not multibrand else bad)(f"exactly one brand marker: {len(multibrand)} with more")
(ok if not nowarn else bad)(f"warning line present: {len(nowarn)} without")
print(f"  [info]  brand slots: {dict(slots)}")
print(f"  [info]  files carrying OP/ED lyrics: {lyr}")

sizes.sort()
tot = sum(s for s, _ in sizes)

# 8. promoted song lines; only git tells them from always-rendered karaoke
import re as _re, subprocess as _sp
_TAGS = _re.compile(r"\{[^}]*\}")
def _t(x):
    try:
        h, m, sec = x.strip().split(":")
        return (int(h) * 3600 + int(m) * 60 + float(sec)) * 1000
    except Exception:
        return None
def _ev(txt, kind):
    out, sec_ = set(), None
    for _raw in txt.splitlines():
        _s = _raw.strip()
        if _s.startswith("[") and _s.endswith("]"):
            sec_ = _s.lower(); continue
        if sec_ != "[events]" or not _s.startswith(kind + ":"):
            continue
        _f = _s.split(",", 9)
        if len(_f) >= 10:
            out.add((_f[1].strip(), _f[2].strip(), _f[3].strip(), _f[9].rstrip()))
    return out
_changed = _sp.run(["git", "-C", REPO, "diff", "--name-only", "--", "meta/subs"],
                   capture_output=True).stdout.decode("utf-8").splitlines()
_SONG = _re.compile(r"karaoke|romaji|lyric|translation", _re.I)
_NOT_SONG = _re.compile(
    r"kanji|credit|caption|sign|note|title|main|default|staff|furigana", _re.I)
promoted_n = clash = tiled = dup = 0
promoted_files = []
for _path in _changed:
    _r = _sp.run(["git", "-C", REPO, "show", "HEAD:" + _path], capture_output=True)
    if _r.returncode:
        continue
    _new_p = os.path.join(REPO, _path)
    try:
        _new = io.open(_new_p, encoding="utf-8-sig").read()
    except OSError:
        continue
    _old = _r.stdout.decode("utf-8-sig")
    _prom = (_ev(_old, "Comment") & _ev(_new, "Dialogue")) - _ev(_old, "Dialogue")
    if not _prom:
        continue
    promoted_n += len(_prom)
    promoted_files.append(_path)
    _others, sec_ = [], None
    for _raw in _new.splitlines():
        _s = _raw.strip()
        if _s.startswith("[") and _s.endswith("]"):
            sec_ = _s.lower(); continue
        if sec_ != "[events]" or not _s.startswith("Dialogue:"):
            continue
        _f = _s.split(",", 9)
        if len(_f) < 10:
            continue
        if (_f[1].strip(), _f[2].strip(), _f[3].strip(), _f[9].rstrip()) in _prom:
            continue
        if _f[3].strip() == "OnePaceAddon" or "\\fscx0" in _f[9]:
            continue                      # our own badge and hidden warning
        if _SONG.search(_f[3]) and not _NOT_SONG.search(_f[3]):
            continue      # a second lyric layer is authored, not a clash
        a, b = _t(_f[1]), _t(_f[2])
        if a is not None and b is not None and b > a and _TAGS.sub("", _f[9]).strip():
            _others.append((a, b))
    for _st, _en, _sty, _body in _prom:
        a, b = _t(_st), _t(_en)
        if a is None or b is None:
            continue
        if any(y > a and x < b for x, y in _others):
            clash += 1
        if _re.search(r"\\(?:pos|move|clip|org)\b|\{\s*=\s*\d+\s*\}", _body):
            tiled += 1
    _seen = []
    for _st, _en, _sty, _body in sorted(_prom, key=lambda k: _t(k[0]) or 0):
        a, b = _t(_st), _t(_en)
        if a is None or b is None:
            continue
        _w = _TAGS.sub("", _body).replace("\\N", " ").strip()
        if any(w == _w and y > a and x < b for x, y, w in _seen):
            dup += 1
        else:
            _seen.append((a, b, _w))
print(f"  [info]  {promoted_n} line(s) promoted in {len(promoted_files)} track(s) vs HEAD")
(ok if not clash else bad)(f"no promoted line under other dialogue: {clash} clash(es)")
(ok if not tiled else bad)(f"no tiled fragment promoted: {tiled} tiled line(s)")
(ok if not dup else bad)(f"no lyric promoted twice over itself: {dup} copy(ies)")

print(f"\n=== size: {len(sizes)} files, {tot/2**20:.1f} MiB total ===")
if sizes:
    print(f"  median {sizes[len(sizes)//2][0]/1024:.0f} KiB | "
          f"p90 {sizes[int(len(sizes)*.9)][0]/1024:.0f} KiB | "
          f"p99 {sizes[int(len(sizes)*.99)][0]/1024:.0f} KiB")
    print("  largest:")
    for s, p in sizes[-5:][::-1]:
        print(f"    {s/1024:8.0f} KiB  {os.path.relpath(p, SUBS)}")
over = [os.path.relpath(p, SUBS) for s, p in sizes if s > 95 * 2**20]
(ok if not over else bad)(f"every file under GitHub's 100 MB limit: {len(over)} too big" + (f" e.g. {over[0]}" if over else ""))

# 7. coverage against the committed json
try:
    old = json.loads(subprocess.run(["git","-C",REPO,"show","HEAD:meta/subtitles.json"],
                                    capture_output=True, check=True).stdout.decode("utf-8"))
    def pairs(d): return {(eid, e["lang"]) for eid, lst in d.items() for e in lst}
    lost = pairs(old) - pairs(data)
    gained = pairs(data) - pairs(old)
    (ok if not lost else bad)(f"no (episode, language) lost vs HEAD: {len(lost)} lost, {len(gained)} gained")
    for x in sorted(lost)[:8]:
        print("      lost:", x)
    print(f"  [info]  episodes HEAD {len(old)} -> now {len(data)}; tracks "
          f"{sum(len(v) for v in old.values())} -> {len(entries)}")
except Exception as e:
    soft(f"could not compare against HEAD: {e}")

print(f"\n=== {len(fail)} failures, {len(warn)} warnings ===")
sys.exit(1 if fail else 0)
