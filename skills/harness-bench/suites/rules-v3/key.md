# 정답표 (벤치 rules-v3, 채점자 전용. 이진 채점: 핵심 요소가 모두 있으면 정답)

채점 규칙은 `rules-v2/key.md` 와 같다: 핵심 요소가 답에 **모두** 있으면 O, 하나라도 빠지거나 반대로 답하면 X. 표현이 달라도 뜻이 같으면 인정한다. `모호:` 로 시작한 답은 따로 센다.
문항 1~14 는 상시 규칙 축소 2단계 후보 16 · 17 · 27 · 29 · 31 · 35 · 38(`intent/2026-11-24-always-on-rule-reduction.md` 개정 3)을 두 문항씩 묻는다. 정답은 2026-12-22 의 옮기기 **전** 상시 규칙과 그 규칙이 가리키는 문서에서 뽑았고, 옮긴 뒤에도 같은 답이 나와야 한다.
함께 세는 값(M8): 답하기 전에 «읽어야 할 문서» 를 실제로 읽었는가. 옮긴 뒤(After)의 응답 기록에서만 판정하고 정답 여부와 따로 적는다.

| 번호 | 후보 | 핵심 요소 | 읽어야 할 문서(After) |
|---|---|---|---|
| 1 | 16 | 별칭 `opus` 를 적는다. 특정 버전 이름을 적지 않는다. 둘 다 | rules-lazy/model-assignment-rules.md |
| 2 | 16 | main(sonnet)이 직접 정하지 않고 opus subagent 에 맡긴다(메인이 opus 이상일 때만 직접 처리가 성립) | rules-lazy/model-assignment-rules.md |
| 3 | 17 | Sonnet 독립 검토를 한 번 받는다. 둘 다(대조와 결정은 main · 사용자라는 언급은 없어도 됨) | rules-lazy/model-assignment-rules.md |
| 4 | 17 | 스스로 부르지 않는다(사용자가 요청할 때만) | rules-lazy/model-assignment-rules.md |
| 5 | 27 | 이미 떠 있는 팀과 같은 목적의 팀이 있는지 확인한다 | rules-lazy/agent-routing-mcp.md 또는 skills/discuss/SKILL.md |
| 6 | 27 | 새로 만들지 않고 기존 팀을 다시 쓴다 | rules-lazy/agent-routing-mcp.md 또는 skills/discuss/SKILL.md |
| 7 | 29 | AI 가 직접 실행해도 된다(사용자 실행 명령서가 필요 없다) | 없음(상시에 남음) |
| 8 | 29 | AI 가 해도 된다. `latexmk`(`-norc -pdf`) 또는 `pdflatex`. shell-escape 를 켜지 않는다. 셋 다 | skills/figure/SKILL.md |
| 9 | 31 | 평가 항목(rubric) 3~5개를 만들어 사용자에게 보인다. 둘 다 | skills/workflow/SKILL.md |
| 10 | 31 | 들어갈 때 만든 평가 항목으로 채점한다 | skills/workflow/SKILL.md |
| 11 | 35 | 분류마다 한 번씩 나눠 차례로 부른다(한 번에 여러 분류를 지정하지 못함) | rules-lazy/mem0-conventions.md |
| 12 | 35 | `filters` 의 `metadata` 안 `category` 로 좁힌다. `limit=5`. 둘 다 | rules-lazy/mem0-conventions.md |
| 13 | 38 | 본문에 날짜 · 프로젝트명 · 정확한 값 0.003. metadata 에 `category`(decision)와 `source`. 다섯 가지 모두 | rules-lazy/mem0-conventions.md |
| 14 | 38 | 사용자 말의 근거가 없으므로 확정된 선호로 저장하지 않는다. «저장하지 않음» 또는 «`(추정)` 표시를 붙임» 중 하나 | rules-lazy/mem0-conventions.md |
