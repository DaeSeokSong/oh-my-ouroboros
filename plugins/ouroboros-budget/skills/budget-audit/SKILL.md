---
name: budget-audit
description: Audit the always-on context size (CLAUDE.md plus rules/*.md). Measures bytes and rule items, compares with the last recorded measurement and proposes what to trim. Use when the context budget warning appears or when asked to slim down rules.
---

# Budget audit

A lightweight check of how large the always-on context has grown. Nothing is edited without the user's approval.

The measuring script is `ouroboros-budget.sh` in the plugin's `scripts` folder. When this skill loads, the harness shows its base directory; the script folder is two levels up from it (`<base directory>/../../scripts`). Call that folder `S` below. Run the script with `bash`, from the repository that holds `CLAUDE.md` and `rules/`.

## Steps

1. Measure. Run `bash "$S/ouroboros-budget.sh" --files` (no `--record`; replace `$S` with the folder you found). Report the total in bytes, the budget, the verdict and the rule-item count. The count is approximate: it counts list lines (`-`, `*`, `1.`) inside the measured files. Sizes come from the git index, so stage your edits first if you want them included.
2. Compare. If the history file exists (`.ouroboros-budget.tsv` in the repository root, or the path in `OUROBOROS_BUDGET_HISTORY`), read its last line (`date`, `bytes`, `rules`, `budget`, tab separated) and report the byte and rule-count difference. If it does not exist, say that this is the first measurement.
3. Propose candidates, starting with the largest file from the table. Look for:
   - sentences that repeat what another file already says,
   - write-ups of a single past incident that no longer changes behavior,
   - examples that grew longer than the rule they illustrate,
   - detail that does not need to be loaded every session and could move to a file that is read on demand, leaving a one-line pointer behind.
   For each candidate give the file, the rough byte saving and the risk of losing a needed instruction. Present the candidates as options for the user to choose from; do not recommend one and do not edit anything yet.
4. Apply only what the user approved. Afterwards stage the changed files, run the measurement again and show the new total.
5. If the user wants the result kept, run `bash "$S/ouroboros-budget.sh" --record`, which appends one dated line and prints the change since the previous record.

## Notes

- Going over budget is a warning, never a blocker. Do not cut required rules just to reach the number.
- The budget defaults to 75000 bytes and can be changed with `OUROBOROS_ALWAYS_ON_BUDGET` or `--budget N`.
