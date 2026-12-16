# demo-budget.tape: records the always-on context budget check on a throwaway git repository.
# vhs runs this file as shell input and the script under plugins/ in the current directory, so read
# it first and render only from a checkout you trust.
# Render from the root of the published oh-my-ouroboros repository (needs vhs v2 and ffmpeg):
#   vhs assets/tapes/demo-budget.tape
# The GIF is written to assets/demo-budget.gif. The hidden lines only set up the shell and a
# scratch repository built by assets/tapes/demo-budget-setup.sh; everything shown is real output.
Output assets/demo-budget.gif

Set Shell bash
Set FontSize 22
Set Width 900
Set Height 520
Set Padding 24
Set Theme "Catppuccin Frappe"
Set TypingSpeed 45ms
Set Framerate 15

Hide
Type 'export PS1="$ " OUROBOROS_ALWAYS_ON_BUDGET=2500 R=$PWD' Enter
Type 'ouroboros-budget() { bash "$R/plugins/ouroboros-budget/scripts/ouroboros-budget.sh" "$@"; }' Enter
Type 'D=$(mktemp -d) && bash "$R/assets/tapes/demo-budget-setup.sh" "$D" && cd "$D"' Enter
Type "clear" Enter
Sleep 500ms
Show

Type "ouroboros-budget --files"
Sleep 400ms
Enter
Sleep 3500ms

Type "git rm -q rules/legacy-notes.md"
Sleep 400ms
Enter
Sleep 1s

Type "ouroboros-budget"
Sleep 400ms
Enter
Sleep 3500ms
