#!/usr/bin/env python3
"""x-fetch: save an X post, or a whole thread by the same author, as verbatim text.

Reads the post through the official X API v2 and writes the exact text to a
Markdown note, or prints it (--stdout). No AI in the path: nothing is
summarized, scored or rewritten.

Standard library only, no pip install. Tested on Python 3.9 to 3.13.
"""
import argparse
import datetime
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

__version__ = "1.0.1"

API = "https://api.x.com/2"
SEARCH_FIELDS = ("created_at,author_id,entities,article,note_tweet,conversation_id,"
                 "referenced_tweets,attachments")
TWEET_FIELDS = SEARCH_FIELDS + ",public_metrics"
EXPANSIONS = "author_id,referenced_tweets.id,attachments.media_keys"


# ---------- pure logic (unit-tested in test_xfetch.py) ----------

def strip_invisible(text):
    """Remove invisible characters a reader can't see but an agent reads:
    Unicode format chars (category Cf: zero-width space/joiner, BOM, bidi
    overrides, tag chars U+E0000..) and variation selectors. Newlines/tabs
    stay. Returns (clean_text, removed_count)."""
    kept = []
    removed = 0
    for ch in text:
        cp = ord(ch)
        if (unicodedata.category(ch) == "Cf"
                or 0xFE00 <= cp <= 0xFE0F or 0xE0100 <= cp <= 0xE01EF):
            removed += 1
        else:
            kept.append(ch)
    return "".join(kept), removed


def extract_post_id(url):
    m = re.search(r"/status/(\d+)", url)
    if not m:
        raise ValueError("no /status/<id> in URL: %s" % url)
    return m.group(1)


def tweet_body(tweet):
    note = (tweet.get("note_tweet") or {}).get("text") or ""
    text = tweet.get("text") or ""
    article = (tweet.get("article") or {}).get("plain_text") or ""
    if note and len(note) >= len(text):
        return note
    if article:
        return article
    return text


SLUG_MAX = 60  # file systems refuse names over 255 bytes


def make_slug(body, post_id):
    s = re.sub(r"https?://\S+", " ", body).lower()
    s = re.sub(r"[^a-z0-9]+", " ", s)
    words = s.split()
    if not words:
        return post_id
    return "-".join(words[:5])[:SLUG_MAX].strip("-")


def topic_from(tweet):
    art = (tweet.get("article") or {}).get("title")
    if art:
        return art
    return " ".join(tweet_body(tweet).split()[:12])


def ordered_tweets(tweets):
    seen = {}
    for t in tweets:
        tid = t["id"]
        if tid not in seen:
            seen[tid] = t
    return sorted(seen.values(), key=lambda t: int(t["id"]))


def thread_text(tweets):
    ordered = ordered_tweets(tweets)
    return len(ordered), "\n\n---\n\n".join(tweet_body(t) for t in ordered)


SEARCH_WINDOW_DAYS = 7  # GET /2/tweets/search/recent only covers the last 7 days
MAX_THREAD_POSTS = 500  # 5 pages of 100; caps the cost of one run
TWITTER_EPOCH_MS = 1288834974657


def id_time(post_id):
    """UTC datetime encoded in an X post id (snowflake)."""
    ms = (int(post_id) >> 22) + TWITTER_EPOCH_MS
    return datetime.datetime(1970, 1, 1) + datetime.timedelta(milliseconds=ms)


def thread_status(count, search, started_at, now, truncated=False):
    """Label for the `thread:` field.

    count: posts captured. search: "all" (full archive), "recent" (last 7
    days only) or None (no thread search worked). started_at: ISO time the
    conversation started. now: current UTC datetime. truncated: stopped at the cap.
    """
    if search is None:
        return "unresolved"
    if truncated:
        return "%d+ posts (stopped at %d)" % (count, MAX_THREAD_POSTS)
    found = "%d posts" % count if count > 1 else "single"
    if search == "all":
        return found
    try:
        started = datetime.datetime.strptime(started_at[:19], "%Y-%m-%dT%H:%M:%S")
    except (TypeError, ValueError):
        return found
    if now - started > datetime.timedelta(days=SEARCH_WINDOW_DAYS):
        # Recent search cannot see the start of the thread, whatever it did find.
        return "unresolved (older than %d days)" % SEARCH_WINDOW_DAYS
    return found


def code_blocks_of(tweet):
    return ((tweet.get("article") or {}).get("entities") or {}).get("code") or []


STATUS_RE = re.compile(r"(?:x|twitter)\.com/[^/]+/status/(\d+)")
REF_LABEL = {"quoted": "quoted", "replied_to": "reply to"}


def links_of(tweets, includes):
    """Links the post carries but the body text hides: quoted/replied posts,
    outside links, attached media. Returns note lines, in post order, no dups.
    The body itself is never touched (verbatim stays verbatim)."""
    ordered = ordered_tweets(tweets)
    own_ids = set(t["id"] for t in ordered)
    inc_tweets = dict((t.get("id"), t) for t in (includes or {}).get("tweets") or [])
    media_type = dict((m.get("media_key"), m.get("type") or "media")
                      for m in (includes or {}).get("media") or [])
    lines, seen = [], set()

    def add(line, key):
        if key not in seen:
            seen.add(key)
            lines.append(line)

    for t in ordered:
        ref_ids = set()
        for ref in t.get("referenced_tweets") or []:
            rid = ref.get("id")
            label = REF_LABEL.get(ref.get("type"))
            if not rid or not label or rid in own_ids:
                continue
            ref_ids.add(rid)
            line = "- %s: https://x.com/i/status/%s" % (label, rid)
            inc = inc_tweets.get(rid) or {}
            title = ((inc.get("article") or {}).get("title")
                     or " ".join((inc.get("text") or "").split()[:12]))
            if title and not title.startswith("https://t.co/"):
                line += " (%s)" % title
            add(line, "status:" + rid)
        for u in (t.get("entities") or {}).get("urls") or []:
            if u.get("media_key"):
                continue  # media is listed from attachments below
            target = u.get("unwound_url") or u.get("expanded_url") or u.get("url")
            if not target:
                continue
            if "/i/article/" in target and (t.get("article") or {}).get("plain_text"):
                continue  # the post's own X article: its text is already in the body
            m = STATUS_RE.search(target)
            sid = m.group(1) if m else None
            if sid and (sid in ref_ids or sid in own_ids or "status:" + sid in seen):
                continue  # already listed as quoted/reply, or a link to the thread itself
            add("- link: %s" % target, "url:" + target)
        for mk in (t.get("attachments") or {}).get("media_keys") or []:
            add("- media: %s (not captured)" % media_type.get(mk, "media"), "media:" + mk)
    return lines


def build_note(meta, body, code_blocks, links=None):
    out = (
        "---\n"
        "date: %(date)s\n"
        "source: %(source)s\n"
        "author: %(author)s\n"
        "topic: %(topic)s\n"
        "thread: %(thread)s\n"
        "invisible_removed: %(invisible_removed)s\n"
        "status: unprocessed\n"
        "---\n\n"
        "## My comment\n\n\n"
        "## Full article\n"
    ) % dict(meta, topic=json.dumps(meta["topic"], ensure_ascii=False))
    out += body
    if links:
        out += "\n\n## Links in post\n" + "\n".join(links) + "\n"
    if code_blocks:
        out += "\n\n## Code blocks\n"
        for cb in code_blocks:
            out += "```%s\n%s\n```\n" % (cb.get("language", ""), cb.get("code", ""))
    return out


def write_new(folder, name, text):
    """Write text into a new file in folder; return its path. Never overwrites: an
    earlier note may hold the user's own comment, so a taken name gets -2, -3, ..."""
    stem = name[:-len(".md")]
    n = 1
    while True:
        path = os.path.join(folder, name if n == 1 else "%s-%d.md" % (stem, n))
        try:
            with open(path, "x", encoding="utf-8") as f:
                f.write(text)
            return path
        except FileExistsError:
            n += 1


# ---------- network layer (verified by real fetches) ----------

def read_token(path):
    with open(path, encoding="utf-8") as f:
        return f.read().strip()


def api_get(path, params, token):
    """GET API/<path>?<params>. Returns parsed JSON dict. Token never on a command line."""
    url = "%s/%s?%s" % (API, path, urllib.parse.urlencode(params))
    req = urllib.request.Request(url, headers={"Authorization": "Bearer %s" % token})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        reset = e.headers.get("x-rate-limit-reset", "?")
        raise SystemExit(
            "X API HTTP %s on /%s%s. Stopping (no retry)."
            % (e.code, path, (" rate-limit-reset=%s" % reset) if e.code == 429 else "")
        )
    except OSError as e:  # URLError, or a timeout while reading the answer
        raise SystemExit("network error reaching X API: %s" % getattr(e, "reason", e))


def fetch_tweet(post_id, token):
    data = api_get(
        "tweets/%s" % post_id,
        {
            "tweet.fields": TWEET_FIELDS,
            "expansions": EXPANSIONS,
            "user.fields": "username,name,description",
            "media.fields": "type",
        },
        token,
    )
    if not data.get("data"):
        raise SystemExit("tweet %s has no data (deleted, private, or wrong id)." % post_id)
    return data["data"], data.get("includes", {})


def search_conversation(endpoint, conversation_id, username, token):
    """Posts by `username` in the conversation from one search endpoint.
    Returns (posts, truncated). Raises SystemExit if the endpoint refuses."""
    collected = []
    params = {
        "query": "conversation_id:%s from:%s" % (conversation_id, username),
        "max_results": "100",
        "tweet.fields": SEARCH_FIELDS,
    }
    if endpoint == "all":
        # Full-archive search: start where the conversation started, so an old
        # thread is found whatever the endpoint's default time window is.
        start = id_time(conversation_id) - datetime.timedelta(seconds=1)
        params["start_time"] = start.strftime("%Y-%m-%dT%H:%M:%SZ")
    pages = MAX_THREAD_POSTS // 100
    for page_no in range(pages):
        if page_no and endpoint == "all":
            time.sleep(1.1)  # full-archive search allows about one request per second
        page = api_get("tweets/search/%s" % endpoint, params, token)
        collected.extend(page.get("data", []))
        nxt = (page.get("meta") or {}).get("next_token")
        if not nxt:
            return collected, False
        params["next_token"] = nxt
    return collected, True


def fetch_thread(conversation_id, username, token):
    """Posts by `username` in the conversation. Tries the full archive first,
    then recent search (last 7 days). Returns (posts, search, truncated);
    search is "all", "recent" or None when neither endpoint worked."""
    for endpoint in ("all", "recent"):
        try:
            posts, truncated = search_conversation(endpoint, conversation_id, username, token)
        except SystemExit:
            continue  # not allowed on this access level, or rate-limited
        return posts, endpoint, truncated
    return [], None, False


# ---------- orchestration ----------

def capture(url, token):
    """Returns (meta, body, code_blocks, links). Walks the whole thread when possible."""
    post_id = extract_post_id(url)
    root, includes = fetch_tweet(post_id, token)
    author_id = root.get("author_id")
    users = includes.get("users") or [{}]
    user = next((u for u in users if u.get("id") == author_id), users[0])
    username = user.get("username", "unknown")

    conv = root.get("conversation_id")
    tweets = [root]
    search, truncated = "all", False
    if conv:
        thread_tweets, search, truncated = fetch_thread(conv, username, token)
        tweets = [root] + thread_tweets  # root first; thread_text dedups by id
    count, body = thread_text(tweets)
    now = datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None)
    started_at = id_time(conv).isoformat() if conv else root.get("created_at")
    thread = thread_status(count, search, started_at, now, truncated)

    body, removed = strip_invisible(body)
    topic, n = strip_invisible(topic_from(root))
    if (root.get("article") or {}).get("title"):  # else the topic is the body's first words
        removed += n
    # code blocks gathered from every tweet that carries an X-native article
    code = []
    for t in ordered_tweets(tweets):
        for cb in code_blocks_of(t):
            clean, n = strip_invisible(cb.get("code", ""))
            removed += n
            code.append(dict(cb, code=clean))
    meta = {
        "date": (root.get("created_at") or "")[:10],
        "source": url,
        "author": username,
        "topic": topic,
        "thread": thread,
        "invisible_removed": removed,
    }
    links = []
    for line in links_of(tweets, includes):
        clean, n = strip_invisible(line)
        removed += n
        links.append(clean)
    meta["invisible_removed"] = removed
    return meta, body, code, links


DEFAULT_TOKEN_FILE = "~/.x_token"


def load_token(token_file, environ):
    """Token from the X_BEARER_TOKEN environment variable, else from token_file.
    Never taken from the command line, so it does not end up in shell history."""
    env = (environ.get("X_BEARER_TOKEN") or "").strip()
    if env:
        return env
    path = os.path.expanduser(token_file)
    try:
        token = read_token(path)
    except OSError:
        raise SystemExit(
            "no token: set X_BEARER_TOKEN or put your X API Bearer token in %s" % path)
    if not token:
        raise SystemExit("token file %s is empty" % path)
    return token


def main(argv):
    ap = argparse.ArgumentParser(
        prog="xfetch.py",
        description="Save an X post or thread as verbatim text (official X API v2, no AI).")
    ap.add_argument("url", help="link to a post: https://x.com/<user>/status/<id>")
    ap.add_argument("--stdout", action="store_true",
                    help="print the note instead of writing a file")
    ap.add_argument("--token-file", default=DEFAULT_TOKEN_FILE,
                    help="file with your X API Bearer token (default: %(default)s); "
                         "X_BEARER_TOKEN overrides it")
    ap.add_argument("--out-dir", default=".",
                    help="folder for the note file, must exist (default: current folder)")
    ap.add_argument("--version", action="version", version="x-fetch " + __version__)
    args = ap.parse_args(argv)

    try:
        extract_post_id(args.url)
    except ValueError as e:
        raise SystemExit(str(e))
    if not args.stdout:  # before the paid read
        if not os.path.isdir(args.out_dir):
            raise SystemExit("--out-dir is not a folder: %s (create it first)" % args.out_dir)
        if not os.access(args.out_dir, os.W_OK):
            raise SystemExit("--out-dir is not writable: %s" % args.out_dir)
    token = load_token(args.token_file, os.environ)

    meta, body, code, links = capture(args.url, token)
    note = build_note(meta, body, code, links)

    if args.stdout:
        sys.stdout.write(note)
        return 0

    post_id = extract_post_id(args.url)
    slug = make_slug(body, post_id)
    fname = "%s-%s-%s.md" % (meta["date"], meta["author"], slug)
    path = write_new(args.out_dir, fname, note)
    print("%s | %s | %d chars" % (path, meta["thread"], len(body)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
