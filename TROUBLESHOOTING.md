# Troubleshooting

Common issues and their solutions.

---

## MCP Server Not Connected

**Symptom**: `mcp__mem0__add_memory` or `mcp__tavily__search` tool not found. Agents fail on memory or search steps.

**Diagnosis**:
```bash
claude --mcp-debug
# or list the registered servers
claude mcp list
```

**Fix**:
1. Verify the secrets file has both key names (this prints the names only, not the values):
   ```bash
   grep -oE '^(export )?(MEM0|TAVILY)_API_KEY=' ~/.claude/mcp-secrets.env
   ```
2. If a name is missing, add it to `~/.claude/mcp-secrets.env` (`chmod 600`). The launchers `scripts/launch-mem0.sh` and `scripts/launch-tavily.sh` read the keys from this file; do not put them in your shell profile or `settings.json`. See `INSTALL.md` for registration.
3. Restart Claude Code session after updating the file
4. Check MCP server process is running (for self-hosted Mem0):
   ```bash
   ps aux | grep mem0
   ```

**Fallback**: If MCP is unavailable, rules fall back to file-based memory (`short-term/decisions.md`). See `rules-lazy/mcp-fallback.md`. For OAuth-based MCP servers, availability is checked via ToolSearch immediately before each call — on disconnect the user is given a 3-way choice (reconnect / skip with fallback / abort). See `rules-lazy/mcp-health-check.md`.

---

## Hook Blocking Commands

**Symptom**: Bash command silently fails or returns "blocked by hook". Claude says "실행하려고 했지만 차단되었습니다".

**Diagnosis**: The block message names what stopped the command. `scripts/bash-write-check.sh` stops shell writes (redirection, `rm`, inline interpreter code) and `scripts/git-guardrails.sh` stops destructive git commands and push/pull. Neither one scans for secrets.

**Fix**:
- For legitimate execution: Claude states the command and its purpose and asks for approval. After you approve, it re-issues the command with a first line `# APPROVED "quoted user utterance, 8+ chars"` (the quoted text must match something the user actually said in the prompt log)
- Push, pull and interpreter code that changes at run time stay blocked even with approval: run those yourself

**Commit blocked by the secret scan** (`scripts/ci-gate-commit.sh`, run as a git commit hook): the report gives the file with line numbers (or a match count) and never the matched text. Open the line yourself. If it is a real secret, remove it and rotate the key. If it is a false positive, there is no allow-list marker: adding a note next to the value does not clear the report. Confirm the false positive yourself, then rewrite the original line (for example, read the value from an environment variable instead of writing a literal).

---

## read-once Blocking a File Read

**Symptom**: Read tool call blocked with reason `이미 읽은 파일 — 변경 없음. 메모리에서 참조하세요.`

**Diagnosis**: `scripts/read-once.sh` (PreToolUse Read) blocks a full re-read of the same file path + same mtime within a 1200-second (20-minute) session-scoped TTL cache.

**Fix**:
1. If the content is already in context — reuse it, do not re-read (this is the intended behavior)
2. If only part of the file is needed, or re-verification is required (`mem0-auto.md` §1.5 "current code first") — pass `offset`/`limit` to Read (partial reads are not cached), or use Grep
3. If the file actually changed, its mtime changes and the block clears automatically. A block that persists after an edit means the edit was not actually saved.

See `~/.claude/rules/code-execution.md` § Read 차단(read-once 훅) 복구 절차.

---

## external-model-gate Rejecting a Codex/Grok Call

**Symptom**: A `grok-ask.sh` or `codex exec` Bash call is blocked by `scripts/external-model-gate.py`.

**Diagnosis**: The gate requires the model string and effort word to appear **literally** in the current user message, or in an answer the user gave after it through AskUserQuestion or the decision popup. Memory, a prior session's answer, a spawn prompt and a code comment do not count. It reads the main transcript, not subagent spawn prompts.

**Fix**: Present the model/effort options as question choices whose labels contain the model ID and effort word (`rules-lazy/codex-model-gate.md` §2.1), wait for the user to pick them, then re-issue the call.

---


## korean-style-gate Rejecting a Confluence Publish

**Symptom**: Confluence page create/update blocked by `scripts/korean-style-gate.sh`.

**Diagnosis**: The page body has a blocking style violation: an em-dash inside a prose sentence or a heading, a typo from the checker's dictionary, or a doubled particle. Comma and particle-pronunciation findings are warnings and do not block.

**Fix**: Run `python3 ~/.claude/scripts/korean_style_check.py <파일>` locally, fix every blocking line (target: 0 blocking findings; warnings are acceptable), then re-attempt the publish. See `rules-lazy/answer-detail.md` § 한국어 문체.

---

## Background Session Not Restoring

**Symptom**: Claude Code background (Agent View) sessions are not restored after a system restart.

**Diagnosis**:
```bash
# Check the systemd unit
systemctl --user status claude-bg-restore.service --no-pager

# Check restore log
cat ~/.claude/bg-restore.log
journalctl --user -u claude-bg-restore.service -n 30 --no-pager
```

**Fix**:
```bash
# Install and enable the unit
mkdir -p ~/.config/systemd/user
cp ~/.claude/config/systemd/user/claude-bg-restore.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now claude-bg-restore.service

# Manual restore
bash ~/.claude/scripts/restore-bg-sessions.sh

# Check session status
bash ~/.claude/scripts/bg-status.sh
```

**If user services do not start at boot** (lingering is off):
```bash
sudo loginctl enable-linger "$USER"
```

---

## Git Worktree Conflicts

**Symptom**: `fatal: 'path' is already checked out` when creating worktree. Multiple branches pointing to same path.

**Diagnosis**:
```bash
git worktree list
```

**Fix**:
```bash
# Remove stale worktree entry (if directory no longer exists)
git worktree prune

# Force remove specific worktree
git worktree remove --force /path/to/worktree

# If branch is locked
git worktree unlock /path/to/worktree
git worktree remove /path/to/worktree
```

**Prevention**: Always use `git worktree remove` when done with a branch. Do not delete worktree directories manually.

---

## Mem0 Memory Not Saving

**Symptom**: Decisions made in session not appearing in next session. T01 trigger fires but memory not retrievable.

**Diagnosis**:
```bash
# Test Mem0 connectivity
claude --print "search for recent decisions in project X"
```

**Possible causes**:

1. **Project name mismatch**: Mem0 uses text prefix `[project-name]` for isolation. If project name differs between sessions, memories won't surface.
   - Fix: Check that cwd-based project name is consistent

2. **Infer stripping content**: Mem0's `infer=True` may rewrite memory text, dropping specific numbers.
   - Fix: For numeric configs, include exact values in `text` field explicitly

3. **Search limit too low**: Default `limit=5` may not surface older memories.
   - Fix: Temporarily use `limit=10` for retrieval

4. **API rate limit**: Mem0 free tier has request limits.
   - Fix: Check Mem0 dashboard for rate limit status

---

## API Key Not Set / Wrong Model

**Symptom**: Claude uses wrong model or "model not found" error. Haiku/Sonnet/Opus routing not working.

**Diagnosis**:
```bash
grep '"model"' ~/.claude/settings.local.json 2>/dev/null; echo "ANTHROPIC_MODEL=$ANTHROPIC_MODEL"
# 새 세션에서 /status 로 실제 적용 모델 확인
```

**Fix**:
1. Model pin is machine-local (2026-07-15 — tracked `settings.json` has no `model` key). Set it in gitignored `~/.claude/settings.local.json`:
   ```json
   {
     "model": "opus"
   }
   ```
   If a new session's `/status` does not reflect it, export `ANTHROPIC_MODEL` in your shell instead.
2. Subagent models use aliases (`opus`/`sonnet`/`haiku`) in agent frontmatter, not settings
3. If using Claude API directly: ensure `ANTHROPIC_API_KEY` is set

---

## Context Too Large / Premature Compact

**Symptom**: Claude compacts session before work is complete. Handover context lost.

**Prevention**: There is no automatic backup. When main sees 75% context, it backs up to Mem0 (T02) and writes `handover.md` before compacting (`rules-lazy/context-management.md`). An automatic compact only runs the PreCompact hooks, which warn when an existing `handover.md` is older than 60 minutes.

**If compact happened without T02**:
```bash
# Check if handover.md was written
cat ~/.claude/projects/$(pwd | tr '/' '-')/memory/short-term/handover.md
```

**Recovery**:
1. Search Mem0 for recent session state:
   ```
   search_memories(query="[project-name] session state handover", category="context")
   ```
2. If handover.md exists, read it to restore context
3. If neither: review git log for last commit to reconstruct state

---

## Scout / Coder Ignoring Rule Files

**Symptom**: Agent doesn't follow a rule from `rules-lazy/`. Behavior inconsistent with documented rule.

**Diagnosis**: Lazy rules require explicit loading. If the trigger condition was not met, the rule was not loaded.

**Fix**:
1. Check the rule file's `트리거` header — was the trigger condition present in this turn?
2. If needed, explicitly mention the rule: "apply `coding-conventions.md`"
3. For persistent rule gaps: promote the rule from lazy to eager (`rules/`)

---

## tmux Panels Not Closing After Discussion

**Symptom**: Teammate panels persist after discuss session ends. Extra tmux windows remain.

**Fix**:
```bash
# Purge all teammate panels, keep main
bash ~/.claude/scripts/tmux-panels.sh purge
```

**Prevention**: The purge condition requires all teammate opinions delivered to main AND `shutdown_request` sent to all teammates. If discussion ends abruptly (compact, error), panels may linger.

---

## ntfy Notification Not Firing

**Symptom**: No push notification when Claude session ends.

**Diagnosis**:
```bash
# Test notification manually
bash ~/.claude/scripts/claude-notify.sh "test"

# Check ntfy server
curl https://ntfy.sh/YOUR_TOPIC
```

**Fix**:
1. Verify `USER_NTFY_TOPIC` is set in `~/.claude/config/env-config` (or `~/.claude/env-config`). The script assigns it to `NTFY_TOPIC`, so setting `NTFY_TOPIC` yourself has no effect
2. Verify ntfy app is installed and subscribed to correct topic
3. Check stop hook is registered in `settings.json`. The tracked file already has it (its command also passes the project name), in this shape:
   ```json
   {
     "hooks": {
       "Stop": [
         {"matcher": "", "hooks": [{"type": "command", "command": "bash $HOME/.claude/scripts/claude-notify.sh"}]}
       ]
     }
   }
   ```
