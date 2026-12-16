# ouroboros-budget

A small Claude Code plugin that watches how large your always-on context has grown. It adds up the bytes of `CLAUDE.md` and `rules/*.md` as they sit in the git index and compares the total with a budget (75,000 bytes by default). When a `git commit` that touches those files would leave the total over budget, it shows a one-line warning before the commit runs. The commit is never blocked. The plugin also ships a `budget-audit` skill that measures, compares with earlier records and suggests what to trim, and a script you can run by hand. It makes no network calls.

## Install

```
/plugin marketplace add DaeSeokSong/oh-my-ouroboros
/plugin install ouroboros-budget@oh-my-ouroboros
```

## Run it by hand

The script is `ouroboros-budget.sh` in the plugin's `scripts` folder. In a clone of this repository that folder is `plugins/ouroboros-budget/scripts`; set `S` to it:

```
S=plugins/ouroboros-budget/scripts
bash "$S/ouroboros-budget.sh"                 # measure the repository in the current directory
bash "$S/ouroboros-budget.sh" --files         # add a per-file table, largest first
bash "$S/ouroboros-budget.sh" --budget 60000  # one-off budget
bash "$S/ouroboros-budget.sh" --record        # append a dated line to the history file and show the change
```

Example output:

```
Always-on context: 76,210 B (budget 75,000 B, rules: 41 items (approximate) in 9 files)
WARNING: 1,210 B over budget. The commit is not blocked. Trim rules or move detail into files loaded on demand.
```

Use the `budget-audit` skill (ask Claude to audit the context budget) for a guided pass: measure, compare with the last record, list trimming candidates, apply only what you approve.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `OUROBOROS_ALWAYS_ON_BUDGET` | `75000` | Byte budget. An empty, zero, negative or non-numeric value falls back to the default. |
| `OUROBOROS_BUDGET_HISTORY` | `<repo>/.ouroboros-budget.tsv` | History file written by `--record` (`date`, `bytes`, `rules`, `budget`, tab separated). |

## What is measured and limits

- Measured: `CLAUDE.md` at the repository root and every `rules/*.md` file, read from the git index (`git show :path`), not from the working tree. A missing `CLAUDE.md` counts as 0 bytes.
- The hook runs before Bash calls that look like `git commit`, and only warns when `CLAUDE.md` or a `rules/*.md` file is added, copied, modified, renamed or type-changed in the index (a staged deletion alone does not warn).
- Detection is textual. These forms are not recognized, so no warning is shown for them: `sh -c "git commit"`, `command git commit`, `sudo`, `time` or `env` prefixes, an absolute path such as `/usr/bin/git commit`, `! git commit`, a commit after `then` in `if ...; then git commit; fi`, `git -P commit`, `git --git-dir .git commit` (value separated by a space) and git aliases. Rarely, an unbalanced quote or a heredoc line that starts with `git commit` triggers one extra measurement.
- `--record` refuses to write to a history file that is a symbolic link.
- If one command stages and commits (`git add ... && git commit`, `git commit -a`), the index is read before the command runs, so the warning can arrive one commit late. Run the script directly for an exact number.
- The rule count is approximate: it counts list lines (`-`, `*`, `1.`) in the measured files.
- `git -C <dir> commit` is measured in the session's working directory, not in `<dir>`.
