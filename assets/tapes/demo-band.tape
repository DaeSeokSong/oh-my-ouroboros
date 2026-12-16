# demo-band.tape: records a mock of the status band, drawn from made-up data by assets/tapes/demo-band-mock.py.
# This screen is not the real band: it is a separate screen drawn from demo data in the same layout, because the real band shows the live
# numbers and session names of the machine it runs on. Every name and number on it is invented.
# vhs runs this file as shell input and the script in the current directory, so read both first and render only from a checkout you trust.
# Render from the root of the published oh-my-ouroboros repository (needs vhs v2 and ffmpeg), then turn the video into a GIF:
#   vhs assets/tapes/demo-band.tape
#   bash assets/tapes/convert.sh assets/raw/band-mock.mp4 assets/demo-band.gif --start <seconds> --end <seconds> --fps 12 --width 1250
# Pick --start just after the typed command ends (about 2 seconds in) and --end after the last scene (the script plays about 13 seconds).
# The script prints to the terminal only. It reads no usage, session or cache file and writes no file.
Output assets/raw/band-mock.mp4

Set Shell bash
Set FontSize 12
Set Width 1250
Set Height 360
Set Padding 10
Set Theme "Catppuccin Frappe"
Set Framerate 15
Set TypingSpeed 35ms

Hide
Type 'export PS1="$ "' Enter
Type "clear" Enter
Sleep 500ms
Show

Type "python3 assets/tapes/demo-band-mock.py"
Sleep 400ms
Enter
Sleep 15s
