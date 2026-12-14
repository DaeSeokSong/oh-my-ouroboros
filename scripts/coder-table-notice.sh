#!/usr/bin/env bash
# coder-table-notice.sh — PreToolUse 훅(대상 도구 SubagentHandback): coder 가 보고를 돌려줄 때 message 에 «돌려주기 전 확인 세 가지» 표 제목이
#   없으면 그 반환 호출을 한 번 거부하고 고정 문구로 안내한다.
# 설계: intent/2026-12-14-coder-return-table-stop-notice.md 개정 1 (피드백 계열 fam-2 3단계). 표 의무의 정본은 agents/coder.md.
# WHY: 종료 훅(SubagentStop)의 미루기로는 백그라운드 coder 가 이어 돌지 않았다(2026-12-14 실측 한 건,
#   knowledge/harness/subagentstop-block-does-not-resume-handback-agent.md). 반환 도구 앞에서 거부하면 coder 가 보고를 고쳐 다시 낸다.
# 계약:
#   입력: PreToolUse 훅 입력(JSON). tool_name · tool_input.message · agent_id · agent_type · session_id 를 읽는다. 서브에이전트 기록은 읽지 않는다.
#   대상: tool_name 이 SubagentHandback 이고 agent_type 이 정확히 coder 이거나 role-alias.sh 의 normalize_role 결과가 coder(T41 과 같은 범위).
#     agent_type 이 없으면(메인 대화의 호출) 대상이 아니다. role-alias.sh 를 못 읽으면 정확히 coder 만.
#   message 가 문자열이 아니거나 비었거나, agent_id 가 비면 거부도 기록도 하지 않는다(되풀이를 막을 수 없다).
#   OK = 표 제목 글자가 있거나 마지막 `RESULT:` 줄이 BLOCKED · NEEDS_CONTEXT.
#   LAST = 기록에서 셋째 칸이 이번 agent_id 와 정확히 같은 마지막 줄의 넷째 칸(없으면 빈 값). 기록이 있는데 못 읽으면 아무것도 하지 않는다.
#     LAST 가 notified(이번 호출은 거부 뒤 재시도) → 거부하지 않고 OK 면 resolved, 아니면 still-missing 을 적는다.
#     그 밖(새 보고) → OK 면 아무것도 적지 않는다. 아니면 notified 를 적고, 쓰기가 성공하면 stdout 에
#       hookSpecificOutput.permissionDecision "deny" 와 고정 사유를 낸다(보고마다 거부는 한 번).
#   기록: ~/.claude/_usage/coder-table-notice.tsv, 머리 줄 없음, 모드 600. 칸 = 시각 · 세션 id 앞 8자 · 서브에이전트 id · 사건.
#     사건 = notified(거부하고 안내함) | still-missing(재시도에도 표가 없음) | resolved(재시도에 표가 있거나 면제로 끝나 안내가 닫힘).
#     보고 글 · 명령 · 경로는 적지 않는다.
#   집계: scripts/harness-usage-check.sh 의 CODER_TABLE_MISSING 경보(최근 14일 still-missing 3건 이상).
#   모든 실패(입력 · jq · 기록 파일 · 쓰기)는 출력 없이 exit 0 이다(도구 호출은 그대로 진행된다).
#   settings.json 에는 hook-deny-wrap.sh --log-only 로 감싸 건다(거부가 _audit/hook-deny.tsv 와 연속 차단 계수에 섞이지 않게).
# NEVER: 거부 사유에 message 나 입력 값을 끼워 넣지 않는다(고정 문구만).
set -uo pipefail

TITLE='돌려주기 전 확인 세 가지'

INPUT=$(cat 2>/dev/null) || exit 0
command -v jq >/dev/null 2>&1 || exit 0

TOOL=$(printf '%s' "$INPUT" | jq -r '.tool_name // empty' 2>/dev/null) || exit 0
[ "$TOOL" = "SubagentHandback" ] || exit 0

ROLE=$(printf '%s' "$INPUT" | jq -r '.agent_type // empty' 2>/dev/null \
    | tr '\t\n\r' '   ' | sed 's/[[:space:]]*$//' | cut -c1-40)
[ -n "$ROLE" ] || exit 0
# WHY: T41 은 normalize_role 로 역할을 묶어 센다(coder-1-2 → coder). 피드백 계열 fam-2 가 세는 범위와 맞춘다.
# shellcheck source=/dev/null
. "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/role-alias.sh" 2>/dev/null
NROLE=""
declare -F normalize_role >/dev/null 2>&1 && NROLE=$(normalize_role "$ROLE" 2>/dev/null)
[ "$ROLE" = "coder" ] || [ "$NROLE" = "coder" ] || exit 0

MSG=$(printf '%s' "$INPUT" | jq -r '.tool_input | objects | .message | strings' 2>/dev/null) || exit 0
[ -n "$MSG" ] || exit 0

AID=$(printf '%s' "$INPUT" | jq -r '.agent_id // empty' 2>/dev/null | tr -d '[:cntrl:]' | cut -c1-64)
[ -n "$AID" ] || exit 0

# WHY: here-string 으로 넘긴다. pipefail 아래 `printf | grep -q` 는 grep 이 먼저 끝나 printf 가 SIGPIPE(141)를 받으면 «없음» 으로 읽힌다.
OK=0
RESULT_LINE=$(LC_ALL=C.utf8 grep -E '^[[:space:]]*RESULT[[:space:]]*[:=]' <<<"$MSG" | tail -1)
if LC_ALL=C grep -qF -- "$TITLE" <<<"$MSG" \
    || LC_ALL=C.utf8 grep -qE '^[[:space:]]*RESULT[[:space:]]*[:=][[:space:]]*(BLOCKED|NEEDS_CONTEXT)\b' <<<"$RESULT_LINE"; then
    OK=1
fi

S8=$(printf '%s' "$INPUT" | jq -r '.session_id // empty' 2>/dev/null | tr -d '[:cntrl:]' | cut -c1-8)

DIR="$HOME/.claude/_usage"
LOG="$DIR/coder-table-notice.tsv"
( umask 077; [ -d "$DIR" ] || mkdir -p -- "$DIR" ) 2>/dev/null
[ -d "$DIR" ] && [ ! -L "$DIR" ] || exit 0
# NEVER: 기록 자리가 링크 · 폴더 · FIFO 등 일반 파일이 아니면 열지 않는다(링크를 따라 다른 파일에 덧붙이거나 FIFO 에서 막히지 않게).
[ -L "$LOG" ] && exit 0
[ -e "$LOG" ] && [ ! -f "$LOG" ] && exit 0

# WHY: 그 id 의 마지막 사건으로 «거부 뒤 재시도» 와 «새 보고» 를 가른다. 검수 반송으로 같은 id 를 다시 깨운 차례도 새 보고라
#   보고마다 거부가 한 번이다(2026-12-14 사용자 결정 «보고마다 한 번», plan 4절 2번).
# NEVER: id 를 정규식이나 awk -v(백슬래시 해석)로 넘기지 않는다. ENVIRON 으로 받아 문자열로 정확히 비교한다("" 를 붙여 숫자 비교를 막음).
# NEVER: 읽기 실패(awk 없음 · 권한 없음)를 «안내한 적 없음» 으로 읽지 않는다. awk 가 정상 종료하고 «ok:» 를 냈을 때만 LAST 를 믿는다.
LAST=""
if [ -e "$LOG" ]; then
    LAST_OUT=$(CTN_AID="$AID" awk -F'\t' '($3 "") == (ENVIRON["CTN_AID"] "") { l = $4 } END { printf "ok:%s", l }' "$LOG" 2>/dev/null) || exit 0
    case "$LAST_OUT" in ok:*) LAST=${LAST_OUT#ok:} ;; *) exit 0 ;; esac
fi
if [ "$LAST" = "notified" ]; then
    if [ "$OK" = 1 ]; then EVENT=resolved; else EVENT=still-missing; fi
else
    [ "$OK" = 1 ] && exit 0
    EVENT=notified
fi

# WHY: 앞선 쓰기가 끊겨 끝 바이트가 줄바꿈(0x0a)이 아니면 줄바꿈을 먼저 붙여 새 줄의 첫 칸을 지킨다(2026-12-14 검수 보강). 확인이 실패하면(빈 값) 그냥 덧붙인다.
NL=""
LASTB=$(tail -c 1 "$LOG" 2>/dev/null | od -An -tx1 2>/dev/null | tr -d ' \n')
[ -n "$LASTB" ] && [ "$LASTB" != "0a" ] && NL=$'\n'
( umask 077; printf '%s%s\t%s\t%s\t%s\n' "$NL" "$(date +%Y-%m-%dT%H:%M:%S%z)" "$S8" "$AID" "$EVENT" >> "$LOG" ) 2>/dev/null || exit 0

[ "$EVENT" = "notified" ] || exit 0
jq -nc '{hookSpecificOutput: {hookEventName: "PreToolUse", permissionDecision: "deny",
        permissionDecisionReason: "보고에 «돌려주기 전 확인 세 가지» 표(agents/coder.md)가 없어 이번 반환을 한 번 거부했습니다. 보고에 «돌려주기 전 확인 세 가지» 라는 제목을 글자 그대로 적고 그 아래에 표(항목 · 시험 이름 · 결과)를 붙여 보고를 다시 내십시오. 제목 없이 표만 붙이면 표가 없는 것으로 판정됩니다. 못 한 항목은 까닭을 표에 적습니다. 문서 · 설정만 고쳤거나 읽기만 한 일이면 «해당 없음» 과 까닭을 표에 적습니다. 이 보고에 대한 거부는 이번 한 번이고 다시 내는 보고는 거부되지 않습니다."}}' 2>/dev/null
exit 0
