"""Build meta/subtitles.json and the subtitle files it points at."""
import os
import re
import json
import time
import urllib.request
import urllib.parse
from src.convert import fonts
from src.convert.ass_filter import build as build_ass, font_urls_for_file
from src.dedupe import VARIANT_ID, dedup_and_label, subtitle_sort_key
from src.external import run_external_pass
from src.lang import LANG_MAP
from src.opening import _ASS_PATH_INDEX, get_op_ed_paths, load_theme, theme_path
from src.paths import CDN_SRT_BASE_URL, CONFIG_URL, CONVERTER_VERSION, HASHES_FILE, META_FILES, META_URL_BASE, OUTPUT_JSON, OUTPUT_SUBS_DIR, RAW_ASS_BASE_URL, REPO_API_URL
from src import source
from src.properties import EP_NUMBER, clean_string, episode_token, pad_episode, parse_arc_folders, parse_folder_prefixes, parse_properties_rules

        
# --- Main Logic ---
def prune_unreferenced(subtitles_dict):
    """Delete subtitle files the finished index does not point at (dedup drops, old .vtt)."""
    if len(subtitles_dict) < 400:
        print("[-] Index looks too small to prune against; skipping.")
        return
    keep = set()
    for tracks in subtitles_dict.values():
        for e in tracks:
            if e["url"].startswith(CDN_SRT_BASE_URL):
                rel = urllib.parse.unquote(e["url"][len(CDN_SRT_BASE_URL):])
                keep.add(os.path.join(OUTPUT_SUBS_DIR, *rel.split("/")))
    removed, freed = 0, 0
    for root, _, files in os.walk(OUTPUT_SUBS_DIR):
        for name in files:
            if not name.endswith((".ass", ".vtt")):
                continue
            path = os.path.join(root, name)
            if path in keep:
                continue
            try:
                freed += os.path.getsize(path)
                os.remove(path)
                removed += 1
            except OSError as e:
                print(f"    [-] could not remove {name}: {e}")
    if removed:
        print(f"[+] Pruned {removed} unreferenced file(s), {freed / 2**20:.0f} MiB freed.")
def published_episode_ids():
    """Every id the four catalogs present, with and without pp_. None if unreadable."""
    ids = set()
    for name in META_FILES:
        try:
            req = urllib.request.Request(META_URL_BASE + name,
                                         headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req, timeout=20) as response:
                meta = json.loads(response.read().decode('utf-8'))
        except Exception as e:
            print(f"[-] Could not read {name} for the orphan check: {e}")
            return None
        for video in meta.get("meta", {}).get("videos", []):
            vid = str(video.get("id", ""))
            if not vid:
                continue
            ids.add(vid)
            if vid.startswith("pp_"):
                ids.add(vid[3:])
    return ids


def report_orphan_ids(subtitles_dict):
    """Subtitles published for an episode no catalog presents any more."""
    ids = published_episode_ids()
    if not ids:
        return

    orphans = sorted(k for k in subtitles_dict if k not in ids)
    if not orphans:
        print(f"[+] Every one of the {len(subtitles_dict)} episodes is published.")
        return

    tracks = sum(len(subtitles_dict[k]) for k in orphans)
    print(f"\n[!] {len(orphans)} id(s) with subtitles but no published episode "
          f"({tracks} track(s)):")
    for key in orphans:
        print(f"      {key:22} {len(subtitles_dict[key])} track(s)")
    print("      Either the episode was collapsed upstream, or a folder name "
          "read as the wrong number.")
    print("      Nothing requests these, so they are dead weight rather than "
          "a fault.\n")


def main():
    print("[?] Fetching config.json from GitHub...")
    try:
        config_req = urllib.request.Request(CONFIG_URL, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(config_req) as response:
            CONFIG = json.loads(response.read().decode('utf-8'))
        ARC_MAP = CONFIG["ARC_MAP"]
    except Exception as e:
        print(f"[-] Fatal Error: Could not load config.json from GitHub: {e}")
        return

    print("[?] Fetching subtitle repository tree from GitHub...")
    req = urllib.request.Request(REPO_API_URL, headers={'User-Agent': 'Mozilla/5.0'})
    
    try:
        with urllib.request.urlopen(req) as response:
            tree_data = json.loads(response.read().decode())
    except Exception as e:
        print(f"[-] Failed to fetch from GitHub API: {e}")
        return

    # Build a case-insensitive index of every .ass path (stored as sub.properties sees
    # them, i.e. without the leading "main/") so fetch_op_ed can correct wrong-case paths.
    tree_sha = {}
    for item in tree_data.get("tree", []):
        p = item.get("path", "")
        if p.endswith(".ass") and p.startswith("main/"):
            rel = p[len("main/"):]
            _ASS_PATH_INDEX[rel.lower()] = rel
            tree_sha[p] = item.get("sha", "")

    mirrored = source.index_tree(tree_data.get("tree", []))
    if mirrored:
        print(f"[+] Local mirror indexed: {mirrored} blobs will be read instead of downloaded.")

    print(f"[+] Indexed {fonts.build_index(tree_data.get('tree', []))} upstream fonts "
          f"by filename, {fonts.index_names()} by the name inside the file.")
    if fonts.index_local() or fonts.index_aliases():
        print(f"[+] {fonts.index_local()} self-hosted font(s) in meta/fonts, "
              f"{fonts.index_aliases()} substitution(s).")
    for miss in fonts.local_files_missing():
        print(f"[!] {miss} is indexed but not on disk; it will 404.")


    print("[?] Fetching sub.properties for OP/ED mapping...")
    try:
        prop_text = source.local_text("main/sub.properties")
        if prop_text is None:
            prop_req = urllib.request.Request(RAW_ASS_BASE_URL + "main/sub.properties", headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(prop_req) as response:
                prop_text = response.read().decode('utf-8')
        op_ed_rules = parse_properties_rules(prop_text)
        folder_prefixes = parse_folder_prefixes(prop_text)
        arc_folders = parse_arc_folders(prop_text)
    except Exception as e:
        print(f"[-] Failed to fetch sub.properties: {e}")
        op_ed_rules = []
        folder_prefixes = {}
        arc_folders = {}

    local_hashes = {}
    if os.path.exists(HASHES_FILE):
        with open(HASHES_FILE, "r", encoding="utf-8") as f:
            try:
                local_hashes = json.load(f)
            except json.JSONDecodeError:
                print("[-] Could not read hashes.json, starting fresh.")

    full_rebuild = local_hashes.pop("_converter_version", None) != CONVERTER_VERSION
    if full_rebuild:
        print("[!] Converter version changed - full rebuild.")
        local_hashes = {}
    local_hashes["_converter_version"] = CONVERTER_VERSION

    os.makedirs(OUTPUT_SUBS_DIR, exist_ok=True)
    subtitles_dict = {}
    all_font_urls = set()
    missing_fonts = {}
    promoted = {}
    
    ass_files = [item for item in tree_data.get("tree", []) if item.get("path", "").endswith(".ass")]
    print(f"[+] Found {len(ass_files)} .ass files to process. Starting conversion...")

    for i, item in enumerate(ass_files):
        path = item.get("path", "")
        # Explicitly ignore the Release folder
        if "Release/" in path or "Final Subs/" in path:
            continue
        file_sha = item.get("sha", "") 
        
        parts = path.split("/")
        if len(parts) < 3: continue
        
        filename = parts[-1]        
        ep_folder = parts[-2]       
        arc_folder = parts[-3]      

        arc_key = clean_string(arc_folder)
        prefix = ARC_MAP.get(arc_key)
        # OP/ED templates key off sub.properties' own prefix (wci/fi/rts/specials…),
        # which differs from the cleaned folder name for some arcs.
        op_ed_key = folder_prefixes.get(arc_key, arc_key)

        # Fallback for Cover Stories & Specials
        if not prefix:
            clean_fname = clean_string(filename)
            for key, val in ARC_MAP.items():
                clean_k = clean_string(key)
                if clean_k and clean_k in clean_fname:
                    prefix = val
                    break

        if not prefix: continue

        if not EP_NUMBER.match(ep_folder.strip()):
            # Only numbered-looking folders are worth a warning.
            if any(c.isdigit() for c in ep_folder):
                print(f"[!] Skipped '{arc_folder}/{ep_folder}': cannot read an episode number")
            continue
        ep_num = episode_token(ep_folder)

        if "Cover Stories" in arc_folder or prefix in ["BUGGYS_CREW", "COVER_KOBYMEPPO", "COVER_SHSS"]:
            stremio_id = f"{prefix}_1"
        else:
            stremio_id = f"{prefix}_{ep_num}"

        name_without_ext = filename.rsplit('.', 1)[0]
        ep_str = pad_episode(ep_num)
        # Anchored on digits: a plain find matches the "19" inside "es-419".
        found = re.search(r'(?<!\d)' + re.escape(ep_str) + r'(?!\d)', name_without_ext)

        # Smarter Language Extraction
        if found:
            raw_lang_str = name_without_ext[found.end():].strip()
        else:
            words = name_without_ext.split()
            lang_parts = []
            for w in reversed(words):
                w_lower = w.lower()
                if w_lower in LANG_MAP or w_lower in ['alternate', 'dub', 'cc', 'sdh', 'typesetting']:
                    lang_parts.insert(0, w_lower)
                else:
                    break 
            raw_lang_str = " ".join(lang_parts)

        for marker, target in VARIANT_ID.get(stremio_id, {}).items():
            if marker in raw_lang_str.lower():
                stremio_id = target
                raw_lang_str = re.sub(rf'\b{marker}\b', '', raw_lang_str,
                                      flags=re.I).strip()
                break

        lang_code = "eng" 
        for word in raw_lang_str.lower().split():
            if word in LANG_MAP:
                lang_code = LANG_MAP[word]
                break 
                
        safe_lang_suffix = raw_lang_str.strip().replace(' ', '_').lower() or "eng"
        unique_sub_id = f"{stremio_id}_{safe_lang_suffix}"

        if stremio_id not in subtitles_dict:
            subtitles_dict[stremio_id] = []
            
        existing_ids = [sub["id"] for sub in subtitles_dict[stremio_id]]
        original_unique_id = unique_sub_id
        counter = 2
        while unique_sub_id in existing_ids:
            unique_sub_id = f"{original_unique_id}_{counter}"
            counter += 1

        ass_filename = f"{unique_sub_id}.ass"

        nested_dir = os.path.join(OUTPUT_SUBS_DIR, arc_folder, ep_folder)
        os.makedirs(nested_dir, exist_ok=True)

        local_ass_path = os.path.join(nested_dir, ass_filename)

        rel_path = f"{arc_folder}/{ep_folder}/{ass_filename}"
        cdn_url = CDN_SRT_BASE_URL + urllib.parse.quote(rel_path, safe='/')

        # OP/ED rules are keyed by whole numbers; a .5 shares its neighbour's era.
        is_dub = "dub" in raw_lang_str.lower().split()
        op_path, ed_path = get_op_ed_paths(op_ed_key, int(float(ep_num)), lang_code,
                                           op_ed_rules, is_dub)
        # A changed theme rebuilds the episodes that use it, and only those.
        for theme in (op_path, ed_path):
            if theme_path(theme):
                file_sha += "+" + tree_sha[theme_path(theme)][:10]
        file_exists = os.path.exists(local_ass_path)
        
        if file_exists and path not in local_hashes and not full_rebuild:
            local_hashes[path] = file_sha
            needs_download = False
        else:
            needs_download = not file_exists or path not in local_hashes or local_hashes[path] != file_sha

        if needs_download:
            download_url = RAW_ASS_BASE_URL + urllib.parse.quote(path)
            
            success = False
            for attempt in range(5):
                try:
                    ass_text = source.local_text(path)
                    downloaded = ass_text is None
                    if downloaded:
                        dl_req = urllib.request.Request(download_url, headers={'User-Agent': 'Mozilla/5.0'})
                        with urllib.request.urlopen(dl_req) as dl_resp:
                            ass_text = dl_resp.read().decode('utf-8-sig', errors='ignore')
                        
                    ass_out, _, st = build_ass(ass_text, load_theme(op_path, lang_code),
                                               load_theme(ed_path, lang_code),
                                               raise_dialogue=True)
                    for fam in st.get("fonts_missing", ()):
                        missing_fonts[fam] = missing_fonts.get(fam, 0) + 1
                    if st.get("promoted"):
                        promoted[ass_filename] = st["promoted"]

                    with open(local_ass_path, "w", encoding="utf-8") as f:
                        f.write(ass_out)
                        
                    local_hashes[path] = file_sha
                        
                    success = True
                    if downloaded:
                        time.sleep(0.5)
                    break
                    
                except urllib.error.HTTPError as e:
                    if e.code in [429, 403]:
                        wait_time = 3 ** attempt
                        print(f"    [!] Blocked by server! Cooling down for {wait_time} seconds...")
                        time.sleep(wait_time)
                    else:
                        print(f"[-] HTTP Error {e.code} on {filename}")
                        break
                except Exception as e:
                    print(f"[-] Error converting {filename}: {e}")
                    break
            
            if not success:
                print(f"[-] Giving up on {filename} after 5 retries.")
                if not file_exists:
                    continue
                local_hashes[path] = ""  # keep the old track, rebuild it next run

        entry = {
            "id": unique_sub_id,
            "url": cdn_url,
            "lang": lang_code
        }
        track_fonts = font_urls_for_file(local_ass_path)
        if track_fonts:
            entry["fonts"] = track_fonts
            all_font_urls.update(track_fonts)
        subtitles_dict[stremio_id].append(entry)

        if i > 0 and i % 50 == 0:
            print(f"    -> Processing {i}/{len(ass_files)} files... (Autosaving hashes)")
            with open(HASHES_FILE, "w", encoding="utf-8") as f:
                json.dump(local_hashes, f, indent=4)

    # ==================================================================
    #  FALLBACK PASS — fill gaps from Release/Final Subs
    #  The old release folder holds pre-merged .ass files with OP/ED already
    #  baked in as clean lyric lines. Use them ONLY for (episode, language)
    #  combos the normal pass didn't produce; the new per-episode files always
    #  win. No OP/ED injection here — it's already inside the merged file.
    # ==================================================================
    # Final Subs language word -> (ISO code, short id suffix). Base (no word) = English.
    FINAL_LANG = {
        "": ("eng", "en"), "arabic": ("ara", "ar"), "deutsch": ("ger", "de"),
        "italian": ("ita", "it"), "turkish": ("tur", "tr"), "portugues": ("por", "pt"),
        "polish": ("pol", "pl"), "czech": ("cze", "cs"), "finnish": ("fin", "fi"),
        "hebrew": ("heb", "he"), "japanese": ("jpn", "ja"), "russian": ("rus", "ru"),
        "spanish": ("spa", "es"),
    }
    FINAL_NAME_RE = re.compile(r'^\[[^\]]*\]\[[^\]]*\]\s*(.+?)\s+(\d+(?:\.\d+)?)\s*\[[^\]]*\]\s*(.*)$')

    have = {(sid, s["lang"]) for sid, subs in subtitles_dict.items() for s in subs}
    final_files = [it for it in tree_data.get("tree", [])
                   if it.get("path", "").endswith(".ass") and "Release/Final Subs/" in it.get("path", "")]
    print(f"\n[+] Final Subs fallback: {len(final_files)} merged files; filling gaps only...")

    # Real folder name per prefix, so arc-name aliases in the old Final Subs land in
    # the SAME folder the normal pass uses (e.g. "Arabasta" -> AL -> "12 Alabasta",
    # "Whiskey Peak" -> WH -> "09 Whisky Peak").
    folder_by_prefix = {}
    for _cf, _raw in arc_folders.items():
        _p = ARC_MAP.get(_cf)
        if _p:
            folder_by_prefix.setdefault(_p, _raw)
    # Arcs the subs repo doesn't fold into a numbered folder, given one for consistency.
    FOLDER_OVERRIDE = {"LR": "15 Long Ring Long Land"}

    filled = 0
    for it in final_files:
        fpath = it.get("path", "")
        file_sha = it.get("sha", "")
        base = fpath.split('/')[-1].rsplit('.', 1)[0]
        m = FINAL_NAME_RE.match(base)
        if not m:
            continue  # no arc+number -> specials/cover stories, skip (normal pass owns them)
        arc_name, ep_raw, lang_word = m.group(1).strip(), m.group(2), m.group(3).strip().lower()
        # Skip extended / alternate / CC variants — per-episode files handle those.
        if any(v in lang_word for v in ("extended", "alternate", "cc")):
            continue
        if lang_word not in FINAL_LANG:
            continue
        lang_code, short = FINAL_LANG[lang_word]
        prefix = ARC_MAP.get(clean_string(arc_name))
        if not prefix:
            continue
        if not EP_NUMBER.match(ep_raw.strip()):
            continue
        ep_num = episode_token(ep_raw)
        stremio_id = f"{prefix}_{ep_num}"
        if (stremio_id, lang_code) in have:
            continue  # normal pass already produced it — new always wins

        arc_folder = FOLDER_OVERRIDE.get(prefix) or folder_by_prefix.get(prefix) or arc_name
        ep_folder = pad_episode(ep_num)
        unique_sub_id = f"{stremio_id}_{short}"
        ass_filename = f"{unique_sub_id}.ass"
        nested_dir = os.path.join(OUTPUT_SUBS_DIR, arc_folder, ep_folder)
        os.makedirs(nested_dir, exist_ok=True)
        local_ass_path = os.path.join(nested_dir, ass_filename)
        rel_path = f"{arc_folder}/{ep_folder}/{ass_filename}"
        cdn_url = CDN_SRT_BASE_URL + urllib.parse.quote(rel_path, safe='/')

        # Convert only if missing or the source changed (hash-tracked like the main pass).
        if (not os.path.exists(local_ass_path)) or (local_hashes.get(fpath) != file_sha):
            ok = False
            for attempt in range(5):
                try:
                    ass_text = source.local_text(fpath)
                    downloaded = ass_text is None
                    if downloaded:
                        dl_req = urllib.request.Request(RAW_ASS_BASE_URL + urllib.parse.quote(fpath),
                                                        headers={'User-Agent': 'Mozilla/5.0'})
                        with urllib.request.urlopen(dl_req) as dl_resp:
                            ass_text = dl_resp.read().decode('utf-8-sig', errors='ignore')
                    ass_out, _, st = build_ass(ass_text)  # OP/ED already baked in
                    for fam in st.get("fonts_missing", ()):
                        missing_fonts[fam] = missing_fonts.get(fam, 0) + 1
                    if st.get("promoted"):
                        promoted[ass_filename] = st["promoted"]
                    with open(local_ass_path, "w", encoding="utf-8") as f:
                        f.write(ass_out)
                    local_hashes[fpath] = file_sha
                    if downloaded:
                        time.sleep(0.5)
                    ok = True
                    break
                except urllib.error.HTTPError as e:
                    if e.code in (429, 403):
                        wait_time = 3 ** attempt
                        print(f"    [!] Blocked by server! Cooling down for {wait_time} seconds...")
                        time.sleep(wait_time)
                    else:
                        print(f"    [-] HTTP Error {e.code} on {base}")
                        break
                except Exception as e:
                    print(f"    [-] Fallback error on {base}: {e}")
                    break
            if not ok:
                continue

        entry = {"id": unique_sub_id, "url": cdn_url, "lang": lang_code}
        track_fonts = font_urls_for_file(local_ass_path)
        if track_fonts:
            entry["fonts"] = track_fonts
            all_font_urls.update(track_fonts)
        subtitles_dict.setdefault(stremio_id, []).append(entry)
        have.add((stremio_id, lang_code))  # so duplicate Final Subs don't double-add
        filled += 1

    print(f"[+] Final Subs fallback: filled {filled} missing (episode, language) gaps.")

    run_external_pass(subtitles_dict, have, local_hashes,
                      folder_by_prefix, FOLDER_OVERRIDE, all_font_urls)

    dedup_and_label(subtitles_dict)

    for ep_id in subtitles_dict:
        subtitles_dict[ep_id].sort(key=subtitle_sort_key)

    prune_unreferenced(subtitles_dict)

    os.makedirs(os.path.dirname(OUTPUT_JSON), exist_ok=True)
    with open(OUTPUT_JSON, "w", encoding="utf-8") as f:
        json.dump(subtitles_dict, f, indent=4, ensure_ascii=False)
        
    with open(HASHES_FILE, "w", encoding="utf-8") as f:
        json.dump(local_hashes, f, indent=4)
    
    if promoted:
        print(f"\n[+] Promoted {sum(promoted.values())} song line(s) upstream left as "
              f"comments, in {len(promoted)} track(s):")
        for name, n in sorted(promoted.items(), key=lambda kv: -kv[1])[:10]:
            print(f"      {name:34} {n} line(s)")

    if missing_fonts:
        print(f"\n[!] {len(missing_fonts)} font famil(ies) not published upstream; "
              f"the baseline covers them:")
        for fam, n in sorted(missing_fonts.items(), key=lambda kv: -kv[1])[:10]:
            print(f"      {fam:34} {n} track(s)")

    if all_font_urls:
        print(f"\n[?] Checking {len(all_font_urls)} distinct font URLs...")
        gone, unanswered = fonts.check(sorted(all_font_urls))
        if unanswered:
            print(f"[!] {len(unanswered)} font URL(s) did not answer; carrying on:")
            for url, why in unanswered[:10]:
                print(f"      {why}  {url}")
        if gone:
            print(f"[-] {len(gone)} font URL(s) are gone - subtitles would "
                  f"render as boxes:")
            for url, why in gone[:10]:
                print(f"      {why}  {url}")
            raise SystemExit(1)
        if not unanswered:
            print("[+] Every font URL answers 200.")

    for uncited in fonts.local_files_uncited(all_font_urls):
        print(f"[!] meta/fonts/{uncited} is not requested by any track - either it "
              f"declares a family nothing asks for, or the name map is stale.")

    print(f"\n[+] Processed {len(subtitles_dict)} episodes.")
    print("[+] Subtitle files saved to meta/subs/")
    print("[+] hashes.json finalized!")
    print("[+] subtitles.json created successfully!")

    report_orphan_ids(subtitles_dict)

if __name__ == "__main__":
    main()