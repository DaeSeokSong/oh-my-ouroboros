# harness-mod

A Claude Code mod that adds a status band above the prompt with session and server state, a collapsible feedback view and a mobile-mode toggle.

## Install

```
/plugin marketplace add DaeSeokSong/oh-my-ouroboros
/plugin install harness-mod@oh-my-ouroboros
```

## What the band shows

- Session and work state.
- Server state.
- A collapsible feedback view. If `~/.claude/knowledge/harness/feedback-causes.md` exists, it lists the causes that came up two or more times, with one closing line for the failures not yet attached to a cause and the causes closest to their next question. Rows it cannot read are counted on their own line. Without that file it lists the feedback families, and if the file lacks either of its two section headings or is over 1 MiB it adds a notice to that list.
- A Jira panel.
- A login-expiry indicator.
- Papers to read and reference papers per session: a total in the collapsed band, a foldable list with links in the expanded view.
- A mobile-mode toggle.

## What it needs from the rest of the harness

The mod alone only draws the band. Most of the band's content is filled in by helper scripts that live in the same harness repository and are called from `~/.claude`:

- `scripts/band_work_collect.py`
- `scripts/band_server_collect.py`
- `scripts/feedback_review.py`
- `scripts/feedback_family.py`
- `scripts/jira_comment.py`
- `scripts/login-expiry-export.sh`
- `scripts/band_papers.py`

If you install only the plugin and `~/.claude` has no harness, those calls fail. The mod catches the failures: the matching sections stay empty or switch off, and the Jira panel shows a single error line. Nothing else breaks.

The mobile-mode toggle runs the `/mobile-mode` command that the `decision-popup` mod provides, and reads the state file that mod writes under `~/.claude/_usage/`. Install both mods for the toggle to work. It does not need the harness scripts.

To use the whole harness, clone the repository into `~/.claude`. The steps are in the repository's `INSTALL.md`.

## Limits

- The on-screen text (buttons, hints, messages) is mostly Korean. It has not been translated.
- The statements above were read from the code. They were not run in a clean environment without the harness.

## License

MIT
