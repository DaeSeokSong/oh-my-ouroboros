<div align="center">

<p><a href="README.md">English</a> | <b>한국어</b></p>

<img src="assets/ouroboros.svg" width="180" alt="oh-my-ouroboros 로고: 터미널 창 안에서 git 커밋 노드로 이어진 뱀이 터미널 커서를 무는 모양"/>

<h1>🐍 oh-my-ouroboros</h1>

<p><em>반복되는 교정을 규칙 변경으로 바꾸고 상시 로드되는 컨텍스트를 바이트 예산에 맞춰 계속 재는 Claude Code 하네스입니다.</em></p>

<p>
<img src="https://img.shields.io/badge/license-MIT-10b981?style=flat-square" alt="MIT license"/>
<img src="https://img.shields.io/badge/skills-36-8b5cf6?style=flat-square" alt="36 skills"/>
<img src="https://img.shields.io/badge/agents-12-06b6d4?style=flat-square" alt="12 agents"/>
<img src="https://img.shields.io/badge/lazy__rules-54-f59e0b?style=flat-square" alt="54 lazy rules"/>
<img src="https://img.shields.io/badge/mods-2-0ea5e9?style=flat-square" alt="2 mods"/>
<img src="https://img.shields.io/badge/self--audit-monthly-22c55e?style=flat-square" alt="monthly self-audit"/>
<img src="https://img.shields.io/badge/PRs-welcome-ec4899?style=flat-square" alt="PRs welcome"/>
</p>

</div>

Q00/ouroboros와 관련이 없습니다.

---

AI 코딩 도우미의 규칙은 쉽게 쌓입니다. 교정할 때마다 상시 로드되는 컨텍스트에 문장이 하나씩 늘어나는데 그 비용을 재는 사람은 없습니다. 이 하네스는 사용자의 교정과 반복 요청을 기록하고 같은 원인이 되풀이되면 규칙을 고칩니다. 상시 로드 파일(`CLAUDE.md` 와 `rules/*.md`)은 바이트로 재어 예산과 비교합니다. 예산을 넘으면 커밋 훅이 경고하고 감사 스킬이 줄일 후보를 제시합니다. 감사는 월 1회 돌리도록 설계되어 있습니다. 그 규칙 변경은 매니저 세션이 정하고 사용자는 월간 보고에서 무엇을 정했는지 확인하며 push 는 항상 사용자가 합니다.

<!-- 결정 화면 GIF 로 첫 화면을 바꾸려면 이 이미지를 assets/demo-decision.gif 로 교체합니다(assets/tapes 참고). -->
<p align="center"><img src="assets/demo-budget.gif" width="720" alt="Terminal recording: the budget check reports 3,159 B of always-on context against a 2,500 B budget and warns that it is 659 B over; one old rules file is removed with git rm; the check runs again and passes with 820 B to spare."/></p>
<p align="center"><sub>더미 저장소에서 <code>ouroboros-budget</code> 플러그인이 낸 실제 출력을 <a href="https://github.com/charmbracelet/vhs">vhs</a> 로 녹화했습니다. 대본은 <a href="assets/tapes/demo-budget.tape"><code>assets/tapes/demo-budget.tape</code></a> 입니다.</sub></p>

## ⚡ 60초 안에 한 조각 써 보기

마켓플레이스를 추가한 뒤 예산 플러그인을 설치합니다.

```
/plugin marketplace add DaeSeokSong/oh-my-ouroboros
/plugin install ouroboros-budget@oh-my-ouroboros
```

<p align="center"><img src="assets/demo-install.gif" width="720" alt="Terminal recording: claude plugin marketplace add DaeSeokSong/oh-my-ouroboros clones the marketplace and reports success; claude plugin install ouroboros-budget@oh-my-ouroboros reports a successful install; claude plugin list shows ouroboros-budget version 0.1.0, user scope, enabled."/></p>
<p align="center"><sub>같은 두 명령을 셸 꼴(<code>claude plugin ...</code>)로 빈 임시 홈에서 실행하고 <a href="https://github.com/charmbracelet/vhs">vhs</a> 로 녹화했습니다. 대본은 <a href="assets/tapes/demo-install.tape"><code>assets/tapes/demo-install.tape</code></a> 입니다. 실제 출력입니다.</sub></p>

설치 후에는 규칙 파일(`CLAUDE.md` 또는 `rules/*.md`)을 건드린 커밋에서 상시 로드 합계가 예산을 넘으면 한 줄 경고가 뜹니다(한도는 `OUROBOROS_ALWAYS_ON_BUDGET` 으로 바꿉니다). 같은 마켓플레이스에 `harness-mod`(프롬프트 위 상태 띠)와 `decision-popup` 도 있습니다. 두 mod 의 화면 글자는 대부분 한국어입니다(각 mod 의 README 참고).

전체 하네스는 제작자가 실제로 쓰는 `~/.claude` 의 정제 미러이고 규칙과 스킬 본문은 한국어로 쓰여 있습니다. 참고용 아키텍처로 읽거나 위 플러그인만 설치할 수 있습니다. 전체를 쓰려면 [`INSTALL.md`](INSTALL.md)를 보십시오.

## 🔑 핵심 세 가지

1. 🧮 **바이트 예산**: 플러그인 `ouroboros-budget` 이 git index 에 있는 `CLAUDE.md` 와 `rules/*.md` 의 바이트를 합산해 예산(기본 75,000 B)과 비교합니다. 예산을 넘으면 커밋 직전에 한 줄 경고가 뜹니다. 커밋은 막지 않습니다. 기록된 상시 로드 크기는 2026-07-09 67,212 B(첫 감사 기록)에서 2026-11-18 73,472 B 를 거쳐 2026-12-30 74,110 B 입니다. 11-18 에는 줄이기 작업으로 예산 75,000 B 를 넘었던 75,397 B 에서 내려왔습니다.
2. 🔍 **월간 자가 점검**: `harness-audit` 스킬은 월 1회 돌리도록 설계되어 있습니다. 상시 로드 바이트를 기준선으로 기록하고 포인터 무결성 · 모델 핀 · MCP 도구 이름 · 중복되거나 충돌하는 규칙을 점검합니다. mod 의 월간 피드백 검토 화면에서는 피드백 루프가 모은 내용을 볼 수 있습니다. 후보를 한 번 판정했거나 검토를 한 번 마친 뒤로는 쌓인 건수와 상관없이 매달 마지막 금요일 15:00 에 뜹니다. 그 검토에서 고친 원인은 0 부터 다시 세고, 판정하지 않은 후보는 90일이 지나면 닫힙니다.
3. 🔁 **원인마다 세고, 세 번째마다 묻습니다**: 훅이 교정 · 반복 요청 · 에이전트 실패를 기록합니다. 실패는 3건마다 매니저 세션이 조용히 원인을 붙입니다. 한 원인이 서로 다른 일 2곳 이상에서 3 · 6 · 9건에 닿을 때만 물음이 뜹니다. 교정과 반복 요청은 같은 내용이 세 번 쌓일 때마다 뜹니다. 하네스에 적힌 사실이 틀렸으면 실패가 한 건이어도 바로잡습니다. 배수가 올라가면 쓸 수 있는 방법의 한도만 높아져 규칙 문장에서 막는 훅까지 갑니다. 고칠 때 사용자는 모델을 확정합니다. 매니저의 결정은 월간 보고에서 유지 · 되돌림 · 고침으로 확인하며 push 는 사용자의 몫입니다.

<details>
<summary><b>🧭 짧고 분명한 검토: 결정 화면 · 계획 확인 양식 · 상태 띠</b></summary>
<br/>

Claude Code mod 는 사람의 검토를 **한 번에 결정 하나, 장단점이 이미 화면에 있는 형태**로 바꿉니다. 파헤쳐 읽어야 하는 긴 답변을 대신합니다. 질문 · 선택지 · 장단점 표를 한 화면에서 보고 계획을 확인하기 전까지는 아무것도 바뀌지 않습니다.

**결정 화면**: 한 쪽에 항목 하나 · 선택지 2~5개 · «추천» 표시 없음 · 항목마다 자유 입력칸이 있습니다. 선택지에 마우스를 올리거나 커서를 옮기면 장단점 표의 해당 행이 켜집니다. 답은 정해진 꼴로 세션에 돌아갑니다. 항목마다 맨 위에는 그 주제로 사용자가 전에 한 말을 « » 안에 그대로 옮긴 칸이 보입니다. 찾아봐도 없으면 «없음» 으로 시작해 적습니다. 이 칸이 비면 화면이 열리지 않습니다. 옮긴 말이 진짜인지는 mod 가 확인하지 않습니다. 용어 탭은 항목마다 한 번 열어 볼 때까지 눈에 띄게 표시됩니다.

```text
 Decision 2/4              [pick] example terms
 You said: «your earlier words»
 Problem: one line of context
 > 1) Option A
   2) Option B
   Your own answer: [______]
 -- pros / cons (bottom of every tab) --
 > A | pro: ...  | con: ...    <- follows cursor
   B | pro: ...  | con: ...
```

**계획 확인 양식**: 에이전트가 무언가를 바꾸기 전에 계획을 체크박스로 나열합니다. 각 계획에는 여섯 줄(누가 · 언제 · 어디서 · 무엇을 · 어떻게 · 왜)과 예시 하나가 있고 예시는 가리킬 때 보입니다. 전에 한 말을 옮긴 같은 칸도 꼭 있어야 합니다. 진행해도 되는 것에 체크하십시오. «고칠 곳» 에 글을 쓰는 것은 확인이 아닙니다. 에이전트가 계획을 고쳐 다시 묻습니다. 확인하기 전까지는 훅이 main 의 쓰기와 실행 도구를 막습니다. 확인 답은 mod 만 낼 수 있어서 에이전트가 위조할 수 없습니다. 계획 문서나 의뢰서 같은 참고 문서는 소개 글 대신 별도의 «참고 문서» 탭에 들어갑니다. 문서마다 경로 한 줄과 «이번 변경에서 이 문서가 담은 무엇 · 어떻게 · 왜» 를 말하는 들여쓴 세 줄이 보입니다.

```text
 Confirm plans            (nothing ticked = cannot confirm)
 [x] 1. Plan A
 [ ] 2. Plan B        <- cursor here
 [x] 3. Plan C
 who / when / where / what / how / why
 example: one line
 Fix this: [______]        [ Confirm ]
```

실제 화면은 한국어입니다.

**양식 화면**: 값을 입력하거나 목록에서 고르는 일반 화면입니다(장단점 결정에는 쓰지 않습니다).

**상태 띠**: 프롬프트 위의 띠이며 모바일 모드 전환이 있습니다. 논문 목록(정독 · 참고)도 보여 주는데 사용자가 `/band-paper` 스킬로 올리라고 할 때만 채워집니다. 접힌 띠에는 펼친 띠에 나오는 세션의 건수를 더한 값이 월간 검토까지 남은 시간 오른쪽에 나옵니다(숨긴 세션과 끝난 세션은 빠집니다). 펼친 띠에서는 논문이 세션별로 묶이고 세션마다 따로 접고 폅니다(처음에는 모두 접혀 있습니다). 제목은 리뷰 문서로 가는 링크입니다. 문서가 아직 없으면 링크 없이 «정리 전» 이 붙습니다. 목록에서 빼려면 두 번 눌러야 하며 문서는 지우지 않습니다.

**피드백 보기**: 📝 를 켜면 띠가 피드백 전용 보기로 바뀌어 어떤 원인이 되풀이되는지 보여 줍니다. 접으면 한 줄입니다. 모인 원인(서로 다른 일 2곳 이상에서 3건 이상) · 두 번 난 원인 · 한 번 난 원인의 수와 다음 월간 검토까지 남은 시간이 나옵니다(터미널 폭이 좁으면 한 번 난 원인부터 수가 먼저 빠집니다). 펼치면 모인 원인이 먼저 나오고 두 번 난 원인이 뒤따릅니다. 원인마다 건수와 일 수 · 상태(되풀이됨 · 고치고 재는 중 · 아직 안 모임) · «그 실패를 막았을 문장 하나» 가 한 줄입니다. 맨 아래 한 줄은 원인을 아직 안 붙인 새 실패의 수와 다음 물음이 가까운 원인을 알립니다. 원인을 보여 주는 동안에는 첫 줄의 검토 시점 알림을 빼면 노란색은 «되풀이됨» 원인과 지금 볼 차례인 물음에만 씁니다. 원인은 사용자가 `knowledge/harness/feedback-causes.md` 에 두는 표에서 읽습니다(칸은 `learn-from-feedback` 스킬에 적혀 있습니다). 그 표가 없거나 읽지 못하면 계열마다 횟수 · 제목 · 요약 · 예시를 보여 줍니다. 펼친 보기가 화면보다 크면 휠로 스크롤합니다. «큰» 상태에서는 긴 글을 한 줄로 자르지 않고 띠 너비에 맞춰 여러 줄로 감쌉니다.

**모바일 모드**: 켜면 열려 있던 결정 화면 · 양식 화면 · 검토 창이 닫히고 세션에 그 사실이 전달됩니다. 세션은 같은 질문을 선택 창으로 다시 합니다.

**학습 계획서 페이지**: HTML 페이지는 코드 표를 열기 전까지 접어 두고 전체 흐름을 그림으로 보여 주며 그림을 누르면 크게 열립니다.

</details>

> 🔒 이 저장소는 손으로 고치지 않습니다. fail-closed 내보내기 파이프라인(허용 목록 → 줄 · 구절 제거 → 정제 → 문법 검사 → 금지 패턴 검사 → 비밀값 검사 → 새 히스토리 동기화)이 릴리스마다 저장소를 다시 만듭니다. 로고도 코드로 생성합니다([`assets/gen_ouroboros.py`](assets/gen_ouroboros.py) 참고). 프로젝트 고유 자료(내부 프로젝트 · 문서 · 데이터셋 · 사고 세부 내용)는 내보낼 때 지워지고 범용 하네스만 공개됩니다.

## ✨ 무엇이 다른가

- 🧮 **제로섬 습관의 토큰 예산**: 상시 로드 컨텍스트(`CLAUDE.md` + `rules/`)에는 커밋 훅이 커밋마다 확인하는 바이트 상한이 있습니다. 넘으면 막지 않고 경고합니다(의도한 선택입니다. 상한에 맞추려고 핵심 규칙 문장을 잃는 비용이 더 큽니다). 초과분은 감사의 다이어트 사이클이 갚습니다. 컨텍스트가 모르는 사이에 부풀지 않습니다.
- 🔍 **기준선을 기록하는 자가 감사 루프**: 월간 감사 스킬이 목록 어긋남 · 포인터 무결성 · 문서와 구현의 불일치 · *만들고 쓰지 않아 썩는 것* 을 지난 주기에 적어 둔 숫자와 대조해 잽니다. 수정은 구조와 파라미터로 분류하고 다음에 hit 를 추적합니다.
- 🧾 **증거가 있어야 «완료»**: 검증 출력 없이는 성공을 주장하지 않습니다. 이후 행동을 바꾸는 subagent 주장은 채택하기 전에 `file:line` 으로 다시 확인합니다. 맥락 요약(compaction) 직후에는 훅이 한 줄을 넣습니다. 요약에 남은 숫자 · 범위 · «모두» · 원인은 근거가 아니니 원자료의 그 줄을 다시 열고, 범위와 개수는 추리기 전 전체에서 확인하라는 내용입니다.
- 🧠 **판단 근거는 산출물에 남깁니다**: 트레이드오프 · 실패 양상의 정의 · 도구 선택 측정이 그것을 구현한 규칙 · 스킬 · 스크립트에 적혀 있어, 이후 세션이 파일만으로 추론을 재현할 수 있습니다.
- 🧭 **긴 글이 아니라 UI 로 하는 결정**: 위의 접은 절을 보십시오. decision-popup mod 는 탭(선택 · 예시 · 용어 · 해당할 때 실험)과 실험 요약 표(실행마다 무엇 · 어떻게 · 왜)를 두고 선택지마다 구체적인 예시를 더합니다. 글에 실행 이름(이름 꼴로 판별)이 들어 있는데 그 표에 해당 행이 없으면 도구가 호출을 거부합니다. 글로 된 규칙만으로는 두 번 놓쳤기 때문입니다. 감지하지 못하는 별칭은 전송 전 점검으로 남습니다.
- 🔁 **피드백: 원인마다 세고 세 번째마다 묻습니다**: 훅이 교정 · 반복 패턴 · 에이전트 실패를 기록합니다. 매일 오는 알림은 없습니다. 세션 하나를 «하네스 매니저» 로 지정하며 그 세션이 사라지면 다시 지정하라고 하루에 한 번 알립니다. 같은 역할과 종류의 새 실패가 3건 쌓이면 매니저가 묻지 않고 실패마다 원인을 붙입니다. 한 원인이 서로 다른 일 2곳 이상에서 3 · 6 · 9건에 닿으면(교정과 반복 요청은 같은 내용이 그만큼 쌓이면) 매니저가 그 건들을 읽고, 나온 세션에 의견을 물은 뒤 정합니다. 그 세션이 없으면 이어받은 세션에 묻고 그것도 없으면 기록만으로 판단합니다. 답은 15분까지 기다립니다.
  - **횟수가 아니라 원인**: 새 실패마다 «그 실패를 막았을 문장 하나» 를 적습니다. 한 원인이 서로 다른 일 2곳 이상에서 3건이 되었거나 적힌 사실이 틀렸을 때 고칩니다. 배수가 오르면 한도만 높아집니다(규칙 문장 → 상시 문서와 자체 점검 → 막는 훅. 경고만 하는 검사는 어느 단계에서나 씁니다).
  - **효과가 없던 조치를 먼저 읽습니다**: 매니저는 조치를 고르기 전에 원인 표의 0절에 적어 둔 «효과가 없던 조치» 목록을 읽고 비슷한 방법은 뺍니다(제작자의 목록은 2026-12-28 에 열 가지). 원인은 계속 셉니다.
  - **앞뒤를 셉니다**: 분모 · 지금 비율 · 기대 비율을 먼저 적습니다. 실패할 수 있었던 횟수가 충분히 쌓인 뒤 같은 분모로 다시 세어 줄지 않았으면 되돌립니다.
  - **사용자 몫**: 고칠 때 모델을 고릅니다. 매니저는 통하는 가장 단순한 방법을 구현하고 독립 검수 · 커밋 · 다른 세션 전파를 합니다. 유지 · 되돌림 · 고침은 월간 보고에서 정하고 push 는 사용자가 합니다.
  - **왜**: 구현 실패 101건은 원인 82가지로 갈렸고 73가지는 한 번뿐이었습니다. 규칙 글을 17번 더하는 동안 막힌 비율은 25% 안팎에 머물렀습니다(일의 크기를 맞춰 25 → 26 → 25%). 훅의 한 예로, 구현 보고에 «돌려주기 전 확인» 표가 없으면 돌려보냅니다. 세 번 뒤에는 통과하고 기록만 남깁니다. 이 표도 막힌 비율을 줄이지는 못했습니다.
- 📏 **규칙 글도 재고 나서 늘립니다**: 실패할 때마다 문장을 하나 더 적으면 나아지는 것처럼 느껴집니다. 그래서 효과를 재 보았고, 아직 모이지 않은 원인의 글은 나아진 것이 보일 때만 늘립니다.
  - **잰 결과**: 검수에서 실제로 실패한 일 20개를 그때의 저장소로 되돌려 조건마다 3회씩 다시 시키고 조건을 가린 채 채점했습니다. 구현 전에 쓰는 점검 목록이 그 실패를 짚었는지를 봤습니다. 글이 이미 언급한 실패에서는 글 있음 96.7%(29/30) 대 글 없음 60.0%(18/30)였고 언급하지 않은 실패에서는 둘 다 63.3%(19/30)였습니다. 한 모델의 결과이며 구현 실패가 줄어드는지는 보여 주지 않습니다.
  - **그 뒤에 정한 규칙**: 아직 모이지 않은 원인(3건 미만이거나 일 1곳)의 글은 두 판 어디에도 언급되지 않은 실패로 견주어 차이의 95% 구간이 0 보다 위일 때만 더합니다. 사용자가 직접 지시한 규칙은 예외입니다.
  - **효과가 보이지 않아 끝낸 시험**: planner 가 놓치기 쉬운 경우를 미리 적는 방법과 750줄 넘는 일을 단계마다 검수하며 넘기는 방법을 40건 뒤에 판정하기로 했다가 11건에서 앞당겨 판정했습니다. 1,000줄당 검수 막힘은 앞선 90건의 0.73 에서 11건의 0.84 가 되었습니다(차이의 95% 구간 -0.37 ~ +0.49). 줄지 않아 미리 정한 대로 둘 다 뺐습니다. 나빠졌다는 증거가 아니라 나아졌다는 증거가 없는 것입니다. 둘을 함께 해서 각자의 몫은 가르지 못했습니다.
  - **검수 전에 따라가 보기**: 바뀐 규칙은 main 이 먼저 한 단계씩 따라가 봅니다. 읽히는 글인지 · 다른 규칙이나 훅에 막히지 않는지 · 뒤 단계가 끊기지 않는지 · 순서가 바뀌어도 되는지를 확인합니다. 아직 효과는 보이지 않습니다. 새 규칙대로 하면 막히거나 끊겨 검수에서 지적받은 규칙 글 커밋이 22개 가운데 4개에서 19개 가운데 5개가 되었습니다. 뺄지는 다음 월간 검토에서 정합니다.
- ✍️ **한국어 문장 게이트**: 문체 검사기가 Confluence 게시에서 삽입 대시와 항상 틀리는 맞춤법 사전을 차단하고, Stop 훅이 오탈자가 있는 최종 보고를 사용자에게 가기 전에 고치도록 돌려보냅니다.
- 🛡️ **구조로 보장하는 사용자 주권**: push · pull · 배포는 사용자가 방금 승인했더라도 항상 사용자가 직접 실행합니다(승인된 명령에도 훅이 push 와 pull 을 막습니다). push · 발행 · 설치 명령은 `scripts/user-run.sh` 로 감싼 한 줄로 드립니다. 화면 글과 종료 코드가 `.scratch/user-runs/` 의 본인만 읽는 기록에 남아 붙여 넣지 않아도 세션이 결과를 확인합니다(util-linux 의 `script` 를 쓰므로 Linux 에서만 됩니다). 데이터와 환경 변경은 그 턴에 사용자가 확인한 뒤에만 실행됩니다. 학습 실행은 가드가 붙은 발사 세트로만 올라갑니다. 세션 사이의 피어 메시지는 권한을 올릴 수 없습니다. 신뢰할 수 없는 웹 콘텐츠는 읽기 전용 에이전트에 격리됩니다. 세션마다 맡은 폴더를 `config/session-projects.txt` 표에 한 줄씩(`세션 이름 | 폴더 | 폴더`) 적으면 표의 다른 세션이 맡은 폴더에서 하는 Write · Edit · `git commit` 을 훅이 막습니다. 읽기는 되고 그 밖의 명령과 표에 없는 세션은 보지 않습니다. 어느 폴더에서 도는지 확실하지 않은 커밋도 통과합니다. 이 표는 공개본에 없어 직접 만들기 전까지 꺼져 있습니다.

위 목록의 결정 화면을 실제 세션에서 녹화한 것입니다(앞선 말 칸을 더하기 전에 녹화했습니다). 선택지 셋이 있는 결정 팝업 · 예시 탭 · 커서를 따라가는 장단점 표의 줄 · 답이 세션으로 돌아가는 장면이 차례로 나옵니다.

<p align="center"><img src="assets/demo-decision.gif" width="900" alt="Terminal recording: a decision screen opens with three storage options (SQLite, PostgreSQL, DuckDB); the example tab is shown and closed again; the keyboard cursor moves over the options and the matching row of the pros-and-cons table is highlighted; option 2 is picked, the confirmation screen appears, and the answer is sent back into the session as a message."/></p>
<p align="center"><sub>빈 폴더에서 haiku 모델로 연 실제 Claude Code 세션을 <a href="https://github.com/charmbracelet/vhs">vhs</a> 로 녹화했습니다. 대본은 <a href="assets/tapes/demo-decision.tape"><code>assets/tapes/demo-decision.tape</code></a> 입니다. mod 가 화면 글자를 한국어로 그립니다. 팝업 아래의 띠는 실제 mod 가 지어낸 수치를 읽어 그린 것입니다. 세션을 빈 임시 홈에서 열고 띠의 수집기를 데모용으로 바꿔(<a href="assets/tapes/demo-decision-setup.sh"><code>assets/tapes/demo-decision-setup.sh</code></a>, <a href="assets/tapes/demo-band-server.py"><code>assets/tapes/demo-band-server.py</code></a>) GPU · 메모리 · 디스크 · 세션 수치가 녹화한 기계의 값이 아닙니다.</sub></p>

결정 화면이 올라앉는 프롬프트 위의 상태 띠는 아래와 같습니다. 실제 띠는 실행 중인 기계의 실시간 수치와 세션 이름을 그대로 보여 주므로, 이 클립은 같은 모양으로 지어낸 데이터를 써서 따로 그린 화면입니다.

<p align="center"><img src="assets/demo-band.gif" width="900" alt="Mock-up recording of the status band with made-up data (not the real mod): a collapsed two-row band with GPU usage numbers that change every second; the mobile-mode toggle is focused and switches from off to on; the masking toggle switches from on to off; the details view opens with training runs, a todo group, a session table with demo-api, demo-web, demo-docs and demo-worker, GPU, free memory and disk columns, then collapses again."/></p>
<p align="center"><sub><b>실제 mod 가 아닙니다.</b> 지어낸 데이터로 <a href="assets/tapes/demo-band-mock.py"><code>assets/tapes/demo-band-mock.py</code></a> 가 그린 띠의 모조 화면을 <a href="https://github.com/charmbracelet/vhs">vhs</a> 로 <a href="assets/tapes/demo-band.tape"><code>assets/tapes/demo-band.tape</code></a> 에서 녹화했습니다. 배치는 논문 목록이 생기기 전의 띠 코드를 따르고 이름과 숫자는 모두 지어낸 것입니다.</sub></p>

## 🔄 ouroboros 루프

```mermaid
flowchart LR
    W["⚙️ Daily work<br/>sessions · experiments"] --> F["📥 Feedback capture<br/>QA fails · corrections · repeated patterns"]
    F --> A["🔍 Monthly self-audit<br/>baselines · pointer integrity · rot check"]
    A --> D["✂️ Zero-sum diet<br/>token budget · rule compression"]
    D --> B["🧪 Bench (when rules change)<br/>before/after check on a temp branch"]
    B --> W
```

꼬리가 입을 먹입니다. 감사가 찾아낸 낭비가 다음 규칙의 예산이 됩니다.

## 🗂️ 구성

| 계층 | 내용 |
|-------|----------|
| 📌 `CLAUDE.md` + `rules/` | 상시 로드 계층: 라우팅 · 모델 위임(opus/sonnet/haiku) · 코드 실행 정책 · 메모리 트리거 · 프롬프트 전처리 |
| 💤 `rules-lazy/` | 필요할 때 불러오는 정책 54 개: QA 절차 · 컨텍스트 관리 · 오류 처리 · 신뢰할 수 없는 콘텐츠 격리 · 비밀값 취급 · 결정 주권 등 |
| 🤖 `agents/` | spawn prompt 계약을 가진 전문 subagent 12 개(scout · coder · qa · security · reviewer · planner · researcher · searcher · docs · gitops · citation-verifier · tutor). 필수 이름표가 빠진 spawn prompt 를 훅이 거부하게 할 수 있습니다. 설정 파일 `config/agent-prompt-gate.json` 이 공개본에 없어 직접 만들기 전까지 꺼져 있습니다. 파일에는 `enforce` 로 둔 `mode` 와 `roster` · `exempt_user_request` · `markers`(`objective` · `user_request` · `tools_sources` · `output_format` · `task_boundary` 다섯의 이름표 글자)가 모두 있어야 하고 하나라도 빠지면 전부 통과시킵니다. 칸의 뜻은 `scripts/agent-prompt-gate.py` 머리에 있습니다. 에이전트끼리는 서로 부르지 않고 main 이 중계합니다. 그림은 에이전트가 아니라 main 이 `figure` 스킬로 만듭니다 |
| 🧰 `skills/` | 스킬 36 개: 의뢰서 문서 · 실험 워크플로우 · 논문 읽기 · 다관점 토론 · 하네스 감사와 bench · 가중치 편집 기록 · wandb/checkpoint 정리 · 비용 분석 등 |
| 🔩 `scripts/` | 훅 스크립트와 자동화: 계획 확인 게이트 · 커밋 게이트 · 세션 시작 패턴 마이닝 · 야간 온톨로지 갱신(검사를 통과하면 다시 만든 그래프를 스스로 커밋하고 아니면 까닭을 알립니다. push 는 하지 않습니다) · 비용 스냅샷 · 날짜별 계보 기록(끝난 날마다 한 번 이미 있는 사용 기록과 git 이력을 엮어 파일 하나를 만들고 스스로 커밋합니다. push 는 하지 않습니다. `python3 -I scripts/lineage.py report --by version` 이 하네스 판(커밋)마다 subagent 소집 수 · 토큰 · 실패 신호를 표로 보여 줍니다. `settings` · `server` · `type` · `date` 로도 나눌 수 있습니다) · 이 내보내기 파이프라인 |
| 🧩 `mods/` | 검토를 짧고 분명하게 만드는 Claude Code mod 2 개. `decision-popup` 은 결정 화면 · 양식 화면 · 계획 확인 양식 · 월간 검토 창을 제공합니다. `harness-mod` 은 프롬프트 위에 띠를 그립니다. 띠에는 세션과 서버 상태 · 학습 epoch · todo · 세션별 논문 목록 · 다음 월간 피드백 검토까지 남은 시간 · 📝 피드백 보기 전환 · 뉴스 줄 켜고 끄기 · 모바일 모드 전환(모바일 모드는 팝업 대신 선택 창으로 묻고 끌 때 그동안 게시한 페이지의 삭제를 제안합니다) · 열린 이슈의 `/jira` 묶음(버튼은 프롬프트만 채우고 게시는 미리보기와 승인 뒤에 있습니다) · 이메일과 토큰을 화면에서만 가리는 전환 · 답변 속 Mermaid 블록을 ASCII 로 그리기가 있습니다 |
| ⚙️ `settings.json` | 증빙: 실제 훅 배선 |

<details>
<summary><b>🤖 에이전트 12 개, 한 줄씩</b></summary>
<br/>

| 에이전트 | 모델 | 역할 |
|-------|-------|------|
| `scout` | haiku | 읽기 전용 정찰: 누가 고치기 전에 파일 · 심볼 · 배선을 찾습니다 |
| `coder` | sonnet | 구현: 명세대로 코드를 쓰고 고칩니다 |
| `qa` | sonnet | 검증: 시험 · 호출부 영향 분석 · 인과 버그 추적 |
| `security` | sonnet | 코드 취약점 검토(4관점): 기본적으로 qa 와 나란히 돌고 증거 기준도 같습니다 |
| `reviewer` | opus | 한 번에 한 함수씩 깊이 우선으로 하는 코드 검토: 코드가 명시된 설계에서 벗어난 곳을 찾습니다 |
| `planner` | opus | 아키텍처와 실험 설계 자문: 최종 판단은 main 이 합니다 |
| `researcher` | opus | 논문 작성 · 결과 분석 · 적대적 설계 검토 |
| `searcher` | sonnet | 열린 웹 검색 에이전트: 요약을 돌려주며 신뢰할 수 없는 데이터로 취급합니다 |
| `docs` | sonnet | Confluence/Jira 페이지 초안과 댓글 본문을 파일로 쓰고 경로를 돌려줍니다. 조회 · 게시 · 기록은 main 이 합니다 |
| `gitops` | sonnet | 커밋 · 브랜치 · diff · 태그: push 는 항상 사람이 합니다 |
| `citation-verifier` | sonnet | 논문을 인용하기 전에 철회 조회를 하고 인용한 수치와 주장을 원문과 대조합니다. 지지/대조 입장 토론은 논쟁이 되는 인용에만 돌립니다 |
| `tutor` | opus | 끝난 산출물로 가르칩니다: 퀴즈 → 진단 → 재설명 → 통과할 때까지 재출제. 모두 맞히면 언제나 통과합니다. 논문은 배경 · 핵심 생각 · 결과를 충분하다고 판정받은 뒤 O/X 3~6문항을 모두 맞혀도 통과하고 그 밖의 재료는 80% 면 통과합니다 |

</details>

<details>
<summary><b>🧰 스킬 36 개, 한 줄씩</b></summary>
<br/>

| 스킬 | 하는 일 |
|-------|--------------|
| `solve` | 의견 · 계획 질문은 5단계 방법으로 처리하고 모호한 실행 요청은 메타프롬프트로 수렴시킵니다 |
| `discuss` | 악마의 대변인 · 설득 공격 가드 · 합의 품질 지표를 갖춘 다중 에이전트 토론 |
| `experiment` | 실험 수명 주기: 설계 → dry-run → 발사 → 분석 → 정리 게이트 |
| `workflow` | 자동 생성되는 rubric 게이트가 붙은 단계별 워크플로우 설계 |
| `harness-audit` | 월간 자가 감사: 기준선 · 포인터 무결성 · 반복 결함 목록 |
| `harness-bench` | 규칙 변경의 전후 측정 도구입니다. 승인 전에 임시 브랜치에서 돌리고 자기 보고 방식입니다. 어느 지표의 평균이 차이의 표준오차 두 배보다 크게 줄어야 통과합니다. 그보다 작게 줄면 판정을 보류하고 하나라도 나빠지거나 전혀 바뀌지 않으면 실패입니다. 기록에는 2026년 10월 감사 · 2026년 11월의 고정 24문항 시트 · 2026년 12월에 상시 규칙 문장을 옮기기 전후를 문제지 두 벌(24문항 · 14문항)로 잰 것이 있습니다 |
| `learn-from-feedback` | 에이전트 실패에는 원인을 붙이고 교정과 반복 요청은 내용으로 묶습니다. 그 가운데 하나가 3의 배수에 닿으면 매니저 세션이 살펴보고 고칠지 정합니다. 사용자는 고칠 때 모델을 확정하고 월간 검토에서 유지 · 되돌림 · 고침을 정합니다 |
| `link-review` | 링크 · 논문 · 도구 이름을 주며 하네스에 넣을지 물으면 씁니다. 격리해서 읽고 이미 있음 · 앞선 결정과 충돌 · 없음으로 가릅니다. 결정이 필요한 것만 묻고 결과를 대장에 남깁니다 |
| `weight-edit` | 재학습 없는 가중치 편집(pruning · quantization · 표적 편집) 하나를 편집 전 판정 규칙이 있는 절차와 비교 표가 있는 누적 장부로 기록합니다. 기록을 보장하며 정확도 향상은 보장하지 않습니다 |
| `intent` | 비자명한 작업 전에 «왜» 문서(문제 · 결과 · 제약 · 열린 질문 · 전제)를 씁니다. 기능 커밋은 이를 인용해야 합니다. 웹 · 앱 화면 작업은 요구 설계서도 필수이며 답이나 변경이 생기면 설계서부터 고칩니다 |
| `paper-read` | 9개 출처 병렬 논문 검색 + PDF 전문 정독 + 리뷰 문서 |
| `paper` | 논문 작성: 초록 · 절 · 심사 응답 |
| `research` | 인용 검증이 붙은 심층 다중 출처 리서치 |
| `neuro-explain` | 쉬운 말 비유가 필수인 신경과학 메커니즘 인용 |
| `figure` | 논문 그림: 구조는 TikZ, 데이터는 matplotlib. main 이 실행합니다(그림 에이전트는 없습니다) |
| `confluence` | 페이지 형식 표준 · 매크로 이스케이프 노하우 · media 를 보존하는 편집 프로토콜 |
| `confluence-research-record` | 4단계 연구 노트 계층(개요 → 연 → 월 → 일) |
| `storytelling` | 연구 기록과 발표를 위한 But/therefore 서사 구조 |
| `dumbify` | 전문가용 글을 숫자는 잃지 않고 비전문가용으로 다시 씁니다 |
| `commit` | 커밋 규약 + 피드백 이력과 대조하는 기각 패턴 검사 |
| `wandb-cleanup` | 3단계 run 분류 + raw GraphQL 로 하는 workspace 가시성 처리(전역 숨김 API 는 없습니다) |
| `ckpt-cleanup` | wandb run 상태에 맞춘 KEEP/DELETE/HOLD checkpoint 분류. 삭제 스크립트는 사용자가 실행합니다 |
| `cost` | 모델별 · 에이전트별 비용 분석을 막대 차트로 그립니다 |
| `cost-reset` | 누적 비용 장부 삭제(파괴적이며 사용자가 실행합니다) |
| `graphify` | 어떤 입력이든 지속되는 지식 그래프로 바꾸고 grep 보다 먼저 질의합니다 |
| `project-init` | 새 연구 프로젝트의 뼈대 생성 |
| `quick-skill` | 새 규칙 · 스킬 · 에이전트를 빠르게 정의하며 작성 시점의 비대화 게이트가 붙습니다 |
| `setup-panels` | teammate 세션용 tmux 패널 배치 |
| `mobile-bang` | 모바일 모드에서 사용자가 `! <명령>` 한 줄을 글로 보내면 훅이 막았던 그 명령을 글 그대로 한 번 실행합니다. 훅이 사람이 친 글인지 · 바이트가 같은지 · 한 번만 쓰는지를 기계로 확인하며 push · pull · 배포 · 여러 줄 명령은 풀리지 않습니다 |
| `band-paper` | 상태 띠의 논문(정독 · 참고)을 올리고 보고 구분을 바꾸고 내립니다. 사용자가 시킬 때만 하며 내려도 문서는 지우지 않습니다 |
| `grok` | 격리된 래퍼와 전송 단계 게이트를 거치는 Grok 의 두 번째 의견 |
| `drawio-skill` | 편집 가능한 draw.io 다이어그램(가져온 것, MIT) |
| `experimental-design` | 데이터 이전의 연구 설계: 무작위화 · 블록화 · 요인 배치(가져온 것, MIT) |
| `statistical-analysis` | 검정 선택 · 가정 점검 · 효과 크기 · 보고(가져온 것, MIT) |
| `statistical-power` | 표본 크기와 검정력 계산(가져온 것, MIT) |
| `pydicom` | DICOM 데이터를 안전하게 읽고 사전 점검하며 범위가 한정된 비식별화 검토를 합니다(가져온 것, MIT) |

</details>

## 🧪 다른 하네스에서 보기 어려운 검증된 세부 사항

- 📉 **느낌이 아니라 측정**: 감사마다 상시 로드 바이트와 규칙 수를 적어 두므로 주기마다 증가가 보이고 다이어트 사이클이 이길 기준선이 생깁니다.
- 🪤 **실제로 반복되는 결함의 목록**: 감사는 실제로 문제를 일으켰던 패턴 아홉 가지를 먼저 grep 합니다. 라벨과 실체의 어긋남 · 카탈로그 비동기화 · 훅 캐시 격리 · MCP 도구 이름 변경 · 만들고 쓰지 않아 썩는 것(«실제 발화로는 도달할 수 없는 트리거 조건» 포함) · 경로 가드의 한쪽만 심링크 해석 같은 것들입니다.
- 🧹 **ML 수명 주기 정리 게이트**: 학습 주기가 끝난 뒤에 wandb run 분류(3단계 태깅 + workspace 가시성)와 checkpoint 삭제 계획(run 상태와 맞춘 KEEP/DELETE/HOLD)을 합니다. 파괴적인 단계는 항상 사용자가 직접 실행합니다.
- 🖼️ **media 를 보존하는 Confluence 편집**: 원문 그대로 받기 → 리터럴 단일 일치 치환 → 노드 수 확인의 순서이며, 본문 전체를 다시 생성하다 한 페이지의 이미지가 전부 사라진 실제 사고 뒤에 규칙으로 굳혔습니다.

## 🛠️ 사용 방법

**참고용 아키텍처** 로 읽거나 위쪽 절의 플러그인을 설치하십시오. 가져다 쓸 만한 조각은 다음과 같습니다.

1. ✂️ 제로섬 상시 로드 예산 훅(커밋 게이트 + 바이트 상한),
2. 🔍 감사 스킬과 기준선 · 이력 규율,
3. 💤 포인터 무결성 점검이 붙은 2계층 규칙 배치(상시 요약 → 필요 시 상세),
4. 📋 spawn prompt 5요소 계약(objective / output format / tools and sources / task boundary / 사용자 지시 인용 또는 링크).

경로와 식별자는 일반화되어 있습니다. 비공개 계층은 일부러 빠져 있습니다. 프로젝트 지식 · 내부 문서 양식과 그 위에 세운 골격 게이트 · 감사 이력 · 개인 메모리가 그것입니다. 이들을 가리키는 포인터 일부는 일부러 끊긴 채로 남겨 두었습니다. `scripts/confluence_patch_page.py` 는 그 게이트의 스탬프를 여전히 요구하므로 이 미러에서는 편집 적용을 거부합니다.

## 🤝 피드백

이슈와 PR 을 환영합니다. 검토한 뒤 비공개 원본에 되반영하고 여기에 다시 공개합니다. 파생 작업도 루프의 일부입니다. 이를 바탕으로 만들었다면 이슈에 링크를 남겨 주십시오. [`CONTRIBUTING.md`](CONTRIBUTING.md)를 보십시오.

## ⚖️ 라이선스

MIT. [`LICENSE`](LICENSE)를 보십시오.

<div align="center"><sub>🐍 뱀은 제 꼬리를 먹으며 스스로를 새롭게 합니다. 이 저장소도 그렇습니다.</sub></div>
