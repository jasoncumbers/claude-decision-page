# decision-page: decide from a page, not a wall of chat

When Claude Code needs you to choose between options, approve drafts, or compare visuals, it stops pasting
everything into the chat. It builds one local web page instead: the question, the options side by side with
pictures, the honest case against its own recommendation, and a place to answer. You click, save or copy your
answer, and Claude reads it back and carries on.

- **Same layout every time:** one question, 2-4 options (or up to 12 drafts to approve), the case against, the
  recommendation. You learn it once.
- **The case against comes first:** exactly three reasons against the option Claude recommends, before the
  recommendation. Nothing is pre-selected.
- **Blind comparisons:** shuffle the options and hide the recommendation when you want an unbiased pick.
- **Local and private:** one self-contained HTML file with the pictures embedded. No server, no accounts, no network
  calls. Python standard library only.

Built by Jason Cumbers.

## Install

Requires [Claude Code](https://claude.com/claude-code) and Python 3. macOS, Linux or Windows (WSL).

```bash
git clone https://github.com/jasoncumbers/claude-decision-page.git
cd claude-decision-page
./install.sh
```

This copies one folder: `~/.claude/skills/decision-page/` (or into `$CLAUDE_CONFIG_DIR` if you set it).

## Use

In a new Claude Code session, just ask for a decision that needs looking at:

```
show me three headline options for the landing page and let me pick
put these four logo drafts on a page so I can approve or reject each
I can't tell these two layouts apart in text, make me a decision page
```

Claude writes a short spec, builds the page into `./decision-pages/`, and opens it in your browser. Make your pick,
then press **Save answer file** (or **Copy answer** and paste it in the chat). Claude checks the answer belongs to
that page and acts on it.

Try the examples yourself:

```bash
python3 ~/.claude/skills/decision-page/decision_page.py build ~/.claude/skills/decision-page/examples/menu-headline.spec.json
python3 ~/.claude/skills/decision-page/decision_page.py read decision-pages/example-bakery-menu-headline.html
```

Settings (output folder, the command that opens pages, where saved answers are found) are environment variables,
listed in [`skill/decision-page/SKILL.md`](skill/decision-page/SKILL.md).

## Uninstall

```bash
./uninstall.sh
```

Pages it built stay in your projects' `decision-pages/` folders; delete them if you don't need them.

## License

MIT. See [LICENSE](LICENSE).
