---
name: decision-page
description: Builds one local HTML "decision page" from a small JSON spec whenever the user has to LOOK at material and DECIDE, instead of dumping options into the chat. Same layout every time (one question, the options side by side with pictures, the case against, the recommendation, an answer box), opened in the user's browser; the user's answer comes back as a saved file or a pasted summary that the skill checks and reads. Two modes, pick one of 2-4 options, or approve/change/reject each of up to 12 drafts. Use when the user must choose between options, compare visuals (designs, screenshots, thumbnails, layouts, headlines), approve or reject drafts, or says "show me the options", "let me pick", "your call, show me", "decision page", "review page". NOT for status reports, long documents, or quick yes/no questions with nothing to look at (ask those in chat).
---

# decision-page

The tool lives next to this file: `decision_page.py` (Python standard library only) and `page.template.html`.
Below, `<skill>` means this skill's folder (normally `~/.claude/skills/decision-page`).

Why a page: a choice between things you have to *see* is hard to make from a wall of chat text. One page with the
options side by side, the honest case against, and a clear place to answer is faster to judge and harder to
misread. Every page looks the same, so the user learns it once.

## When to build one

- The user has to choose between 2-4 options, and seeing them helps (designs, copy, layouts, screenshots, plans).
- The user has to approve, send back or reject a set of drafts (up to 12).
- Not for: status updates, long reports, or a question with nothing to look at and little riding on it. Ask those in
  chat, batched.

Ask only for decisions that are the user's to make (taste, money, direction). Decide technical details yourself and
say why in one line.

## The layout (the builder enforces it; don't hand-edit the page)

Top to bottom:
1. **One question in plain words**, answerable with a pick, plus one line of context.
2. **The options side by side**, each with a letter, a short name and **one line on what it is**, and up to 3
   pictures (click to enlarge). Text-only options are fine when the decision is about words.
3. **The case against, before the recommendation** (pick mode): exactly three reasons against the option you
   recommend. Leading with the downside keeps the recommendation honest and gives the user what they need to
   overrule you.
4. **The recommendation**, marked on its card and in its own box, one or two sentences. **Never pre-selected**: the
   user's answer should be their own.
5. **The answer box**: pick buttons (or a verdict per item in review mode), an optional note, then
   **Save answer file** and **Copy answer**.

Nothing else on the page: no internal scores, file paths or jargon. To point at a spot on a picture, use `ring` (a
red box with a short label).

## 1. Write the spec

JSON. Examples: `<skill>/examples/menu-headline.spec.json` (pick mode, with pictures) and
`<skill>/examples/newsletter-review.spec.json` (review mode, text only).

| Field | Required | What it is |
|---|---|---|
| `id` | yes | lowercase slug, unique per decision (date first works well: `2026-01-15-hero-headline`) |
| `question` | yes | the one question, plain words |
| `options[]` | yes | `id`, `title`, `line`, optional `images[]` |
| `mode` | no | `pick` (default, 2-4 options) or `review` (1-12 items, approve / needs changes / reject each) |
| `page_title` | no | browser tab title (defaults to the question) |
| `kicker`, `context` | no | small label above the question; one line of context under it |
| `blind` | no | `true` for a blind comparison: shuffled, no recommendation (see below) |
| `recommend` | pick mode, unless blind | `{id, why}`: the option you recommend and why, one or two sentences |
| `against` | no (pick mode) | `{of, reasons[3]}`: exactly three reasons against `of` (defaults to the recommended option). Strongly encouraged. |
| `extras[]` | no | extra answers, `{id, label}`. Pick mode defaults to one: "None of these, let's talk" |
| `sample_note` | no | a small note under the answer box |

Pictures: `images[]` items are `{src, caption, alt, ring}`. `src` is a local file (absolute, `~/`, or relative to
the spec file): png, jpg, gif, webp or svg. They are embedded into the page, so it works offline and as a single
file; the total is capped at 10 MB (over that: fewer or smaller pictures, or split the decision into two pages).
`ring` is `{x, y, w, h, label}` in percent of the picture.

- **Show the real thing**, not a description of it. If the fix can't be shown yet, show it as it is today with a
  `ring` and say so in the caption.
- **Blind comparisons** (rating samples, "can you tell which is better?"): set `"blind": true` and give options neutral
  ids and titles. The options are shuffled (letters follow the new order) and the page refuses a recommendation or
  case against, which would give the answer away. If you're testing whether a difference is noticeable at all,
  include an unchanged control among the options. `--shuffle` alone shuffles a normal page.

## 2. Build and open it

```bash
python3 <skill>/decision_page.py build spec.json
```

- Writes `<out-dir>/<id>.html` (the page) and `<out-dir>/<id>.spec.json` (what the page asked, used to check the
  answer). The output folder defaults to `./decision-pages/` in the current project.
- Opens the page in the default browser. `--no-open` skips that (for tests, or a machine with no display).
- Refuses to overwrite an existing page: an answer made on one version of a page shouldn't silently apply to
  another. Use a new `id` for a new round, or `--force` if nobody has seen the page yet.

Tell the user the page is open, paste its path, and say what to do: "Make your pick, then press **Save answer
file** (or **Copy answer** and paste it here)." Then stop and wait for them.

## 3. Read the answer back

When the user says they're done, or pastes the copied answer:

```bash
python3 <skill>/decision_page.py read decision-pages/<id>.html                 # finds the saved file
python3 <skill>/decision_page.py read decision-pages/<id>.html --text '<pasted>'  # or the pasted summary
```

- With no `--text`/`--file`/`--stdin`, it looks for `<id>.decision*.json` next to the page, then in the downloads
  folder (where browsers save by default), and takes the newest.
- It checks the answer belongs to this page and this version of it, and that every pick is one the page offered.
  Exit code 0 = answered, 2 = no answer yet, 1 = an answer that doesn't fit (say so; don't guess).
- `--json` prints the raw answer for scripts.

Then **act on it**:
1. Do exactly what the picked option said, without asking again. A pick answers only the page's question;
   anything beyond it (spending more than the page showed, a new direction) still gets its own question.
2. "None of these, let's talk" (or any extra): ask one plain question in chat. Don't guess a pick.
3. Review mode: carry out approvals, revise the "needs changes" items using their notes, drop rejections. A revised
   draft goes on a **new** page (new id) if it needs another look.
4. Say in one line what was decided and what you did.

## Settings

| Setting | Default | What it changes |
|---|---|---|
| `--out-dir DIR` or `DECISION_PAGE_DIR` | `./decision-pages` | where pages are written |
| `DECISION_PAGE_OPENER` | `open` (macOS), `xdg-open` (Linux), default app (Windows) | the command that opens a page; the page path is appended. Example: `DECISION_PAGE_OPENER="firefox --new-tab"` |
| `--no-open` or `DECISION_PAGE_NO_OPEN=1` | off | build without opening anything |
| `DECISION_PAGE_INBOX` | `~/Downloads` | the extra folder `read` searches for saved answer files |

`decision_page.py open <page>` reopens an existing page.

## Limits

- The browser can't write next to the page by itself. Chromium-based browsers offer a "save as" dialog; others
  download to the downloads folder, which `read` searches. Copy-and-paste always works as a fallback.
- Saving a second time from local pages can make the browser ask "allow multiple downloads?". If the user changed
  their mind and the save was blocked, `read` would find the older file: ask them to allow it, or to copy instead.
- Pictures are embedded as-is (no resizing, standard library only). Shrink large photos before building.
- Answers in progress are remembered in the browser's local storage for that page, so a reload keeps them; that
  storage is per browser and isn't the answer of record. The saved file or pasted summary is.
- Pages are local files with no network access needed. Don't publish one anywhere if its pictures are private.
