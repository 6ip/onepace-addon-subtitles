import os
import sys
import tempfile
from unittest import mock
from urllib.parse import quote

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import subs
from src import external
from src.paths import CDN_SRT_BASE_URL

FOLDER = "32 Wano/01"


def run(files, tracks):
    """(listed ids, files left) after dedup and prune over `files` {name: text}."""
    with tempfile.TemporaryDirectory() as root, \
            mock.patch.object(subs, "OUTPUT_SUBS_DIR", root), \
            mock.patch.object(external, "OUTPUT_SUBS_DIR", root):
        here = os.path.join(root, *FOLDER.split("/"))
        os.makedirs(here)
        for name, text in files.items():
            with open(os.path.join(here, name + ".ass"), "w") as f:
                f.write(text)
        index = {f"XX_{n}": [] for n in range(400)}
        index["WA_1"] = [{"id": t, "lang": "eng",
                          "url": CDN_SRT_BASE_URL + quote(f"{FOLDER}/{t}.ass")} for t in tracks]
        keep = subs.track_files(index)
        subs.dedup_and_label(index)
        subs.prune_stale(index, keep)
        return [e["id"] for e in index["WA_1"]], sorted(f[:-4] for f in os.listdir(here))


def test_a_duplicate_is_hidden_but_kept():
    listed, left = run({"WA_1_en": "a", "WA_1_en_dub": "a"}, ["WA_1_en", "WA_1_en_dub"])
    assert listed == ["WA_1_en"]
    assert left == ["WA_1_en", "WA_1_en_dub"]


def test_a_duplicate_is_listed_once_it_differs():
    listed, _ = run({"WA_1_en": "a", "WA_1_en_dub": "b"}, ["WA_1_en", "WA_1_en_dub"])
    assert listed == ["WA_1_en", "WA_1_en_dub"]


def test_a_file_upstream_dropped_is_still_deleted():
    _, left = run({"WA_1_en": "a", "WA_1_en_dub": "a"}, ["WA_1_en"])
    assert left == ["WA_1_en"]
