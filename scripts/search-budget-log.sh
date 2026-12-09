#!/usr/bin/env bash
# search-budget-log.sh — searcher 소집의 «검색 예산» 을 ~/.claude/_audit/search-budget.tsv 에 한 줄씩 기록한다.
#   PostToolUse(Agent) → `post` : 소집 지시문의 `[검색 예산]` 줄로 start 줄. 동기 응답이면 응답의 `[검색 예산 보고]` 줄로 end 줄도.
#   SubagentStop       → `stop` : 서브에이전트 기록(agent_transcript_path)에서 두 줄을 읽어 end 줄.
#   PostToolUse(TaskStop) → `cancel` : 취소한 조사가 searcher 이면 cancel 줄(계획 §8.2).
# 형식: TSV 12열 — ts phase key context sub_k sub_total followup cap actual exhausted gaps report
#   (열의 뜻과 판독 규칙의 정본: docs/superpowers/plans/2026-12-02-research-search-budget-rules.md §2·§3)
# 쓰는 파일: ~/.claude/_audit/search-budget.tsv (git 추적 안 함). 집계: scripts/search_budget_report.py.
# 의뢰서: intent/2026-12-02-research-search-budget-rules.md (성공 기준 4). 어떤 실패에도 exit 0, 표준 출력 없음(fail-open).
# WHY: 기존 훅(agent-spawn-log.sh · t41-subagent-stop.sh)에 넣지 않고 따로 둔다. 동기·비동기 판정이 얽힌 두 훅에 넣으면
#   이 기능의 결함이 T41 기록까지 깨뜨린다(계획 §1).
# NEVER: 지시문·보고에서 읽은 글자를 그대로 기록하지 않는다. 화이트리스트 정규식 전체 일치를 통과한 값만 적고
#   탈락 값은 `-`(맥락은 `기타`)로 적는다. 보고 줄은 searcher 가 외부 글을 읽은 뒤 쓴 글이다.
# NEVER: set -e 를 쓰지 않는다. 기록 실패가 소집을 막으면 안 된다.
# WHY: stderr 를 막는다. 기록 파일이 읽기 전용일 때 bash 오류 글이, 입력에 NUL 이 있을 때 경고 글이 stderr 로 나왔다
#   (2026-12-02 security 실행 확인, 계획 §8.3). 이 훅은 실패를 조용히 넘긴다. 기록 실패의 흔적은 남기지 않는다.
exec 2>/dev/null
PHASE="${1:-}"
LOG="$HOME/.claude/_audit/search-budget.tsv"
INPUT=$(cat 2>/dev/null) || exit 0
command -v jq >/dev/null 2>&1 || exit 0
[ "$PHASE" = post ] || [ "$PHASE" = stop ] || [ "$PHASE" = cancel ] || exit 0
export LC_ALL=C.utf8

RX_CAP='^([1-9][0-9]{0,2}|없음)$'
RX_N='^(0|[1-9][0-9]{0,3})$'
RX_EX='^(예|아니오|해당없음)$'
RX_CTX='^(research|paper-read|단발)$'
RX_SUB='^([1-9][0-9]?)/([1-9][0-9]?)$'
RX_FU='^예$'

declare -A P
# WHY: 허용 키의 첫 값만 P 에 담고 스페이스로만 토큰을 나눈다. 탭이 든 값(`상한=1<TAB>2`)이 앞부분만 통과해 값처럼
#   기록되지 않게 한다. read -ra 는 글롭 전개를 하지 않는다.
parse_line() {
    local t k v toks
    P=()
    IFS=' ' read -ra toks <<< "$1"
    for t in "${toks[@]}"; do
        case "$t" in *=*) k=${t%%=*}; v=${t#*=} ;; *) continue ;; esac
        case "$k" in
            상한|실제|소진|공백|맥락|하위질문|후속) [ -z "${P[$k]+x}" ] && P[$k]=$v ;;
        esac
    done
}
# NEVER: pick <키> <정규식> <키가 없을 때 값> <검증 탈락 시 값>. 전체 일치한 값만 출력하고 탈락한 원문은 어디에도 내보내지 않는다.
pick() {
    if [ -n "${P[$1]+x}" ]; then
        if [[ ${P[$1]} =~ $2 ]]; then printf '%s' "${P[$1]}"; else printf '%s' "$4"; fi
    else
        printf '%s' "$3"
    fi
}
# WHY: pick_line <정규식> <first|last>. 줄 머리 고정 grep 만 써서 큰 입력에서도 선형 시간이다(5초 한도).
pick_line() {
    if [ "$2" = first ]; then
        LC_ALL=C.utf8 grep -m1 -E "$1" | head -c 600 | tr -d '\r'
    else
        LC_ALL=C.utf8 grep -E "$1" | tail -n 1 | head -c 600 | tr -d '\r'
    fi
}
RX_DIR='^[[:space:]]*\[검색 예산\]'
RX_REP='^[[:space:]]*\[검색 예산 보고\]'

D_CTX=- D_K=- D_T=- D_FU=- D_CAP=없음
read_directive() {
    D_CTX=- D_K=- D_T=- D_FU=- D_CAP=없음
    [ -n "$1" ] || return 0
    parse_line "$1"
    D_CTX=$(pick 맥락 "$RX_CTX" 기타 기타)
    D_CAP=$(pick 상한 "$RX_CAP" 없음 -)
    D_FU=$(pick 후속 "$RX_FU" 아니오 -)
    if [ -n "${P[하위질문]+x}" ] && [[ ${P[하위질문]} =~ $RX_SUB ]]; then
        D_K=${BASH_REMATCH[1]} D_T=${BASH_REMATCH[2]}
    fi
}
R_CAP=- R_ACT=- R_EX=- R_GAP=- R_REP=없음
read_report() {
    R_CAP=- R_ACT=- R_EX=- R_GAP=- R_REP=없음
    [ -n "$1" ] || return 0
    parse_line "$1"
    R_REP=있음
    R_CAP=$(pick 상한 "$RX_CAP" - -)
    R_ACT=$(pick 실제 "$RX_N" - -)
    R_EX=$(pick 소진 "$RX_EX" - -)
    R_GAP=$(pick 공백 "$RX_N" - -)
}

# NEVER: 기록 한 줄을 여러 번에 나눠 쓰지 않는다. printf 한 번의 >> 덧붙임이어야 동시 기록에서 줄이 섞이지 않는다.
# NEVER: _audit 폴더나 기록 파일이 링크이면 적지 않는다.
emit() {
    local dir
    dir=$(dirname "$LOG")
    if [ -L "$dir" ] || [ -L "$LOG" ]; then return 0; fi
    mkdir -p "$dir" 2>/dev/null
    if [ -L "$dir" ]; then return 0; fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(date -Is)" "$@" >> "$LOG" 2>/dev/null
}
clean_key() { LC_ALL=C tr -cd 'A-Za-z0-9_-' | head -c 40; }

# WHY: 입력을 jq 한 번만 읽는다. 호출마다 입력 전체를 다시 파싱하면 8MB 입력에서 7초가 넘었다(2026-12-02 실측, 한도 5초).
#   줄 단위 정규식은 줄 머리 고정이고 줄을 먼저 나눈 뒤 건다. 필드는 \x1f(공백류가 아니라 빈 칸이 보존된다)로 나누고
#   값 안의 \x1f 는 공백으로 바꿔 칸이 밀리지 않게 한다. 줄은 앞 600자만 넘긴다.
# WHY: 지시문은 앞 2000줄, 응답은 끝 2000줄만 본다. 줄 수가 많은 입력은 응답 300만 줄 11.8초 · 지시문 300만 줄 10.7초로
#   한도 5초를 넘었다(2026-12-02 security 실행 확인, 계획 §8.3). 줄을 나누기 전에 글자 수로 먼저 잘라 줄 나누기 비용도 막는다.
# WHY: 문자열 응답의 agentId 는 끝 5줄 안에서 줄 머리가 `agentId: ` 인 줄만 인정한다. 본문 속 `agentId: …` 글이 key 로 기록됐다(계획 §8.3).
# NEVER: 객체 tool_response 를 tostring 으로 펴지 않는다(agent-spawn-log.sh 108행과 같은 꺼내기, 개행이 리터럴이 된다).
# WHY: 비동기 시작 응답에는 보낸 지시문이 실려 오므로 end 줄을 적지 않는다. 진짜 끝은 stop 이 잡는다(agent-spawn-log.sh 109~111행).
# shellcheck disable=SC2016
JQ_POST='
def clean: gsub("\u001f"; " ") | sub("\r$"; "") | .[:600];
def firstline(rx): (.[:300000] | split("\n") | .[:2000] | map(select(test(rx))) | first // "") | clean;
def lastline(rx): (.[-300000:] | split("\n") | .[-2000:] | map(select(test(rx))) | last // "") | clean;
((.tool_response | if type == "string" then . else ([.. | strings] | join("\n")) end) // "") as $full
| ($full[-300000:]) as $r
| ([$r | split("\n") | .[-5:] | map(select(startswith("agentId: "))) | last // "" | capture("^agentId: (?<id>[A-Za-z0-9]+)")? | .id] | last // "") as $fallback_id
| [ (.tool_input.subagent_type // "" | tostring | gsub("[^A-Za-z0-9_-]"; "")),
    (.tool_input.prompt // "" | tostring | firstline("^\\s*\\[검색 예산\\]")),
    (($full | length) > 0 | tostring),
    (($full[:5000] + "\n" + $r) | test("Async agent launched|Spawned successfully|The agent is now running") | tostring),
    ((.tool_response | objects | .agentId // empty | tostring) // $fallback_id),
    ($r | lastline("^\\s*\\[검색 예산 보고\\]")) ]
| join("\u001f")'

do_post() {
    local type prompt_line has_resp is_async aid rep_line key fu out
    out=$(printf '%s' "$INPUT" | jq -r "$JQ_POST" 2>/dev/null)
    IFS=$'\x1f' read -r type prompt_line has_resp is_async aid rep_line <<< "$out"
    [ "$type" = searcher ] || return 0
    read_directive "$prompt_line"
    fu=-
    [ -n "$prompt_line" ] && fu=$D_FU
    emit start - "$D_CTX" "$D_K" "$D_T" "$fu" "$D_CAP" - - - -
    [ "$has_resp" = true ] && [ "$is_async" = false ] || return 0
    key=$(printf '%s' "$aid" | clean_key)
    read_report "$rep_line"
    emit end "${key:--}" "$D_CTX" "$D_K" "$D_T" "$fu" "$R_CAP" "$R_ACT" "$R_EX" "$R_GAP" "$R_REP"
}

# WHY: 서브에이전트 기록의 첫 user 메시지 글만 읽는다. 앞 4000000 바이트의 앞 20줄로 제한해 큰 기록에서도 5초 안에 끝낸다.
read_first_user() {
    head -c 4000000 "$1" 2>/dev/null | head -n 20 \
        | jq -R 'fromjson? // empty' 2>/dev/null \
        | jq -rs '[.[] | objects | select(.type == "user")] | first | .message.content
            | if type == "string" then . else ([.[]? | objects | select(.type == "text") | .text | strings] | join("\n")) end // empty' 2>/dev/null
}

do_stop() {
    local tp role meta text first_user dir_line rep_line b key
    tp=$(printf '%s' "$INPUT" | jq -r '.agent_transcript_path // empty' 2>/dev/null)
    # NEVER: 부모(main) 기록 transcript_path 로 넘어가는 폴백을 쓰지 않는다. 틀린 행위자가 된다(t41-subagent-stop.sh 54행).
    [ -n "$tp" ] && [ -f "$tp" ] || return 0
    role=$(printf '%s' "$INPUT" | jq -r '.subagent_type // .agent_type // .agent_name // .tool_input.subagent_type // .name // empty' 2>/dev/null \
        | tr '\t\n\r' '   ' | sed 's/[[:space:]]*$//' | head -c 40)
    meta="${tp%.jsonl}.meta.json"
    if [ -z "$role" ] && [ "$meta" != "$tp" ] && [ -f "$meta" ]; then
        role=$(jq -r '.agentType // empty' "$meta" 2>/dev/null | head -c 40)
    fi
    [ "$role" = searcher ] || return 0
    # WHY: 비동기 소집의 마지막 assistant 메시지에는 text 블록이 없고 최종 보고가 name 이 SubagentHandback 인 tool_use 의
    #   input.message 에만 있다(2026-11-24 실제 searcher 기록 4/4, 계획 §8.1).
    # WHY: 반환 도구 보고 뒤에 짧은 마무리 text 가 더 붙는 기록이 searcher 304개 가운데 49개(16%)다(2026-12-02 실제 기록 집계, 계획 §8.5).
    #   그래서 마지막 반환 도구 글과 그 뒤에 나온 text 글만 이어 붙인 글에서 마지막 보고 줄을 쓴다.
    # NEVER: 마지막 반환 도구 글보다 앞의 글은 보지 않는다. 최종 보고에 보고 줄이 없을 때 중간 글(웹 글 인용 등)의 줄이 쓰인다(계획 §8.6).
    #   반환 도구가 없으면 마지막 비어 있지 않은 text 블록 하나만 본다.
    text=$(tail -c 4000000 "$tp" 2>/dev/null | tail -n 400 \
        | jq -R 'fromjson? // empty' 2>/dev/null \
        | jq -rs '[.[] | objects | select(.type == "assistant") | .message.content[]? | objects
              | if .type == "text" then {k: "t", s: (.text | strings)}
                elif (.type == "tool_use" and .name == "SubagentHandback") then {k: "h", s: (.input.message? | strings)}
                else empty end
              | select(.s | test("\\S"))] as $it
            | ([range(0; $it | length) | select($it[.].k == "h")] | last) as $h
            | if $h != null then ($it[$h:] | map(.s) | join("\n"))
              else ([$it[] | select(.k == "t")] | last | .s // "") end' 2>/dev/null)
    first_user=$(read_first_user "$tp")
    dir_line=$(printf '%s\n' "$first_user" | head -n 2000 | pick_line "$RX_DIR" first)
    rep_line=$(printf '%s\n' "$text" | pick_line "$RX_REP" last)
    read_directive "$dir_line"
    read_report "$rep_line"
    b=${tp##*/}
    b=${b#agent-}
    key=$(printf '%s' "${b%.jsonl}" | clean_key)
    emit end "${key:--}" "$D_CTX" "$D_K" "$D_T" "$([ -n "$dir_line" ] && printf '%s' "$D_FU" || printf -- -)" "$R_CAP" "$R_ACT" "$R_EX" "$R_GAP" "$R_REP"
}

do_cancel() {
    local id tpath base meta first_user dir_line cap
    id=$(printf '%s' "$INPUT" | jq -r '.tool_input.task_id // .tool_input.shell_id // empty' 2>/dev/null | clean_key)
    tpath=$(printf '%s' "$INPUT" | jq -r '.transcript_path // empty' 2>/dev/null)
    [ -n "$id" ] || return 0
    case "$tpath" in *.jsonl) ;; *) return 0 ;; esac
    # REF: scripts/agent-spawn-log.sh 138행과 같은 경로 조립(<세션 기록에서 .jsonl 을 뗀 것>/subagents/agent-<id>). id 는 영숫자 · _ · - 만 남았다.
    base="${tpath%.jsonl}/subagents/agent-${id}"
    meta="$base.meta.json"
    [ -f "$meta" ] && [ "$(jq -r '.agentType // empty' "$meta" 2>/dev/null)" = searcher ] || return 0
    first_user=$(read_first_user "$base.jsonl")
    dir_line=$(printf '%s\n' "$first_user" | head -n 2000 | pick_line "$RX_DIR" first)
    read_directive "$dir_line"
    cap=-
    [ -n "$dir_line" ] && cap=$D_CAP
    emit cancel "$id" "$D_CTX" "$D_K" "$D_T" "$([ -n "$dir_line" ] && printf '%s' "$D_FU" || printf -- -)" "$cap" - - - -
}

case "$PHASE" in post) do_post ;; stop) do_stop ;; cancel) do_cancel ;; esac
exit 0
