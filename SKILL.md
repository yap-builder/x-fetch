---
name: x-fetch
description: "Use when the user shares an X (Twitter) post link and wants its exact text, the whole thread by the same author, or a saved note of it. Read-only capture through the official X API. Not for posting, replying, or summarizing."
---

# x-fetch

Get the verbatim text of an X post, or of its whole thread by the same author, with `xfetch.py` in this folder. It needs the user's X API Bearer token in `X_BEARER_TOKEN` or `~/.x_token`. If it is missing, follow https://github.com/yap-builder/x-fetch/blob/main/INSTALL.md, step 3.

## When to use

The user sends a link like `https://x.com/<user>/status/<id>` (or `twitter.com`) and wants to read, save, quote or check what it says.

## Run

To read the post yourself:

```bash
python3 <this skill folder>/xfetch.py --stdout "<link>"
```

To save it as a note:

```bash
python3 <this skill folder>/xfetch.py "<link>" --out-dir <folder>
```

The save prints one line: path, thread size, characters. Pass that line to the user.

## Rules

- Capture only. Don't summarize, rate or rewrite the post unless the user asks. If they ask for a summary, quote from the captured text.
- Never print, echo or log the token. Never pass it on the command line.
- `thread: unresolved` means the thread could not be checked (no thread search worked, or the access allows only the last 7 days). `500+ posts (stopped at 500)` means it was cut. Say so. Don't guess what the rest of the thread says.
- Media is listed under "Links in post", not downloaded. Don't describe media you did not see.
- On any error (exit 1), relay the message and stop. Don't retry in a loop. Each read costs the user money (X API pay-per-use).
