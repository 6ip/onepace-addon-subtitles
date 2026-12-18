"""Where everything lives, and the upstream endpoints."""
import os

# --- Configuration ---
REPO_API_URL = "https://api.github.com/repos/one-pace/one-pace-public-subtitles/git/trees/main?recursive=1"

#RAW_ASS_BASE_URL = "https://cdn.jsdelivr.net/gh/one-pace/one-pace-public-subtitles@main/"
RAW_ASS_BASE_URL = "https://raw.githubusercontent.com/one-pace/one-pace-public-subtitles/main/"

CDN_SRT_BASE_URL = "https://6ip.github.io/onepace-addon-subtitles/meta/subs/"

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

OUTPUT_JSON = os.path.join(BASE_DIR, "meta", "subtitles.json")
OUTPUT_SUBS_DIR = os.path.join(BASE_DIR, "meta", "subs")
HASHES_FILE = os.path.join(BASE_DIR, "hashes.json")
# Internal family name -> upstream font path. libass matches a font by the name
# inside the file, which an 8.3 or edited filename does not carry.
FONT_NAMES_FILE = os.path.join(BASE_DIR, "meta", "fonts", "font_names.json")
# Fonts we host ourselves, for families upstream does not publish. Served from
# Pages next to the subtitles; the resolver falls back to these last.
LOCAL_FONTS_DIR = os.path.join(BASE_DIR, "meta", "fonts")
LOCAL_FONTS_PREFIX = "meta/fonts/"
LOCAL_FONTS_URL = "https://raw.githubusercontent.com/6ip/onepace-addon-subtitles/main/meta/fonts/"
# Optional {"family asked for": "family to serve instead"} for substitutes.
FONT_ALIASES_FILE = os.path.join(BASE_DIR, "meta", "fonts", "font_aliases.json")

# Locally kept .ass files, listed in external/index.json. They already contain
# OP + episode + ED, and only fill gaps the subs repo does not cover.
EXTERNAL_DIR = os.path.join(BASE_DIR, "external")
EXTERNAL_INDEX = os.path.join(EXTERNAL_DIR, "index.json")
# The .ass sources are not in the repo, so what they produced is recorded here
# and replayed on every run, including the bot's.
EXTERNAL_STATE = os.path.join(BASE_DIR, "meta", "external.json")

# Bump when the converter changes: forces one full rebuild so old files cannot stay stale.
CONVERTER_VERSION = 12

CONFIG_URL = "https://raw.githubusercontent.com/6ip/onepace-streams/refs/heads/main/config.json"

META_URL_BASE = "https://raw.githubusercontent.com/6ip/onepace-streams/refs/heads/main/meta/"
META_FILES = ("pp_onepacee.json", "pp_muhnpace.json", "pp_onipace.json",
              "pp_KUMA_SHAVED.json")
