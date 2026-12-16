# demo-install.tape: records the two install commands from the README in an empty throwaway home.
# vhs runs this file as shell input and the commands in it contact github.com (a read-only clone of the marketplace),
# so read it first. Needs vhs v2, ffmpeg and a `claude` binary; no login is needed for these commands.
# Render from the root of the published oh-my-ouroboros repository:
#   vhs assets/tapes/demo-install.tape
# The GIF is written to assets/demo-install.gif. The hidden lines only point HOME at a fresh /tmp/demo-install-home, so nothing
# of your own Claude home is read or changed. Everything shown is real output, in the shell form of the same commands
# that the README gives as slash commands (/plugin marketplace add ..., /plugin install ...).
# Clean up afterwards: rm -rf /tmp/demo-install-home
Output assets/demo-install.gif

Set Shell bash
Set FontSize 18
Set Width 1000
Set Height 400
Set Padding 20
Set Theme "Catppuccin Frappe"
Set TypingSpeed 40ms
Set Framerate 15

Hide
Type 'export PS1="$ " DISABLE_AUTOUPDATER=1 HOME=/tmp/demo-install-home' Enter
Type 'rm -rf "$HOME" && mkdir -p "$HOME" && cd "$HOME"' Enter
Type "clear" Enter
Sleep 500ms
Show

Type "claude plugin marketplace add DaeSeokSong/oh-my-ouroboros"
Sleep 400ms
Enter
Wait+Screen@120s /Successfully added/
Sleep 1500ms

Type "claude plugin install ouroboros-budget@oh-my-ouroboros"
Sleep 400ms
Enter
Wait+Screen@120s /Successfully installed/
Sleep 1500ms

Type "claude plugin list"
Sleep 400ms
Enter
Sleep 3500ms
