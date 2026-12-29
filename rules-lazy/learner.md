# 행동 교정 → 규칙 업데이트 제안 (Learner)

> **로드 시점**: 사용자 교정 감지 시 (`memory-write.md`에서 참조)
> **목적**: 사용자 교정을 feedback.md 기록에서 그치지 않고, 반복적·전역적 패턴은 실제 rules 파일 수정까지 자동 제안한다.
> **OMC learner 기능 흡수** — Oh-my-claudecode의 learner가 하던 역할을 현재 구조에 통합

## 규칙 업데이트 제안 트리거 (아래 중 하나라도 해당 시)

| 조건 | 예시 |
|------|------|
| 같은 교정의 계열이 **3의 배수**에 닿아 `[피드백 계열 물음]` 이 왔거나 월간 보고 중임(정본 `skills/learn-from-feedback/SKILL.md` § 계열 물음 · § 월간 보고) | "또 요약 달았네" 가 세 번째로 쌓임 |
| 사용자가 "앞으로는", "매번", "항상", "다시는" 사용 | "앞으로는 표를 먼저 보여줘" |
| 교정 내용이 특정 프로젝트가 아닌 **전역 행동**에 해당 | 말투, 응답 형식, 도구 선택 습관 |
| 교정이 기존 rules 파일 내용과 **명시적으로 충돌** | "qa-process.md에 있는 방식이 틀렸어" |
| **중립적 반복 패턴** — 동일 요청·작업방식·발화(교정 아님, T40 연계)의 계열이 위와 같은 때에 닿음 | "매번 '토큰 점검해'", 특정 작업 순서 반복 |

### § Mem0 크로스 세션 교정 감지

사용자 교정 발생 시 저장 및 반복 여부 자동 확인 → `mem0-auto.md` T12 참조
- 저장 후 유사 교정 검색은 앞선 사례를 보려는 것이다. 검색 건수로 제안을 띄우지 않고 아래 § 제안 흐름 1번대로 기록한다
- 제안은 위 표의 때에만 한다

## 제안 흐름

원인 · 계열의 3의 배수 물음과 월간 보고는 이 흐름을 쓰지 않고 `skills/learn-from-feedback/SKILL.md` § 계열 물음 · § 월간 보고의 절차를 따른다. 아래는 위 표의 나머지 조건으로 1회에도 제안할 때의 흐름이다.

```
1. 교정 감지 → short-term/decisions.md에 즉시 기록하고 long-term/feedback.md로는 `rules-lazy/memory-promotion.md` 대로 승격 + `task_input`(현재 작업 요약) 및 `ruleset_sha`(`git -C ~/.claude rev-parse --short HEAD`, 실패 시 'nogit') 함께 캡처 → T12 전방계측 (regression suite 구축용)
2. Learner 트리거 조건 해당 여부 판단
3. 해당하면 → [Tier-1 prefilter] `harness-bench.sh gate {벤치ID}` 호출:
     - exit 0 (Pareto strict improvement): **현재는 step 4(사용자 승인)로 직접 연결** (Tier-2 blind gate 자동 활성화는 P2 — 아래 참조)
     - exit 1 (동점·악화): 사용자에게 묻지 않고 reject buffer로 → §거절 기록 흐름 진행
     - exit 2 (잠정 n<3·사이클 흔들림 폭 안의 개선·metric 누락): REJECT 아님. 레지스트리 상태를 `pending-bench`로 갱신하고 사이클을 더 쌓은 뒤 재판정한다(정본 상태열: `pending`(훅 기록)→`pending-bench`→`pending-approval`→`accepted|rejected`, `skills/learn-from-feedback/SKILL.md` § 채택 게이트)
   ※ Tier-2 blind gate: 비활성(P2), 부록 참조. **현재 운영**: Tier-1 통과 후보는 step 4 **사용자 승인**이 곧 게이트.
4. (Tier-1 통과 후) 사용자에게 규칙 업데이트 제안:

   📝 규칙 업데이트 제안 (Learner):
   | 항목 | 내용 |
   |------|------|
   | 교정 내용 | "[교정 요약 1줄]" |
   | 영향 범위 | 전역 행동 / 특정 에이전트 / 특정 규칙 |
   | 수정 대상 파일 | CLAUDE.md / rules/[파일명].md |
   | 제안 변경 | [기존 규칙 → 새 규칙 diff 요약] |

   rules 파일을 업데이트할까요? (Y/N/내용 수정 후 적용. 고르게 하는 것이므로 결정 팝업이 우선이고,
   매니저 세션이면 승인 선택지를 `확정:` 으로 시작한다)

5. 사용자 승인 → 하네스 매니저 세션이면 `확정:` 답 아래에서 해당 rules 파일 직접 Edit. 그 밖의 세션은 하네스에 쓸 수 없으므로
   ListAgents 로 `[Harness] Manager` 를 확인해 제안을 SendMessage 로 넘기고, 매니저가 자기 계획 확정을 받아 반영한다
   (매니저 세션이 없으면 제안을 최종 보고에 남긴다)
6. 사용자 거부 → 규칙 변경 없음. § 거절 기록 (Mem0) 대로 남긴다
```

## 반복 패턴 → 산출물 3택 (T40 연계 — 자가진화 확장)

> 교정이 아닌 **중립적 반복 패턴**(T40)이 3회+ 누적되면, 룰뿐 아니라 **스킬화/편입**도 후보로 제안한다.

| 패턴 성격 | 대상 .md | 처리 |
|----------|---------|------|
| 전역 행동(말투·형식·보고) | **CLAUDE.md** | 필수 규칙 보강 제안 |
| 라우팅·전처리·모델배정 | **rules/** | 해당 룰 파일 Edit 제안 |
| 특정 에이전트 약점·행동 (T41) | **agents/{name}.md** | 해당 에이전트 회피 가이드 추가 |
| 재사용 절차·명령 묶음 | **스킬 신설/편입** | `/quick-skill` 또는 기존 SKILL.md |
| 상세 규칙·템플릿 | **rules-lazy/** | 해당 lazy 파일 Edit |
| 같은 입력이면 같은 결과여야 하는 점검·대조·집계·절차 | **검사 스크립트** | `scripts/` 에 스크립트 + 시험, 룰·스킬은 호출 명령만 |

> 제목의 «3택» 은 종전 이름이고 다른 문서가 이 제목을 가리켜 두었다. 지금 산출물 후보는 위 표의 6행이다.

> **검사가 먼저 (2026-11-24 사용자 지시)**: 교정을 규칙 문장으로 더하기 전에 결정적 검사(스크립트 · 훅 · 시험)로 바꿀 수 있는지 먼저 판정한다. 바꿀 수 있으면 검사가 먼저다. 근거: 사용자 지시와 Anthropic 글 «A real guardrail needs to be deterministic» (Steering Claude Code, 2026-06-18).

> "자가진화"는 스킬뿐 아니라 **모든 하네스 .md**(rule/agent/CLAUDE.md/rules-lazy)를 대상으로 한다. 모호 시 후보 2~3개 제시 후 사용자 선택.

제안 형식에 "산출물 유형(룰/스킬신설/편입/검사 스크립트)" 행을 포함하고, 모호 시 2~3 후보를 제시해 사용자가 선택한다. 채택 게이트(harness-bench Tier-1 → blind A/B)는 룰과 동일하게 적용 — **단 Tier-2 blind 자동활성은 P2 미활성, 현재는 Tier-1 통과 후 사용자 승인** (§ 제안 흐름 상태 참조).

### 감지 파이프라인 (3층 — "어떻게 반복을 알아채나")
1. **수집(로컬, 토큰 0)**: UserPromptSubmit hook → `scripts/prompt-log.sh` → `_evolve/prompts.jsonl`에 매 프롬프트 적재
2. **빈도(로컬, 토큰 0)**: `scripts/pattern-detect.sh` → 정규화 후 반복 표면 1차 후보
3. **의미+영속(mem0 보강)**: learn-from-feedback이 1차 후보를 LLM 의미 묶음(표면 다른 같은 의도 통합) → **mem0 T40 저장**(머신·세션 넘어 누적). 로컬 로그의 휘발성·머신별 한계를 mem0가 보강.
> 3회 판정은 Mem0 가 아니라 후보 대장과 계열 등록부로 센다(`skills/learn-from-feedback/SKILL.md` § 실행 순서 4). Mem0 T40 은 다른 서버에서 본 같은 패턴을 찾아보는 참고 이력이다.

## feedback.md 기록 vs 규칙 업데이트 구분 기준

| 기준 | feedback.md 기록만 | rules 파일 업데이트 제안 |
|------|-------------------|------------------------|
| 적용 범위 | 이 프로젝트/맥락에서만 | 모든 대화·프로젝트에서 |
| 빈도 | 1회 교정 | 반복 교정 또는 "앞으로는" 발언 |
| 기존 규칙 | 관련 규칙 없음 | 기존 규칙과 충돌하거나 보완 필요 |
| 예시 | "이 실험에서는 wandb 꺼줘" | "응답 끝에 요약 절대 하지 마" |

## 금지 사항
- 사용자의 확정 없이 rules 파일 수정(계열 물음에서는 조치 한 줄을 보인 모델 팝업의 «확정» 답이 그 확정이다)
- 1회 교정만으로 즉시 규칙 수정 제안 (트리거 조건 미충족 시 § 제안 흐름 1번의 기록으로 갈음)
- CLAUDE.md 필수 규칙 번호(1~14) 삭제 또는 의미 훼손

## 자동 패턴 분석 (Auto Pattern Detection — MANDATORY)

> **목적**: 되풀이된 교정 패턴에서 룰 후보를 만든다. 횟수는 위 § 감지 파이프라인의 끝 줄대로 세고, Mem0 feedback 카테고리는 앞선 사례를 모으는 데만 쓴다.
> **트리거**: 원인(원인 표 밖의 것은 그 계열) 횟수의 3의 배수 물음 · 원인을 안 붙인 새 실패 3건(사용자에게 묻지 않음) · 월간 검토 시점(상태 띠가 고른 한 세션) 또는 명시적 호출(`/learn-from-feedback`). 세션 시작(`mem0-auto.md` T03)에는 일간 보고가 없다. `FEEDBACK_FAMILY_TODO` 줄을 받은 한 세션만 계열 묶기 · 첫 요약을 사용자 보고 없이 한다(2026-12-08 개정 1. `skills/learn-from-feedback/SKILL.md` § 계열 묶기와 첫 요약 · § 계열 물음). 「세션 종료 hook(Stop)」은 셸이라 LLM 미실행이므로 트리거가 아니다(`skills/learn-from-feedback/SKILL.md` 머리의 트리거 줄).

### 트리거 조건
- 같은 원인(에이전트 실패, 원인 표의 건수로 세고 서로 다른 일 2곳 이상일 때)이나 같은 계열(교정 · 반복 요청 등 원인 표 밖의 것)의 횟수가 3 · 6 · 9 …회가 됨(배수마다 한 번 묻고 오를수록 제재안이 강해진다. 원인은 월간 검토 뒤에도 이어서 세고(월간 보고에서 고친 원인만 0 부터: 그 스킬 § 월간 보고 4단계) 그 밖의 계열은 월간 검토 뒤부터 센다): `skills/learn-from-feedback/SKILL.md` § 계열 물음 · § 원인 붙이기. 30일 무판정 경보(`CANDIDATES_UNJUDGED_30D`)는 2026-12-08 개정 1 로 없앴다
- 월간 검토 시점(마지막 월간 보고를 마친 날짜보다 뒤에 처음 오는 «그달의 마지막 금요일» 15:00, 상태 띠의 카운트와 한 세션의 물음 창): `skills/learn-from-feedback/SKILL.md` § 월간 보고
- 사용자가 `/learn-from-feedback` 직접 호출

### 만료 시계 표 (정본, 2026-10-17)

다른 파일은 이 표를 가리키고 복제하지 않는다.

| 시계 | 기간 | 하는 일 | 집행 지점 |
|---|---|---|---|
| 후보 자동 만료 | 90일 | 생성일이 90일 넘은 `pending`(보호 note 없음. `kw=`·`effect:quiet` 기계 비고는 보호 아님, `effect:recurred` 행과 이번 달의 T41 월별 집계 행은 만료 제외)을 `expired` 로 닫는다. 삭제 없음. 만료된 후보는 생성일 120일(만료 90일 + 30일)까지 중복으로 막힌다(기한은 2026-12-08 7→30일, 2026-12-24 30→90일) | `harness-usage-check.sh` 가 SessionStart 에 `candidates-append.sh expire --older-than-days 90` 호출 |
| 교차검증 신선도 | 7일 | 마지막 `일치` 행이 7일을 넘으면 `stale`. 7일 초과면 `--auto` 를 백그라운드로 실행 | `agent-crosscheck.sh latest` · `harness-usage-check.sh` |
| T41 효과 관찰 | 14일 | 미결 T41 후보 note 에 `effect:quiet n_spawn=X` 또는 `effect:recurred k=Y` 를 쓴다(월별 집계 행은 요약의 `×N` 이 재발 횟수라 쓰지 않는다). 판정은 사람 | `harness-usage-check.sh` (미결 T41 후보가 있으면 하루 1회) |
| 벤치 지연 | 14일 | 규칙 변경 첫 커밋 뒤 14일 동안 bench 가 없으면 `BENCH_PENDING` | `harness-usage-check.sh` |
| 감사 | 30일 | 마지막 감사 뒤 30일이면 `AUDIT_STALE` | `harness-usage-check.sh` |

- **후보 «보류»**: 상태 어휘가 아니다. `pending` 행의 사람 비고 `hold: <사유>` 이며 90일 만료 보호를 받는다.
- **`accepted`**: 뜻은 «판정 채택» 이다. 규칙·에이전트 파일에 반영됐다는 증명은 비고 `commit=<해시>` 로 한다(해시 없는 accepted 는 아직 반영 증명이 없다).
- **쓰기 범위**: learner·후보 대장 쓰기는 하네스 안에서만 하며, learner 기록 한정으로 scope-gate 의 전원 허용은 `_evolve/quiz/` 뿐이다(전원 허용 폴더 전체는 `scripts/scope-gate.sh` 헤더. 대장 파일은 스크립트 전용, 그 밖의 하네스 경로는 `[Harness] Manager` 세션 전용).

### 분석 흐름

```
1. Mem0 search_memories(query="[프로젝트] feedback 교정", filters={"metadata": {"category": "feedback"}}, limit=50)
   ※ limit=50은 `mem0-auto.md` §1.3 기본 limit=5의 **의도적 예외** — 패턴 마이닝은 코퍼스 전량이 필요하다
2. 시간 순 정렬 → 키워드 클러스터링 (간이 — 동의어/유사 표현 묶음)
3. 후보 대장과 계열 등록부(`~/.claude/scripts/feedback_family.py status`)의 횟수가 3회 이상인 교정 패턴 고르기 (예: "한글 보고 누락", "재질문 형식 위반", "추측 실행"). Mem0 검색 건수로 세지 않는다
4. 각 패턴별 룰 후보 생성 (위치·텍스트 초안 제안). 산출물은 룰·스킬·**검사 스크립트** 중 고르고, 결정적 검사(스크립트·훅·시험)로 바꿀 수 있으면 검사를 먼저 제안한다(§ 반복 패턴 → 산출물 3택)
5. 사용자 승인 형식으로 글을 만든다 (아래 § 룰 후보 출력 형식). 보이는 것은 § 제안 흐름 3번의 Tier-1 뒤다 (3의 배수 물음 · 월간 보고는 그 절차대로)
```

### 룰 후보 출력 형식 (MANDATORY)

```
🔍 패턴 발견 (피드백 분석 결과):

| # | 패턴 | 횟수(대장 · 등록부) | 첫 발견 | 최근 발견 |
|---|------|----------|--------|--------|
| 1 | "{교정 내용 요약}" | N회 | YYYY-MM-DD | YYYY-MM-DD |

📌 룰 후보:
- 적용 위치: {파일 경로} (예: rules/prompt-routing.md Step 1)
- 추가 텍스트:
  ```
  {3~5줄 텍스트 초안}
  ```
- 영향 범위: always-loaded / lazy / agent spawn 시
- 추정 토큰: +N줄

이 룰을 추가할까요? (Y / 수정 / N)
```

> 위 Y/N 질문은 결정 팝업이 우선이다(CLAUDE.md 원칙 7.5).

### 사용자 승인 후 처리
- **Y** → § 제안 흐름 5번대로 적절한 파일에 반영한 뒤 사용자 보고. **승격 산출물(룰·스킬)에는 근거 실측 사례 포인터(knowledge/·decisions.md·mem0 항목) 1줄을 유지**한다 — 경험을 규칙으로 증류할 때 원 사례를 버리면 손실 병목(lossy abstraction)으로 규칙이 원 경험보다 못해지는 실측(SkillEvolBench arXiv 2605.24117, 2026-08-18 검증)
- **수정** → 사용자 텍스트를 반영한 뒤 위 **Y** 와 같이 처리
- **N** → Mem0에 거절 기록

### 거절 기록 (Mem0)
거절된 룰 후보는 그 계열의 다음 3의 배수 물음이나 월간 보고가 오면 다시 묻고, 그 전에는 다시 제안하지 않는다(`skills/learn-from-feedback/SKILL.md` § 안전장치):
```
add_memory(
  text="[YYYY-MM-DD] [claude-global] 룰 후보 거절: {패턴 요약}. proxy_drop: attempts_delta={A_ATT-B_ATT} interventions_delta={A_INT-B_INT} qa_fail_delta={A_QAF-B_QAF}",
  metadata={"category": "feedback", "source": "learner-rejection", "proxy_drop": "{게이트 metric 악화폭 합산}"}
)
```
`proxy_drop` 필드: 게이트 대상 metric(attempts/interventions/qa_fail)의 악화폭을 정량 기록한다(다시 물을 때 앞선 결과로 본다).

### Tier-2 (QUARANTINED, P2 미활성)
Kill Switch 점검(T3.2)과 Zero-Sum 토큰 예산 점검(T3.3)은 실행 순서에서 빠져 있다. 본문은 아래 «부록: 비활성 절차» 로 옮겼다.

### 안전장치 (MANDATORY)
- 사용자의 확정 없이 고치지 않는다. 계열 물음에서는 조치 한 줄을 보인 모델 팝업의 «확정» 답이 그 확정이다(Tier-2 blind 선택도 곧 확정이므로 무인 자동수정 아님)
- 룰 위치 모호 시 후보 위치 2~3개 제시 후 사용자 선택
- 분석 결과 0건 시 — 알림 없이 종료

---

## 부록: 비활성 절차

### Tier-2 blind gate 상태 (2026-07-17, 단일 상태 출처)

`regression-blind.sh`는 **QUARANTINED**: blind-by-construction 아님(verdict가 정답 키를 판정자 입력에서 읽음 + trial 순서 셔플 없음, 스크립트 헤더에 재설계 요건 명시). learner 자동 연결 **P2 미활성**. **현재 운영**: Tier-1 통과 후보는 step 4 **사용자 승인**이 곧 게이트이며 Tier-2 스크립트는 미사용이다.

### G5 Kill Switch 점검 (T3.2 — QUARANTINED, 지금은 실행하지 않음)

P2 미활성(QUARANTINED). 예산은 `ci-gate-commit.sh` 75,000B가 측정만 하고 초과는 경고로 알린다(2026-10-01).
지금은 실행하지 않는다(정본: `skills/learn-from-feedback/SKILL.md` § 부록: 비활성 절차). 다시 켜면 아래를 쓴다(자동 롤백 없음 — 판정/제안만):

```
# history_tsv: week<TAB>blind_win_rate<TAB>regression_count (주 단위 누적)
harness-evolve.sh killswitch <history_tsv>
```

- **exit 1 (ROLLBACK 판정)** → 사용자에게 이전 ruleset_sha로의 롤백을 **제안**
  - 실제 롤백은 사용자가 직접 수행: `git -C ~/.claude checkout <sha> -- .`
  - 자동 적용 없음 (불변식 1)
- **exit 2 (INSUFFICIENT)** → 데이터 2주 미만, 충분한 데이터 축적 후 재점검
- **exit 0 (OK)** → 현재 룰셋 유지

### (보류) Zero-Sum 토큰 예산 점검 (T3.3)

P2 미활성(QUARANTINED). 예산은 `ci-gate-commit.sh` 75,000B가 측정만 하고 초과는 경고로 알린다(2026-10-01, 커밋을 막지 않는다).
룰 후보 제안 전 토큰 예산을 확인한다 (자동 제거 없음 — 판정/제안만):

```
# budget_tokens: 허용 토큰 수 / candidate_file: 추가 후보 룰 파일 / rule_file...: 현재 룰 파일 목록
harness-evolve.sh zerosum <budget_tokens> <candidate_file> <rule_file...>
```

- **exit 1 (예산 초과)** → 초과량·제거 권장량 출력 후 사용자에게 제거/병합 후보 제시
  - 제거 대상 자동 선정 없음 — 사용자가 직접 결정 (불변식 1)
  - **예산 위기 반복 시** (여유 < 1,000B): `skills/harness-audit/SKILL.md` § Step 1.5 다이어트 사이클 단독 실행으로 라우팅 (2026-07-28 사용자 결정 C, 임계는 08-10 한도 상향에 비례 재보정)
- **exit 0 (예산 이하)** → 룰 추가 가능 (Tier-1 통과 → 현재는 사용자 승인; Tier-2 자동 blind은 P2 미활성 — § 제안 흐름)
