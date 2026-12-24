# x-fetch

**Save an X post, or a whole thread by the same author, as verbatim text for you or your AI agent. One Python file, the official X API, no AI inside.**

```
$ python3 xfetch.py "https://x.com/example_user/status/1000000000000000002"
./2030-01-19-example_user-how-we-cut-our-build.md | 4 posts | 2381 chars
```

You need your own X API key, and X charges for each post read: about $0.005 per post as of December 2026, so one post costs about half a cent and a 10-post thread about 5 cents. Reads are paid from credits you buy in the X developer console. Details in [Cost](#cost).

The note it writes (example data, shortened):

```markdown
---
date: 2030-01-19
source: https://x.com/example_user/status/1000000000000000002
author: example_user
topic: "How we cut our build time in half. A thread on what actually worked"
thread: 4 posts
invisible_removed: 0
status: unprocessed
---

## My comment


## Full article
How we cut our build time in half. A thread on what actually worked.

---

1. We stopped rebuilding what didn't change...

## Links in post
- quoted: https://x.com/i/status/1000000000000000001 (Our old build setup)
- link: https://example.com/build-notes
- media: photo (not captured)
```

## Why

x-fetch asks the official X API for the post and writes down exactly what the author wrote, post by post, so you or your agent work from the real words instead of a summary or a screenshot. Nothing is summarized, scored or rewritten. The one change: invisible characters are removed and counted (see [What it captures](#what-it-captures)).

It only reads. It never posts, replies, likes or follows, and it does not download media.

## Who it's for

- People who keep X threads to read later or keep them in notes (the note is plain Markdown with front matter, so it works in Obsidian and similar apps).
- AI agents that need the real words of a post, not a summary.

No AI is needed at any step. It is just as useful as a plain archive of threads you want to keep.

## What it captures

- The full text of a post, including long posts over 280 characters (`note_tweet`).
- X articles: the full text and their code blocks.
- The whole thread by the same author, in order, however old it is (X's full-archive search). If your X access refuses full-archive search, x-fetch falls back to the last 7 days and says so (see [Limits](#limits)).
- Quoted posts and replied-to posts, as links with their first words or title.
- Outside links, unwrapped from `t.co`.
- Attached media, listed by type (photo, video). Not downloaded.
- Invisible characters (zero-width and similar) are removed, and the front matter says how many. They can hide instructions meant for AI agents. Side effect: combined emoji can come apart (👨‍👩‍👧 becomes 👨👩👧), and some emoji lose their color variant.

## What it is built on

Python's standard library and the official X API v2. Nothing else to install.

What x-fetch adds on top of the API: one verbatim note per post or thread, the walk through a thread by the same author, the "Links in post" section for everything the text itself hides, the invisible-character cleanup, and an honest `thread:` label when the thread could not be checked.

## Install

### Easiest: let your AI agent do it

Paste this to your agent:

```text
Install x-fetch from https://github.com/yap-builder/x-fetch by following its INSTALL.md.
Ask me for my X API Bearer token and store it the way INSTALL.md says. Never print it.
Then fetch this post as a test: <a link to any public X post>
```

This way the token passes through your agent's chat. If you'd rather it didn't, store the token yourself first (step 3 below) and tell your agent it is already in `~/.x_token`.

To let an agent use x-fetch on its own later, put `SKILL.md` and `xfetch.py` together in one skill folder (for Claude Code: `~/.claude/skills/x-fetch/`).

### Yourself

Python 3.9 or newer. Tested on macOS and Linux. Windows: not checked.

1. Download the one file:

   ```bash
   curl -LO https://raw.githubusercontent.com/yap-builder/x-fetch/main/xfetch.py
   ```

2. Get an X API Bearer token: sign in at [console.x.com](https://console.x.com), buy some credits, create an app and copy its Bearer token.

3. Store the token where x-fetch looks for it. This asks for the token without showing it, so it does not end up in your shell history:

   ```bash
   (umask 077; python3 -c "import getpass, os; open(os.path.expanduser('~/.x_token'), 'w').write(getpass.getpass('X API Bearer token: ') + '\n')")
   ```

   Or set `X_BEARER_TOKEN` in your environment. It wins over the file. x-fetch itself never takes the token on its command line.

4. Check it:

   ```bash
   python3 xfetch.py --version
   python3 xfetch.py --stdout "https://x.com/<any user>/status/<any id>"
   ```

To update, download `xfetch.py` again.

## Usage

```bash
python3 xfetch.py "<post link>"
python3 xfetch.py "<post link>" --out-dir notes
python3 xfetch.py "<post link>" --stdout
python3 xfetch.py "<post link>" --token-file path/to/token
```

Keep the quotes: links copied from the X app often end in `?s=20`, and zsh, the default shell on macOS, stops at an unquoted `?`.

The first writes a note in the current folder, the second in `./notes` (the folder must already exist), the third prints the note instead.

The file is named `DATE-AUTHOR-first-words.md`. Nothing is overwritten: if that name is taken, for example because you saved the same post before, the new note gets `-2` at the end. After writing it, x-fetch prints one line: the path, the thread size and the number of characters.

Front matter fields:

| Field | Meaning |
|---|---|
| `date` | When the post was published |
| `source` | The link you gave |
| `author` | The author's handle |
| `topic` | The article title, or the first 12 words, in quotes |
| `thread` | `single`, `N posts`, `500+ posts (stopped at 500)`, `unresolved` (no thread search worked) or `unresolved (older than 7 days)` (only the last 7 days could be searched) |
| `invisible_removed` | How many invisible characters were removed |
| `status` | Always `unprocessed`, for read-later workflows |

`## My comment` is left empty for your own notes.

## Cost

As of December 9, 2026, X's [pricing page](https://docs.x.com/x-api/getting-started/pricing) says: "Posts: Read $0.005 per resource", "Charged per resource returned in the response", and "Prices are subject to change." Examples at that price:

| What you fetch | About |
|---|---|
| One post | $0.005 |
| A 10-post thread | $0.05 |
| The largest thread x-fetch reads (500 posts) | $2.50 |

Whether the quoted post and author details in the response count as extra resources: not checked.

## Limits

- **Old threads need full-archive search.** x-fetch first tries X's full-archive search, which goes back to 2006 and, per the [X docs](https://docs.x.com/x-api/posts/search/introduction), is "Available to pay-per-use and Enterprise customers". If your access refuses it, x-fetch uses recent search, which covers "Posts from the last 7 days". Then a post from an older thread is saved with whatever part of it falls in the last 7 days and marked `thread: unresolved (older than 7 days)`, because x-fetch cannot see the rest. It never makes thread content up.
- Up to 500 posts per thread. A longer thread is cut there and marked `500+ posts (stopped at 500)`.
- Only posts by the same author count as the thread. Other people's replies are left out. The author's own replies to other people in the same conversation are included, because X's search returns them together with the thread.
- Deleted, private or protected posts stop with an error.
- Media is listed, not downloaded.
- On a rate limit (HTTP 429), x-fetch stops and prints the reset time. It never retries on its own.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Done |
| 1 | Stopped with a one-line message: no token, bad link, missing or read-only `--out-dir` folder, X API error (401, 403, 429 and others), deleted or private post, network error |
| 2 | Wrong arguments (`--help` shows the right ones) |

## If something goes wrong

| Message | What to do |
|---|---|
| `zsh: no matches found: https://...` | The link has a `?` in it. Put it in quotes |
| `no token: set X_BEARER_TOKEN or put ...` | Store your token as in Install, step 3 |
| `X API HTTP 401` | The token is wrong or revoked. Copy it again from the X developer console |
| `X API HTTP 403` | Your X API access does not allow this request. Check your app's access in the console |
| `X API HTTP 429 ... rate-limit-reset=...` | Wait until the reset time (a Unix timestamp) and run again |
| `... has no data (deleted, private, or wrong id)` | The post is gone or not public |
| `thread: unresolved` in the note | No thread search worked (access or rate limit). The post itself was saved |
| `thread: unresolved (older than 7 days)` | Your access allows only recent search, and the thread started earlier. The post was saved, with any part of the thread from the last 7 days |

## Run the tests

```bash
git clone https://github.com/yap-builder/x-fetch.git
cd x-fetch
python3 -m unittest -v test_xfetch
```

The tests use made-up data and need no network and no token.

## Related

[rawfetch](https://github.com/yap-builder/rawfetch) does the same for YouTube captions, Reddit threads and articles.

## License

[MIT](LICENSE)

Built by [@Yap452](https://x.com/Yap452).
