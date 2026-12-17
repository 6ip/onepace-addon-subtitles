"""Optional local mirror of the upstream repo; set ONEPACE_SUBS_REPO to skip downloads.

Blobs are read through `git cat-file --batch`, not off the working tree: with
core.autocrlf the checkout has CRLF where the blob has LF, and the converter must
see exactly the bytes CI would have downloaded.
"""
import os
import subprocess

LOCAL_REPO = os.environ.get("ONEPACE_SUBS_REPO", "")
_TREE_SHA = {}
_BATCH = None


def index_tree(items):
    """Remember every blob's git sha; that sha is what we then ask git for."""
    if not LOCAL_REPO:
        return 0
    for it in items:
        if it.get("type") == "blob" and it.get("path") and it.get("sha"):
            _TREE_SHA[it["path"]] = it["sha"]
    return len(_TREE_SHA)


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
        if len(header) != 3 or header[1] != b"blob":
            return None
        size = int(header[2])
        raw = proc.stdout.read(size)
        proc.stdout.read(1)
    except Exception:
        return None
    if len(raw) != size:
        return None
    return raw.decode("utf-8-sig", errors="ignore")
