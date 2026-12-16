#!/bin/bash
# Builds a throwaway Claude home for recording the decision screen with made-up band numbers.
# The band reads $HOME/.claude/_cache/band/server.json and runs $HOME/.claude/scripts/band_server_collect.py, so a separate
# HOME is enough to keep this machine's GPU, memory, disk and session numbers off the screen (no mod code is changed).
# What it makes under /tmp/demo-home/.claude: your login file copied once, a settings.json that loads the two mods and
# switches the status line off, an onboarding/trust file for /tmp/demo-app, and scripts/ with the demo collector.
# Usage: DEMO_ROOT=<repo root holding mods/ and scripts/> bash demo-decision-setup.sh   (default: the published repo root)
# Afterwards, in the shell that records: export HOME=/tmp/demo-home CLAUDE_CONFIG_DIR=/tmp/demo-home/.claude
# Remove it when done: rm -rf /tmp/demo-home /tmp/demo-app
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
ROOT=${DEMO_ROOT:-$(cd "$HERE/../.." && pwd)}
CRED=${DEMO_CREDENTIALS:-$HOME/.claude/.credentials.json}
H=/tmp/demo-home
for need in "$ROOT/mods/harness-mod" "$ROOT/mods/decision-popup" "$ROOT/scripts/band_work_collect.py" "$CRED"; do
  [ -e "$need" ] || { echo "missing: $need" >&2; exit 2; }
done
rm -rf "$H"
# WHY: the decision popup reads run-name patterns from config/projects and, when the folder is missing, adds a note about it to its result (seen on screen in the 2026-12-16 trial recording).
mkdir -p "$H/.claude/scripts" "$H/.claude/config/projects" /tmp/demo-app
cp "$CRED" "$H/.claude/.credentials.json"
chmod 600 "$H/.claude/.credentials.json"
cp "$HERE/demo-band-server.py" "$H/.claude/scripts/band_server_collect.py"
ln -s "$ROOT/scripts/band_work_collect.py" "$H/.claude/scripts/band_work_collect.py"
cat >"$H/.claude/settings.json" <<EOF
{
  "env": { "CLAUDE_CODE_PLUGIN_DIRS": "$ROOT/mods/harness-mod:$ROOT/mods/decision-popup", "DISABLE_AUTOUPDATER": "1" },
  "statusLine": { "type": "command", "command": "printf ' '" }
}
EOF
cat >"$H/.claude/.claude.json" <<'EOF'
{
  "hasCompletedOnboarding": true,
  "theme": "dark",
  "projects": { "/tmp/demo-app": { "hasTrustDialogAccepted": true } }
}
EOF
echo "demo home ready: $H"
