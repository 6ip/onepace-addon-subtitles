import io
import os
import sys
import urllib.error
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import subs
from src import source
from src.paths import CONFIG_URL, RAW_ASS_BASE_URL, REPO_API_URL

LIMITED = urllib.error.HTTPError("u", 403, "rate limit exceeded", {}, None)


def fetch(url, answers, token=""):
    """(text or None if the run stopped, the requests sent)."""
    replies = [a if isinstance(a, Exception) else io.BytesIO(a) for a in answers]
    with mock.patch.object(source.time, "sleep"), \
            mock.patch.dict(os.environ, {"GITHUB_TOKEN": token}), \
            mock.patch.object(source.urllib.request, "urlopen", side_effect=replies) as opened:
        try:
            text = source.fetch(url)
        except SystemExit as e:
            assert e.code == 1
            text = None
    return text, [c.args[0] for c in opened.call_args_list]


def test_fetch_retries_a_rate_limit():
    text, sent = fetch(REPO_API_URL, [LIMITED, TimeoutError(), "caf\u00e9".encode()])
    assert text == "caf\u00e9" and len(sent) == 3


def test_fetch_stops_the_run_when_nothing_answers():
    text, sent = fetch(REPO_API_URL, [LIMITED] * 4)
    assert text is None and len(sent) == 4


def test_the_token_only_goes_to_the_github_api():
    assert fetch(REPO_API_URL, [b"x"], "t")[1][0].get_header("Authorization") == "Bearer t"
    assert fetch(REPO_API_URL, [b"x"])[1][0].get_header("Authorization") is None
    assert fetch(CONFIG_URL, [b"x"], "t")[1][0].get_header("Authorization") is None


def test_any_failed_startup_download_stops_before_writing():
    good = {CONFIG_URL: '{"ARC_MAP": {}}', REPO_API_URL: '{"tree": []}'}
    for bad in (CONFIG_URL, REPO_API_URL, RAW_ASS_BASE_URL + "main/sub.properties"):
        def answer(url):
            if url == bad:
                raise SystemExit(1)
            return good[url]
        with mock.patch.object(source, "fetch", side_effect=answer), \
                mock.patch.object(source, "local_text", return_value=None), \
                mock.patch.object(subs, "open", create=True) as opened:
            try:
                subs.main()
                raise AssertionError(f"carried on without {bad}")
            except SystemExit as e:
                assert e.code == 1
            opened.assert_not_called()
