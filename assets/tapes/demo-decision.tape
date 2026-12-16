# demo-decision.tape: records the decision-popup screen in a real Claude Code session with made-up band numbers.
# Needs vhs v2, ffmpeg, a logged-in `claude` (your login file is copied once into a throwaway home) and the two mods.
# vhs runs this file as shell input and starts a real session (one short haiku turn plus one reply), so read it first.
# It uses a little of your usage limit. Nothing is written to your real Claude home: demo-decision-setup.sh builds
# /tmp/demo-home (login copy, settings that load the mods, a trust entry for /tmp/demo-app, a demo band collector) and the shell
# then runs with HOME and CLAUDE_CONFIG_DIR pointing there, so the band shows made-up GPU, memory, disk and session numbers.
# Render from the root of the published oh-my-ouroboros repository, then turn the video into a GIF:
#   vhs assets/tapes/demo-decision.tape
#   bash assets/tapes/convert.sh assets/raw/decision.mp4 assets/demo-decision.gif --start <seconds> --end <seconds> --fps 12 --width 1250
# Pick --start by looking at the video: it is the moment the popup first appears (about 20 to 30 seconds in).
# If the mods and scripts are not at the repo root, set DEMO_ROOT before running vhs.
# Clean up afterwards: rm -rf /tmp/demo-home /tmp/demo-app. Check every frame before publishing.
Output assets/raw/decision.mp4

Set Shell bash
Set FontSize 12
Set Width 1250
Set Height 560
Set Padding 10
Set Theme "Catppuccin Frappe"
Set Framerate 15
Set TypingSpeed 35ms

Hide
Type 'export PS1="$ " R=$PWD' Enter
Type 'bash "$R/assets/tapes/demo-decision-setup.sh"' Enter
Type 'export HOME=/tmp/demo-home CLAUDE_CONFIG_DIR=/tmp/demo-home/.claude && cd /tmp/demo-app' Enter
Type "clear" Enter
Sleep 500ms
Show

Type "claude --model haiku"
Enter
Sleep 7s
Type "Ask me with a decision popup: which storage should the demo app use, SQLite, PostgreSQL or DuckDB? Give each option pros, cons and an example."
Sleep 500ms
Enter
# wait until the popup is drawn (the model sometimes needs a second try, so a fixed sleep would be too long or too short)
Wait+Screen@90s /Tab 으로/

# the popup is open: look at it, open the example tab and come back
Sleep 2s
Type "e"
Sleep 2500ms
Type "s"
Sleep 1200ms

# move the keyboard cursor onto the options: the matching row of the pros and cons table is highlighted
Hide
Tab
Sleep 300ms
Tab
Sleep 300ms
Tab
Sleep 300ms
Show
Tab
Sleep 1500ms
Tab
Sleep 1500ms
Tab
Sleep 1500ms

# pick option 2, confirm with y, and the answer comes back into the session
Type "2"
Sleep 1800ms
Type "y"
Sleep 2500ms
