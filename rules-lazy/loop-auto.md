# Loop Auto-Trigger — 반복 실행 패턴

> **로드 시점**: 반복 루프 패턴이 필요한 작업 시작 전 (학습 모니터링 감지, /loop 호출, Ralph 트리거, G-E Loop 진입 시)
> **비용 모델**: Pro/Max 구독 토큰만 (추가 비용 없음)
> **흡수 통합**: `generator-evaluator-loop.md` 내용을 이 파일이 완전 흡수. 해당 파일 삭제됨.

---

## 3+1 loop 패턴 비교표

| 패턴 | 스킬/명령 | 페이싱 | 주요 용도 | 종료 조건 |
|------|---------|--------|---------|---------|
| **Interval `/loop`** | `/loop interval=5m` 등 | 고정 (5m / 30m / 1h) | wandb 학습 모니터링, PR 상태 babysit | 사용자 중단 또는 목표 달성 |
| **Dynamic `/loop`** | `/loop dynamic` | 자가 페이싱 (이전 결과 기반 조정) | CI 대기, deploy 점검, 비동기 작업 완료 감지 | 조건 충족 시 자동 종료 |
| **Ralph Wiggum** | `ralph-loop:ralph-loop` | qa 가 고칠 수 있는 경미한 FAIL 마다 | qa 테스트 자동 재시도, import/경로 오류 반복 수정 | PASS 또는 main 에스컬레이션 |
| **G-E Loop** | (내장 — 스킬 없음) | coder ↔ qa 메시지 교환 라운드 | coder 수정 → qa 검증 → 재수정 자동화 (호출은 main 중계) | 3회 소진 → main 에스컬레이션 |

---

## 학습 모니터링 자동 질문 패턴

아래 키워드가 감지될 때 자동으로 모니터링 여부를 질문한다:
- 파일명: `train.py`, `run_trains.py`
- 출력 패턴: `wandb run started`, `epoch begin`, `Epoch [N`, `step [N`

> 학습 와쳐(`tools/train-watcher/train-watcher.sh`)가 부착돼 있으면 ntfy·eval 이 자동이므로 폴링 모니터링은 불필요하다(`background-task.md` § 학습 와쳐 부착). 아래 선택은 고르게 하는 것이므로 결정 팝업이 우선이다(CLAUDE.md 원칙 7.5).

```
루프 학습 시작이 감지되었습니다. 지속적으로 진행 상황을 모니터링할까요?
  A) 예, 추적해주세요
  B) 끝나면 알려줄게

(A 선택 시) 추적 간격은?
  1) 5분  2) 10분  3) 30분  4) 1시간  5) 직접 입력
```

### 학습 완료 시 정리 게이트 (2026-07-20 사용자 지시)

모니터링 루프가 **학습 완료**로 종료되면(사용자 중단·오류 종료 제외), 종료 보고 말미에 wandb-cleanup·ckpt-cleanup 정리 질문을 포함한다 — 질문 형식·조건: `skills/experiment/SKILL.md` § 학습 사이클 종료 후 정리 게이트.

---

## /loop 추천 시 비용 표시 (MANDATORY)

`/loop` 또는 모니터링 추천 시 아래 4개 표를 반드시 출력한다.

### 1) Sonnet 1턴 추정 (모니터링 경량 기준 — 참고치, 이하 단가표 전부 Sonnet 가격에 묶인 참고치)

| 항목 | 수치 |
|------|------|
| Input 토큰 | ~13,000 |
| Output 토큰 | ~500 |
| API 비용 (참고) | ~$0.047 / turn |

### 2) 24시간 운영 누계

| 간격 | 일 턴수 | 일 토큰 (approx) | 일 API 비용 (참고) |
|------|--------|----------------|-----------------|
| 5분 | 288회 | ~3.9M | ~$13.5 |
| 30분 | 48회 | ~644K | ~$2.3 |
| 1시간 | 24회 | ~322K | ~$1.1 |

### 3) 구독 한도 대비

| 구독 | 5분 간격 | 30분 간격 | 1시간 간격 |
|------|--------|---------|---------|
| Pro | 한도 초과 위험 | 안전 | 안전 |
| Max 5x | 주의 필요 | 안전 | 안전 |
| Max 20x | 안전 | 안전 | 안전 |

### 4) 경고

> ⚠️ 위 수치는 모니터링 경량 턴 기준. 실제 작업 복잡도에 따라 +50~300% 증가 가능.
> 학습 로그 분석, 에러 진단, coder 소집이 포함되면 토큰 소비가 크게 증가할 수 있음.

---

## G-E Loop 자동 진입 조건

사용자가 Ralph 를 명시했거나 qa 직접 수정 범위의 경미한 FAIL 이면 G-E 대상이 아니다(§ G-E ↔ Ralph 우선순위 1 · 2번). 그 밖의 FAIL 은 아래 조건 **모두** 충족 시 G-E 루프에 자동 진입한다:

| 조건 | 기준 |
|------|------|
| FAIL 위치 명확 | `{파일}:{라인}` 단위로 특정 가능 |
| FAIL 원인 명확 | 단일 지점 수정으로 해결 가능 (아키텍처 변경 ❌) |
| 재시도 3회 미소진 | 동일 파일·함수 기준 |
| 동일 원인 < 2회 연속 | 무한 루프 방지 |

> **이중 카운터 (병행)**: 같은 함수 재시도 상한 3회(원인 불문) + 동일 원인 2회 연속 시 **조기** 에스컬레이션 — 후자는 상한이 아니라 조기 종료 조건. coder.md·qa.md의 동일 서술과 한 설계다. (Ralph 루프의 동일 원인 3회 기준과는 별개 루프)
> **3회와 2회의 구분**: 3회는 이 절의 단일 지점 수정 반복이다. 결합도 높은 구현의 검수 반송은 두 번 뒤에도 FAIL 이면 사용자에게 보고한다(`rules/model-assignment.md` § 구현 갈래 «검수»).

미충족 시 → main 에스컬레이션 (자동 재시도 ❌)

---

## G-E ↔ Ralph 우선순위

FAIL 발생 시 아래 순서로 판단:

| 우선순위 | 조건 | 처리 |
|--------|------|------|
| 1 | 사용자가 Ralph 명시 (사용자 최신 명시 지시) | Ralph 루프 (`ralph-loop:ralph-loop`) |
| 2 | qa 직접 수정 범위의 경미한 FAIL (`qa-process.md` § 기존 qa 직접 수정 범위) | qa 가 스스로 고치고 다시 검증한다. 되풀이해 돌리는 것이 Ralph 이며 5-Gate(`qa-process.md` § Ralph Wiggum 루프)를 통과해야 한다. 통과하지 못하면 main 에스컬레이션 |
| 3 | 그 밖이고 G-E 자동 진입 조건 **모두** 충족 (위치 · 원인이 분명한 단일 지점) | G-E 루프 (coder 가 고치고 qa 가 재검증) |
| 4 | 그 밖 | main 에스컬레이션 |

G-E 3회 실패 뒤에는 main 에스컬레이션이며 저절로 Ralph 로 넘어가지 않는다. main 의 보고를 받은 사용자가 Ralph 로 정하면 1번이다.

**횟수**: max cycle(`qa-process.md` § 종료 조건 선택지, 기본 5)은 Ralph 를 포함한 검증 전체의 상한이다. 같은 함수 3회는 G-E 의 고침에만 걸린다. Ralph 에는 같은 함수 횟수를 걸지 않고 같은 원인 3회에서 멈춘다(`qa-process.md` § 동일 실패 패턴 감지). Ralph 루프 도중에 coder 에 맡긴 고침은 G-E 가 아니라 Ralph 로 센다.

---

## 호출 명령

```bash
# Interval 루프 (5분 간격)
/loop interval=5m target="wandb 학습 모니터링"

# Dynamic 루프 (자가 페이싱)
/loop dynamic target="CI 완료 감지"

# Ralph Wiggum 루프 (아래는 플러그인 스킬 이름이다. 사용자 입력은 /ralph-loop 래퍼 command, qa 자율 진입은 5-Gate 통과 후)
# 프롬프트가 없으면 오류로 끝나고 --max-iterations 가 없으면 상한이 없다
ralph-loop:ralph-loop "<프롬프트>" --max-iterations N

# G-E Loop (자동 진입 — 별도 명령 없음)
# § G-E ↔ Ralph 우선순위 3번의 qa FAIL 보고를 받은 main 이 coder 를 다시 spawn 해 G-E Loop 진입
# (subagent 는 Agent 도구가 없어 coder·qa 호출은 main 이 번갈아 중계한다)
```

---

## G-E Loop 흐름도

```
[main 요청]   ※ 아래 coder·qa·scout 호출은 전부 main 이 번갈아 spawn 한다(subagent 는 서로 못 부름)
  ↓
[scout 정찰] → 파일 목록·라인 정보
  ↓
[coder] 수정 적용 → "수정 완료" 보고
  ↓
[scout QA정찰] → 영향 범위
  ↓
[qa Evaluator] 검증
  ├─ PASS → main 보고 (루프 종료)
  └─ FAIL → (경미한 FAIL 은 qa 가 직접 수정) 그 밖은 "Evaluator Feedback" 섹션 + 구체 수정 지시 출력
                ↓
              [coder Generator] 재시도 (직접 Edit)
                ↓
              [qa Evaluator] 재검증
                ↓
              ↑ 최대 3회 반복 ↑
                ↓
              3회 소진 → main 에스컬레이션 (저절로 Ralph Wiggum 으로 넘어가지 않는다)
```

---

## main 에스컬레이션 형식

G-E Loop 종료 시 (3회 소진 또는 조건 미충족):

```
⚠️ G-E Loop 종료 (자동 해결 실패):
- 파일: {파일}:{함수}
- 시도 횟수: N/3
- 최종 FAIL 원인: {요약}
- 권장 조치: {예: 아키텍처 변경, 사용자 결정 필요(Ralph Wiggum 전환 포함)}
```

---

## 토큰 영향

| 항목 | 추정 |
|------|------|
| G-E Loop 1회 — Evaluator Feedback 출력 | ~+200자 |
| G-E Loop 1회 — Generator 재시도 응답 | ~+150자 |
| 평균 1.5회 반복 시 추가 토큰 | ~+500자 |
| 효과 | 사용자 수동 에스컬레이션 빈도 감소 |

---

## G-E vs Ralph 비교

| 항목 | Ralph Wiggum | Generator-Evaluator |
|------|-------------|---------------------|
| 트리거 | 사용자 명시, 또는 qa 직접 수정 범위의 경미한 FAIL 을 되풀이해 고침 (§ G-E ↔ Ralph 우선순위) | 검증 결과 + 구체 수정 지시 (위치 · 원인이 분명한 단일 지점) |
| 정밀도 | 낮음 (시도 위주) | 높음 (피드백 기반) |
| 횟수 제한 | max cycle (사용자 설정), 같은 원인 3회에서 중단 | 같은 함수 3회, max cycle 안에서 (§ G-E ↔ Ralph 우선순위 «횟수») |
| Mem0 source | `qa-ralph` | `generator-evaluator` |
| 카테고리 | `code_pattern` | `code_pattern` |

G-E 3회 실패 시 → main 에스컬레이션. 저절로 Ralph Wiggum 으로 넘어가지 않는다(Ralph 를 쓰는 때: § G-E ↔ Ralph 우선순위).
