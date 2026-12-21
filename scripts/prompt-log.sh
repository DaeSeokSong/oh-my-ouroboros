#!/usr/bin/env bash
# UserPromptSubmit hook — 사용자 프롬프트를 _evolve/prompts.jsonl에 append.
#
# 목적: 자가진화 감지의 "수집층". LLM 외부(hook)에서 실행되므로 토큰 0.
#       반복 패턴 감지는 이 로그를 pattern-detect.sh가 빈도 분석한다.
# 입력: stdin으로 UserPromptSubmit hook payload(JSON) 수신.
# 안전: 실패해도 사용자 입력 흐름을 막지 않도록 항상 exit 0.
# REF: knowledge/harness/code-history/scripts__prompt-log.sh.md
set -uo pipefail

# WHY: 자동화가 띄우는 -p 세션의 프롬프트가 수집되면 반복 패턴 감지를 오염시킨다(2026-07-16 실측: 추출 코디네이터 프롬프트가 빈도 3위 ×5).
# 자동화 호출부는 이 변수를 export 한다.
[ -n "${CLAUDE_PROMPT_LOG_SKIP:-}" ] && exit 0
# WHY: claudenews 플러그인의 번역·요약 자식 세션은 위 변수를 export 하지 않아 T40 후보 1·2위(×44 · ×24)를 차지했다(2026-09-11 실측).
# 이 표식은 플러그인이 자식 env 에 직접 넣는다(hooks/background_claude.py::build_background_env).
[ -n "${CODE_EARN_BACKGROUND_CHILD:-}" ] && exit 0

# WHY: 프롬프트 원문(앞 2000자)이 담기므로 같은 그룹 계정이 읽지 못하게 600 으로 만든다(2026-10-01 감사 D).
# 새 파일(로테이션 임시 파일 포함)은 umask 로, 이미 664 로 만들어진 기존 파일은 chmod 로 맞춘다.
umask 077
EVOLVE_DIR="$HOME/.claude/_evolve"
LOG="$EVOLVE_DIR/prompts.jsonl"
mkdir -p "$EVOLVE_DIR" 2>/dev/null || exit 0
[ -f "$LOG" ] && chmod 600 "$LOG" 2>/dev/null

INPUT=$(cat 2>/dev/null) || exit 0
command -v jq >/dev/null 2>&1 || exit 0

PROMPT=$(printf '%s' "$INPUT" | jq -r '.prompt // .user_prompt // .input // empty' 2>/dev/null)
[ -z "$PROMPT" ] && exit 0

# WHY: 백그라운드 태스크 알림·피어 세션 메시지·시스템 알림이 프롬프트 자리로 들어와 T40 빈도와 T12 교정 탐지를 오염시킨다
# (2026-08-15 감사, 2026-09-14 재감사 §3).
case "$PROMPT" in
  '<task-notification'*|'<agent-message'*|'<teammate-message'*|'Another Claude session sent a message'*|'{"type":"idle_notification"'*) exit 0 ;;
  '<cross-session-message'*|'<local-command-stdout'*|'[SYSTEM NOTIFICATION'*) exit 0 ;;
esac

# WHY: 200자 절단이 최근 400줄 중 89줄을 잘라 `# APPROVED` 인용 검사와 T12 교정 탐지가 문장 뒤쪽을 못 봤다(2026-09-14, 200 → 2000).
# 빈도 키는 pattern-detect 가 읽는 쪽에서 앞 200자로 잘라 쓴다.
# WHY: C 로케일에서 cut -c 는 바이트 절단이라 한글(3B)이 경계에서 깨져 로그 JSON 이 손상된다(2026-07-18 Codex).
# WHY: python3 로 못 자르면 바이트 절단(cut) 갈래로 떨어진다. 그 줄은 글자 수가 어긋날 수 있어 아래 lossy 를 반드시 true 로 둔다(spec G7, 2026-12-21 qa).
CUT=""
SNIPPET=$(printf '%s' "$PROMPT" | tr '\n\t' '  ' | python3 -c 'import sys; sys.stdout.write(sys.stdin.read()[:2000])' 2>/dev/null) \
  || { CUT=1; SNIPPET=$(printf '%s' "$PROMPT" | tr '\n\t' '  ' | cut -c1-2000); }
TS=$(date -u +%Y-%m-%dT%H:%M:%SZ 2>/dev/null || echo "")
CWD=$(pwd 2>/dev/null || echo "")

# WHY: session_id · lossy 는 bash-write-check.sh 의 `# MOBILE-BANG` 갈래가 «이 세션의 가장 최근 글» 과 «글이 원문 그대로 남았나» 를 가리는 데 쓴다(2026-12-21 intent/2026-12-21-mobile-bang-approval.md).
#   session_id 는 그 갈래가 파일 이름 부품으로 쓰므로 모양(영문 · 숫자 · _ · -, 1~64자)이 아니면 "" 로 둔다(키는 늘 둔다).
#   lossy 는 원문에 개행 · 탭이 있거나 2000자(코드포인트)를 넘을 때 true 다. 위 SNIPPET 은 개행 · 탭을 공백으로 바꾸고 앞 2000자만 남기므로 그 줄은 친 글과 같다는 증거가 못 된다.
#   키 순서는 ts · cwd · session_id · lossy · prompt 로 고정한다(spawn-tree.sh 의 prompts 줄 검사가 이 순서를 본다).
#   NEVER: 원문을 명령 인자로 넘기지 않는다(인자 하나 128KiB 한도를 넘는 붙여넣기는 jq 가 못 떠 줄이 통째로 빠진다). 표준 입력으로만 재고, 못 재면 true 로 둔다.
SID=$(printf '%s' "$INPUT" | jq -rn 'input | (.session_id | strings | select(length >= 1 and length <= 64 and (test("[^A-Za-z0-9_-]") | not))) // ""' 2>/dev/null)
LOSSY=$(printf '%s' "$PROMPT" | jq -Rs 'test("[\n\t]") or length > 2000' 2>/dev/null)
[ "$LOSSY" = false ] && [ -z "$CUT" ] || LOSSY=true
jq -cn --arg ts "$TS" --arg cwd "$CWD" --arg sid "$SID" --argjson lossy "$LOSSY" --arg p "$SNIPPET" \
  '{ts:$ts, cwd:$cwd, session_id:$sid, lossy:$lossy, prompt:$p}' >> "$LOG" 2>/dev/null || exit 0

LINES=$(wc -l < "$LOG" 2>/dev/null || echo 0)
if [ "$LINES" -gt 5000 ]; then
  # WHY: 공유 "$LOG.tmp" 는 동시 세션 로테이션이 서로 덮어쓴다(2026-07-18 Codex). append 중 로테이션 유실은 빈도 로그 특성상 무해하다.
  TMP="$LOG.tmp.$$.$(date +%N 2>/dev/null || echo 0)"
  if ! { tail -n 3000 "$LOG" > "$TMP" 2>/dev/null && mv "$TMP" "$LOG" 2>/dev/null; }; then rm -f "$TMP" 2>/dev/null; fi
fi
exit 0
