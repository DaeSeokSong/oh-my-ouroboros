#!/usr/bin/env bash
# Builds a throwaway git repository for the demo recording (demo-budget.tape).
# Usage: bash demo-budget-setup.sh <empty directory>
# The repository holds a CLAUDE.md and two rules files (about 3,150 bytes in total), which is over the
# 2,500 byte budget the tape sets, so the recording shows the warning, the removal of one old rules file
# (about 1,480 bytes) and the passing check.
# Nothing here comes from a real project: every line is a generic sentence.
set -euo pipefail

D=${1:?usage: demo-budget-setup.sh <empty directory>}
mkdir -p "$D"
if [ -n "$(ls -A -- "$D")" ]; then
  echo "error: $D is not empty; pass a new empty directory" >&2
  exit 2
fi
mkdir -p "$D/rules"
cd "$D"
git init -q -b main
git config user.email demo@example.invalid
git config user.name demo

SENT=(
  "Keep functions short and name them after what they return."
  "Write a test before fixing a bug."
  "Prefer plain data over clever abstractions."
  "Explain why in a comment, not what."
  "Handle errors where they can be acted on."
  "Do not commit generated files."
  "Ask before deleting anything you did not create."
  "Log decisions that will be hard to reverse."
)

# WHY: gen prints numbered rule lines so the three files total about 3,150 B, over the 2,500 B budget set in assets/tapes/demo-budget.tape
gen() {
  local i
  printf '# %s\n' "$1"
  for ((i = 0; i < $2; i++)); do
    printf -- '- %s (%d)\n' "${SENT[i % ${#SENT[@]}]}" "$((i + 1))"
  done
}

gen "Project rules" 12 > CLAUDE.md
gen "Style" 22 > rules/style.md
gen "Legacy notes" 30 > rules/legacy-notes.md
git add -A
git commit -q -m "initial rules"
