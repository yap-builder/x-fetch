"""Tests for xfetch.py (standard library unittest, no network).

All fixtures are made up. Their shape follows what the X API v2 returns.
"""
import contextlib
import datetime
import io
import os
import socket
import tempfile
import unittest
from unittest import mock

import xfetch as x

# Made-up post that quotes another post and carries a video.
ROOT = {
    "id": "1000000000000000002",
    "text": "look at this https://t.co/aaaaaaaaaa https://t.co/bbbbbbbbbb",
    "entities": {"urls": [
        {"url": "https://t.co/aaaaaaaaaa",
         "expanded_url": "https://x.com/example_user/status/1000000000000000002/video/1",
         "media_key": "13_1000000000000000009"},
        {"url": "https://t.co/bbbbbbbbbb",
         "expanded_url": "https://twitter.com/example_user/status/1000000000000000001"},
    ]},
    "attachments": {"media_keys": ["13_1000000000000000009"]},
    "referenced_tweets": [{"id": "1000000000000000001", "type": "quoted"}],
}
INCLUDES = {
    "media": [{"media_key": "13_1000000000000000009", "type": "video"}],
    "tweets": [{
        "id": "1000000000000000001",
        "text": "https://t.co/cccccccccc",
        "article": {"title": "An example article title"},
    }],
}
NOW = datetime.datetime(2030, 1, 20, 12, 0, 0)


class LinksTest(unittest.TestCase):
    def test_quoted_article_listed_with_title(self):
        lines = x.links_of([ROOT], INCLUDES)
        self.assertIn(
            "- quoted: https://x.com/i/status/1000000000000000001 (An example article title)",
            lines)

    def test_media_listed_not_as_link(self):
        lines = x.links_of([ROOT], INCLUDES)
        self.assertIn("- media: video (not captured)", lines)
        self.assertFalse(any("/video/1" in line for line in lines))

    def test_quoted_not_duplicated_as_plain_link(self):
        lines = x.links_of([ROOT], INCLUDES)
        self.assertEqual(sum("1000000000000000001" in line for line in lines), 1)
        self.assertEqual(len(lines), 2)

    def test_external_link_kept(self):
        t = {"id": "1", "entities": {"urls": [
            {"url": "https://t.co/a", "expanded_url": "https://example.com/page"}]}}
        self.assertEqual(x.links_of([t], {}), ["- link: https://example.com/page"])

    def test_quote_without_includes_still_listed(self):
        t = {"id": "1", "referenced_tweets": [{"id": "99", "type": "quoted"}]}
        self.assertEqual(x.links_of([t], {}), ["- quoted: https://x.com/i/status/99"])

    def test_quote_title_falls_back_to_text(self):
        inc = {"tweets": [{"id": "99", "text": "just a normal quoted post here"}]}
        t = {"id": "1", "referenced_tweets": [{"id": "99", "type": "quoted"}]}
        self.assertEqual(x.links_of([t], inc),
                         ["- quoted: https://x.com/i/status/99 (just a normal quoted post here)"])

    def test_reply_inside_own_thread_ignored(self):
        a = {"id": "1"}
        b = {"id": "2", "referenced_tweets": [{"id": "1", "type": "replied_to"}]}
        self.assertEqual(x.links_of([a, b], {}), [])

    def test_reply_to_someone_else_listed(self):
        t = {"id": "5", "referenced_tweets": [{"id": "4", "type": "replied_to"}]}
        self.assertEqual(x.links_of([t], {}), ["- reply to: https://x.com/i/status/4"])

    def test_same_link_in_two_thread_posts_once(self):
        u = {"url": "https://t.co/a", "expanded_url": "https://example.com/p"}
        a = {"id": "1", "entities": {"urls": [u]}}
        b = {"id": "2", "entities": {"urls": [u]}}
        self.assertEqual(x.links_of([a, b], {}), ["- link: https://example.com/p"])

    def test_own_article_link_skipped_when_article_captured(self):
        t = {"id": "1", "article": {"title": "T", "plain_text": "full"},
             "entities": {"urls": [{"url": "https://t.co/a",
                                    "expanded_url": "https://x.com/i/article/5"}]}}
        self.assertEqual(x.links_of([t], {}), [])

    def test_article_link_kept_when_not_captured(self):
        t = {"id": "1", "entities": {"urls": [{"url": "https://t.co/a",
                                               "expanded_url": "https://x.com/i/article/5"}]}}
        self.assertEqual(x.links_of([t], {}), ["- link: https://x.com/i/article/5"])


class NoteTest(unittest.TestCase):
    META = {"date": "d", "source": "s", "author": "a", "topic": "t",
            "thread": "single", "invisible_removed": 0}

    def test_links_section_only_when_links(self):
        with_links = x.build_note(self.META, "body", [], ["- link: https://e.com"])
        self.assertIn("## Links in post\n- link: https://e.com\n", with_links)
        self.assertNotIn("## Links in post", x.build_note(self.META, "body", [], []))
        self.assertNotIn("## Links in post", x.build_note(self.META, "body", []))

    def test_body_kept_verbatim(self):
        body = "Line one.\n\nLine two, with *stars* and a URL https://t.co/x"
        self.assertIn("## Full article\n" + body, x.build_note(self.META, body, []))

    def test_long_post_uses_note_tweet(self):
        t = {"text": "short cut-off text", "note_tweet": {"text": "the full long text " * 30}}
        self.assertEqual(x.tweet_body(t), "the full long text " * 30)

    def test_invisible_characters_removed_and_counted(self):
        clean, n = x.strip_invisible("a​b﻿c\nd")
        self.assertEqual((clean, n), ("abc\nd", 2))

    def test_thread_posts_in_order_without_duplicates(self):
        count, text = x.thread_text([{"id": "3", "text": "c"}, {"id": "1", "text": "a"},
                                     {"id": "3", "text": "c"}])
        self.assertEqual((count, text), (2, "a\n\n---\n\nc"))


class ThreadStatusTest(unittest.TestCase):
    OLD = "2030-01-01T10:00:00.000Z"
    NEW = "2030-01-19T10:00:00.000Z"

    def test_no_search_worked(self):
        self.assertEqual(x.thread_status(1, None, self.NEW, NOW), "unresolved")

    def test_thread_found(self):
        self.assertEqual(x.thread_status(4, "all", self.NEW, NOW), "4 posts")

    def test_full_archive_single_is_single_at_any_age(self):
        self.assertEqual(x.thread_status(1, "all", self.OLD, NOW), "single")

    def test_recent_search_single_post(self):
        self.assertEqual(x.thread_status(1, "recent", self.NEW, NOW), "single")

    def test_recent_search_old_post_is_not_called_single(self):
        self.assertEqual(x.thread_status(1, "recent", self.OLD, NOW),
                         "unresolved (older than 7 days)")

    def test_missing_date_falls_back_to_single(self):
        self.assertEqual(x.thread_status(1, "recent", None, NOW), "single")

    def test_cut_thread_says_so(self):
        self.assertEqual(x.thread_status(500, "all", self.NEW, NOW, truncated=True),
                         "500+ posts (stopped at 500)")


class ThreadSearchTest(unittest.TestCase):
    """fetch_thread with api_get replaced: no network."""

    def setUp(self):
        self._api_get, self._sleep = x.api_get, x.time.sleep
        x.time.sleep = lambda s: None
        self.calls = []

    def tearDown(self):
        x.api_get, x.time.sleep = self._api_get, self._sleep

    def fake(self, refuse=(), endless=False):
        def api_get(path, params, token):
            self.calls.append((path, dict(params)))
            if any(path.endswith(r) for r in refuse):
                raise SystemExit("X API HTTP 403 on /%s. Stopping (no retry)." % path)
            page = {"data": [{"id": str(len(self.calls)), "text": "p"}]}
            if endless:
                page["meta"] = {"next_token": "t%d" % len(self.calls)}
            return page
        x.api_get = api_get

    def test_full_archive_first_with_start_time(self):
        self.fake()
        cid = "2069075880912027687"
        posts, search, cut = x.fetch_thread(cid, "u", "tok")
        self.assertEqual((len(posts), search, cut), (1, "all", False))
        path, params = self.calls[0]
        self.assertEqual(path, "tweets/search/all")
        start = x.id_time(cid) - datetime.timedelta(seconds=1)
        self.assertEqual(params["start_time"], start.strftime("%Y-%m-%dT%H:%M:%SZ"))
        self.assertTrue(params["start_time"].startswith("2026-06-22T"))

    def test_falls_back_to_recent(self):
        self.fake(refuse=("search/all",))
        posts, search, cut = x.fetch_thread("1", "u", "tok")
        self.assertEqual(search, "recent")
        self.assertNotIn("start_time", self.calls[-1][1])

    def test_both_refused(self):
        self.fake(refuse=("search/all", "search/recent"))
        self.assertEqual(x.fetch_thread("1", "u", "tok"), ([], None, False))

    def test_stops_at_cap_and_says_so(self):
        self.fake(endless=True)
        posts, search, cut = x.fetch_thread("1", "u", "tok")
        self.assertEqual((len(self.calls), cut), (5, True))

    def test_id_time(self):
        self.assertEqual(x.id_time("2069075880912027687").date(), datetime.date(2026, 6, 22))


class InputTest(unittest.TestCase):
    def test_post_id_from_both_domains(self):
        self.assertEqual(x.extract_post_id("https://x.com/u/status/123?s=20"), "123")
        self.assertEqual(x.extract_post_id("https://twitter.com/u/status/456"), "456")

    def test_bad_url_rejected(self):
        with self.assertRaises(ValueError):
            x.extract_post_id("https://x.com/u")

    def test_token_from_environment_wins(self):
        self.assertEqual(x.load_token("/nonexistent", {"X_BEARER_TOKEN": " abc "}), "abc")

    def test_token_from_file(self):
        with tempfile.NamedTemporaryFile("w", delete=False) as f:
            f.write("filetoken\n")
        try:
            self.assertEqual(x.load_token(f.name, {}), "filetoken")
        finally:
            os.unlink(f.name)

    def test_no_token_is_a_clean_error(self):
        with self.assertRaises(SystemExit) as cm:
            x.load_token("/nonexistent/x_token", {})
        self.assertIn("X_BEARER_TOKEN", str(cm.exception))


class SaveTest(unittest.TestCase):
    """main() with the network replaced: what happens to files on disk."""

    URL = "https://x.com/u/status/1"

    def _main(self, args, topic="t"):
        meta = {"date": "2030-01-19", "source": self.URL, "author": "u", "topic": topic,
                "thread": "single", "invisible_removed": 0}
        self.reads = 0

        def capture(url, token):
            self.reads += 1
            return meta, "one two three", [], []
        with mock.patch.object(x, "capture", capture), \
                mock.patch.dict(os.environ, {"X_BEARER_TOKEN": "made-up"}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            x.main([self.URL] + args)
        return out.getvalue()

    def test_second_save_keeps_the_first_note(self):
        with tempfile.TemporaryDirectory() as folder:
            self._main(["--out-dir", folder])
            first = os.path.join(folder, "2030-01-19-u-one-two-three.md")
            with open(first, "a", encoding="utf-8") as f:
                f.write("my own comment")
            printed = self._main(["--out-dir", folder])
            with open(first, encoding="utf-8") as f:
                self.assertIn("my own comment", f.read())
            self.assertEqual(sorted(os.listdir(folder)), [
                "2030-01-19-u-one-two-three-2.md", "2030-01-19-u-one-two-three.md"])
            self.assertIn("-2.md | single", printed)

    def test_missing_folder_stops_before_the_paid_read(self):
        with self.assertRaises(SystemExit) as e:
            self._main(["--out-dir", "/no/such/folder"])
        self.assertIn("/no/such/folder", str(e.exception))
        self.assertEqual(self.reads, 0)

    @unittest.skipIf(hasattr(os, "geteuid") and os.geteuid() == 0, "root can write anywhere")
    def test_read_only_folder_stops_before_the_paid_read(self):
        with tempfile.TemporaryDirectory() as folder:
            os.chmod(folder, 0o500)
            try:
                with self.assertRaises(SystemExit) as e:
                    self._main(["--out-dir", folder])
            finally:
                os.chmod(folder, 0o700)
        self.assertIn(folder, str(e.exception))
        self.assertEqual(self.reads, 0)

    def test_topic_is_quoted_so_front_matter_stays_valid(self):
        note = x.build_note({"date": "d", "source": "s", "author": "a", "thread": "single",
                             "topic": 'How to: say "hi"', "invisible_removed": 0}, "body", [])
        self.assertIn('\ntopic: "How to: say \\"hi\\""\n', note)


class NetworkErrorTest(unittest.TestCase):
    def test_timeout_while_reading_is_one_line(self):
        with mock.patch("urllib.request.urlopen", side_effect=socket.timeout("timed out")):
            with self.assertRaises(SystemExit) as e:
                x.api_get("tweets/1", {}, "made-up")
        self.assertIn("network error", str(e.exception))


class CaptureTest(unittest.TestCase):
    """capture() with the API replaced: labels and counts must match what was saved."""

    def _capture(self, root, thread, search):
        with mock.patch.object(x, "fetch_tweet", lambda i, t: (root, {})), \
                mock.patch.object(x, "fetch_thread", lambda c, u, t: (thread, search, False)):
            return x.capture("https://x.com/u/status/" + root["id"], "made-up")

    def test_invisible_characters_counted_once(self):
        root = {"id": "1000000000000000002", "text": "a\u200bb\u200bc", "created_at": None}
        meta, body, _, _ = self._capture(root, [], "all")
        self.assertEqual(body, "abc")
        self.assertEqual(meta["topic"], "abc")
        self.assertEqual(meta["invisible_removed"], 2)

    def _post(self, when, text):
        ms = int((when - datetime.datetime(1970, 1, 1)).total_seconds() * 1000)
        return {"id": str((ms - x.TWITTER_EPOCH_MS) << 22), "text": text,
                "created_at": when.strftime("%Y-%m-%dT%H:%M:%S.000Z")}

    def test_recent_part_of_an_old_thread_is_not_called_complete(self):
        now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)
        start = self._post(now - datetime.timedelta(days=30), "start")
        one = dict(self._post(now - datetime.timedelta(days=1), "one"),
                   conversation_id=start["id"])
        two = self._post(now - datetime.timedelta(hours=5), "two")
        meta = self._capture(one, [one, two], "recent")[0]
        self.assertEqual(meta["thread"], "unresolved (older than 7 days)")
        meta = self._capture(one, [start, one, two], "all")[0]
        self.assertEqual(meta["thread"], "3 posts")


class SlugTest(unittest.TestCase):
    def test_very_long_word_still_makes_a_valid_file_name(self):
        self.assertLessEqual(len(x.make_slug("l" * 400 + " two", "1")), 60)
        self.assertEqual(x.make_slug("One two, three four five six", "1"),
                         "one-two-three-four-five")


if __name__ == "__main__":
    unittest.main()
