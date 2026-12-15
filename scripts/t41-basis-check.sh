#!/usr/bin/env bash
# t41-basis-check.sh — T41 판정 줄의 «기준 문서와 다름» 표기(`stop=basis-conflict basis=<경로>`)를 맡기는 글과 대조한다.
#   무엇을: 표준 입력의 판정 줄 하나(앞 2000자만, 뒤는 버림)를 받아 고친 줄 하나를 낸다. 인자는 보고 에이전트의 기록 파일 경로 하나다.
#     첫 `stop=` 값이 basis-conflict 이고 첫 `basis=` 값(끝 `.` 은 뗀다)이 경로다운 값(영문 · 숫자 하나 이상과 `/` 또는 `.` 하나 이상)이며
#     기록 파일 첫 줄(type user)의 맡기는 글 가운데
#     «기준 문서» 절(`#` 으로 시작하고 `기준 문서` 가 든 첫 줄의 다음 줄부터 다음 `#` 줄 앞까지) 안에 글자 그대로, 낱말 하나로 따로 서 있으면
#     (바로 앞뒤가 경로 글자 영문 · 숫자 · _ · . · / · - 가 아니면) 인정한다.
#     인정하면 `basis=…` 토큰만 지우고, 인정하지 않으면 `stop=basis-conflict` 토큰도 지운다. `basis=…` 토큰은 어느 경우든 모두,
#     `basis=` 부터 다음 공백 앞(또는 줄 끝)까지 통째로 지운다.
#     토큰은 줄 머리이거나 공백 바로 뒤의 것만 센다(t41-append.sh 의 cause= · stop= 판독과 같은 규칙). 그 밖의 글자는 바꾸지 않는다.
#   왜: 기준 문서와 실제가 달라 고치기 전에 멈춘 건을 피드백 계열 횟수에서 빼되, 그 문서를 실제로 맡겼을 때만 뺀다.
#     두 훅이 판정 줄을 80자로 자르기 전에 불러야 긴 경로를 비교할 수 있어 t41-append.sh 와 따로 둔다.
#     의뢰서 intent/2026-12-15-t41-attribute-by-review-target.md 개정 1 · 계획 docs/superpowers/plans/2026-12-15-t41-stop-reason.md 3절 2.
#   계약: 파일을 쓰지 않고 경로 파일을 열지 않는다(글자 비교만). 기록 파일을 못 읽음 · jq 없음 · 절 없음 등 확인의 어떤 실패도 «인정하지 않음» 이다.
#     종료 코드는 언제나 0 이다. 호출하는 두 훅(t41-subagent-stop.sh · agent-spawn-log.sh)은 이 스크립트가 빈 출력을 내면 입력 줄을 그대로 쓴다.
set -uo pipefail

TP="${1:-}"
IFS= read -r L || [ -n "${L:-}" ] || exit 0
# WHY: 앞 2000자만 본다. 아주 긴 줄에서 토큰 지우기 반복이 훅 제한(5초)에 닿지 않게 한다(계획 3절 2, security 비차단 지적). 뒤는 버린다.
L=${L:0:2000}

# WHY: 마지막(가장 뒤) 토큰부터 하나씩 지운다. 앞뒤 글자를 정규식 묶음으로 정확히 갈라 같은 글자의 다른 자리를 건드리지 않는다.
#   토큰 앞의 공백 한 글자를 함께 지운다(t41_hoist 가 토큰을 옮길 때와 같은 처리).
#   $2 는 토큰 글자, $3 은 토큰 바로 뒤에 와야 하는 글자 한 자의 묶음이다(없으면 줄 끝).
drop_tokens() {
    local s="$1" rx="^(.*[[:space:]]|)$2($3.*|)$" pre
    while [[ "$s" =~ $rx ]]; do
        pre=${BASH_REMATCH[1]}
        s="${pre%[[:space:]]}${BASH_REMATCH[2]}"
    done
    printf '%s' "$s"
}

SV="" BV=""
[[ "$L" =~ (^|[[:space:]])stop=([A-Za-z0-9_-]*) ]] && SV=${BASH_REMATCH[2]}
[[ "$L" =~ (^|[[:space:]])basis=([A-Za-z0-9_./-]*) ]] && BV=${BASH_REMATCH[2]}
while [[ "$BV" == *. ]]; do BV=${BV%.}; done

OK=0
# WHY: 경로다운 값(영문 · 숫자 하나 이상과 / 또는 . 하나 이상)만 대조한다. 처음 판은 절이 «- 없음» 이면 basis=- 가 낱말 하나로 서서
#   인정됐다(계획 3절 2, 2026-12-15 security 차단 지적).
if [ "$SV" = basis-conflict ] && [[ "$BV" =~ [A-Za-z0-9] && "$BV" =~ [./] ]] && [ -n "$TP" ] && [ -f "$TP" ] && [ -r "$TP" ] && command -v jq >/dev/null 2>&1; then
    PROMPT=$(head -n 1 -- "$TP" 2>/dev/null | jq -r 'select(type == "object" and .type == "user") | .message | objects | .content | strings' 2>/dev/null)
    SEC=$(printf '%s\n' "$PROMPT" | awk 'in_s && /^#/ { exit } in_s { print } !in_s && /^#/ && index($0, "기준 문서") { in_s = 1 }' 2>/dev/null)
    # WHY: 경로가 절 안에서 낱말 하나로 따로 서 있을 때만 인정한다. 앞뒤가 경로 글자이면 아니다(계획 3절 2, 2026-12-15 main 결정:
    #   부분 문자열 비교는 basis=d 같은 짧은 값도 인정했다). 같은 경로가 여러 번이면 하나만 경계를 갖춰도 된다. BV 의 글자 가운데 정규식에서 뜻이 있는 것은 . 뿐이다.
    RX="(^|[^A-Za-z0-9_./-])${BV//./\\.}([^A-Za-z0-9_./-]|\$)"
    [[ "$SEC" =~ $RX ]] && OK=1
fi

# WHY: basis= 토큰은 다음 공백 앞(또는 줄 끝)까지 통째로 지운다. 백틱 · 따옴표로 감싼 값도 경로가 남지 않게 한다(계획 3절 2, reviewer 비차단 지적).
OUT=$(drop_tokens "$L" 'basis=[^[:space:]]*' '[[:space:]]')
if [ "$SV" = basis-conflict ] && [ "$OK" -ne 1 ]; then
    OUT=$(drop_tokens "$OUT" 'stop=basis-conflict' '[^A-Za-z0-9_-]')
fi
printf '%s\n' "$OUT"
exit 0
