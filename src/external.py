"""The external pass: subtitles this repo supplies itself."""
import os
import json
import hashlib
import urllib.parse
from .convert.ass_filter import build as build_ass, font_urls_for_file
from .lang import LANG_SHORT
from .paths import CDN_SRT_BASE_URL, EXTERNAL_DIR, EXTERNAL_INDEX, EXTERNAL_STATE, OUTPUT_SUBS_DIR

EXTERNAL_TAGS = {}


def _subtitle_digest(url: str):
    """md5 of the local file behind a CDN url; None if unreadable (never deduped)."""
    if not url.startswith(CDN_SRT_BASE_URL):
        return None
    rel = urllib.parse.unquote(url[len(CDN_SRT_BASE_URL):])
    path = os.path.join(OUTPUT_SUBS_DIR, rel)
    try:
        with open(path, "rb") as fh:
            return hashlib.md5(fh.read()).hexdigest()
    except OSError:
        return None


def load_external_index() -> list:
    """Read external/index.json and remember each tag for labelling."""
    if not os.path.exists(EXTERNAL_INDEX):
        return []
    try:
        with open(EXTERNAL_INDEX, encoding="utf-8") as fh:
            entries = json.load(fh)
    except Exception as e:
        print(f"[-] Could not read external/index.json: {e}")
        return []
    for entry in entries:
        remember_tag(entry.get("tag"), entry.get("label"))
    return entries


def remember_tag(tag, label):
    """An explicit label wins; a bare tag only fills in a default."""
    tag = str(tag or "").strip().lower()
    if not tag:
        return
    if label:
        EXTERNAL_TAGS[tag] = label
    else:
        EXTERNAL_TAGS.setdefault(tag, tag.title())


def load_external_state() -> dict:
    """What earlier runs built, keyed by track id. Also restores the labels."""
    if not os.path.exists(EXTERNAL_STATE):
        return {}
    try:
        with open(EXTERNAL_STATE, encoding="utf-8") as fh:
            state = json.load(fh)
    except Exception as e:
        print(f"[-] Could not read meta/external.json: {e}")
        return {}
    for record in state.values():
        remember_tag(record.get("tag"), record.get("label"))
    return state


def save_external_state(state: dict):
    os.makedirs(os.path.dirname(EXTERNAL_STATE), exist_ok=True)
    with open(EXTERNAL_STATE, "w", encoding="utf-8") as fh:
        json.dump(state, fh, indent=4, ensure_ascii=False, sort_keys=True)


def file_digest(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha1(fh.read()).hexdigest()


def external_output_dir(stremio_id, subtitles_dict, folder_by_prefix, overrides):
    """Sit beside the tracks already written for that episode."""
    for s in subtitles_dict.get(stremio_id, []):
        url = s.get("url", "")
        if url.startswith(CDN_SRT_BASE_URL):
            return os.path.dirname(
                urllib.parse.unquote(url[len(CDN_SRT_BASE_URL):]))
    prefix, _, num = stremio_id.rpartition("_")
    folder = overrides.get(prefix) or folder_by_prefix.get(prefix)
    if folder and num.isdigit():
        return "%s/%s" % (folder, num.zfill(2))
    return None


def run_external_pass(subtitles_dict, have, local_hashes, folder_by_prefix, overrides,
                      font_sink=None):
    """
    Fill (episode, language) gaps from our own complete .ass files.

    The .ass sources live outside the repo, so a run that has them converts and
    records what it built; every run then replays that record. Anything the subs
    repo provides still wins, and a record is never dropped on its own.
    """
    state = load_external_state()
    # Gaps are measured against the subs repo only. Two external tracks may share
    # a language on purpose - a full one and a signs-and-songs one.
    repo_has = set(have)

    # --- with the sources present: convert what is still a gap ---
    for entry in load_external_index():
        stremio_id = str(entry.get("id", "")).strip()
        lang_code = str(entry.get("lang", "")).strip()
        filename = str(entry.get("file", "")).strip()
        if not (stremio_id and lang_code and filename):
            print(f"    [-] external: entry missing id/lang/file: {entry}")
            continue
        source = os.path.join(EXTERNAL_DIR, filename)
        if not os.path.exists(source):
            print(f"    [-] external: no such file: {filename}")
            continue
        if (stremio_id, lang_code) in repo_has:
            continue                      # the repo covers it; nothing to build

        # "dir" in the index wins, for an arc the folder map does not know.
        rel_dir = str(entry.get("dir", "")).strip().replace("\\", "/").strip("/")
        if ".." in rel_dir.split("/"):
            print(f"    [-] external: bad dir {rel_dir!r}, skipping {filename}")
            continue
        if not rel_dir:
            rel_dir = external_output_dir(stremio_id, subtitles_dict,
                                          folder_by_prefix, overrides)
        if not rel_dir:
            print(f"    [-] external: cannot place {stremio_id} - add a \"dir\" to "
                  f"index.json, skipping {filename}")
            continue

        tag = str(entry.get("tag", "")).strip().lower()
        short = LANG_SHORT.get(lang_code, lang_code)
        sub_id = f"{stremio_id}_{tag}_{short}" if tag else f"{stremio_id}_{short}"
        nested_dir = os.path.join(OUTPUT_SUBS_DIR, *rel_dir.split("/"))
        os.makedirs(nested_dir, exist_ok=True)
        local_ass_path = os.path.join(nested_dir, f"{sub_id}.ass")

        hash_key = f"external/{filename}"
        file_sha = file_digest(source)
        if (not os.path.exists(local_ass_path)) or local_hashes.get(hash_key) != file_sha:
            try:
                with open(source, encoding="utf-8-sig", errors="ignore") as fh:
                    ass_text = fh.read()
                ass_out, _, _ = build_ass(ass_text)
                with open(local_ass_path, "w", encoding="utf-8") as f:
                    f.write(ass_out)
                local_hashes[hash_key] = file_sha
                print(f"    [+] external: built {sub_id}")
            except Exception as e:
                print(f"    [-] external: failed on {filename}: {e}")
                continue

        record = {"id": stremio_id, "lang": lang_code, "dir": rel_dir}
        if tag:
            record["tag"] = tag
        if entry.get("label"):
            record["label"] = entry["label"]
        state[sub_id] = record             # merge: records are never dropped here

    # --- every run: replay the record ---
    added = covered = missing = 0
    for sub_id in sorted(state):
        record = state[sub_id]
        stremio_id = record.get("id", "")
        lang_code = record.get("lang", "")
        rel_dir = record.get("dir", "")
        if not (stremio_id and lang_code and rel_dir):
            print(f"    [-] external: incomplete record for {sub_id}")
            continue
        rel_path = f"{rel_dir}/{sub_id}.ass"
        if not os.path.exists(os.path.join(OUTPUT_SUBS_DIR, *rel_path.split("/"))):
            print(f"    [-] external: {sub_id}.ass is missing, keeping the record")
            missing += 1
            continue
        if (stremio_id, lang_code) in repo_has:
            covered += 1                   # the repo has it now; the record stays
            continue
        entry = {
            "id": sub_id,
            "url": CDN_SRT_BASE_URL + urllib.parse.quote(rel_path, safe='/'),
            "lang": lang_code,
        }
        track_fonts = font_urls_for_file(os.path.join(OUTPUT_SUBS_DIR, *rel_path.split("/")))
        if track_fonts:
            entry["fonts"] = track_fonts
            if font_sink is not None:
                font_sink.update(track_fonts)
        subtitles_dict.setdefault(stremio_id, []).append(entry)
        have.add((stremio_id, lang_code))
        added += 1

    if state or added or missing:
        print(f"[+] External subs: {added} added, {covered} now covered by the repo, "
              f"{missing} missing on disk ({len(state)} recorded).")
    if state or os.path.exists(EXTERNAL_STATE):
        save_external_state(state)
    return added, covered
