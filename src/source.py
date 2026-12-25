"""Optional local mirror of the upstream repo; set ONEPACE_SUBS_REPO to skip downloads.

Blobs are read through `git cat-file --batch`, not off the working tree: with
core.autocrlf the checkout has CRLF where the blob has LF, and the converter must
see exactly the bytes CI would have downloaded.
"""
import os
import subprocess
import time
import urllib.request

LOCAL_REPO = os.environ.get("ONEPACE_SUBS_REPO", "")
_TREE_SHA = {}
_BATCH = None


def fetch(url, timeout=30, pauses=(0, 5, 20, 60)):
    """Text at `url`, retried. Stops the run if it never arrives."""
    headers = {"User-Agent": "Mozilla/5.0"}
    token = os.environ.get("GITHUB_TOKEN")
    if token and url.startswith("https://api.github.com/"):
        headers["Authorization"] = f"Bearer {token}"
    for pause in pauses:
        time.sleep(pause)
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8")
        except Exception as e:
            print(f"[-] Could not fetch {url}: {e}")
    print(f"[-] Gave up after {len(pauses)} tries; nothing was changed.")
    raise SystemExit(1)


def index_tree(items):
    """Remember every blob's git sha; that sha is what we then ask git for."""
    if not LOCAL_REPO:
        return 0
    for it in items:
        if it.get("type") == "blob" and it.get("path") and it.get("sha"):
            _TREE_SHA[it["path"]] = it["sha"]
    return len(_TREE_SHA)


def _disable(why):
    """A desynced cat-file stream could return another blob's bytes, so stop trusting it."""
    global _BATCH
    print(f"[-] Local mirror disabled ({why}); falling back to downloads.")
    _TREE_SHA.clear()
    if _BATCH is not None:
        try:
            _BATCH.kill()
        except Exception:
            pass
        _BATCH = None


def _batch():
    global _BATCH
    if _BATCH is None:
        _BATCH = subprocess.Popen(
            ["git", "-C", LOCAL_REPO, "cat-file", "--batch"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    return _BATCH


def local_text(path):
    """Repo-relative `path` from the mirror, or None if the mirror cannot serve it."""
    sha = _TREE_SHA.get(path)
    if not (LOCAL_REPO and sha):
        return None
    try:
        proc = _batch()
        proc.stdin.write(sha.encode() + b"\n")
        proc.stdin.flush()
        header = proc.stdout.readline().split()
        if len(header) == 2 and header[1] == b"missing":
            return None               # the clone is behind; the stream is still in step
        if len(header) != 3 or header[1] != b"blob" or header[0] != sha.encode():
            _disable("unexpected cat-file header")
            return None
        size = int(header[2])
        raw = proc.stdout.read(size)
        proc.stdout.read(1)
    except Exception as e:
        _disable(repr(e))
        return None
    if len(raw) != size:
        _disable("short read")
        return None
    return raw.decode("utf-8-sig", errors="ignore")
