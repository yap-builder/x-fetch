# Installing x-fetch (for AI agents)

Follow these steps exactly. Ask the user before anything that costs money or needs their account.

## 1. Check Python

```bash
python3 --version
```

Needs 3.9 or newer. No packages to install: x-fetch uses only the standard library.

## 2. Download the script

```bash
mkdir -p ~/x-fetch && cd ~/x-fetch
curl -LO https://raw.githubusercontent.com/yap-builder/x-fetch/main/xfetch.py
python3 xfetch.py --version
```

Expected: `x-fetch 1.0.1` (or newer).

## 3. Store the token

The user needs an X API Bearer token from https://console.x.com. X charges for reads (about $0.005 per post as of December 2026), so the user must set up their own account. Do not create accounts or buy credits for them.

Ask the user for the token. Store it without printing it:

```bash
umask 077
printf '%s\n' "$TOKEN_FROM_USER" > ~/.x_token
```

Rules:
- Never echo, print or log the token.
- Never put it on the x-fetch command line. x-fetch reads `X_BEARER_TOKEN` or `~/.x_token` (or `--token-file`).
- If the file can't be read, stop and tell the user. Do not change permissions on files you did not create.

## 4. Test

Ask the user for a link to a public post, then:

```bash
python3 ~/x-fetch/xfetch.py --stdout "<link>"
```

Expected: a note that starts with `---`, then `date:`, `source:`, `author:`, and a `## Full article` section with the post text.

Optional, no network and no token needed:

```bash
curl -LO https://raw.githubusercontent.com/yap-builder/x-fetch/main/test_xfetch.py
python3 -m unittest -v test_xfetch
```

## 5. Use

- Save to a file: `python3 ~/x-fetch/xfetch.py "<link>" --out-dir <folder>`. The folder must exist. It prints one line: path, thread size, characters.
- Read it yourself: add `--stdout`.
- Report the result to the user as is. Do not summarize the post unless they ask.

## Errors

| Exit | Message starts with | Do this |
|---|---|---|
| 1 | `no token` | Ask the user for the token, store it as in step 3 |
| 1 | `X API HTTP 401` | Token wrong or revoked. Ask the user for a new one |
| 1 | `X API HTTP 403` | Their X API access does not allow it. Tell the user, stop |
| 1 | `X API HTTP 429` | Rate limit. Tell the user the reset time. Do not retry in a loop |
| 1 | `tweet ... has no data` | Post deleted, private or wrong link. Tell the user |
| 1 | `no /status/<id> in URL` | Not a post link. Ask for a link like `https://x.com/<user>/status/<id>` |
| 1 | `network error` | Check the connection, try once more, then stop |
| 2 | `usage:` | Wrong arguments. Run `python3 xfetch.py --help` |

`thread: unresolved` in the note is not an error: the post was saved, but the thread could not be checked (no thread search worked, or the user's access allows only the last 7 days). `500+ posts (stopped at 500)` means the thread was longer and was cut.

## As an agent skill

To let an agent use x-fetch on its own, copy `SKILL.md` and `xfetch.py` into one skill folder, for example `~/.claude/skills/x-fetch/` for Claude Code.
