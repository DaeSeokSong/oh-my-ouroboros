# demo-decision.tape: records the decision-popup screen in a real Claude Code session.
# Needs vhs v2, ffmpeg, a logged-in `claude`, and the harness-mod and decision-popup plugins installed.
# vhs runs this file as shell input and starts a real session (one short haiku turn plus one reply), so read it first.
# The session uses a little of your usage limit and leaves a folder-trust entry and a session record for /tmp/demo-app in your
# Claude home. The first time, Claude Code asks whether to trust /tmp/demo-app: answer that by hand once before recording.
# Render from the root of the published oh-my-ouroboros repository, then turn the video into a GIF:
#   vhs assets/tapes/demo-decision.tape
#   bash assets/tapes/convert.sh assets/raw/decision.mp4 assets/demo-decision.gif --start <seconds> --end <seconds> --fps 12 --width 1250
# Pick --start by looking at the video: it is the moment the popup first appears (about 20 to 30 seconds in).
# The session runs in an empty /tmp/demo-app, the status line is switched off by demo-statusline-off.json, and the band
# helpers read empty folders, so no account, session name or project name is on screen. Check every frame before publishing.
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
Type 'export BAND_SESSIONS_DIR=/tmp/demo-iso/sessions BAND_JOBS_DIR=/tmp/demo-iso/jobs BAND_TASKS_DIR=/tmp/demo-iso/tasks BAND_CACHE_DIR=/tmp/demo-iso/cache' Enter
Type 'mkdir -p /tmp/demo-iso/sessions /tmp/demo-iso/jobs /tmp/demo-iso/tasks /tmp/demo-iso/cache /tmp/demo-app' Enter
Type 'cp "$R/assets/tapes/demo-statusline-off.json" /tmp/demo-iso/settings.json && cd /tmp/demo-app' Enter
Type 'claude() { command claude --settings /tmp/demo-iso/settings.json "$@"; }' Enter
Type "clear" Enter
Sleep 500ms
Show

Type "claude --model haiku"
Enter
Sleep 7s
Type "Ask me with a decision popup: which storage should the demo app use, SQLite, PostgreSQL or DuckDB? Give each option pros, cons and an example."
Sleep 500ms
Enter
Sleep 32s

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
