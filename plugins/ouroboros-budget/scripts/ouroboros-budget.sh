#!/usr/bin/env bash
# ouroboros-budget: measure the always-on context (CLAUDE.md + rules/*.md) and warn when it exceeds a byte budget.
#
# Usage: ouroboros-budget.sh [--budget N] [--repo DIR] [--files] [--record] [--hook] [--help]
#   (no flag)  print the total, the budget and a verdict for the repository at --repo (default: current directory)
#   --files    also print a per-file byte table, largest first
#   --record   append "date<TAB>bytes<TAB>rules<TAB>budget" to the history file and print the change since the last record
#   --hook     Claude Code PreToolUse mode: read the hook JSON on stdin, stay silent unless a `git commit` Bash call
#              touches CLAUDE.md or rules/*.md in the index and the total is over budget
# Environment: OUROBOROS_ALWAYS_ON_BUDGET (bytes, default 75000), OUROBOROS_BUDGET_HISTORY (default <repo>/.ouroboros-budget.tsv)
# Exit codes: 0 always for measurements and for --hook; 2 only for usage errors, a non-git directory, or a history file
# that is unwritable or a symbolic link.
#
# WHY: sizes come from index blobs (`git show :path`), not the working tree, as in scripts/ci-gate-commit.sh (index-blob sum).
# Measuring the working tree can be dodged by staging a large file and then reverting it on disk; the blob is what the
# commit will contain (tests/test_ouroboros_budget.py::test_measures_index_blobs_not_working_tree).
# WHY: going over the 75000 B default only warns and never blocks, matching scripts/ci-gate-commit.sh, which downgraded
# the budget from a failure to a warning on 2026-10-01. Trimming rules to hit a number tends to cut the key words out of
# required rules, which costs more than a few hundred extra bytes.
# WHY: the hook is PreToolUse on Bash so that the warning reaches the user just before the commit runs. Exit code 0 with
# a {"systemMessage": ...} JSON on stdout is the only channel that is shown to the user without blocking the call
# (stderr on exit 0 is not shown, additionalContext goes to the model only, exit code 2 would block the commit).
# NEVER: the hook reads the index before the Bash command runs. A single command that stages and commits
# (`git add ... && git commit`, `git commit -a`) is therefore measured against the previous index, so its warning
# can arrive one commit late or be missed. Run the script directly for an exact number.
# NEVER: input strings (hook command, cwd) are never passed to eval or substituted into a command; the cwd is only
# used as a quoted argument of `git -C`, and the hook message is built from numbers only.

set -u

DEFAULT_BUDGET=75000
RULE_ITEM_RE='^[[:space:]]*([-*]|[0-9]+\.)[[:space:]]'
TOUCHED_RE='^(CLAUDE\.md|rules/.*\.md)$'

# WHY: `git commit` detection works on the command with quoted strings collapsed, split into shell segments, so that
# `echo "git commit"`, `echo git commit` and `git commit-tree` are not matched while `git -C x commit` and
# `git add . && git commit -m "..."` are (10 matching and 10 non-matching forms are pinned in
# tests/test_ouroboros_budget.py). Forms it misses (false negatives): `sh -c "git commit"`, `command git commit`,
# `sudo` / `time` / `env` prefixes, an absolute path (`/usr/bin/git commit`), `! git commit`, the command after `then`
# in `if ...; then git commit; fi`, `git -P commit`, `git --git-dir .git commit` (space-separated value), aliases.
# False positives are limited to unbalanced quotes and heredoc bodies that start a line with `git commit`, and cost
# only one extra measurement.
HOOK_PY='
import json, re, sys
try:
    d = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if not isinstance(d, dict) or d.get("tool_name") != "Bash":
    sys.exit(0)
ti = d.get("tool_input")
cmd = ti.get("command") if isinstance(ti, dict) else None
if not isinstance(cmd, str):
    sys.exit(0)
collapsed = re.sub(r"\"[^\"]*\"|\x27[^\x27]*\x27", "Q", cmd)
pat = re.compile(r"\s*(?:[A-Za-z_]\w*=\S*\s+)*git(?:\s+(?:-C\s+\S+|-c\s+\S+|--[\w-]+(?:=\S+)?))*\s+commit(?:\s|$)")
for seg in re.split(r"&&|\|\||[;|&\n]", collapsed):
    if pat.match(seg):
        cwd = d.get("cwd")
        print(cwd if isinstance(cwd, str) and cwd and "\n" not in cwd else ".")
        break
'

usage() {
    cat <<'EOF'
Usage: ouroboros-budget.sh [--budget N] [--repo DIR] [--files] [--record] [--hook] [--help]

Measures the always-on context (CLAUDE.md + rules/*.md, from the git index) in bytes.
Going over budget prints a warning only; nothing is ever blocked.

  --budget N   byte budget (default: $OUROBOROS_ALWAYS_ON_BUDGET, else 75000)
  --repo DIR   repository to measure (default: current directory)
  --files      print a per-file byte table, largest first
  --record     append a dated record to the history file and show the change since the last one
  --hook       Claude Code PreToolUse mode (reads the hook JSON on stdin)
  --help       show this help

History file: $OUROBOROS_BUDGET_HISTORY, else <repo>/.ouroboros-budget.tsv
EOF
}

fmt() {
    local n=$1 s=""
    while [ "${#n}" -gt 3 ]; do
        s=",${n: -3}$s"
        n=${n:0:${#n}-3}
    done
    printf '%s' "$n$s"
}

BUDGET=$DEFAULT_BUDGET
BUDGET_INVALID=0
resolve_budget() {
    local raw=""
    if [ -n "${CLI_BUDGET+x}" ]; then
        raw=$CLI_BUDGET
    elif [ -n "${OUROBOROS_ALWAYS_ON_BUDGET+x}" ]; then
        raw=$OUROBOROS_ALWAYS_ON_BUDGET
    else
        return 0
    fi
    if [[ $raw =~ ^[0-9]{1,12}$ ]] && [ $((10#$raw)) -gt 0 ]; then
        BUDGET=$((10#$raw))
    else
        BUDGET_INVALID=1
    fi
}

TOTAL=0
RULES=0
NFILES=0
ROWS=""
measure() {
    local f sz n
    TOTAL=0 RULES=0 NFILES=0 ROWS=""
    while IFS= read -r -d '' f; do
        [ -z "$f" ] && continue
        git -C "$TOP" cat-file -e ":$f" 2>/dev/null || continue
        sz=$(git -C "$TOP" show ":$f" 2>/dev/null | wc -c | tr -d '[:space:]')
        n=$(git -C "$TOP" show ":$f" 2>/dev/null | grep -Ec "$RULE_ITEM_RE" || true)
        TOTAL=$((TOTAL + sz))
        RULES=$((RULES + n))
        NFILES=$((NFILES + 1))
        ROWS+="$sz"$'\t'"$f"$'\n'
    done < <({ printf 'CLAUDE.md\0'; git -C "$TOP" ls-files -z -- 'rules/*.md' 2>/dev/null; })
}

staged_touches_always_on() {
    git -C "$TOP" diff --cached --diff-filter=ACMRT --name-only -z 2>/dev/null | tr '\0' '\n' | grep -Eq "$TOUCHED_RE"
}

SHOW_FILES=0
DO_RECORD=0
HOOK=0
REPO=""
while [ $# -gt 0 ]; do
    case "$1" in
        --budget)
            [ $# -ge 2 ] || { echo "ouroboros-budget: --budget needs a value" >&2; exit 2; }
            CLI_BUDGET=$2
            shift 2
            ;;
        --repo)
            [ $# -ge 2 ] || { echo "ouroboros-budget: --repo needs a directory" >&2; exit 2; }
            REPO=$2
            shift 2
            ;;
        --files) SHOW_FILES=1; shift ;;
        --record) DO_RECORD=1; shift ;;
        --hook) HOOK=1; shift ;;
        --help|-h) usage; exit 0 ;;
        *) echo "ouroboros-budget: unknown option (try --help)" >&2; exit 2 ;;
    esac
done

resolve_budget

if [ "$HOOK" -eq 1 ]; then
    command -v python3 >/dev/null 2>&1 || exit 0
    IFS= read -r HOOK_CWD < <(python3 -c "$HOOK_PY" 2>/dev/null) || exit 0
    [ -n "$HOOK_CWD" ] || exit 0
    TOP=$(git -C "$HOOK_CWD" rev-parse --show-toplevel 2>/dev/null) || exit 0
    staged_touches_always_on || exit 0
    measure
    [ "$TOTAL" -gt "$BUDGET" ] || exit 0
    printf '{"systemMessage":"ouroboros-budget: always-on context is %s B, %s B over the %s B budget (CLAUDE.md + rules/*.md in the index). The commit is not blocked."}\n' \
        "$(fmt "$TOTAL")" "$(fmt $((TOTAL - BUDGET)))" "$(fmt "$BUDGET")"
    exit 0
fi

if [ "$BUDGET_INVALID" -eq 1 ]; then
    echo "ouroboros-budget: invalid budget value ignored; using the default $(fmt "$DEFAULT_BUDGET") B." >&2
fi

TOP=$(git -C "${REPO:-.}" rev-parse --show-toplevel 2>/dev/null) || {
    echo "ouroboros-budget: not a git repository (use --repo DIR or run inside one)." >&2
    exit 2
}

measure
echo "Always-on context: $(fmt "$TOTAL") B (budget $(fmt "$BUDGET") B, rules: $RULES items (approximate) in $NFILES files)"
if [ "$TOTAL" -gt "$BUDGET" ]; then
    echo "WARNING: $(fmt $((TOTAL - BUDGET))) B over budget. The commit is not blocked. Trim rules or move detail into files loaded on demand."
elif [ "$TOTAL" -eq "$BUDGET" ]; then
    echo "OK: exactly at budget."
else
    echo "OK: $(fmt $((BUDGET - TOTAL))) B under budget."
fi

if [ "$SHOW_FILES" -eq 1 ]; then
    printf '%s' "$ROWS" | sort -t$'\t' -k1,1nr -k2,2 | while IFS=$'\t' read -r sz f; do
        printf '  %10s B  %s\n' "$(fmt "$sz")" "$f"
    done
fi

if [ "$DO_RECORD" -eq 1 ]; then
    HISTORY=${OUROBOROS_BUDGET_HISTORY:-$TOP/.ouroboros-budget.tsv}
    if [ -L "$HISTORY" ]; then
        echo "ouroboros-budget: the history file is a symbolic link; refusing to write." >&2
        exit 2
    fi
    TODAY=$(date +%F)
    NEW_LINE="$TODAY"$'\t'"$TOTAL"$'\t'"$RULES"$'\t'"$BUDGET"
    LAST=""
    [ -s "$HISTORY" ] && LAST=$(tail -n 1 "$HISTORY")
    IFS=$'\t' read -r PREV_DATE PREV_BYTES _ <<<"$LAST"
    if [ "$LAST" = "$NEW_LINE" ]; then
        echo "Record unchanged (same day, same values); nothing appended."
    else
        if [ -s "$HISTORY" ] && [ "$(tail -c 1 "$HISTORY" | wc -l)" -eq 0 ]; then
            printf '\n' 2>/dev/null >>"$HISTORY"
        fi
        printf '%s\n' "$NEW_LINE" 2>/dev/null >>"$HISTORY" || {
            echo "ouroboros-budget: cannot write the history file." >&2
            exit 2
        }
    fi
    if [[ ${PREV_DATE:-} =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ && ${PREV_BYTES:-} =~ ^[0-9]{1,12}$ ]]; then
        DELTA=$((TOTAL - 10#$PREV_BYTES))
        if [ "$DELTA" -gt 0 ]; then
            echo "Change since last record ($PREV_DATE): +$(fmt "$DELTA") B"
        elif [ "$DELTA" -lt 0 ]; then
            echo "Change since last record ($PREV_DATE): -$(fmt $((-DELTA))) B"
        else
            echo "Change since last record ($PREV_DATE): no change"
        fi
    else
        echo "First record; no earlier measurement to compare with."
    fi
fi
exit 0
