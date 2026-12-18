"""Record the family name declared inside each upstream font.

libass matches a font by the name in its name table, not by its filename, so an
8.3 name (SHOWG.TTF) or an edited one (playboy_edit.ttf) is unreachable without
this map. Needs fontTools and a local clone, so it runs here, not in CI; the
result is committed as meta/fonts/font_names.json.

    python tools/build_font_names.py <path-to-one-pace-public-subtitles>
"""
import hashlib
import io
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.convert.fonts import FONT_EXT, _norm
from src.paths import FONT_NAMES_FILE, LOCAL_FONTS_DIR, LOCAL_FONTS_PREFIX

# 1 = family, 4 = full name, 16 = typographic family
NAME_IDS = (1, 4, 16)


def families(path):
    """Every family name the file declares, normalised."""
    from fontTools.ttLib import TTCollection, TTFont
    try:
        faces = (TTCollection(path).fonts if path.lower().endswith(".ttc")
                 else [TTFont(path, fontNumber=0, lazy=True)])
    except Exception as exc:
        print("    [-] unreadable: %s (%s)" % (os.path.basename(path), exc))
        return set()
    out = set()
    for face in faces:
        try:
            records = face["name"].names
        except Exception:
            continue
        for rec in records:
            if rec.nameID not in NAME_IDS:
                continue
            try:
                value = rec.toUnicode()
            except Exception:
                continue
            key = _norm(value) if value else ""
            if key:
                out.add(key)
        try:
            face.close()
        except Exception:
            pass
    return out


def main(root):
    if not os.path.isdir(root):
        sys.exit("not a directory: %s" % root)
    found = []
    for base, _, files in os.walk(root):
        if ".git" in base.replace("\\", "/").split("/"):
            continue
        for name in files:
            if name.lower().endswith(FONT_EXT):
                full = os.path.join(base, name)
                rel = os.path.relpath(full, root).replace("\\", "/")
                # subs.py sees tree paths, which carry the repo's own main/ prefix
                found.append((full, rel if rel.startswith("main/") else "main/" + rel))
    upstream = len(found)
    # our own fonts need the same treatment: a downloaded file rarely declares
    # the family under the name we saved it as
    for name in sorted(os.listdir(LOCAL_FONTS_DIR)) if os.path.isdir(LOCAL_FONTS_DIR) else []:
        if name.lower().endswith(FONT_EXT):
            found.append((os.path.join(LOCAL_FONTS_DIR, name),
                          LOCAL_FONTS_PREFIX + name))
    found.sort(key=lambda x: x[1])
    print("[+] %d upstream font files, %d in meta/fonts"
          % (upstream, len(found) - upstream))

    names = {}
    for full, rel in found:
        for key in families(full):
            names.setdefault(key, []).append(rel)

    digest = hashlib.sha1(
        "\n".join(rel for _, rel in found
                  if not rel.startswith(LOCAL_FONTS_PREFIX)).encode("utf-8")).hexdigest()
    payload = {
        "_comment": "Family name inside each font file; built by "
                    "tools/build_font_names.py. Keys are normalised.",
        "_font_files": sum(1 for _, rel in found
                           if not rel.startswith(LOCAL_FONTS_PREFIX)),
        "_local_files": sum(1 for _, rel in found
                            if rel.startswith(LOCAL_FONTS_PREFIX)),
        "_paths_sha1": digest,
        "names": {k: sorted(set(v)) for k, v in sorted(names.items())},
    }
    with io.open(FONT_NAMES_FILE, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=1, sort_keys=False)
        fh.write("\n")
    print("[+] %d distinct family names -> %s" % (len(names), FONT_NAMES_FILE))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else os.environ.get("ONEPACE_SUBS_REPO", ""))
