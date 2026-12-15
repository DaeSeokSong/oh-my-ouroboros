#!/usr/bin/env bash
# subagent-start-note.sh — SubagentStart 훅: 모든 서브에이전트의 맥락 맨 앞에 고정 안내 글 하나를 넣는다.
#   무엇을: 서브에이전트가 실행할 수 없는 명령(지우기 · 옮기기 · 복사 · 제자리 치환 · 파일로 보내기 · 셸로 넘겨 실행 · push · pull)과
#     막혔을 때 할 일을 알린다. 훅에 막혀 멈출 때의 끝줄 표기(stop=hook-blocked, 계획 docs/superpowers/plans/2026-12-15-t41-stop-reason.md
#     3절 6)도 알린다. 이 글의 정본은 이 파일이다.
#   어떻게: 표준 입력을 읽어 버리고 JSON 객체 하나를 한 줄로 낸다(hookSpecificOutput.hookEventName = SubagentStart,
#     additionalContext = 고정 글). 입력의 어떤 칸도 해석하지 않으므로 jq 가 필요 없고, 입력이 비거나 깨져도 같은 글이다.
#   왜: 2026-12-14 구현 담당이 출력을 셸로 넘기는 시험 구동에, 2026-12-13 에는 mv 에 훅이 막혀 일을 못 끝내고 돌아왔다. 의뢰서 intent/2026-12-15-spec-checklist-and-coder-checks.md
#     개정 3(사용자 답 «가) 시작할 때 모든 서브에이전트에게 같은 안내»), 계획 docs/superpowers/plans/2026-12-15-spawn-unrunnable-command-warning.md 3절 C2.
#   계약: 출력은 언제나 아래 한 줄이고 종료 코드는 언제나 0 이다. 파일을 쓰지 않는다. 이 훅은 서브에이전트 생성을 막을 수 없다
#     (공식 훅 문서 code.claude.com/docs/en/hooks.md, SubagentStart). 등록: settings.json hooks.SubagentStart(matcher 빈 글, timeout 5).
# NEVER: 글에 변수 치환 · 입력에서 온 글 · 시각 · 세션 정보를 섞지 않는다(계획 3절 C2 2). 시험이 글자 단위로 고정한다.
# WHY: 감싸개(hook-deny-wrap.sh) 없이 직접 불릴 때 입력을 읽지 않고 끝나면 쓰는 쪽(Claude Code)의 파이프가 먼저 닫혀 쓰기 오류가 나므로 읽어 버린다.
cat >/dev/null 2>&1
# shellcheck disable=SC2016  # WHY: 글 속 백틱은 셸이 아니라 읽는 서브에이전트를 위한 코드 표시다
printf '%s\n' '{"hookSpecificOutput":{"hookEventName":"SubagentStart","additionalContext":"[하네스 안내] 서브에이전트는 아래 명령을 실행할 수 없습니다.\n- 파일 지우기(rm) · 옮기기(mv) · 복사(cp) · 제자리 치환(sed -i)\n- 출력을 파일로 보내기(리다이렉션 · tee)\n- 출력을 셸이나 인터프리터로 넘겨 실행 · git push · pull\n이런 명령이 훅에 막히면 꼴을 바꿔 다시 시도하지 마십시오.\n무엇이 막혔는지와 필요한 명령을 보고에 적어 돌려주십시오.\n파일은 Write · Edit 도구로 만들고 고칩니다.\n훅에 막혀 일을 멈추면 끝줄을 `RESULT: BLOCKED stop=hook-blocked` 로 적으십시오."}}' 2>/dev/null
exit 0
