"""Print a commit message describing the staged changes.

Run after `git add`, before `git commit`:
    python -u report.py > msg.txt || echo "[auto] subtitles refreshed" > msg.txt
    git commit -F msg.txt

Reporting must never block the commit, so the caller keeps a fallback message.
"""
import json
import os
import re
import subprocess
import sys
from urllib.parse import unquote

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX = "meta/subtitles.json"
HASHES = "hashes.json"
MAX_LISTED = 6

LANG_NAMES = {
    "ara": "Arabic", "chi": "Chinese", "cze": "Czech", "dut": "Dutch", "eng": "English",
    "fin": "Finnish", "fre": "French", "ger": "German", "heb": "Hebrew",
    "ind": "Indonesian", "ita": "Italian", "jpn": "Japanese", "pol": "Polish",
    "por": "Portuguese", "rus": "Russian", "spa": "Spanish", "tur": "Turkish",
    "vie": "Vietnamese",
}


def git(*args):
    out = subprocess.run(
        ["git", "-c", "core.quotepath=off", *args], cwd=BASE_DIR, capture_output=True, text=True, encoding="utf-8"
    )
    return out.stdout if out.returncode == 0 else ""


def blob(rev, path):
    try:
        return json.loads(git("show", f"{rev}:{path}"))
    except ValueError:
        return {}


def episode_name(url_or_path):
    """'meta/subs/08 Reverse Mountain/02/RM_2_ru.ass' -> 'Reverse Mountain 2'."""
    tail = unquote(url_or_path)
    if "meta/subs/" not in tail:
        return None
    part = tail.split("meta/subs/")[-1].split("/")
    if len(part) < 2:
        return None
    arc = re.sub(r"^\d+\s+", "", part[0])
    number = re.fullmatch(r"0*(\d+(?:\.\d+)?)", part[1])
    return f"{arc} {number[1]}" if number else arc


def lang(code):
    return LANG_NAMES.get(code, code)


def track_name(entry):
    """'English (DUB)', without the '(2)' that only tells twins apart."""
    label = re.sub(r"\s*\(\d+\)$", "", entry.get("label") or "")
    return label or lang(entry.get("lang", "?"))


def path_tracks(*indexes):
    """Map a repo path to its track, using the urls in each index."""
    out = {}
    for index in indexes:
        for entries in index.values():
            for e in entries:
                url = unquote(e.get("url", ""))
                if "meta/subs/" in url:
                    out["meta/subs/" + url.split("meta/subs/")[-1]] = e
    return out


def shared_name(entries):
    """The name every track shares, else their language, else ''."""
    for name in (track_name, lambda e: lang(e.get("lang", "?"))):
        names = {name(e) for e in entries}
        if len(names) == 1:
            return names.pop()
    return ""


def name_for(ep_id, *indexes):
    """Prefer the arc name from the path; fall back to the raw episode id."""
    for index in indexes:
        for entry in index.get(ep_id) or []:
            got = episode_name(entry.get("url", ""))
            if got:
                return got
    return ep_id


def count(n, noun):
    return f"{n} {noun}" + ("" if n == 1 else "s")


def natural(text):
    """Sort 'Alabasta 2' before 'Alabasta 12'."""
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", text)]


def join_capped(items):
    items = sorted(set(items), key=natural)
    shown = items[:MAX_LISTED]
    extra = len(items) - len(shown)
    return ", ".join(shown) + (f" +{extra} more" if extra else "")


def staged_files():
    """Subtitle files added, modified, renamed and deleted in the index."""
    added, modified, renamed, deleted = [], [], [], []
    out = git("diff", "--cached", "--name-status", "-M", "--", "meta/subs/")
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 2:
            continue
        status, path = parts[0], parts[-1]
        if not path.endswith(".ass"):
            continue
        if status.startswith("R"):
            renamed.append(path)
        elif status.startswith("A"):
            added.append(path)
        elif status.startswith("M"):
            modified.append(path)
        elif status.startswith("D"):
            deleted.append(path)
    return added, modified, renamed, deleted


def missing_from(index, other):
    """{episode: entries} whose id the other index does not carry."""
    out = {}
    for ep, entries in index.items():
        ids = {e.get("id") for e in other.get(ep, [])}
        rest = [e for e in entries if e.get("id") not in ids]
        if rest:
            out[ep] = rest
    return out


def refonted(before, after, touched):
    """How many tracks got new font links while their file stayed the same."""
    old = path_tracks(before)
    return sum(1 for path, e in path_tracks(after).items()
               if path in old and path not in touched
               and e.get("fonts") != old[path].get("fonts"))


def describe(files, before, after, versions):
    """The commit message for one staged change."""
    added, rewritten, renamed, deleted = files
    gained, lost = missing_from(after, before), missing_from(before, after)
    new_eps = set(after) - set(before)
    tracks = path_tracks(before, after)
    listed_in = [path_tracks(before), path_tracks(after)]
    # A duplicate is stored but not listed, so its changes are invisible.
    modified = [p for p in rewritten
                if not all(listed_in) or all(p in index for index in listed_in)]
    changed = [tracks.get(p, {}) for p in modified]
    fonts = refonted(before, after, set(rewritten))
    rebuilt = versions[1] is not None and versions[0] != versions[1]

    def listed(change):
        return join_capped(
            f"{name_for(ep, after, before)} ({', '.join(sorted({track_name(e) for e in es}))})"
            for ep, es in change.items())

    body = []
    if rebuilt:
        title = f"converter rebuild - {len(added) + len(rewritten)} subtitles rewritten"
        body.append(f"Converter:   version {versions[1]}")
    elif renamed and not (added or modified or gained or lost):
        title = f"renamed {count(len(renamed), 'subtitle file')}"
    else:
        head = []
        if gained:
            new = [e for es in gained.values() for e in es]
            where = f" for {name_for(next(iter(gained)), after)}" if len(gained) == 1 else ""
            if len(new) == 1:
                head.append(f"{track_name(new[0])} added{where}")
            else:
                extra = f" ({count(len(new_eps), 'new episode')})" if new_eps and not where else ""
                noun = f"{shared_name(new)} subtitle".strip()
                head.append(f"{count(len(new), noun)} added{where}{extra}")
        if modified:
            noun = f"{shared_name(changed)} subtitle".strip() if all(changed) else "subtitle"
            eps = {episode_name(p) or p for p in modified}
            span = ""
            if len(eps) < len(modified):
                span = f" for {eps.pop()}" if len(eps) == 1 else f" across {len(eps)} episodes"
            head.append(f"{count(len(modified), noun)} updated{span}")
        if renamed:
            head.append(f"{len(renamed)} renamed")
        if lost:
            n = sum(len(es) for es in lost.values())
            head.append(f"{n if head else count(n, 'subtitle')} removed")
        if fonts and not head:
            head.append(f"font links updated for {count(fonts, 'track')}")
        if not head and (added or rewritten):
            head.append(f"{count(len(added) + len(rewritten), 'hidden duplicate')} saved")
        if not head:
            head.append("refreshed source hashes" if not deleted else "removed stale files")
        title = ", ".join(head)

    if gained:
        body.append("New:         " + listed(gained))
    # After a rebuild every file is listed, so naming them says nothing.
    if modified and not rebuilt:
        shared = shared_name(changed) if all(changed) else ""
        names = [episode_name(p) or os.path.basename(p) for p in modified]
        body.append("Updated:     " + join_capped(names) + (f" ({shared})" if shared else ""))
    if lost:
        body.append("Removed:     " + listed(lost))
    if fonts and body and not rebuilt:
        body.append("Font links:  " + count(fonts, "track"))
    return "\n".join([f"[auto] {title}", *([""] if body else []), *body])


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    before, after = blob("HEAD", INDEX), blob("", INDEX)
    if not after:
        before = {}
    versions = [blob(rev, HASHES).get("_converter_version") for rev in ("HEAD", "")]
    print(describe(staged_files(), before, after, versions))


if __name__ == "__main__":
    main()
