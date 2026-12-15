#!/usr/bin/env bash
# t41-subagent-stop.sh — SubagentStop 훅: 서브에이전트의 진짜 마지막 답에서 실패 신호를 잡아 T41 기록
#   비동기 소집의 결과 판정은 이 훅이 맡는다(agent-spawn-log.sh 는 비동기 응답을 건너뛴다).
# 읽기: 기록 파일이 있으면 읽기 전에 2초를 기다린 뒤 꼬리 400줄을 한 번 읽는다. 마지막 보고 줄이 훅이 돈 뒤에 파일에 쓰일 때가 있어서다
#   (knowledge/harness/code-todo.md CT-039). 입력이 비었거나 jq · 기록 파일이 없으면 기다리지 않고 끝난다.
# 판정 대상 글: 반환 도구(SubagentHandback)의 마지막 input.message 가 있으면 그것(H)과 H 뒤 text 가운데 행두 `RESULT:` 줄이 있는 가장 뒤의 것 중 뒤쪽,
#   H 가 없으면 종전대로 마지막 text 블록.
# 판정: 고른 글의 마지막 `RESULT:` 줄을 먼저 보고, 없으면 agent-spawn-log.sh 와 같은 강형 정규식(행 앞 고정)만 신호로 본다.
# NEVER: 정규식을 이 파일에서만 고치지 않는다. agent-spawn-log.sh 에 같은 정규식이 있다.
# 기록: scripts/t41-basis-check.sh 로 «기준 문서와 다름» 표기를 대조한 뒤 t41-append.sh --from 으로 넘긴다. 파싱·기록 실패를 포함해 항상 exit 0.
# 쓰는 쪽 정본: agents/*.md 보고 형식(행두 `RESULT: <값>` 한 줄, target=<역할> 선택. 동기 소집은 마지막 text 블록, 비동기 소집은 반환 도구의 message 안).
# REF: knowledge/harness/code-history/scripts__t41-subagent-stop.sh.md
set -uo pipefail

INPUT=$(cat 2>/dev/null) || exit 0
command -v jq >/dev/null 2>&1 || exit 0

TP=$(printf '%s' "$INPUT" | jq -r '.agent_transcript_path // empty' 2>/dev/null)
[ -n "$TP" ] && [ -f "$TP" ] || TP=$(printf '%s' "$INPUT" | jq -r '.transcript_path // empty' 2>/dev/null)
[ -n "$TP" ] && [ -f "$TP" ] || exit 0

ROLE=$(printf '%s' "$INPUT" \
    | jq -r '.subagent_type // .agent_type // .agent_name // .tool_input.subagent_type // .name // "general-purpose"' 2>/dev/null \
    | tr '\t\n\r' '   ' | sed 's/[[:space:]]*$//' | cut -c1-40)
[ -n "$ROLE" ] || ROLE="general-purpose"

# WHY: 2026-12-15 CT-039 관찰에서 반환 줄이 훅이 읽은 뒤에 쓰였다(지연 모두 0.5초 안, 표본 넷). 2초는 사용자가 준 범위 1~3초의 가운데 값이다.
#   sleep 이 실패해도 그대로 읽는다(set -e 아님).
READ_WAIT_S=2
sleep "$READ_WAIT_S" 2>/dev/null

# WHY: 손상된 줄 하나가 전체를 중단시키지 않게 fromjson? 로 관용 파싱한다(scripts/pattern-detect.sh 와 같은 방식).
# 마지막 메시지는 파일 끝이므로 꼬리 400줄만 본다.
# WHY: 비동기 소집의 최종 보고는 text 블록이 아니라 name 이 SubagentHandback 인 tool_use 의 input.message 에 담긴다
#   (2026-12-02 실제 서브에이전트 기록 집계: text 만 읽으면 놓치는 신호 기록 259건, text 로 잡히는 것은 65건).
# WHY: 반환 도구 뒤에 짧은 마무리 text 가 붙는 기록이 18%(3589건 중 659건, 그중 292건은 뒤 text 에 RESULT 줄이 있는 더 새로운 보고)라
#   H 뒤 text 는 RESULT 줄이 있을 때만 H 를 이긴다. H 보다 앞의 글은 보지 않는다(최종 보고에 RESULT 줄이 없을 때 중간 글이 골라지는 길을 닫음).
#   H 가 없으면 종전과 같은 값(모든 text 의 마지막)이라 반환 도구 없는 꼴의 판정은 바뀌지 않는다.
# WHY: RESULT 줄 유무는 글의 끝 300000자 중 끝 2000줄만 본다(줄 나누기 비용 상한). 고른 글은 자르지 않고 내보낸다.
TEXT=$(tail -n 400 "$TP" 2>/dev/null \
    | jq -R 'fromjson? // empty' 2>/dev/null \
    | jq -rs '[.[] | objects | select(.type == "assistant") | (.message | objects | .content | arrays | .[] | objects)
          | if .type == "text" then (.text | strings | {k: "t", s: .})
            elif (.type == "tool_use" and .name == "SubagentHandback") then (.input | objects | .message | strings | {k: "h", s: .})
            else empty end] as $b
        | ([$b | to_entries[] | select(.value.k == "h" and (.value.s | test("\\S")))] | last) as $h
        | if $h == null then ([$b[] | select(.k == "t") | .s] | last // empty)
          else (([$b[$h.key + 1:][] | select(.k == "t" and (.s | test("\\S"))
                  and (.s | .[-300000:] | split("\n") | .[-2000:] | any(.[]; test("^\\s*RESULT\\s*[:=]")))) | .s] | last) // $h.value.s)
          end' 2>/dev/null)
[ -n "$TEXT" ] || exit 0

T41_RX='^[[:space:]]*(RESULT|STATUS|status|판정)[[:space:]]*[:=][[:space:]]*(FAIL|BLOCKED|NEEDS_CONTEXT|REJECT)\b|^[[:space:]]*(FAIL|BLOCKED|NEEDS_CONTEXT)\b'
# WHY: 행두 단독형 뒤에 조사가 바로 붙은 서술 줄(«FAIL 이 있으면 …»)은 신호에서 뺀다(2026-12-08 오탐 7건). agent-spawn-log.sh 와 같은 글자.
T41_NARR_RX='^[[:space:]]*(FAIL|BLOCKED|NEEDS_CONTEXT)[[:space:]]*(이|가|은|는|을|를|로|으로|와|과|도|만|의|에|에서|이면|면|이라면|라면|이나|나|이고|이거나|이며|이라|라|인|일|이든|든|시|때)([[:space:][:punct:]]|$)'
# WHY: 마지막 RESULT 줄이 DONE·PASS 면 본문에 행두 «FAIL»류가 있어도 신호가 아니다.
# «FAIL 0건»·«FAIL: 없음» 같은 0건 보고는 신호에서 뺀다(2026-10-01 감사 D).
RESULT_LINE=$(printf '%s\n' "$TEXT" | LC_ALL=C.utf8 grep -E '^[[:space:]]*RESULT[[:space:]]*[:=]' | tail -1)
if [ -n "$RESULT_LINE" ]; then
    SIGNAL=$(printf '%s\n' "$RESULT_LINE" | LC_ALL=C.utf8 grep -E "$T41_RX" | head -1)
else
    SIGNAL=$(printf '%s\n' "$TEXT" | LC_ALL=C.utf8 grep -E "$T41_RX" | LC_ALL=C.utf8 grep -v -E "$T41_NARR_RX" \
        | LC_ALL=C.utf8 grep -v -E '(FAIL|BLOCKED|NEEDS_CONTEXT|REJECT)[[:space:]]*[:=]?[[:space:]]*(0|없음|none|zero)([^0-9A-Za-z]|$)' | head -1)
fi
[ -n "$SIGNAL" ] || exit 0
# WHY: 80자로 자르기 전에 첫 target= · 첫 cause= 를 판정 토큰 바로 뒤로 옮긴다. 줄 끝의 귀속 토큰이 잘려 만든 쪽을 잃었다
#   (intent 2026-12-15-t41-attribute-by-review-target). 토큰이 없거나 판정 머리를 못 찾으면 줄을 글자 그대로 낸다.
# NEVER: 이 함수를 이 파일에서만 고치지 않는다. agent-spawn-log.sh 에 같은 글자의 함수가 있다.
t41_hoist() {
    local l h r t="" c="" a
    local kx='^([[:space:]]*(RESULT|STATUS|status|판정)[[:space:]]*[:=][[:space:]]*[A-Za-z_]+(\([^)]*\))?)([^A-Za-z_(].*)?$'
    local bx='^([[:space:]]*(FAIL|BLOCKED|NEEDS_CONTEXT|REJECT)(\([^)]*\))?)([^A-Za-z_(].*)?$'
    # WHY: 토큰 규칙은 t41-append.sh 의 판독과 같은 글자다(target= 은 앞 경계 없음, cause= 는 줄 머리 · 공백 뒤만). 판정 머리(괄호 덧글)에
    #   이미 토큰이 있으면 그 종류는 옮기지 않는다. 읽는 쪽은 머리의 것을 먼저 고르므로 옮기면 서로 다른 토큰을 고르게 된다.
    local tx='target=[A-Za-z0-9_-]+' cx='(^|[[:space:]])cause=[A-Za-z0-9_-]*' m
    IFS= read -r l || [ -n "$l" ] || return 0
    if [[ "$l" =~ $kx ]] || [[ "$l" =~ $bx ]]; then
        h=${BASH_REMATCH[1]}; r=${BASH_REMATCH[4]}
        if ! [[ "$h" =~ $tx ]] && [[ "$r" =~ $tx ]]; then t=${BASH_REMATCH[0]}; a=${r%%"$t"*}; r="${a%[[:space:]]}${r#*"$t"}"; fi
        if ! [[ "$h" =~ $cx ]] && [[ "$r" =~ $cx ]]; then m=${BASH_REMATCH[0]}; c=${m#[[:space:]]}; r="${r%%"$m"*}${r#*"$m"}"; fi
    fi
    if [ -n "$t$c" ]; then printf '%s\n' "$h${t:+ $t}${c:+ $c}$r"; else printf '%s\n' "$l"; fi
}
# NEVER: transcript_path 폴백을 보고 에이전트 transcript 로 넘기지 않는다. 부모(main) 기록이라 틀린 행위자가 된다(2026-11-16).
RTP=$(printf '%s' "$INPUT" | jq -r '.agent_transcript_path // empty' 2>/dev/null)
# WHY: «기준 문서와 다름» 표기(stop=basis-conflict basis=<경로>)는 80자로 자르기 전에 맡기는 글과 대조하고 경로를 지운다
#   (계획 docs/superpowers/plans/2026-12-15-t41-stop-reason.md 3절 2). 확인 스크립트가 빈 출력을 내면 줄을 그대로 쓴다.
#   agent-spawn-log.sh 에 같은 호출이 있다.
B=$(printf '%s\n' "$SIGNAL" | bash "$HOME/.claude/scripts/t41-basis-check.sh" "$RTP" 2>/dev/null) && [ -n "$B" ] && SIGNAL=$B
SIGNAL=$(printf '%s\n' "$SIGNAL" | t41_hoist)
[ -n "$SIGNAL" ] || exit 0
# WHY: 추적 파일(history.md)로 가는 자유 문장이라 토큰·UID 형태를 가린다. mask_cut 의 정본은 scripts/t41-mask.sh 다.
# shellcheck source=/dev/null
. "$HOME/.claude/scripts/t41-mask.sh" 2>/dev/null || exit 0
SIGNAL=$(printf '%s' "$SIGNAL" | mask_cut 80)
[ -n "$SIGNAL" ] || exit 0

# WHY: SubagentStop 입력에는 소집 설명이 없어 서브에이전트 기록 옆 `<agent-…>.meta.json` 의 description 을 읽는다
# (2026-11-12 실측: agentType · description · toolUseId 키).
DESC40=""
META="${TP%.jsonl}.meta.json"
[ "$META" != "$TP" ] && [ -f "$META" ] \
    && DESC40=$(jq -r '.description // ""' "$META" 2>/dev/null | mask_cut 40 | sed 's/[[:space:]]*$//')

SID=$(printf '%s' "$INPUT" | jq -r '.session_id // empty' 2>/dev/null)

# NEVER: t41-append.sh 의 stderr 를 막지 않는다.
T41_REPORTER_TP="$RTP" T41_SESSION_ID="$SID" T41_PATH_KIND=async \
    bash "$HOME/.claude/scripts/t41-append.sh" --from "$ROLE" --signal "${DESC40:+$DESC40 | }from=$ROLE | $SIGNAL" >/dev/null
exit 0
