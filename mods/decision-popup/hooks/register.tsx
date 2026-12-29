import { atom, read, update } from 'claude-code'
import type { Register } from 'claude-code'

import type { DecisionExperiment, DecisionItem, DecisionRequest, FormCell, FormColumn, FormDetail, FormField, FormRef, FormRequest, FormValue, ReviewFamilies, ReviewPending, ReviewSession, ReviewStatus, ReviewUnit, ReviewView } from '../types'

// 결정 팝업: 모델이 결정 항목을 넘기면 대화창처럼 포커스를 잡는 pane 을 연다.
// 항목마다 한 페이지, 숫자키로 고르면 다음 항목으로 넘어가고, 마지막 요약 페이지에서
// «확인»을 누르면 고른 값이 이 세션에 새 메시지로 들어간다(확인 전에는 아무것도 보내지 않는다).
// 확정하지 않고 닫으면 «확정하지 않고 닫음»만 알린다.
// 항목 페이지 차례(2026-12-08 사용자 결정, intent/2026-12-08-decision-popup-tabs-form-screen.md 성공 기준 1 · 2, 디자인 허가 판 5):
// 제목 → 탭 줄(«선택» · «예시» · «용어 N», experiments 가 있으면 «실험 N») → 고른 탭의 본문 → 장단점 표(어느 탭에서나 맨 아래, 강조 줄에 배경색) → 이동 줄.
// 용어가 있는 항목의 용어 탭은 한 번 열 때까지 바탕색으로 칠한다(같은 의뢰서 개정 4). 기억은 창마다 새로 시작하고, 항목이 붙거나 /decision 으로 다시 열면 이어진다.
// 앞선 지시(prior, 같은 개정): 모델이 넘기는 항목마다 필수이고 관련된 사용자 원문을 « » 안에 옮긴 글이거나 «없음» 으로 시작하는 글이다. 아니면 창을 띄우지 않는다.
// mod 가 만드는 정리 질문에는 이 칸이 없다.
// 계획 확인 양식도 맨 위 칸 prior 가 필수, 일반 양식은 선택이고 안내 글 아래에 보인다. 답 글과 닫힘 글에는 싣지 않는다(그 글을 읽는 검사가 모델 글을 사용자 답으로 읽지 않게).
// 선택 탭 = 앞선 지시 · 문제(문단마다 한 줄) · 번호 선택지 · «직접 입력» 칸, 예시 탭 = «예시(문제)» 와 들여 쓴 «선택지별 예시»(강조 줄에 배경색),
// 강조 줄(같은 의뢰서 개정 2 개-7): 키보드 커서(ui.focus)가 이 항목의 선택지 버튼에 있으면 그 선택지 줄, 커서가 선택지 밖이면 고른 선택지 줄, 고른 것도 없으면 없음.
// 이미 답한 항목에서 다시 고르면(단축키 포함) 강조도 누른 선택지로 옮기고, 그 뒤 커서를 옮기면 다시 커서를 따른다.
// 처음 고르면 바로 다음 항목으로 넘어가 고른 줄 강조는 볼 틈이 없어서 고르기 전 커서 기준으로 바꿨다. 선택지의 ● · ○ 와 primary 는 종전대로 고른 것을 가리킨다.
// 포인터는 엔진의 올려놓기 묶음(hover.scope)으로 선택지와 그 줄이 함께 밝아진다(엔진이 칠하고 훅은 돌지 않는다).
// 용어 탭 = 용어 | 설명 표(없으면 «용어 없음»), 실험 탭 = 실험 정리 표. 표는 머리 아래와 행 사이마다 가로 구분선(2026-10-28 사용자 지시).
// 탭은 페이지를 넘기면 «선택» 으로 돌아간다. 처음 고르는 항목은 고르면 다음 항목으로 넘어가고, 이미 답이 있는 항목에서 다시 고르면
// 그 페이지에 남아 강조 줄이 따라 바뀐다(첫 답의 숫자키 흐름은 그대로 두고 «바꿀 때마다 줄 색이 바뀐다» 를 보이게 한 절충).
// 선택지 상한은 5개(같은 의뢰서 성공 기준 4). 6개는 거부한다.
//
// 양식 화면(같은 의뢰서 성공 기준 5 ~ 8, 도구 mcp__decision-popup__form): 칸 목록(줄 묶음 · 하나 고르기 · 여러 개 고르기 · 숫자 · 글 입력 ·
// 본문 미리보기)과 버튼 이름을 받아 한 화면에 그린다. 버튼을 누르는 순간 «[양식 팝업 확인] 제목» 머리와 «- 누른 버튼: 이름» · «- 적은 글: 없음 | 있음(N칸)»,
// 보이는 칸마다 한 줄을 한 번에 보낸다. 모든 글은 한 줄로 눌러 적어(clean) 칸 이름 · 값 · 사용자 글로는 줄을 꾸밀 수 없다.
// 계획 확인 꼴(kind: plan)만 머리 바로 다음 줄에 자리 고정 표시 «- 양식 꼴: 계획 확인» 을 쓴다(2026-12-08 1차 검수 반송 결정 B).
// scripts/plan-confirm-gate.py 는 출처(이 mod) · 첫 줄 머리 · 둘째 줄 표시 · 셋째 줄 누른 버튼이 PLAN_BUTTONS[0] 와 정확히 같음 · 넷째 줄 «적은 글: 없음» 이
// 모두 맞을 때만 확정으로 친다. 일반 양식은 버튼 이름이 «확정:» 으로 시작하면 입력을 거부하고, 그 답은 확정이 아니다.
// «적은 글» 은 보이는 글 입력 칸 가운데 값이 처음 값과 달라진 칸 수이고, 그 칸 줄은 결정 팝업처럼 «직접 입력) 글» 로 적는다.
// 계획 확인 꼴은 계획 목록 하나에 선택지마다 육하원칙 여섯 칸과 예시가 있어야 하고, 버튼과 «고칠 곳» 글 칸은 mod 가 정한다.
// 계획 목록은 체크 버튼(f-<칸>-c<i>)과 이름 버튼(f-<칸>-n<i>)으로 나뉜다. 이름을 누르거나 커서(ui.focus, 엔진 타입 선언의 «Fires before a site's focus ring
// moves: the person's Tab, arrows or click»)가 둘 가운데 하나에 오면 아래 설명이 그 계획으로 바뀌고, 체크는 체크 버튼으로만 바뀐다.
// 양식의 동작 버튼에는 숫자 단축키를 두지 않는다(글을 치는 도중 양식이 뜨면 숫자 하나로 확정되는 길을 막는다, 결정 C).
// 참고 문서(refs, 같은 의뢰서 개정 3): 있으면 제목 아래 탭 줄 «양식» · «참고 문서 N»(단축키 없음)을 두고 늘 «양식» 탭으로 연다. 참고 문서 탭은 문서마다
// 경로 줄 하나와 한 단계 들여 쓴 «무엇을» · «어떻게» · «왜» 세 줄이고, 버튼 줄은 두 탭 모두에 보인다. 참고 문서는 답 글에 싣지 않는다. 없으면 화면은 종전과 같다.
// 한 번에 하나만 연다: 답이 안 온 결정 팝업이나 양식이 있으면 새 양식을 거부하고, 열린 양식이 있으면 결정 팝업도 거부한다(덧붙이지 않는다).
// 양식 답은 그릴 주체 사전 차단의 «팝업 답» 으로 치지 않는다(그 차단과의 연결은 범위 밖, 의뢰서 «범위 밖»).
//
// 모바일 아티팩트 정리 질문(같은 의뢰서 성공 기준 9 · 2026-12-08 1차 검수 반송 결정 A): 모바일 모드가 켜진 동안 main 이 Artifact 로 게시하면
// <HOME>/.claude/_usage/decision-popup/mobile-artifacts/<세션 id> 에 «현지 날짜 · 주소 · 제목» 한 줄을 적는다. /mobile-mode 로 끄는 순간
// (입력창 명령이든, 띠의 📱 버튼처럼 다른 mod 가 인자 없이 $.command.run 으로 부르든) 기록이 있으면 mod 가 모델을 거치지 않고 결정 화면에
// «모바일 모드에서 만든 아티팩트 정리» 를 띄운다. 오래된 것부터 최대 CLEANUP_MAX 개를 항목 하나씩(선택지 «지움» · «둠»)으로 싣고, 답이 오지 않은
// 결정 팝업이 있으면 그 뒤 페이지로 붙인다(합계 MAX_ITEMS 까지). 기록은 그 팝업의 답이 확정될 때 답에 실린 줄만 지우고, 창을 못 열었거나(양식이 열림 ·
// 놓이지 못함) 사용자가 닫으면 그대로 두어 다음 끄기에 다시 묻는다(«지움» · «둠» 을 가리지 않음). mod 는 아티팩트를 지우지 않는다(답을 받은 main 이 건마다
// 확인을 거쳐 지운다). 선택지에 «확정:» 접두를 두지 않으므로 이 답은 계획 확정이 아니다. 기록은 세션마다 MOBILE_ARTIFACT_MAX 줄까지라 그 뒤의 게시는
// 기록되지 않고 정리 질문에도 오르지 않는다. 항목 제목의 아티팩트 제목은 반각 «:» · «)» 를 전각 «：» · «）» 로 바꿔 싣는다(답 줄이 차단의 답 구간이나
// 사용자 직접 입력으로 읽히지 않게).
// 정리 항목만 담긴 팝업의 확정은 그릴 주체 사전 차단의 «팝업 답» 으로 치지 않는다(사람 글 판정은 그대로). 띠 버튼(mods/harness-mod)은 명령 출력에
// ARTIFACT_DELETE_PENDING 이 있을 때만 toast 하므로, 정리 질문은 명령 출력이 아니라 팝업으로만 전한다.
// 명령 출력은 이 서버 기록에서 type system · subtype local_command 줄로 남기도 하고 출처 없는 user 줄로 남기도 했다(2026-12-08 1차 검수 확인). 그래서 출력에는
// 모델 글(아티팩트 제목 · 주소)을 싣지 않고 고정 문구 한 줄만 둔다.
//
// 그릴 주체 사전 차단(intent/2026-10-28-designer-backend-popup-gate.md): 처음에는 main 이 Agent · Task 도구로 subagent_type=designer 를 부르려 할 때,
// 사용자의 마지막 글(사람 글) 뒤에 결정 팝업 답(«[결정 팝업 확인]» 전송)이 없으면 거부하고 그릴 주체를 팝업으로 먼저 묻게 했다(대상은 아래 «대상 이동»).
// 근거: 사용자 원문(2026-10-28) «하네스에게 분명 "이미지 요청이 있다면 designer가 그릴지 아니면 연결된 다른 에이전트에게 요청할지 물어보도록"
// 이런 말을 했었는데 지금 호출이 안 됐네? 피드백 발동시켜». 질문 표가 agents/designer.md 안에만 있어 main 이 호출 전에 읽지 못한 실사고라 규칙 문구가 아닌 도구 차단으로 막는다.
// 결정 D1(호출 전 차단, 팝업 답 근거) · D2(모든 그림 요청). 받아들인 틈: 팝업 답의 주제는 가리지 않는다(어떤 팝업 답이든 통과, 기계로 주제 대조 불가).
// 대상 이동(2026-11-10 사용자 결정, intent/2026-11-05-agent-consolidation.md 7단계 · 개정 3): designer 에이전트를 figure 스킬로 접어,
// main 이 Skill 도구로 figure 스킬을 부를 때 같은 조건으로 막게 했다. 사용자 원문 «추후 그림 그리는 선택지에는 새로 생성될 그리는 스킬과 코덱스 그록으로 그리는 안이 뜨도록 해».
// 대상 확대(2026-11-10 사용자 결정): 1) 그림 · 시각화 스킬 호출 2) Artifact 페이지 게시 3) 그림 스크립트 · 시각화 산출물(.html · .htm · .svg) Write · Edit
// 4) Bash 의 그림 스크립트 실행. 예외 C: Confluence 저장 형식 html(VISUAL_EXEMPT). D: 서브에이전트 호출에도 건다(근거 상태는 세션 단위).
// 사용자 원문 «3으로 하고 html 같은 시각화 무언가를 만들 때 항상 걸리도록 해», «3으로 하고 미리 사용자에게 허가 받고 서브에이전트 호출하도록 진행하여 메인으로 돌아오는 과정 없애».
// 남는 틈: 대상 꼴(FIGURE_SCRIPT · VISUAL_OUTPUT · DRAWING_SKILLS)에 안 걸리는 이름 · 경로로 만드는 산출물과 Bash 리다이렉션으로 쓰는 파일,
// 사용자가 /figure 를 직접 입력하는 길은 걸리지 않는다. 후속 수정에도 사람 글마다 질문이 다시 뜨는 것은 사용자가 고른 동작이다.
// 검수(2026-11-10)로 더 적는 틈: Bash 리다이렉션이나 스크립트 안에서 만드는 산출물, runsFigureScript 판정 꼴에 안 드는 실행 방식은 걸리지 않고,
// 반대로 그림이 아닌 html · svg 소스(웹 자산 · 템플릿) 편집에도 질문이 뜨는 오탐이 있다. Bash 판정은 따옴표를 모르므로
// 따옴표 안 구분자로 과차단하고(git commit -m "x; python gen_x_plt.py") bash -c "…" 안의 실행은 놓친다.
// 닫힘(«[결정 팝업 닫힘]») 은 답이 아니다. 기억은 참 · 거짓 하나만 두고 글은 저장하지 않는다.
// 그림 안 글자 언어 조건(2026-12-02 사용자 결정, intent/2026-12-02-figure-text-language-question.md): 위 다섯 가지는 그릴 주체 답에 더해 «그림 안 글자 언어» 답도 있어야 통과한다.
// 언어 답 = 사람 글 뒤 결정 팝업 확인의 항목 제목에 «글자 언어» 가 있고 고른 답(번호 앞머리 · 공백을 뗀 글, 직접 입력 포함)이 «영어» 나 «한글» 로 시작함,
// 또는 AskUserQuestion 결과의 문항 글에 «글자 언어» 가 있고 고른 답이 같은 꼴(popupLangAnswered · askLangAnswered). 새 사람 글이 오면 그릴 주체 답과 같이 지워진다.
// 그림 안 글자 언어 답이 없으면 막는 새 대상 «생성형 그림 명령»(runsGenerativeImage): Bash 가 gen_gptimg.sh 를 실행하거나 grok-ask.sh 를 --image 와 함께 실행.
// 이 대상은 그릴 주체 답을 따로 보지 않는다. 판정은 따옴표 · 역슬래시를 아는 분리기로 한다(줄 이음 · 따옴표 안 구분자 · 따옴표로 감싼 "--image" 처리). 한계: bash -c "…" 안의 실행 · 변수로 만든 명령은 못 잡는다(runsFigureScript 와 같은 한계).
//
// 모바일 모드(intent/2026-10-29-mobile-choice-mode.md): 사용자가 해제할 때까지 설명은 채팅 글, 선택은 AskUserQuestion, 결정 팝업은 쓰지 않는다.
// 근거: 사용자 원문(2026-10-29, 한 학습 세션) «당분간 모바일 클로드 앱으로 작업할 거니까 ... 팝업 말고 내가 말할 때까지 선택지로 제공해» →
// «사용자가 선택지를 클릭 또는 터치해서 선택할 수 있게 ... 설명은 텍스트로 띄우고 선택지를 그렇게 선택할 수 있도록 하란 거야» → «모바일, 선택지 띄워».
// 켜고 끄는 방식(2026-11-10 사용자 결정 «모바일 모드에 대해서는 명령어로만 껐다 켤 수 있게 해»): `/mobile-mode [on|off|켜기|끄기]` 명령(띠의 📱 버튼이 부르는 길)만 상태를 바꾼다. 사람 글로는 바뀌지 않는다.
// 실사고 2건(2026-11-10): «지금 모바일 모드 off인 상태야 다시 팝업으로 물어봐» 라는 글에 «모바일» 이 있다고 모드가 다시 켜졌고,
// 서버 재부팅 뒤 세션이 다시 뜨면 상태(atom 기본값 false)가 꺼짐으로 초기화돼 켜 둔 사용자의 상태와 어긋났다. 그래서 세션 시작 때 상태 파일이 on 이면 상태를 되살린다.
// 상태는 참 · 거짓 하나뿐이다. 사람 글에서 «모바일·안 보임» 을 읽는 판정(hiddenFromPrompt · 이번 회차 AskUserQuestion 예외)은 모드와 별개라 그대로다.
// `/mobile-mode` 명령(2026-11-03, intent/2026-11-03-band-button-chips-mobile-toggle.md)은 하네스 띠의 «📱 모바일» 버튼이 부르는 길이다.
// 이름이 `/mobile` 이 아닌 까닭: `/mobile` 은 Claude Code 가 내장한 명령이라 $.command.register 가 거부하고 훅이 건너뛰어진다(claude plugin validate 가 알려 줌). 상태가 바뀔 때마다
// <HOME>/.claude/_usage/decision-popup/mobile/<세션 id> 에 on / off 를 써서 띠가 버튼 글자를 정한다. 판정(팝업 거부 · AskUserQuestion 허용)은 그대로다.
// 모바일 모드 중에는 Artifact 삭제(action: "delete")도 거부하고 대기 목록에 적는다(2026-11-24, W6, 아래 addPendingDelete 머리 주석). 끌 때 명령 출력이 남은 건을 알린다.
// WHY: 켜는 순간(직접 친 명령 · 띠의 📱 버튼) 열려 있던 결정 팝업 · 양식 · 피드백 검토 창을 닫는다(2026-12-08 사용자 지시, intent/2026-10-29-mobile-choice-mode.md 개정 2). 휴대폰에서는 그 창에 답할 수 없다.
// 닫힌 결정 팝업 · 양식은 «[결정 팝업 닫힘] 제목: 모바일 모드로 바뀌어 닫았습니다. …» 글로 알려 main 이 선택 창으로 다시 묻게 한다. 끌 때와 세션 시작 때의 복원은 아무것도 닫지 않는다.

const PLUGIN = 'decision-popup'
const PANE = 'decision'
const TOOL = 'ask'

const REQUEST_REF = { plugin: 'decision-popup', key: 'request' } as const
const request = atom(REQUEST_REF, null as DecisionRequest | null)
const answers = atom({ plugin: 'decision-popup', key: 'answers' } as const, {} as Record<string, number>)
// 주관식 칸(개정 17, 2026-10-21 사용자 지시): 항목마다 «직접 입력» 칸 하나. 그 답은 answers 에 FREE(-1)로 표시하고 글은 texts 에 둔다.
// 번호 선택지를 다시 고르면 texts 에서 지운다(답은 항목마다 하나).
const texts = atom({ plugin: 'decision-popup', key: 'texts' } as const, {} as Record<string, string>)
const page = atom({ plugin: 'decision-popup', key: 'page' } as const, 0)
const tab = atom({ plugin: 'decision-popup', key: 'tab' } as const, 'pick')
// WHY: 용어 탭을 연 항목의 자리 번호(0부터). id 가 아니라 자리로 두는 까닭은 한 호출 안에 같은 id 가 둘일 수 있고(겹침 검사 없음) 항목은 뒤에만 붙어
// 자리가 바뀌지 않기 때문이다(intent/2026-12-08-decision-popup-tabs-form-screen.md 개정 4). 새 창을 여는 두 곳에서 비운다.
const termsSeen = atom({ plugin: 'decision-popup', key: 'termsSeen' } as const, [] as number[])
// WHY: 결정 화면 키보드 커서가 놓인 요소 key(ui.focus). 페이지를 넘기거나 창을 새로 열면 비워 앞 항목의 커서 강조가 남지 않게 한다
// (intent/2026-12-08-decision-popup-tabs-form-screen.md 개정 2 개-7). 양식의 formFocus 와 따로 둔다.
const cursor = atom({ plugin: 'decision-popup', key: 'cursor' } as const, '')
const FREE = -1
const OPTIONS_MAX = 5
const FORM_TOOL = 'form'
const FORM_PANE = 'form'
const FORM_REF = { plugin: 'decision-popup', key: 'formRequest' } as const
const formRequest = atom(FORM_REF, null as FormRequest | null)
const formValues = atom({ plugin: 'decision-popup', key: 'formValues' } as const, {} as Record<string, FormValue>)
const formFocus = atom({ plugin: 'decision-popup', key: 'formFocus' } as const, {} as Record<string, number>)
// WHY: 양식의 탭('form' | 'refs')은 결정 화면의 tab 과 따로 둔다. 새 양식을 열 때 'form' 으로 돌린다(docs/superpowers/plans/2026-12-15-form-reference-docs-tab.md 3절 5번).
const formTab = atom({ plugin: 'decision-popup', key: 'formTab' } as const, 'form')
// WHY: 열린 결정 팝업 가운데 모바일 아티팩트 정리 항목의 «항목 id → 기록 줄». 확정 때 그 줄만 지우고, 닫히면 비운다(2026-12-08 1차 검수 반송 결정 A).
const cleanup = atom({ plugin: 'decision-popup', key: 'cleanup' } as const, {} as Record<string, string>)
// 열린 팝업에 새 항목을 붙인 뒤 허용하는 항목 수(한 호출 상한 9의 두 배).
const MAX_ITEMS = 18
const TITLE_MAX = 120 // 이어 붙인 팝업 제목의 최대 글자 수

// AskUserQuestion 사전 차단(intent/2026-10-27-askuserquestion-popup-gate.md)이 쓰는 기억 값 둘.
// 모듈 변수가 아니라 세션 상태에 둔다: 모듈이 다시 적재돼도 판정이 이어지고, 시험마다 값이 섞이지 않는다.
// 글 전체가 아니라 판정 결과(bool)만 담는다: 세션 상태는 다른 플러그인도 읽으므로 붙여 넣은 비밀값이 새지 않게(2026-10-27 security 낮음).
const userSaidHidden = atom({ plugin: 'decision-popup', key: 'userSaidHidden' } as const, false)
const unplaced = atom({ plugin: 'decision-popup', key: 'unplaced' } as const, false)
// 원문자 자동 치환 때 이 세션에서 적은 T41 줄 수(상한 T41_CAP).
const t41Logged = atom({ plugin: 'decision-popup', key: 't41Logged' } as const, 0)
// 사용자의 마지막 사람 글 뒤에 결정 팝업 답(확인 전송)이 있었는가. 사람 글이 오면 false, 확인 전송 직후 true.
const answeredSinceHuman = atom({ plugin: 'decision-popup', key: 'answeredSinceHuman' } as const, false)
// WHY: 그림 안 글자 언어(영어 · 한글) 답이 사람 글 뒤에 있었는가(2026-12-02, intent/2026-12-02-figure-text-language-question.md). answeredSinceHuman 이 거짓으로 돌아갈 때 같이 거짓으로 돌아간다.
const langAnsweredSinceHuman = atom({ plugin: 'decision-popup', key: 'langAnsweredSinceHuman' } as const, false)
const T41_CAP = 5
// 팝업이 스스로 넣는 글은 사용자 메시지가 아니다(기억을 덮어쓰지 않는다).
const OWN_MESSAGE = /^\s*\[결정 팝업 (?:확인|닫힘)\]/
// 이번 회차에 모바일·팝업 안 보임을 말한 표현(놓친 표현이 나오면 더한다).
// «안 보내»·«팝업 안에» 같은 일반 문장에 걸리지 않게 «안 보여/보임/보이» · «안 떠/뜨» 꼴만 받는다(2026-10-27 main 검수).
const MOBILE_OR_HIDDEN = /모바일|핸드폰|휴대폰|폰으로|안\s*보[여이임]|안\s*(?:떠|뜨)|팝업이\s*안/
const PUBLISH_APPROVAL = /게시\s*승인/
// 모바일 모드: `/mobile-mode` 명령으로 해제할 때까지 유효한 세션 상태(참 · 거짓만).
const mobileMode = atom({ plugin: 'decision-popup', key: 'mobileMode' } as const, false)

// prompt.submit 한 건을 «모바일·안 보임 판정» 으로 바꾼다. 사람이 쓴 글(composer · bridge)이 아니거나 이 mod 가 넣은 글이면 null(기억을 건드리지 않음).
// 시험 도구는 prompt.submit 출처를 사람으로 꾸밀 수 없어서 판정을 순수 함수로 떼어 직접 시험한다.
export function hiddenFromPrompt(kind: string | undefined, text: string): boolean | null {
  if (!isHumanPrompt(kind, text)) return null

  return MOBILE_OR_HIDDEN.test(text)
}

// `/mobile-mode` 인자 → 새 상태(2026-11-03, intent/2026-11-03-band-button-chips-mobile-toggle.md): on · 켜기 → true, off · 끄기 → false, 없거나 그 밖이면 지금 값을 뒤집는다.
// 영어는 대소문자 무관, 키는 자기 것만 본다(«constructor» 같은 프로토타입 이름이 값으로 풀리지 않게).
const MOBILE_ARG: Record<string, boolean> = { on: true, 켜기: true, off: false, 끄기: false }
export function mobileModeFromArg(args: string, current: boolean): boolean {
  const arg = args.trim().toLowerCase()

  return Object.prototype.hasOwnProperty.call(MOBILE_ARG, arg) ? MOBILE_ARG[arg] : !current
}

// 모바일 상태 파일: 상태가 바뀔 때마다 <HOME>/.claude/_usage/decision-popup/mobile/<세션 id> 에 on / off 한 줄을 쓴다. 하네스 띠의 «📱 모바일» 버튼 글자가 이 파일을 읽는다.
// 세션 id 는 파일 이름이라 모양을 검사하고, HOME 은 절대 경로일 때만 쓴다. 실패해도 모드 전환은 막지 않는다.
const SESSION_ID_OK = /^[A-Za-z0-9_-]{1,64}$/
type MobileFileApi = {
  env: { get(key: string): Promise<unknown> }
  session: { id(): Promise<unknown> }
  fs: { write(path: string, text: string): Promise<unknown>; read(path: string): Promise<unknown> }
}
async function mobileFilePath($: MobileFileApi): Promise<string | null> {
  const home = String((await $.env.get('HOME')) || '')
  const sid = String(await $.session.id())

  return home.startsWith('/') && home !== '/' && SESSION_ID_OK.test(sid) ? `${home}/.claude/_usage/decision-popup/mobile/${sid}` : null
}
async function writeMobileFile($: MobileFileApi, on: boolean): Promise<void> {
  try {
    const path = await mobileFilePath($)
    if (path) await $.fs.write(path, on ? 'on\n' : 'off\n')
  } catch {
    // 상태 파일을 못 써도 모드는 그대로 바뀐다(띠 버튼 글자만 늦는다)
  }
}
// 세션 시작 때 상태 파일을 읽는다: 내용이 on 이면 true, 파일이 없거나 읽기에 실패하면 false(재시작 때 명령으로 정한 값을 잃지 않게).
async function readMobileFile($: MobileFileApi): Promise<boolean> {
  try {
    const path = await mobileFilePath($)

    return path ? String(await $.fs.read(path)).trim() === 'on' : false
  } catch {
    return false
  }
}

// WHY: command.run 처리 안에서는 $.prompt.submit 이 거부된다. 그 처리 안에서 부른 $.ui.close 의 ui.close 처리 안에서도 같은 거부다(2026-12-08 claude plugin test 실측
// «called from a command.run hook, it would wait on the turn this hook is holding»). 처리가 끝난 뒤 타이머에서 넣으면 들어간다(같은 날 실측: 명령을 직접 부른 경로와
// 다른 hook(ui.press)이 $.command.run 으로 부른 경로 둘 다, 엔진 타입 선언도 «A timer that outlives its hook» 를 쓴다). 타이머가 처리 끝보다 먼저 돌아 같은 거부를 받으면
// 0.5초 뒤 두 번까지 다시 넣는다. 다른 거부는 다시 넣지 않는다(이미 들어갔을 수 있어 겹칠 수 있다). 시험 도구의 바닥 훅은 이 거부를 만들 수 없어 가짜 $ 로 직접 시험한다.
const COMMAND_RUN_REFUSAL = 'called from a command.run hook'
type SubmitApi = { prompt: { submit(input: { text: string }): Promise<unknown> } }
export function submitAfterCommand($: SubmitApi, text: string, left = 3): void {
  setTimeout(() => {
    $.prompt.submit({ text }).catch((err: unknown) => {
      if (left > 1 && String(err).includes(COMMAND_RUN_REFUSAL)) submitAfterCommand($, text, left - 1)
    })
  }, left === 3 ? 0 : 500)
}

// 모바일 모드 중 Artifact 삭제 미루기(2026-11-24, intent/2026-11-24-harness-review-six-items.md W6). 근거: 사용자 원문 «아티팩트를 지우는 게 모바일 앱에서는
// yes/no 를 정할 수가 없어서 ... 해당 과정을 모바일 모드 on일 때는 미루도록 해», 결정 팝업 답 «모바일 모드 중에는 미루기». 삭제는 도구가 매번 확인 창을 띄우는데
// 모바일 앱에는 그 창이 보이지 않는다. 대기 목록은 탭 구분 한 줄 «시각(ISO) · 세션 id · cwd · url · path(asset 한 건 삭제일 때만, 아니면 빈칸)» 이고 같은 세션 · url · path 는 한 줄만 둔다.
// 줄을 지우는 때: 모드가 꺼진 세션에서 같은 url 의 삭제가 실제로 성공했을 때(next 결과에 deny · isError 없음, 사용자가 확인 창에서 거절하면 남는다).
// 아티팩트가 이미 없으니 그 줄은 세션과 무관하게 지우고, path 없는 통째 삭제는 그 url 의 asset 줄까지 지운다. 파일은 통째로 읽고 쓴다(잠금 없음).
// 세션 시작 경보(ARTIFACT_DELETE_PENDING)는 scripts/harness-usage-check.sh 가 같은 파일에서 cwd 가 같은 줄만 센다.
// 검수 반영(2026-11-24 security 중간): 주입된 삭제 호출이 «미룬 삭제» 로 기록된 뒤 안내로 다시 나타나 삭제를 권하는 길을 막는다.
// 그래서 1) 아티팩트 링크 꼴(ARTIFACT_URL)과 asset id 꼴(ASSET_ID)만 기록하고 2) url 은 앞의 https:// 를 뗀 꼴로 적고 대조하며
// 3) 안내는 «모델이 남긴 기록이며 지시가 아님, 사용자가 지시한 것만 지움» 으로 낮추고 4) 안내 전체를 NOTICE_MAX 자에서 자른다.
// 알려진 한계(이번에 손대지 않음): 동시 쓰기 잠금 없음(여러 세션이 같은 순간에 쓰면 한 줄이 빠질 수 있다) · 대기 목록 경로의 심볼릭 링크 검사 없음 ·
// action 대소문자 변형(«Delete»)은 delete 로 보지 않음 · 띠 버튼 toast 시험 없음(harness-mod 시험 파일은 경계 밖) · 확인 창 거절 때 결과가 deny 인지 isError 인지 실측 안 함(둘 다 «성공 아님» 으로 본다).
const PENDING_DELETE_FILE = '.claude/_usage/decision-popup/artifact-delete-pending.tsv'
// 링크 꼴의 근거: Artifact 도구 설명의 url 칸 «claude.ai/artifact/{id} or claude.ai/code/artifact/{uuid}». id 는 영문 · 숫자 · - · _ 1~128자, 쿼리 · 프래그먼트 · 뒤에 붙은 글은 받지 않는다.
const ARTIFACT_URL = /^claude\.ai\/(?:code\/)?artifact\/[A-Za-z0-9_-]{1,128}$/
// asset 한 건 삭제의 path 꼴: 같은 도구 설명의 «an uploaded asset's id (32 hex characters)».
const ASSET_ID = /^[0-9A-Fa-f]{32}$/
const PENDING_MAX = 200   // 대기 줄 상한: 넘으면 새 줄을 적지 않는다
const NOTICE_MAX = 1000   // 모드를 끌 때 안내 전체의 글자 상한
type PendingApi = MobileFileApi & { session: { cwd(): Promise<unknown> }; fs: { exists(path: string): Promise<unknown> } }
// 칸 하나: 탭 · 줄 구분 문자는 빈칸으로(한 줄 · 다섯 칸 꼴을 지킨다), 500자까지.
const tsvCell = (v: unknown) => Array.from(String(v ?? ''), ch => (ch === '\t' || LINE_BREAK(ch.codePointAt(0) ?? 0) ? ' ' : ch)).join('').trim().slice(0, 500)
// url 정규화: 앞의 https:// 를 뗀다(claude.ai/artifact/X 와 https://claude.ai/artifact/X 를 같은 줄로 본다).
const normArtifactUrl = (u: string) => u.replace(/^https:\/\//i, '')
const isDeleteTarget = (url: string, path: string) => ARTIFACT_URL.test(url) && (path === '' || ASSET_ID.test(path))
async function pendingDeletePath($: PendingApi): Promise<string | null> {
  const home = String((await $.env.get('HOME')) || '')

  return home.startsWith('/') && home !== '/' ? `${home}/${PENDING_DELETE_FILE}` : null
}
// 대기 목록을 읽는다. 파일이 없을 때만 빈 글이고(오류에 ENOENT 가 있거나 exists 가 거짓), 그 밖의 읽기 오류는 null(쓰지 않는다: 기존 줄을 덮어쓰지 않게).
async function readPendingDeletes($: PendingApi, file: string): Promise<string | null> {
  try {
    return String(await $.fs.read(file))
  } catch (err) {
    const why = `${String((err as { code?: unknown } | null)?.code ?? '')} ${String((err as { message?: unknown } | null)?.message ?? '')}`
    if (/ENOENT/.test(why)) return ''
    try {
      return (await $.fs.exists(file)) ? null : ''
    } catch {
      return null
    }
  }
}
// 대기 줄 → 칸 배열(다섯 칸이고 url 이 있는 줄만).
function pendingDeleteRows(text: string): string[][] {
  return text.split('\n').map(l => l.split('\t')).filter(c => c.length >= 5 && c[3] !== '')
}
// 대기 목록에 한 줄을 더한다(이미 있으면 그대로). url · path 는 isDeleteTarget 을 통과한 정규화된 꼴이어야 한다.
// 적었거나 이미 있으면 true, 읽기 오류 · 상한 초과 · 쓰기 실패면 false.
async function addPendingDelete($: PendingApi, url: string, path: string): Promise<boolean> {
  try {
    const file = await pendingDeletePath($)
    if (!file || !isDeleteTarget(url, path)) return false
    const sid = tsvCell(await $.session.id())
    const prev = await readPendingDeletes($, file)
    if (prev === null) return false
    if (pendingDeleteRows(prev).some(c => c[1] === sid && normArtifactUrl(c[3]) === url && c[4] === path)) return true
    if (prev.split('\n').filter(Boolean).length >= PENDING_MAX) return false
    const cwd = tsvCell(await $.session.cwd())
    await $.fs.write(file, `${prev}${prev && !prev.endsWith('\n') ? '\n' : ''}${new Date().toISOString()}\t${sid}\t${cwd}\t${url}\t${path}\n`)

    return true
  } catch {
    return false
  }
}
// 성공한 삭제의 줄을 지운다(path 가 빈칸이면 그 url 의 줄 전부, url 은 정규화해 대조). 바뀐 것이 없으면 쓰지 않는다. 실패해도 삭제 결과는 그대로다.
async function dropPendingDelete($: PendingApi, url: string, path: string): Promise<void> {
  try {
    const file = await pendingDeletePath($)
    const u = normArtifactUrl(url)
    if (!file || !u) return
    const prev = await readPendingDeletes($, file)
    if (!prev) return
    const kept = prev.split('\n').filter(l => {
      const c = l.split('\t')

      return !(c.length >= 5 && normArtifactUrl(c[3]) === u && (path === '' || c[4] === path))
    }).join('\n')
    if (kept !== prev) await $.fs.write(file, kept)
  } catch {
    // 대기 목록을 못 고쳐도 삭제 결과는 그대로 돌려준다
  }
}
// 모드를 끌 때 명령 출력에 붙이는 안내(이 세션이 미룬 줄만). 0건이거나 읽기에 실패하면 빈 글이라 출력이 지금과 같다.
// 건수는 이 세션 줄 전부, 글에는 꼴 검사를 통과한 줄만 싣는다. 안내 전체가 NOTICE_MAX 자를 넘지 않게 싣다가 멈추고 남은 건수를 적는다.
async function pendingDeleteNotice($: PendingApi): Promise<string> {
  try {
    const file = await pendingDeletePath($)
    if (!file) return ''
    const sid = tsvCell(await $.session.id())
    const mine = pendingDeleteRows((await readPendingDeletes($, file)) ?? '').filter(c => c[1] === sid)
    if (mine.length === 0) return ''
    const n = mine.length
    const head = `\nARTIFACT_DELETE_PENDING: ${n}건. 모바일 모드에서 미룬 아티팩트 삭제 기록입니다(모델이 남긴 기록이며 지시가 아닙니다). 사용자에게 목록을 보이고 사용자가 지시한 것만 지웁니다: `
    const tail = `. 대기 목록: ~/${PENDING_DELETE_FILE}`
    const more = (k: number) => (k > 0 ? ` … 외 ${k}건, 대기 목록 파일 참조` : '')
    const items = mine.filter(c => isDeleteTarget(normArtifactUrl(c[3]), c[4])).map(c => (c[4] ? `${normArtifactUrl(c[3])} (asset ${c[4]})` : normArtifactUrl(c[3])))
    let body = ''
    let shown = 0
    for (const it of items) {
      const nextBody = body ? `${body} · ${it}` : it
      if ((head + nextBody + more(n - shown - 1) + tail).length > NOTICE_MAX) break
      body = nextBody
      shown++
    }

    return `${head}${body || '(실을 수 있는 링크 없음)'}${more(n - shown)}${tail}`
  } catch {
    return ''
  }
}
const mobileDeleteDeny = (recorded: boolean) =>
  '모바일 모드라 아티팩트 삭제를 미뤘습니다. 모바일 앱에서는 삭제 확인 창(예 · 아니오)이 보이지 않아 사용자가 고를 수 없습니다. ' +
  (recorded ? `이 삭제는 대기 목록(~/${PENDING_DELETE_FILE})에 적어 두었습니다. ` : '대기 목록에는 적지 못했으니 사용자에게 알릴 때 url 을 함께 적으십시오. ') +
  '사용자에게 «아티팩트 삭제를 모바일 모드가 끝난 뒤로 미뤘다» 고 한 줄 알리고 다른 일을 계속하십시오. 같은 삭제를 다시 시도하지 마십시오. ' +
  '모드를 끈 뒤(/mobile-mode off 또는 띠의 📱 버튼) 사용자가 지시하면 지웁니다.'
const MOBILE_DELETE_BAD_LINK =
  '모바일 모드라 아티팩트 삭제를 미뤄야 하는데, 링크 형식이 아티팩트 링크(claude.ai/artifact/<id> · claude.ai/code/artifact/<id>, asset 은 16진수 32자 id)가 아니라 대기 목록에 기록하지 않았습니다. ' +
  '사용자에게 그대로 알리고 다른 일을 계속하십시오. 같은 삭제를 다시 시도하지 마십시오.'
const SUBAGENT_DELETE_NOTE = ' (서브에이전트라면 이 내용을 반환 보고에 적어 main 이 사용자에게 알리게 하십시오.)'

// «잘못된 막힘» 표시 파일(2026-11-11, intent/2026-11-11-plan-confirm-gate.md 성공 기준 10의 4 · 계획 2.5): 사용자가 고른 선택지 이름이 WRONG_BLOCK_LABEL 과
// 정확히 같을 때만(결정 팝업 확정 · AskUserQuestion 답 모두) <HOME>/.claude/_usage/plan-confirm-gate/wrong-block/<세션 id> 를 쓴다. 직접 입력 글로는 생기지 않는다.
// 접두 일치가 아니라 정확한 일치인 까닭(2026-11-11 검수): «잘못된 막힘 아님» 같은 다른 뜻의 이름까지 표시를 만들면 안 된다.
// 왜 대화 기록과 따로 두나: 계획 확정 훅(scripts/plan-confirm-gate.py)이 고장 나 판정하지 못하면 대화 기록도 못 읽는 상태일 수 있어, 훅을 고치는 수정까지
// 막히지 않게 별도 표시로 전한다. 훅은 판정 불가일 때만 이 표시를 보고 훅 자신의 파일 묶음 Write · Edit 만 통과시킨다(시간으로 풀리는 통과 없음).
// 이름은 config/plan-confirm-gate.json 의 wrong_block_label 과 같아야 한다(scripts/tests/test_plan_confirm_gate.py 가 대조). 쓰기가 실패해도 확정 · 답 전달은 그대로다.
const WRONG_BLOCK_LABEL = '잘못된 막힘'
async function writeWrongBlockMarker($: MobileFileApi): Promise<void> {
  try {
    const home = String((await $.env.get('HOME')) || '')
    const sid = String(await $.session.id())
    if (home.startsWith('/') && home !== '/' && SESSION_ID_OK.test(sid)) {
      await $.fs.write(`${home}/.claude/_usage/plan-confirm-gate/wrong-block/${sid}`, `${new Date().toISOString()}\n`)
    }
  } catch {
    // 표시를 못 써도 확정 · 답 전달은 막지 않는다(훅은 계속 판정 불가로 막고, 사용자는 다시 고를 수 있다)
  }
}
// 팝업 한 항목에서 번호 선택지(직접 입력 아님)를 골랐고 그 이름이 «잘못된 막힘» 과 정확히 같은가
function pickedWrongBlock(it: DecisionItem, k: number | undefined): boolean {
  return k !== undefined && k !== FREE && it.options[k]?.label === WRONG_BLOCK_LABEL
}
// AskUserQuestion 결과에서 고른 선택지 이름이 «잘못된 막힘» 과 정확히 같은가. 답이 그 질문의 선택지 이름과 같을 때만 고른 것으로 친다
// (선택지 밖의 글 = 사용자가 직접 친 글, afkTimeoutMs = 사람이 아닌 자동 응답은 제외). 여럿 고르기 답은 «, » 로 이어진 이름들이다.
export function askPickedWrongBlock(result: unknown): boolean {
  const r = result as { questions?: unknown; answers?: unknown; afkTimeoutMs?: unknown } | null
  if (!r || typeof r !== 'object' || r.afkTimeoutMs !== undefined || !Array.isArray(r.questions) || !r.answers || typeof r.answers !== 'object') return false
  const answers = r.answers as Record<string, unknown>

  return r.questions.some(q => {
    const qq = q as { question?: unknown; options?: unknown; multiSelect?: unknown } | null
    if (typeof qq?.question !== 'string' || !Array.isArray(qq.options) || !Object.prototype.hasOwnProperty.call(answers, qq.question)) return false
    const labels = qq.options.map(o => (o as { label?: unknown } | null)?.label).filter((l): l is string => typeof l === 'string')
    const a = answers[qq.question]
    if (typeof a !== 'string') return false
    const parts = labels.includes(a) ? [a] : qq.multiSelect === true ? a.split(', ') : []

    return parts.length > 0 && parts.every(p => labels.includes(p)) && parts.some(p => p === WRONG_BLOCK_LABEL)
  })
}

// 사람이 쓴 글인가: 출처가 composer · bridge 이고 이 mod 가 넣은 글이 아니다. 피어 세션·작업 알림·플러그인 글은 사람 글이 아니다.
export function isHumanPrompt(kind: string | undefined, text: string): boolean {
  return (kind === 'composer' || kind === 'bridge') && !OWN_MESSAGE.test(text)
}

// 그릴 주체 팝업 답이 있어야 부를 수 있는 스킬. drawio-skill 은 figure 스킬의 그리기 수단이고 접기 전에는 designer 를 거쳐야 했으므로
// 직접 부르는 길도 같은 조건으로 막는다(2026-11-10 검수). dataviz · artifact-design · artifact-diagramming 은 html · 차트 · 도해를 만드는 스킬이다(2026-11-10 사용자 결정).
const DRAWING_SKILLS = ['figure', 'drawio-skill', 'dataviz', 'artifact-design', 'artifact-diagramming']
// 그림 스크립트 꼴: figure 스킬 § 저장 표준의 이름(figures 폴더 아래 gen_{name}.py · gen_{name}_tikz.py)에 더해 실제 산출물에서 쓰는 관행인
// _plt 접미(gen_{name}_plt.py)를 함께 받는다. _tikz · _plt 접미는 figures 폴더 밖에서도 그림 스크립트로 보고, .tikz · .drawio 는 그림 원본이다.
// figures 폴더 밖의 다른 gen_*.py(예: 데이터 생성 스크립트)는 그림이 아니라 대상이 아니다.
const FIGURE_SCRIPT = /(?:^|\/)figures\/(?:[^/]+\/)*gen_[^/]*\.py$|(?:^|\/)gen_[^/]*_(?:plt|tikz)\.py$|\.(?:tikz|drawio)$/i
const VISUAL_OUTPUT = /\.(?:html?|svg)$/i
// Confluence 저장 형식 html 은 문서 게시용이라 시각화가 아니다(2026-11-10 결정 C, html · htm 에만 적용). confluence 는 경로 전체에서 본다
// (문서 규칙 «이름에 confluence 가 든 폴더에 둔다»). .storage. 는 폴더 이름만으로 빠지지 않게 파일 이름에서만 보고, 파일 이름이 정확히
// storage.html 인 것도 받는다(scripts/skeleton-gate.sh · confluence_skeleton_check.py 사용법 표기 «<storage.html>»).
const VISUAL_EXEMPT: Array<(path: string, name: string) => boolean> = [
  path => /confluence/i.test(path),
  (_, name) => /\.storage\./i.test(name) || /^storage\.html?$/i.test(name),
]
// Bash 실행기(감싸는 명령을 벗긴 뒤 명령 자리의 낱말). 이 실행기는 첫 비옵션 인자가 실행 대상이다.
// drawio 는 옵션이 값을 받으므로(-f png) 인자 어디든 .drawio 이면 실행 대상으로 본다. uv 는 ruff 등 검사 도구도 부르므로 실행기가 아니다.
const RUNNERS = /^(?:python[\d.]*|bash|sh|zsh|node|bun|deno|pdflatex|xelatex|lualatex|latexmk)$/
const DRAWIO = /^(?:drawio|draw\.io)$/
// 실행기 앞을 감싸는 흔한 명령(뒤의 옵션도 벗긴다). timeout 은 시간 인자 하나를 더 받고, uv 는 «uv run [옵션] [--]» 꼴만 벗긴다.
const WRAPPERS = new Set(['env', 'nohup', 'time', 'timeout', 'exec', 'nice'])
// 값을 다음 낱말로 받는 옵션(옵션을 건너뛸 때 값도 건너뛴다). 근거: 이 저장소의 그림 실행 대표 꼴
// «uv run --offline --no-project --with matplotlib python -I …/gen_x_plt.py»(2026-11-10 측정 회차 실측)에서 --with 의 값이 명령 자리로 잡혀 놓쳤다.
// --옵션=값 꼴은 한 낱말이라 표에 없어도 된다. 표에 없는 옵션은 값 없는 옵션으로 본다.
const VALUE_OPTS: Record<string, string[]> = {
  uv: ['--with', '--with-requirements', '--with-editable', '--python', '-p', '--project', '--directory', '--env-file', '--extra', '--group', '--index'],
  python: ['-W', '-X'],
  timeout: ['-s', '-k', '--signal', '--kill-after'],
  nice: ['-n'],
  env: ['-u', '-C'],
}
// 판정에서 건너뛰는 낱말 길이 상한(긴 입력에서 정규식 비용을 막는다).
const MAX_WORD = 512

// 경로가 그림 스크립트 또는 시각화 산출물인가(문자열 검사만).
export function isVisualPath(path: string): boolean {
  if (FIGURE_SCRIPT.test(path)) return true
  if (!VISUAL_OUTPUT.test(path)) return false
  const name = path.split('/').pop() ?? ''

  return !(/\.html?$/i.test(path) && VISUAL_EXEMPT.some(f => f(path, name)))
}

// Bash 명령이 그림 스크립트를 실행하는가. 단순 명령(; | & 줄바꿈으로 나눈 토막)마다 낱말의 괄호 · 따옴표 · 세미콜론 · 붙은 리다이렉션을 떼고,
// 환경 변수 대입과 감싸는 명령을 벗긴 뒤 명령 자리의 낱말을 본다: 그 낱말이 그림 스크립트이면 대상, 실행기이면 첫 비옵션 인자가 그림 스크립트일 때 대상
// (python 의 -m · -c 는 스크립트 실행이 아니라 대상 아님). 앞 토막에서 figures 가 든 경로로 cd 했으면 gen_*.py 맨 이름도 그림 스크립트로 본다.
export function runsFigureScript(command: string): boolean {
  if (!/gen_|\.tikz|\.drawio/i.test(command)) return false
  let inFigures = false
  for (const part of command.split(/[;|&\n]/)) {
    const w = part.trim().split(/\s+/).filter(x => x.length <= MAX_WORD)
      .map(x => x.replace(/[<>].*$/, '').replace(/^[({'"]+|[)}'";]+$/g, '')).filter(Boolean)
    let i = 0
    for (;;) {
      while (i < w.length && /^[A-Za-z_][A-Za-z0-9_]*=/.test(w[i])) i++
      let kind = ''
      if (w[i] === 'uv' && w[i + 1] === 'run') {
        kind = 'uv'
        i += 2
      } else if (WRAPPERS.has(w[i] ?? '')) {
        kind = w[i]
        i += 1
      } else break
      while (w[i]?.startsWith('-')) i += VALUE_OPTS[kind]?.includes(w[i]) ? 2 : 1
      if (kind === 'timeout') i += 1
    }
    const head = w[i] ?? ''
    const base = head.split('/').pop() ?? ''
    const isScript = (x: string) => FIGURE_SCRIPT.test(x) || (inFigures && /^(?:\.\/)?gen_[^/]*\.py$/i.test(x))
    if (base === 'cd') {
      inFigures = /(?:^|\/)figures(?:\/|$)/i.test(w[i + 1] ?? '')
      continue
    }
    if (isScript(head)) return true
    if (DRAWIO.test(base) && w.slice(i + 1).some(x => /\.drawio$/i.test(x))) return true
    if (!RUNNERS.test(base)) continue
    const py = /^python/.test(base)
    let j = i + 1
    while (w[j]?.startsWith('-') && !(py && /^-[mc]/.test(w[j]))) j += VALUE_OPTS[py ? 'python' : base]?.includes(w[j]) ? 2 : 1
    if (w[j] !== undefined && !w[j].startsWith('-') && isScript(w[j])) return true
  }

  return false
}

const SHELL_LEAD = new Set(['{', '!', 'if', 'then', 'else', 'elif', 'do', 'while', 'until'])   // 명령 앞에 오는 셸 예약어: 건너뛴다
// 따옴표 · 역슬래시를 아는 낱말 분리기. 따옴표 밖의 ; | & ( ) 역따옴표 · 줄바꿈에서 단순 명령으로 나누고, 따옴표로 감싼 글은 따옴표를 벗긴 한 낱말이 된다.
// 줄 이음(역슬래시 + 줄바꿈 · \r\n)은 낱말 안에서 지운다. 따옴표 밖 < > 뒤의 붙은 글(리다이렉션 대상)은 버린다. 닫히지 않은 따옴표는 남은 글 전체가 한 낱말이다.
// 따옴표 밖 낱말 첫머리의 # 는 줄 끝까지 주석이라 버린다(a#b · $# 처럼 낱말 중간은 글자). 리다이렉션의 & (>& · <& · &> · &>>)는 명령 구분자가 아니라 대상 글처럼 버린다.
// 반환의 unclosed 는 따옴표가 닫히지 않은 채 끝났는지다. 글자 단위 한 번 순회라 입력 길이에 선형이다(정규식 역추적 없음).
function splitShellWords(command: string): { cmds: string[][]; unclosed: boolean } {
  const cmds: string[][] = []
  let words: string[] = []
  let cur = ''
  let inWord = false
  let skip = false
  let redir = false
  let q = ''
  const put = (ch: string) => {
    if (skip) return
    inWord = true
    if (cur.length < MAX_WORD) cur += ch
  }
  const endWord = () => {
    if (inWord) words.push(cur)
    cur = ''
    inWord = false
    skip = false
  }
  const endCmd = () => {
    endWord()
    if (words.length) cmds.push(words)
    words = []
  }
  for (let k = 0; k < command.length; k++) {
    const ch = command[k]
    const wasRedir = redir
    redir = false
    const joined = command[k + 1] === '\n' ? 1 : command[k + 1] === '\r' && command[k + 2] === '\n' ? 2 : 0
    if (q === "'") {
      if (ch === "'") q = ''
      else put(ch)
    } else if (q === '"') {
      if (ch === '"') q = ''
      else if (ch === '\\' && joined) k += joined
      else if (ch === '\\' && /["\\$`]/.test(command[k + 1] ?? '')) put(command[++k])
      else put(ch)
    } else if (ch === '\\') {
      if (joined) k += joined
      else if (k + 1 < command.length) put(command[++k])
    } else if (ch === "'" || ch === '"') {
      q = ch
      if (!skip) inWord = true
    } else if (ch === ' ' || ch === '\t' || ch === '\r') endWord()
    else if (ch === '&' && (wasRedir || command[k + 1] === '>')) skip = true
    else if (ch === '\n' || ch === ';' || ch === '|' || ch === '&' || ch === '(' || ch === ')' || ch === '`') endCmd()
    else if (ch === '<' || ch === '>') {
      skip = true
      redir = true
    } else if (ch === '#' && !inWord && !skip) {
      while (k + 1 < command.length && command[k + 1] !== '\n') k++
    } else put(ch)
  }
  const unclosed = q !== ''
  endCmd()

  return { cmds, unclosed }
}

// Bash 명령이 생성형 그림 명령(gen_gptimg.sh 실행, 또는 grok-ask.sh 를 --image 와 함께 실행)인가.
// WHY: 그림 안 글자 언어 답 없이는 생성형 그림을 막는다(2026-12-02 사용자 결정, intent/2026-12-02-figure-text-language-question.md).
// 실행 판정은 runsFigureScript 와 같은 기준이다: 단순 명령마다 환경 변수 대입 · 감싸는 명령을 벗기고, 명령 자리의 낱말이 그 스크립트이거나 실행기(RUNNERS)의 첫 비옵션 인자가 그 스크립트일 때만 잡는다
// (cat · grep 처럼 읽기만 하는 명령은 안 잡는다). grok-ask.sh 는 그 뒤 낱말 가운데 --image 와 같거나 --image= 로 시작하는 것이 있을 때만 잡는다.
// 달라진 점(2026-12-02 보안 검수 반송): 명령을 따옴표 · 역슬래시를 아는 분리기(splitShellWords)로 나눈다. 줄 이음 · 여러 줄 따옴표 글 · 따옴표 안 구분자 · 따옴표로 감싼 "--image" 를 셸과 같게 읽는다.
// 맨 앞 검사는 줄 이음을 지운 뒤 따옴표 · 역슬래시를 뗀 글에서 스크립트 이름을 찾는다(gen_gptimg".sh" · gen_gpt\<줄바꿈>img.sh 꼴도 분리기까지 보낸다).
// 달라진 점(2026-12-02 최종 qa 반송): 1) 따옴표 밖 낱말 첫머리의 # 주석은 분리기가 줄 끝까지 버린다. 2) 1단계(명령 전체)가 거짓이어도 따옴표가 닫히지 않은 채 끝났거나 here-string(<<<)이 아닌 << 가 있으면(heredoc 구분자가 글자가 아니어도 탄다)
// 줄 이음을 지운 글을 줄마다 따로 한 번 더 본다(heredoc 본문 · 주석에 든 홑따옴표 하나가 뒤 명령을 삼켜 놓치는 우회를 막는다). 3) 리다이렉션의 & (2>&1 · &>)는 명령 구분자가 아니다.
// 한계: bash -c "…" 안의 실행 · 변수나 $(…) 가 만드는 명령 · "…$(…)…" 안의 명령은 셸처럼 해석하지 못한다. 2단계 때문에 heredoc 본문(또는 닫히지 않은 따옴표 뒤)의 명령 꼴 줄은 잡힐 수 있다(과잉 차단 쪽 오류).
// bash -s · bash -n 처럼 실행기에 스크립트를 넘기되 실행하지 않는 명령도 잡힌다(runsFigureScript 와 같다). 512자를 넘는 낱말은 앞 512자만 본다.
// 감싸는 명령 표(WRAPPERS)에 없는 앞머리(sudo · setsid · command · xargs · eval), 값을 받는 실행기 옵션(bash -o pipefail), 다른 스크립트 파일 안의 호출은 못 잡는다(2026-12-02 독립 검수의 탐침 실행으로 확인).
export function runsGenerativeImage(command: string): boolean {
  const joined = command.replace(/\\\r?\n/g, '')
  if (!/gen_gptimg\.sh|grok-ask\.sh/.test(joined.replace(/["'\\]/g, ''))) return false
  const first = splitShellWords(command)
  if (hasGenerativeCmd(first.cmds)) return true
  if (!first.unclosed && !/(?:^|[^<])<<(?!<)/.test(command)) return false

  return joined.split('\n').some(line => hasGenerativeCmd(splitShellWords(line).cmds))
}

function hasGenerativeCmd(cmds: string[][]): boolean {
  for (const w of cmds) {
    let i = 0
    for (;;) {
      while (i < w.length && (/^[A-Za-z_][A-Za-z0-9_]*=/.test(w[i]) || SHELL_LEAD.has(w[i]))) i++
      let kind = ''
      if (w[i] === 'uv' && w[i + 1] === 'run') {
        kind = 'uv'
        i += 2
      } else if (WRAPPERS.has(w[i] ?? '')) {
        kind = w[i]
        i += 1
      } else break
      while (w[i]?.startsWith('-')) i += VALUE_OPTS[kind]?.includes(w[i]) ? 2 : 1
      if (kind === 'timeout') i += 1
    }
    const base = (x: string | undefined) => (x ?? '').split('/').pop() ?? ''
    let target = base(w[i])
    let at = i
    if (RUNNERS.test(target)) {
      const py = /^python/.test(target)
      let j = i + 1
      while (w[j]?.startsWith('-') && !(py && /^-[mc]/.test(w[j]))) j += VALUE_OPTS[py ? 'python' : target]?.includes(w[j]) ? 2 : 1
      target = w[j] !== undefined && !w[j].startsWith('-') ? base(w[j]) : ''
      at = j
    }
    if (target === 'gen_gptimg.sh') return true
    if (target === 'grok-ask.sh' && w.slice(at + 1).some(x => x === '--image' || x.startsWith('--image='))) return true
  }

  return false
}

// 한 항목의 «제목 · 고른 답» 목록에서 그림 안 글자 언어 답이 있는가: 제목에 «글자 언어» 가 있고 답이 «영어» 나 «한글» 로 시작하면 참.
// WHY: 그림 안 글자 언어 답 없이는 그림 작업을 막는다(2026-12-02, intent/2026-12-02-figure-text-language-question.md). 판정은 순수 함수로 떼어 시험이 직접 부른다.
// 앞머리 번호 꼴(«1) »)과 앞뒤 공백은 떼고 보며, 직접 입력 글도 같은 기준이다. 모양이 깨진 입력은 거짓.
const LANG_TOPIC = '글자 언어'
const LANG_ANSWER = /^(?:영어|한글)/
const isLangAnswer = (a: unknown) => typeof a === 'string' && LANG_ANSWER.test(a.trim().replace(/^\d+\)\s*/, '').trim())
export function popupLangAnswered(items: unknown): boolean {
  return Array.isArray(items) && items.some(it => {
    const x = it as { title?: unknown; answer?: unknown } | null

    return !!x && typeof x === 'object' && typeof x.title === 'string' && x.title.includes(LANG_TOPIC) && isLangAnswer(x.answer)
  })
}

// AskUserQuestion 결과에서 같은 판정(askPickedWrongBlock 과 같은 결과 꼴: questions[].question · answers[질문 글]). 문항 글에 «글자 언어» 가 있고 고른 답이
// «영어» · «한글» 로 시작하는 문항이 하나라도 있으면 참. 자동 응답(afkTimeoutMs)은 사람의 답이 아니라 치지 않는다. 거부 · 오류 결과는 호출하는 쪽이 이미 거른다.
export function askLangAnswered(result: unknown): boolean {
  const r = result as { questions?: unknown; answers?: unknown; afkTimeoutMs?: unknown } | null
  if (!r || typeof r !== 'object' || r.afkTimeoutMs !== undefined || !Array.isArray(r.questions) || !r.answers || typeof r.answers !== 'object') return false
  const answers = r.answers as Record<string, unknown>

  return r.questions.some(q => {
    const question = (q as { question?: unknown } | null)?.question

    return typeof question === 'string' && question.includes(LANG_TOPIC) && Object.prototype.hasOwnProperty.call(answers, question) && isLangAnswer(answers[question])
  })
}

const FIGURE_DENY =
  '그림이나 시각화 산출물을 만들기 전에 그릴 주체를 결정 팝업(mcp__decision-popup__ask)으로 먼저 물으십시오(사용자 결정 2026-10-28, 모든 그림 요청). 모바일 모드에서는 결정 팝업 대신 AskUserQuestion 으로 묻습니다. ' +
  '선택지: figure 스킬(코드로 그리기: TikZ · matplotlib · drawio) / Codex 이미지 생성(gen_gptimg.sh, main 이 실행 · 모델 · effort 1회 질문 · Codex 한도 3~5배) / Grok(grok-ask.sh --image, 결과는 JPG) / 연결된 다른 에이전트(ListAgents 의 다른 세션에 SendMessage 로 요청). ' +
  '팝업을 띄우고 턴을 끝낸 뒤, 사용자가 고른 대로 진행하십시오. 근거: skills/figure/SKILL.md § 그릴 주체 선택. ' +
  '그릴 주체와 함께 «그림 안 글자 언어»(선택지 «영어» · «한글») 항목도 같은 팝업에서 물으십시오(2026-12-02 사용자 결정).'
// WHY: 그림 안 글자 언어 답이 없을 때의 거부 글(2026-12-02 사용자 결정, intent/2026-12-02-figure-text-language-question.md). 그릴 주체 답은 있고 언어 답만 없는 다섯 가지 대상과 생성형 그림 명령에 쓴다.
const LANG_DENY =
  '그림 안 글자 언어를 먼저 물으십시오. 사람 글 뒤에 «그림 안 글자 언어» 항목의 답(«영어» 또는 «한글»)이 없습니다(사용자 결정 2026-12-02, 모든 그림 작업과 생성형 그림 명령). ' +
  '결정 팝업(mcp__decision-popup__ask)에 제목에 «글자 언어» 가 든 항목을 두고 선택지를 «영어» · «한글» 둘로 물으십시오. 모바일 모드에서는 AskUserQuestion 문항으로 묻습니다. ' +
  '근거: skills/figure/SKILL.md § 그릴 주체 선택.'
const SUBAGENT_LANG_DENY =
  '서브에이전트는 사용자에게 물을 수 없습니다. 그림 작업을 여기서 멈추고 main 에 «그림 안 글자 언어»(영어 · 한글) 질문을 요청하십시오(NEEDS_CONTEXT). ' +
  '근거: skills/figure/SKILL.md § 그릴 주체 선택.'
const SUBAGENT_FIGURE_DENY =
  '서브에이전트는 사용자에게 물을 수 없습니다. 그림이나 시각화 산출물 작업을 여기서 멈추고 main 에 그릴 주체 질문을 요청하십시오(NEEDS_CONTEXT). ' +
  'main 은 결정 팝업으로 그릴 주체를 물은 뒤 다시 소집합니다. 근거: skills/figure/SKILL.md § 그릴 주체 선택.'
const MOBILE_DENY =
  '모바일 모드입니다(해제할 때까지): 설명은 채팅 글로 쓰고, 선택은 AskUserQuestion 으로 띄우십시오. 결정 팝업은 쓰지 않습니다. ' +
  '해제는 /mobile-mode off 명령(또는 띠의 📱 버튼)으로만 합니다. 사람 글로는 바뀌지 않습니다.'
const AGENT_DENY =
  '결정 팝업은 메인 대화에서만 띄웁니다. 서브 에이전트 · 엔진 작업(입력 제안 · 압축)은 팝업을 띄우지 말고 선택지를 메인에 돌려주십시오.'
const FORM_AGENT_DENY =
  '양식 팝업은 메인 대화에서만 띄웁니다. 서브 에이전트 · 엔진 작업(입력 제안 · 압축)은 양식을 띄우지 말고 필요한 입력 항목을 메인에 돌려주십시오.'
const ASK_DENY =
  '결정 팝업이 있는 세션에서는 사용자 선택을 mcp__decision-popup__ask 로 띄웁니다(rules-lazy/answer-detail.md § 문제·선택지 보고 형식 «띄우는 도구»). ' +
  '같은 선택지를 결정 팝업으로 다시 띄우고 턴을 끝내십시오. 선택지 label 에는 값(모델 ID·effort 등)을 그대로 적습니다. ' +
  'AskUserQuestion 은 Confluence «게시 승인» 질문, 사용자가 이번 회차에 모바일·팝업 안 보임이라고 말했을 때만 씁니다.'

// AskUserQuestion 입력의 question · header · options[].label · options[].description 을 이어 붙인 판정 글. 모양이 깨져 있으면 빈 글.
function askText(e: unknown): string {
  const qs = (e as { questions?: unknown }).questions
  if (!Array.isArray(qs)) return ''
  const parts: string[] = []
  for (const q of qs as Record<string, unknown>[]) {
    if (!q || typeof q !== 'object') continue
    for (const v of [q.question, q.header]) if (typeof v === 'string') parts.push(v)
    if (Array.isArray(q.options)) {
      for (const o of q.options as Record<string, unknown>[]) {
        if (!o || typeof o !== 'object') continue
        for (const v of [o.label, o.description]) if (typeof v === 'string') parts.push(v)
      }
    }
  }

  return parts.join('\n')
}

// 작은 번호 글자(원문자 숫자·괄호 숫자·검은 원 숫자·원문자 알파벳)는 사용자 화면에서 작아 읽히지 않는다(2026-10-27 사용자 지시,
// intent/2026-10-27-no-circled-numbers.md). 받은 입력의 모든 문자열에서 «(3)» · «(a)» 꼴로 바꾸고 건수를 센다. 검사·표시는 바꾼 글 기준이다.
function smallNumber(cp: number): string | null {
  const spans: Array<[number, number, number, boolean]> = [
    [0x2460, 0x2473, 1, true], [0x2474, 0x2487, 1, true], [0x2776, 0x277f, 1, true], [0x2780, 0x2789, 1, true], [0x278a, 0x2793, 1, true],
    [0x24b6, 0x24cf, 0x41, false], [0x24d0, 0x24e9, 0x61, false],
  ]
  for (const [lo, hi, base, isDigit] of spans) {
    if (cp >= lo && cp <= hi) return `(${isDigit ? cp - lo + base : String.fromCharCode(base + cp - lo)})`
  }

  return null
}

export function replaceSmallNumbers(v: unknown): { value: unknown; count: number } {
  let count = 0
  const walk = (x: unknown): unknown => {
    if (typeof x === 'string') {
      let out = ''
      for (const ch of x) {
        const sub = smallNumber(ch.codePointAt(0) ?? 0)
        if (sub === null) out += ch
        else { out += sub; count++ }
      }

      return out
    }
    if (Array.isArray(x)) return x.map(walk)
    if (x && typeof x === 'object') return Object.fromEntries(Object.entries(x).map(([k, val]) => [k, walk(val)]))

    return x
  }
  const value = walk(v)

  return { value, count }
}

const PRIOR_ABOUT = '앞선 지시: 관련된 사용자 원문을 이 대화 · 의뢰서 · 메모리에서 찾아 « » 안에 글자 그대로 옮긴다(요약하거나 기억으로 지어 쓰지 않는다). 찾아봐도 없으면 «없음» 으로 시작하고 찾아본 곳을 적는다. 500자까지, 문단은 줄바꿈(\\n)으로 나눈다. 답 글에는 실리지 않는다.'
const INPUT_SCHEMA = {
  type: 'object',
  required: ['title', 'items'],
  properties: {
    title: { type: 'string', description: '팝업 제목(예: 열린 질문 5건)' },
    items: {
      type: 'array',
      minItems: 1,
      maxItems: 9,
      items: {
        type: 'object',
        required: ['id', 'title', 'prior', 'scenario', 'options'],
        properties: {
          id: { type: 'string', description: '항목 표지(예: Q1)' },
          title: { type: 'string', description: '항목 제목 한 줄' },
          prior: { type: 'string', description: `${PRIOR_ABOUT} 안이 그 지시와 어긋나면 problem 첫머리에서 먼저 밝힌다` },
          problem: { type: 'string', description: '무엇이 문제인지. 문단은 줄바꿈(\\n)으로 나눈다. 용어 정의는 terms 칸에' },
          scenario: { type: 'string', description: '문제 자체의 구체 예시: 이 문제가 실제로 어떤 장면에서 생기는지(수치·파일·장면). 선택지 example 은 이 장면에서 그 선택지를 고르면 어떻게 되는지로 쓴다' },
          terms: {
            type: 'array',
            maxItems: 8,
            description: '이 항목에 나오는 그 작업 문서 고유 용어마다 한 줄(«용어 | 설명» 표 한 행): meaning = 설명 열에 들어갈 뜻 + 예시 수치 하나. problem 안에 정의를 이어 붙이지 않는다',
            items: {
              type: 'object',
              required: ['term', 'meaning'],
              properties: {
                term: { type: 'string', description: '용어 이름' },
                meaning: { type: 'string', description: '설명 열에 들어갈 뜻 + 예시 수치 하나, 한 줄' },
              },
            },
          },
          experiments: {
            type: 'array',
            maxItems: 10,
            description: '이 항목의 제목·문제·선택지 어디에든 등장하는 모든 실험·판 이름과 새 판 별칭(예: 등록부 꼴의 판 id, P, R3)마다 무엇을·어떻게·왜를 각 한 줄. 출처(의뢰서·결정 기록·발사 기록)에서 옮기고 없으면 «기록 없음»',
            items: {
              type: 'object',
              required: ['name', 'what', 'how', 'why'],
              properties: {
                name: { type: 'string', description: '판 이름 또는 별칭(예: 판 id, R3)' },
                what: { type: 'string', description: '무엇을 한 판인지 한 줄' },
                how: { type: 'string', description: '어떻게 한 판인지 한 줄' },
                why: { type: 'string', description: '왜 한 판인지 한 줄' },
              },
            },
          },
          options: {
            type: 'array',
            minItems: 2,
            maxItems: OPTIONS_MAX,
            items: {
              type: 'object',
              required: ['label', 'example'],
              properties: {
                label: { type: 'string', description: '선택지 이름 한 줄(번호는 화면이 붙이므로 넣지 않는다)' },
                detail: { type: 'string', description: '무엇을·어떻게 한 줄' },
                pros: { type: 'string', description: '장점 한 줄' },
                cons: { type: 'string', description: '단점 한 줄' },
                example: { type: 'string', description: '위 scenario 장면에서 이 선택지를 고르면 실제로 어떻게 되는지 구체 예시 한 줄(필수, 수치·파일·장면). 기존 실험(판) 하나를 고르는 항목이면 그 실험의 무엇을·어떻게·왜를 두 줄로 요약해 « / » 로 이어 쓴다(판 이름만 금지, 2026-10-23 사용자 지시)' },
              },
            },
          },
        },
      },
    },
  },
} as const

// REF: 양식 도구 입력 꼴, intent/2026-12-08-decision-popup-tabs-form-screen.md 성공 기준 5 ~ 7 과 디자인 견본 판 5 의 SPECS. 상한 값은 validateForm 위 FORM_*_MAX.
const FORM_SCHEMA = {
  type: 'object',
  required: ['title', 'fields'],
  properties: {
    title: { type: 'string', description: '양식 제목(예: 계획 확인)' },
    note: { type: 'string', description: '제목 아래 안내 글. 문단은 줄바꿈(\\n)으로 나눈다' },
    prior: { type: 'string', description: `${PRIOR_ABOUT} 계획 확인(kind: plan)은 필수, 그 밖의 양식은 선택(넣으면 같은 꼴을 지킨다). 안내 글 아래에 보인다` },
    kind: { type: 'string', enum: ['plan'], description: '계획 확인 꼴: 계획 목록(multi) 하나와 preview 만 받고, 계획마다 details 에 who · when · where · what · how · why · example 이 있어야 한다' },
    fields: {
      type: 'array',
      minItems: 1,
      maxItems: 12,
      items: {
        type: 'object',
        required: ['id', 'label', 'type'],
        properties: {
          id: { type: 'string', description: '칸 id: 영문으로 시작하는 영문 · 숫자 · _ 1~32자, 칸마다 다르게' },
          label: { type: 'string', description: '칸 이름 한 줄' },
          type: { type: 'string', enum: ['rows', 'choice', 'multi', 'number', 'text', 'preview'] },
          options: { type: 'array', items: { type: 'string' }, description: 'choice(2~10개) · multi(1~10개)의 선택지' },
          value: { description: 'choice: 미리 고른 선택지(없으면 미선택. 결정 성격의 칸에는 넣지 않는다) · multi: 미리 고른 선택지 배열 · number: 숫자 · text: 처음 글 · preview: 보여 줄 본문(필수, 30줄까지)' },
          details: { type: 'object', description: 'multi 전용 «선택지: {who, when, where, what, how, why, example}». 커서가 놓인(또는 누른) 선택지의 설명이 목록 아래에 보인다' },
          min: { type: 'number' },
          max: { type: 'number' },
          step: { type: 'number', description: 'number 의 − + 간격(기본 1)' },
          placeholder: { type: 'string', description: 'text 의 빈 칸 안내' },
          columns: { type: 'array', maxItems: 3, items: { type: 'object' }, description: 'rows 전용 열 {id, label, type: choice(options) | number(min · max · step)}' },
          rows: { type: 'array', maxItems: 8, items: { type: 'object' }, description: 'rows 전용 줄 {id, label, value: {열 id: 처음 값}}' },
          showWhen: { type: 'object', description: '{field: 앞 칸 id, includes: 값}(multi 칸이 그 값을 포함할 때 보임) 또는 {field, equals: 값}(choice 칸이 그 값일 때 보임)' },
        },
      },
    },
    buttons: { type: 'array', minItems: 1, maxItems: 4, items: { type: 'string' }, description: '버튼 이름 1~4개(계획 확인 꼴은 mod 가 정한다)' },
    refs: {
      type: 'array',
      maxItems: 8,
      description: '참고 문서(계획 문서 · 의뢰서 등) 0~8개. 참고 문서는 안내 글(note)에 적지 말고 여기에 넣는다. 화면의 참고 문서 탭에 문서마다 경로와 무엇을 · 어떻게 · 왜 세 줄로 보인다(답 글에는 실리지 않는다)',
      items: {
        type: 'object',
        required: ['path', 'what', 'how', 'why'],
        properties: {
          path: { type: 'string', description: '문서 경로 한 줄(괄호 · 따옴표로 싸지 않는다)' },
          what: { type: 'string', description: '그 문서에 이번 수정의 무엇이 적혀 있는지 한 줄' },
          how: { type: 'string', description: '그것이 어떻게 반영돼 있는지 한 줄' },
          why: { type: 'string', description: '왜 그렇게 정했는지나 왜 봐야 하는지 한 줄' },
        },
      },
    },
  },
} as const

// 판 이름 꼴은 코드에 두지 않고 하네스 프로젝트 등록부(config/projects/<프로젝트>.json 의 decision_popup.run_name_patterns)에서 읽는다.
// 모든 프로젝트 파일의 꼴을 합쳐 모든 세션에 건다: 세션의 cwd 가 워크스페이스 뿌리나 상위 폴더인 경우가 많아(2026-11-10 실측)
// mod 가 세션의 프로젝트를 알 수 없기 때문이다. 등록된 꼴이 없거나 파일 · 정규식이 깨지면 그 꼴만 빠지고 팝업은 그대로 뜬다.
// \b 는 ASCII 기준이라 «<판>를» 처럼 한글 조사가 붙어도 잡힌다.
// 등록부 꼴 방어(2026-11-10 외부 검증 2회): `(a+)+$` 같은 꼴이 a 27개 + `!` 입력에 11.9초 걸린 재현이 있었다.
// 처음 넣은 금지 목록(중첩 수량자 · 역참조 거름)은 같은 계열의 다른 꼴을 두 번 놓쳤다: 묶음을 한 겹 더 싼 `((b+))+$` 와
// 겹치는 갈래를 반복하는 `(b|b)+$` 가 통과해 b 26개 + `!` 에 1.2~1.3초 걸렸다(2차 재검토 R1). 그래서 허용 문법으로 바꿨다.
// 꼴을 토큰으로 끝까지 읽어 아래에 없는 토큰이 하나라도 있으면 그 꼴을 버린다.
//   위치: \b ^ $ / 원자: 영숫자 · - · _ 글자 그대로, \d, 부정 없는 단순 문자 클래스(글자 · 범위만. 클래스 안의 + . 는 글자다)
//   수량자는 원자에만: ? {m} {m,n}(n ≤ 4). + * {n,} 는 받지 않는다.
//   묶음은 비캡처 (?:…) 한 겹만, 안에는 원자와 그 수량자만, 뒤에는 ? 만. 갈래 | · 임의 글자 . · 캡처 묶음 · 역참조 · 전후방 탐색은 없다.
//   갈래 수의 곱: 수량자마다 (n − m + 1), ? 마다 2(원자에 붙든 묶음에 붙든)를 모두 곱한 값이 RUN_CHOICE_MAX(64) 이하여야 한다.
// 이 문법에서는 일치 길이가 꼴 길이 × 4 이하로 묶이고, 시작 위치마다 엔진이 시도하는 경로 수가 위 갈래 수의 곱으로 묶인다.
// 처음엔 «수량자 붙은 원자 4개 이하» 로 셌는데 묶음 뒤 ? 가 계수에서 빠져, {0,4} 4개 뒤 (?:a)? 6개를 이은 61자 꼴이
// 같은 글자 4,999개 + 다른 글자 하나에 978ms 걸렸다(2026-11-10 qa 반증). 그래서 개수 대신 곱에 상한을 둔다(지금 등록된 꼴의 곱은 18).
// 대조 시간이 글 길이에 선형이라 칸을 자르지 않고 전체 글을 대조한다(자르면 뒤의 판 이름을 놓치고 자른 자리에 가짜 낱말 경계가 생겼다, R3 · R4).
// 둘째 방어로 빈 글 · 평범한 낱말(5자 이상 포함, R2) · 평범한 문장(흔한 짧은 낱말 · 두 자리 수 · 연도 · 대문자 약어 · 한글 낱말)
// 어디에든 맞는 꼴도 버린다. 버린 까닭은 off 에 모아 도구 결과에 한 줄로 알린다.
export const RUN_PATTERN_MAX = 64
const RUN_QUANT_MAX = 4
const RUN_CHOICE_MAX = 64
const RUN_SAMPLES = ['', 'the', '모델', '2026', 'a', 'hello', 'model', '학습데이터', '20261110',
  'This is a plain sentence: we trained the model on 12 of 30 items in 2026 with an API and a GPU.',
  'We compare at most two of them to see if it works, and it did.',
  'There are 12 items in 3 groups, so a 4 is left over by the end of May.',
  '오늘 11월 10일에 API를 호출해서 모델을 학습했고 결과는 좋다. 이 값은 내 표에 둔다.',
  '결정: 이번 실험은 검증데이터기준으로 다시 정리했습니다.']
const RUN_LIT = /^[A-Za-z0-9_-]$/

// p[i] 에서 원자 하나를 읽고 끝 위치를 돌려준다(원자가 아니면 -1).
function runAtomEnd(p: string, i: number): number {
  if (p.startsWith('\\d', i)) return i + 2
  if (RUN_LIT.test(p[i] ?? '')) return i + 1
  if (p[i] !== '[' || p[i + 1] === '^') return -1
  let j = i + 1
  while (j < p.length && p[j] !== ']') {
    if ('\\[^'.includes(p[j])) return -1
    j++
  }
  return j > i + 1 && j < p.length ? j + 1 : -1
}

// p[i] 에서 수량자를 읽고 [끝 위치, 갈래 수] 를 돌려준다(수량자가 없으면 [i, 1], 문법 밖이면 [-1, 0]).
function runQuant(p: string, i: number): [number, number] {
  if (p[i] === '?') return [i + 1, 2]
  if (p[i] !== '{') return [i, 1]
  const m = /^\{(\d+)(?:,(\d+))?\}/.exec(p.slice(i))
  if (!m) return [-1, 0]
  const lo = Number(m[1])
  const hi = Number(m[2] ?? m[1])
  return lo <= hi && hi <= RUN_QUANT_MAX ? [i + m[0].length, hi - lo + 1] : [-1, 0]
}

export function runPatternProblem(p: string): string | null {
  if (p.length === 0 || p.length > RUN_PATTERN_MAX) return `길이 ${p.length}자(1~${RUN_PATTERN_MAX}자만 받음)`
  const badQuant = (at: number) => `수량자는 ? · {m} · {m,n}(n ≤ ${RUN_QUANT_MAX})만(${at + 1}번째 글자)`
  let choices = 1
  let i = 0
  while (i < p.length) {
    if (p.startsWith('\\b', i)) { i += 2; continue }
    if (p[i] === '^' || p[i] === '$') { i += 1; continue }
    if (p.startsWith('(?:', i)) {
      let j = i + 3
      while (j < p.length && p[j] !== ')') {
        const a = runAtomEnd(p, j)
        if (a < 0) return `묶음 안에는 원자만(${j + 1}번째 글자 «${p[j]}»)`
        const [q, k] = runQuant(p, a)
        if (q < 0) return badQuant(a)
        choices *= k
        j = q
      }
      if (j >= p.length || j === i + 3) return '빈 묶음이나 닫히지 않은 묶음'
      i = j + 1
      if (p[i] === '?') { i++; choices *= 2 }
      else if (i < p.length && '*+{'.includes(p[i])) return '묶음 뒤에는 ? 만'
      continue
    }
    const a = runAtomEnd(p, i)
    if (a < 0) return `허용 문법 밖의 글자 «${p[i]}»(${i + 1}번째)`
    const [q, k] = runQuant(p, a)
    if (q < 0) return badQuant(a)
    choices *= k
    i = q
  }
  if (choices > RUN_CHOICE_MAX) return `갈래 수의 곱 ${choices}(${RUN_CHOICE_MAX}까지만)`
  let re: RegExp
  try {
    re = new RegExp(p)
  } catch {
    return '정규식 오류'
  }
  const hit = RUN_SAMPLES.map(s => re.exec(s)).find(m => m !== null)
  return hit ? `아무 글에나 맞음(«${hit[0]}»)` : null
}

export async function loadRunNamePatterns(list: (p: string) => Promise<readonly { name: string }[]>,
  readFile: (p: string) => Promise<unknown>, projectsDir: string): Promise<{ patterns: RegExp[]; off: string[] }> {
  const patterns: RegExp[] = []
  const off: string[] = []
  let names: string[] = []
  try {
    names = (await list(projectsDir)).map(x => x.name).filter(n => n.endsWith('.json')).sort()
  } catch {
    return { patterns, off: ['등록부 폴더를 읽지 못함'] }
  }
  for (const n of names) {
    try {
      const cfg = JSON.parse(String(await readFile(`${projectsDir}/${n}`))) as { decision_popup?: { run_name_patterns?: unknown } }
      const pats = cfg.decision_popup?.run_name_patterns
      for (const p of Array.isArray(pats) ? pats : []) {
        const why = typeof p === 'string' ? runPatternProblem(p) : '문자열 아님'
        if (why) off.push(`${n} 의 꼴 하나 제외(${why})`)
        else patterns.push(new RegExp(p as string, 'g'))
      }
    } catch {
      off.push(`${n} 를 읽지 못함`)
    }
  }
  return { patterns, off }
}

function validate(raw: unknown, runNames: readonly RegExp[] = []): DecisionRequest | string {
  const r = raw as { title?: unknown; items?: unknown }
  if (typeof r.title !== 'string' || !Array.isArray(r.items) || r.items.length === 0) {
    return 'title(문자열)과 items(1개 이상)가 필요합니다'
  }
  const items: DecisionItem[] = []
  for (const it of r.items as DecisionItem[]) {
    if (!it || typeof it.id !== 'string' || typeof it.title !== 'string' || !Array.isArray(it.options)) {
      return '각 항목에 id·title·options 가 필요합니다'
    }
    if (it.options.length < 2 || it.options.length > OPTIONS_MAX) {
      return `${it.id}: 선택지는 2~${OPTIONS_MAX}개여야 합니다`
    }
    // 장단점 표 아래 «선택지별 예시» 는 항상 그린다(개정 17 보충, 2026-10-21 사용자 «항상»): 예시가 빈 선택지는 받지 않는다.
    const noExample = it.options.findIndex(o => !o || typeof o.label !== 'string' || typeof o.example !== 'string' || !o.example.trim())
    if (noExample >= 0) {
      return `${it.id}: ${noExample + 1}번 선택지에 label 과 example(구체 예시 한 줄)이 필요합니다`
    }
    // 문제 자체의 구체 예시(개정 19): 필수. 선택지별 예시는 이 장면의 하위 단계로 그려진다.
    const scenario = typeof (it as { scenario?: unknown }).scenario === 'string' ? clean((it as { scenario: string }).scenario).trim() : ''
    if (!scenario) {
      return `${it.id}: scenario(문제 자체의 구체 예시 한 줄: 이 문제가 실제로 생기는 장면)가 필요합니다`
    }
    const checked = checkPrior(it.id, it.prior)
    if (typeof checked === 'string') return checked
    const { prior } = checked
    // 용어 칸(개정 19): 선택. 있으면 원소마다 term·meaning 이 비어 있지 않아야 한다.
    const rawTerms: unknown = (it as { terms?: unknown }).terms
    if (rawTerms !== undefined && (!Array.isArray(rawTerms) || rawTerms.length > 8)) {
      return `${it.id}: terms 는 최대 8개의 배열이어야 합니다`
    }
    const terms: Array<{ term: string; meaning: string }> = []
    for (const [i, x] of ((rawTerms ?? []) as Partial<Record<'term' | 'meaning', unknown>>[]).entries()) {
      const cell = (v: unknown) => (typeof v === 'string' ? clean(v).trim() : '')
      const row = { term: cell(x?.term), meaning: cell(x?.meaning) }
      if (!row.term || !row.meaning) {
        return `${it.id}: 용어 칸(terms) ${i + 1}번 행의 term·meaning 은 모두 비어 있지 않은 글이어야 합니다`
      }
      terms.push(row)
    }
    const problem = typeof it.problem === 'string' ? cleanPara(it.problem) : undefined
    // 화면이 «1) » 번호를 붙이므로, 모델이 label 앞에 붙여 보낸 번호(«1) », «2. », «(3) »)는 뗀다(2026-10-21 «1) 1)» 겹침).
    // «.» 는 뒤에 공백이 있을 때만 번호로 본다: «2.5배 방식»·«1.0 버전» 같은 이름을 지키기 위해서다(qa 2026-10-21).
    const options = it.options.map(o => {
      const label = clean(o.label)

      return {
        label: label.replace(/^\s*\(?\d+(?:\)\s*|\.\s+)/, '') || label,
        detail: optClean(o.detail), pros: optClean(o.pros), cons: optClean(o.cons), example: clean(o.example),
      }
    })
    // 실험 정리 표(2026-10-23 사용자 지시): 0e39c90ba 문구 규칙 뒤 같은 날 재발 → 도구 거부로 구조화.
    // 판 이름 꼴(등록부 decision_popup.run_name_patterns)이 글에 나오면 experiments 에 같은 이름이 있어야 하고, 칸이 비어도 거부한다. 별칭(P·R3)은 기계가 못 찾는다.
    const rawExp: unknown = (it as { experiments?: unknown }).experiments
    if (rawExp !== undefined && (!Array.isArray(rawExp) || rawExp.length > 10)) {
      return `${it.id}: experiments 는 최대 10개의 배열이어야 합니다`
    }
    const experiments: DecisionExperiment[] = []
    for (const [i, x] of ((rawExp ?? []) as Partial<Record<keyof DecisionExperiment, unknown>>[]).entries()) {
      const cell = (v: unknown) => (typeof v === 'string' ? clean(v).trim() : '')
      const row = { name: cell(x?.name), what: cell(x?.what), how: cell(x?.how), why: cell(x?.why) }
      if (!row.name || !row.what || !row.how || !row.why) {
        return `${it.id}: 실험 정리 표(experiments) ${i + 1}번 행의 name·what·how·why 는 모두 비어 있지 않은 글이어야 합니다`
      }
      experiments.push(row)
    }
    // 칸 전체를 대조하고(허용 문법이라 선형), 찾은 이름과 표의 이름은 둘 다 소문자로 맞춰 비교한다.
    const runs = (s: string) => runNames.flatMap(re => s.match(re) ?? [])
    const lc = (s: string) => s.toLowerCase()
    const known = new Set(experiments.flatMap(x => [lc(x.name), ...runs(x.name).map(lc), ...runs(lc(x.name)).map(lc)]))
    const fields = [clean(it.title), prior, problem ?? '', scenario, ...terms.flatMap(t => [t.term, t.meaning]), ...options.flatMap(o => [o.label, o.detail ?? '', o.pros ?? '', o.cons ?? '', o.example])]
    const lost = [...new Set(fields.flatMap(runs))].filter(n => !known.has(lc(n)))
    if (lost.length > 0) {
      return `${it.id}: 실험 정리 표(experiments)에 없는 판: ${lost.join(', ')} — 항목에 나오는 판·별칭마다 무엇을·어떻게·왜 한 줄씩 넣으십시오`
    }
    items.push({ id: clean(it.id), title: clean(it.title), prior, problem, scenario, ...(terms.length > 0 ? { terms } : {}), options, ...(experiments.length > 0 ? { experiments } : {}) })
  }

  return { title: clean(r.title), items }
}

// 모델이 보낸 글은 받을 때 한 번 정리한다(2026-10-21 security·qa): 줄 구분 문자는 « / » 로(oneLine), 그 밖의 제어 문자(C0·DEL·C1)와
// 방향 제어 문자(U+202A~202E · U+2066~2069)는 지운다. 정리하지 않으면 ① 엔진이 제어 문자 든 글을 그리기 거부하고(«a text child holds a
// control character») ② 확정·닫힘 메시지의 줄 꼴을 꾸며 외부 모델 게이트(scripts/external-model-gate.py popup_answers)를 속일 수 있다.
const DROP = (c: number) => c < 0x20 || (c >= 0x7f && c <= 0x9f) || (c >= 0x202a && c <= 0x202e) || (c >= 0x2066 && c <= 0x2069)
function clean(s: string): string {
  let out = ''
  for (const ch of oneLine(s)) if (!DROP(ch.codePointAt(0) ?? 0)) out += ch

  return out
}
// problem 전용(개정 19): 줄바꿈(\n, CRLF·CR 포함)은 문단 구분으로 남기고 줄마다 clean, 연속 빈 줄은 하나로, 앞뒤 공백·빈 줄은 뗀다.
function cleanPara(s: string): string {
  const out: string[] = []
  for (const line of String(s).split(/\r\n|\r|\n/)) {
    const t = clean(line).trim()
    if (t || (out.length > 0 && out[out.length - 1] !== '')) out.push(t)
  }
  while (out.length > 0 && out[out.length - 1] === '') out.pop()

  return out.join('\n')
}
// 문단 목록(빈 줄 제외). 그리기와 창 높이 계산이 같이 쓴다.
const paragraphs = (p: string | undefined): string[] => (p ? p.split('\n').filter(Boolean) : [])
const optClean = (s: string | undefined) => (typeof s === 'string' ? clean(s) : undefined)

// 글자색: 보색 짝으로 칸끼리 갈라 본다(2026-10-21 사용자 지시). 제목 파랑 ↔ 항목 번호·이동 주황, 문제 노랑 ↔ 안 고른 선택지 보라,
// 장점 초록 ↔ 단점 분홍, 고른 선택지 초록. 어두운·밝은 테마마다 값을 따로 두고(하네스 띠 팔레트와 같은 계열) Claude Code 테마 이름이
// light 로 시작하면 밝은 팔레트를 쓴다. 읽기 실패는 어두운 팔레트.
// 선택지 설명(detail)은 흐린 글자만으로는 안 보인다는 지적(2026-10-21)에 따라 바탕을 깔고 그 위에 대비되는 글자색(detailFg/detailBg)을 쓴다.
// 장점·단점은 선택지마다 따로 두지 않고 페이지 아래에 «선택지 · 장점 · 단점» 테두리 표 하나로 모은다(2026-10-21 사용자 지시).
type Palette = {
  title: string; id: string; problem: string; label: string; picked: string; unpicked: string; detail: string
  detailFg: string; detailBg: string; border: string; pros: string; cons: string; nav: string; missing: string; hitFg: string; hitBg: string
  // WHY: 아직 안 연 용어 탭의 글자색 · 바탕색. 고른 탭 · 강조 줄 · 설명 바탕과 겹치지 않는 값이다(2026-12-25 사용자 확정 «용어 탭을 눈에 띄게»).
  freshFg: string; freshBg: string
}
const PALETTES: Record<'dark' | 'light', Palette> = {
  dark: { title: '#A9D8FF', id: '#FFC4A3', problem: '#F6E3A1', label: '#ECEBF5', picked: '#A8E6C1', unpicked: '#C9B8FF', detail: '#8D8AA6',
    detailFg: '#FFE7B3', detailBg: '#353A5C', border: '#6B6F8E', pros: '#A8E6C1', cons: '#FFA8C5', nav: '#FFC4A3', missing: '#FFA8C5',
    hitFg: '#F2FFF6', hitBg: '#2F5A43', freshFg: '#2A1E00', freshBg: '#FFC94D' },
  light: { title: '#2F6FA8', id: '#B5582B', problem: '#94740F', label: '#242132', picked: '#2E8A57', unpicked: '#6A4FC0', detail: '#8A879C',
    detailFg: '#3A2E6E', detailBg: '#E6E1F7', border: '#B7B2CC', pros: '#2E8A57', cons: '#C23B6A', nav: '#B5582B', missing: '#C23B6A',
    hitFg: '#14301F', hitBg: '#CDEBD8', freshFg: '#2A1E00', freshBg: '#F5A800' },
}

// WHY: 창 높이는 머리 · 탭 · 빈 줄 3줄 + 가장 긴 탭 본문 + 장단점 표(테두리 2 · 머리 1 · 선택지마다 2: 행 + 구분선) + 이동 2줄이다.
// 탭 본문: 선택 = 앞선 지시(있으면 문단 수 + 이름 · 빈 줄 2) + 문제 문단마다 2 + 1 + 선택지마다 2(이름 · 설명) + 직접 입력 1, 예시 = 3 + 선택지 수, 용어 · 실험 = 행마다 2 + 3.
// 40줄을 넘으면 창이 스크롤한다(2026-10-21 상한, 2026-12-08 탭 개편 뒤 같은 상한). 긴 문단이 접혀 늘어나는 줄은 세지 않는다.
function wantedRows(req: DecisionRequest): number {
  const per = req.items.map(it => {
    const n = it.options.length
    const body = Math.max((it.prior ? paragraphs(it.prior).length + 2 : 0) + paragraphs(it.problem).length * 2 + 1 + n * 2 + 1, 3 + n,
      it.terms ? it.terms.length * 2 + 3 : 1, it.experiments ? it.experiments.length * 2 + 3 : 0)

    return 3 + body + (it.options.some(o => o.pros || o.cons) ? n * 2 + 3 : 0) + 2
  })

  return Math.min(40, Math.max(14, ...per, req.items.length + 7))
}

// 답 메시지는 항목당 한 줄이다. 외부 모델 게이트(scripts/external-model-gate.py popup_answers)가 «- » 줄의 마지막 «: » 뒤를
// 사용자 답으로 읽으므로, 모델이 쓴 제목·표지·이름에 줄바꿈이 있으면 가짜 «- » 줄을 만들 수 있다. 줄바꿈은 « / » 로 바꾼다(2026-10-21).
// 줄 구분 문자: LF·VT·FF·CR·FS·GS·RS·US·NEL·LS·PS. Python splitlines() 가 나누는 문자를 모두 덮는다(qa 2026-10-21).
const LINE_BREAK = (c: number) => (c >= 0x0a && c <= 0x0d) || (c >= 0x1c && c <= 0x1e) || c === 0x1f || c === 0x85 || c === 0x2028 || c === 0x2029
const oneLine = (s: string) => {
  let out = ''
  for (const ch of String(s)) out += LINE_BREAK(ch.codePointAt(0) ?? 0) ? ' / ' : ch

  return out.replace(/ \/ (?:\s*\/ )+/g, ' / ')
}

// 한 항목의 답을 한 줄 글로. 직접 입력도 같은 방식으로 한 줄로 싣는다.
function pickedText(it: DecisionItem, k: number | undefined, free: string | undefined): string | undefined {
  if (k === FREE && free !== undefined) return `직접 입력) ${oneLine(free)}`
  const opt = k === undefined ? undefined : it.options[k]

  return opt ? `${k! + 1}) ${oneLine(opt.label)}` : undefined
}

// 한 항목의 답 원문(번호 선택지의 이름 또는 직접 입력 글). popupLangAnswered 가 구조로 받도록 «n) » 나 «직접 입력) » 꼴을 붙이지 않는다.
function pickedAnswer(it: DecisionItem, k: number | undefined, free: string | undefined): string | undefined {
  if (k === FREE) return free
  const opt = k === undefined ? undefined : it.options[k]

  return opt?.label
}

function answerText(req: DecisionRequest, chosen: Record<string, number>, free: Record<string, string>): string {
  const lines = req.items.map(it => `- ${oneLine(it.id)} ${oneLine(it.title)}: ${pickedText(it, chosen[it.id], free[it.id]) ?? '(미선택)'}`)

  return [`[결정 팝업 확인] ${oneLine(req.title)}`, ...lines].join('\n')
}

// WHY: 양식 입력 상한(2026-12-08, 의뢰서 성공 기준 6). 창 높이 상한 40줄(wantedRows 와 같은 값)에 칸마다 이름 · 본문 · 빈 줄이 들어
// 칸 12개, 고르기 선택지 10개(디자인 견본의 Codex 모델 목록 8개 + 여유), 줄 묶음 8줄 · 열 3개, 버튼 4개, 본문 미리보기 30줄로 둔다.
const FORM_FIELDS_MAX = 12
const FORM_OPTIONS_MAX = 10
const FORM_ROWS_MAX = 8
const FORM_COLUMNS_MAX = 3
const FORM_BUTTONS_MAX = 4
const FORM_PREVIEW_LINES_MAX = 30
// WHY: 글 길이 상한(코드 포인트 수, 2026-12-08 1차 검수 반송 결정 F). 제목은 결정 팝업 이어 붙인 제목 상한(TITLE_MAX 120)과 같게, 칸 이름 · 선택지는
// 창 폭 100칸 안팎의 한두 줄, 버튼은 한 줄에 넷이 놓이는 길이, 설명 칸 · 미리보기 한 줄은 두세 줄, 안내 글 · 처음 글은 미룬 삭제 안내 상한(NOTICE_MAX 1,000)을 넘지 않게 둔다.
const FORM_LEN = { title: 120, note: 1000, label: 80, option: 120, button: 40, placeholder: 80, text: 500, previewLine: 200, detail: 300 } as const
// WHY: 참고 문서는 8개까지, 네 칸은 각 200자 한 줄까지(intent/2026-12-08-decision-popup-tabs-form-screen.md 개정 3 기본값).
const FORM_REFS_MAX = 8
const FORM_REF_LEN = 200
const REF_KEYS = ['path', 'what', 'how', 'why'] as const
const tooLong = (s: string, max: number) => [...s].length > max
// WHY: 조사는 끝 글자의 받침으로 고른다. 영문 이름은 읽는 소리로 받침이 나는 끝(label · when · what · title · example 의 l · m · n · k · t · p · b · le)만 «은»이다(2026-12-08 둘째 판 검수 비차단 P7).
const topic = (w: string) => {
  const ch = w.codePointAt(w.length - 1) ?? 0
  if (ch >= 0xac00 && ch <= 0xd7a3) return (ch - 0xac00) % 28 ? '은' : '는'

  return /([lmnktpb]|le)$/i.test(w) ? '은' : '는'
}
const lenError = (at: string, what: string, s: string, max: number) => `${at}: ${what}${topic(what)} ${max}자까지입니다(${[...s].length}자)`
// WHY: 칸 · 줄 · 열 id 는 화면 요소 주소(f-<칸>-<줄>-<열>-<번호>)와 상태 객체 키에 그대로 들어간다. «-» 가 없어야 두 주소가 겹치지 않고,
// 영문으로 시작해야 «__proto__» 같은 이름이 상태 객체의 원형을 건드리지 않는다.
const FORM_ID = /^[A-Za-z][A-Za-z0-9_]{0,31}$/
const FORM_TYPES = ['rows', 'choice', 'multi', 'number', 'text', 'preview'] as const
// NEVER: PLAN_BUTTONS[0] 과 PLAN_MARK 를 scripts/plan-confirm-gate.py 의 FORM_PLAN_CONFIRM · FORM_PLAN_MARK 와 따로 바꾸지 않는다(양쪽 시험이 글자를 대조한다).
const PLAN_BUTTONS = ['확정: 고른 계획대로 진행', '고칠 곳 있음']
const PLAN_MARK = '- 양식 꼴: 계획 확인'
const CONFIRM_PREFIX = '확정:'
const DIRECT_MARK = '직접 입력)'
const PLAN_FIX: FormField = { id: 'fix', label: '고칠 곳', type: 'text', value: '', placeholder: '고칠 곳이 있으면 적어 주십시오' }
const W6: Array<[keyof FormDetail, string]> = [['who', '누가'], ['when', '언제'], ['where', '어디서'], ['what', '무엇을'], ['how', '어떻게'], ['why', '왜']]
const DETAIL_KEYS: Array<keyof FormDetail> = [...W6.map(([k]) => k), 'example']

// WHY: «앞선 지시» 칸 검사(intent/2026-12-08-decision-popup-tabs-form-screen.md 개정 4). 받는 꼴은 속이 있는 « » 인용이 든 글이나 «없음» 으로 시작하는 글 둘뿐이고,
// 적은 원문이 진짜 사용자 글인지는 대조하지 않는다(개정 4 «범위 밖»). 길이를 꼴보다 먼저 보아 넘치는 글을 자르지 않고 글자 수로 알린다.
// 거부 글에 두 꼴과 예시를 다 싣는 까닭은 떠 있는 세션이 이 칸이 없는 옛 도구 설명을 볼 수 있어서다. 받은 글은 거부 글에 되싣지 않는다.
const PRIOR_MAX = 500
const PRIOR_QUOTE = /«[^«»]*[^«»\s\p{Cf}][^«»]*»/u
const PRIOR_HELP = `prior(앞선 지시) 칸에는 두 꼴 가운데 하나를 ${PRIOR_MAX}자 안으로 적어야 합니다. ` +
  '1) 이 결정과 관련된 사용자 원문을 이 대화 · 의뢰서 · 메모리에서 찾아 « » 안에 글자 그대로 옮긴 글 2) 찾아봐도 없으면 «없음» 으로 시작하고 찾아본 곳을 적은 글. ' +
  '예: prior: "2026-12-25 «용어 탭을 눈에 띄게»" 또는 prior: "없음: 이 대화 · 의뢰서 · 메모리에서 찾지 못함"'
function checkPrior(at: string, v: unknown): { prior: string } | string {
  const prior = typeof v === 'string' ? cleanPara(v) : ''
  if (tooLong(prior, PRIOR_MAX)) return `${lenError(at, 'prior', prior, PRIOR_MAX)}. ${PRIOR_HELP}`

  return prior.startsWith('없음') || PRIOR_QUOTE.test(prior) ? { prior } : `${at}: ${PRIOR_HELP}`
}

type Raw = Record<string, unknown>
const isObj = (v: unknown): v is Raw => !!v && typeof v === 'object' && !Array.isArray(v)
const str = (v: unknown) => (typeof v === 'string' ? clean(v).trim() : '')
const finite = (v: unknown) => (typeof v === 'number' && Number.isFinite(v) ? v : undefined)
// WHY: 칸 id 가 toString · constructor 같은 이름이어도 원형의 속성을 읽지 않게 자기 속성만 읽는다(2026-12-08 1차 검수 반송 결정 F)
const own = <T,>(o: Record<string, T>, k: string): T | undefined => (Object.prototype.hasOwnProperty.call(o, k) ? o[k] : undefined)
type NumberLimits = { min?: number; max?: number; step: number }
const inRange = (n: number, c: NumberLimits) => (c.min === undefined || n >= c.min) && (c.max === undefined || n <= c.max)
const numberDefault = (c: NumberLimits) => c.min ?? Math.min(0, c.max ?? 0)

function formOptions(at: string, v: unknown, lo: number): string[] | string {
  if (!Array.isArray(v) || v.length < lo || v.length > FORM_OPTIONS_MAX) return `${at}: options 는 ${lo}~${FORM_OPTIONS_MAX}개의 배열이어야 합니다`
  const out = v.map(str)
  if (out.some(o => !o)) return `${at}: options 의 선택지는 비어 있지 않은 글이어야 합니다`
  const long = out.find(o => tooLong(o, FORM_LEN.option))
  if (long !== undefined) return lenError(at, '선택지', long, FORM_LEN.option)

  return new Set(out).size === out.length ? out : `${at}: options 에 같은 선택지가 두 번 있습니다`
}

function formLimits(at: string, x: Raw): NumberLimits | string {
  const min = finite(x.min)
  const max = finite(x.max)
  const step = x.step === undefined ? 1 : finite(x.step)
  if ((x.min !== undefined && min === undefined) || (x.max !== undefined && max === undefined)) return `${at}: min · max 는 숫자여야 합니다`
  if (min !== undefined && max !== undefined && min > max) return `${at}: min 이 max 보다 큽니다`
  if (step === undefined || step <= 0) return `${at}: step 은 0 보다 큰 숫자여야 합니다`

  return { ...(min !== undefined ? { min } : {}), ...(max !== undefined ? { max } : {}), step }
}

function formRows(at: string, x: Raw): Raw | string {
  if (!Array.isArray(x.columns) || x.columns.length === 0 || x.columns.length > FORM_COLUMNS_MAX) return `${at}: columns 는 1~${FORM_COLUMNS_MAX}개의 배열이어야 합니다`
  const columns: FormColumn[] = []
  for (const [j, c] of x.columns.entries()) {
    const cw = `${at} ${j + 1}번 열`
    if (!isObj(c) || typeof c.id !== 'string' || !FORM_ID.test(c.id)) return `${cw}: id 는 영문으로 시작하는 영문 · 숫자 · _ 1~32자여야 합니다`
    if (columns.some(k => k.id === c.id)) return `${cw}: 열 id 가 겹칩니다`
    const label = str(c.label)
    if (!label) return `${cw}: label 이 필요합니다`
    if (tooLong(label, FORM_LEN.label)) return lenError(cw, 'label', label, FORM_LEN.label)
    if (c.type === 'choice') {
      const options = formOptions(cw, c.options, 2)
      if (typeof options === 'string') return options
      columns.push({ id: c.id, label, type: 'choice', options })
    } else if (c.type === 'number') {
      const lim = formLimits(cw, c)
      if (typeof lim === 'string') return lim
      columns.push({ id: c.id, label, type: 'number', ...lim })
    } else return `${cw}: type 은 choice · number 가운데 하나여야 합니다`
  }
  if (!Array.isArray(x.rows) || x.rows.length === 0 || x.rows.length > FORM_ROWS_MAX) return `${at}: rows 는 1~${FORM_ROWS_MAX}개의 배열이어야 합니다`
  const rows: Array<{ id: string; label: string; value: Record<string, FormCell> }> = []
  for (const [j, r] of x.rows.entries()) {
    const rw = `${at} ${j + 1}번 줄`
    if (!isObj(r) || typeof r.id !== 'string' || !FORM_ID.test(r.id)) return `${rw}: id 는 영문으로 시작하는 영문 · 숫자 · _ 1~32자여야 합니다`
    if (rows.some(k => k.id === r.id)) return `${rw}: 줄 id 가 겹칩니다`
    const label = str(r.label)
    if (!label) return `${rw}: label 이 필요합니다`
    if (tooLong(label, FORM_LEN.label)) return lenError(rw, 'label', label, FORM_LEN.label)
    if (r.value !== undefined && !isObj(r.value)) return `${rw}: value 는 «열 id: 값» 객체여야 합니다`
    const given = (r.value ?? {}) as Raw
    const cells: Array<[string, FormCell]> = []
    for (const c of columns) {
      const got = own(given, c.id)
      if (c.type === 'choice') {
        const s = got === undefined || got === null ? null : str(got)
        if (s !== null && !c.options.includes(s)) return `${rw}: ${c.label} 값이 선택지에 없습니다`
        cells.push([c.id, s])
      } else {
        const n = got === undefined ? numberDefault(c) : finite(got)
        if (n === undefined || !inRange(n, c)) return `${rw}: ${c.label} 값이 숫자가 아니거나 min · max 밖입니다`
        cells.push([c.id, n])
      }
    }
    rows.push({ id: r.id, label, value: Object.fromEntries(cells) })
  }

  return { id: '', label: '', type: 'rows', columns, rows }
}

// WHY: 계획 확인 꼴(plan)이면 계획 목록의 선택지마다 육하원칙 여섯 칸과 예시를 강제한다(2026-12-08 사용자 결정, intent/2026-12-08-decision-popup-tabs-form-screen.md 성공 기준 7).
function formField(at: string, x: Raw, type: string, plan: boolean): Raw | string {
  if (type === 'choice') {
    const options = formOptions(at, x.options, 2)
    if (typeof options === 'string') return options
    const value = x.value === undefined || x.value === null ? null : str(x.value)
    if (value !== null && !options.includes(value)) return `${at}: value 가 선택지에 없습니다`

    return { type, options, value }
  }
  if (type === 'multi') {
    const options = formOptions(at, x.options, 1)
    if (typeof options === 'string') return options
    if (x.value !== undefined && !Array.isArray(x.value)) return `${at}: value 는 선택지 배열이어야 합니다`
    const picked = Array.isArray(x.value) ? x.value.map(str) : undefined
    if (picked?.some(p => !options.includes(p))) return `${at}: value 에 선택지에 없는 값이 있습니다`
    if (x.details !== undefined && !isObj(x.details)) return `${at}: details 는 «선택지: 설명» 객체여야 합니다`
    const entries: Array<[string, FormDetail]> = []
    for (const [k, d] of Object.entries((x.details ?? {}) as Raw)) {
      const key = str(k)
      if (!options.includes(key)) return `${at}: details 의 «${key}» 가 선택지에 없습니다`
      const row = isObj(d) ? (Object.fromEntries(DETAIL_KEYS.map(w => [w, str(own(d, w))])) as FormDetail) : null
      if (!row || DETAIL_KEYS.some(w => !row[w])) return `${at}: «${key}» 의 설명에 who · when · where · what · how · why · example 이 모두 있어야 합니다`
      const longKey = DETAIL_KEYS.find(w => tooLong(row[w], FORM_LEN.detail))
      if (longKey) return lenError(at, `«${key}» 의 설명 ${longKey}`, row[longKey], FORM_LEN.detail)
      entries.push([key, row])
    }
    const lacking = plan ? options.find(o => !entries.some(([k]) => k === o)) : undefined
    if (lacking !== undefined) return `${at}: 계획 «${lacking}» 에 육하원칙(who · when · where · what · how · why)과 example 이 필요합니다`
    const value = picked ? options.filter(o => picked.includes(o)) : plan ? [...options] : []

    return { type, options, value, ...(entries.length > 0 ? { details: Object.fromEntries(entries) } : {}) }
  }
  if (type === 'number') {
    const lim = formLimits(at, x)
    if (typeof lim === 'string') return lim
    const value = x.value === undefined ? numberDefault(lim) : finite(x.value)
    if (value === undefined || !inRange(value, lim)) return `${at}: value 가 숫자가 아니거나 min · max 밖입니다`

    return { type, value, ...lim }
  }
  if (type === 'text') {
    if (x.value !== undefined && typeof x.value !== 'string') return `${at}: value 는 글이어야 합니다`
    const placeholder = str(x.placeholder)
    const value = str(x.value)
    if (tooLong(value, FORM_LEN.text)) return lenError(at, 'value', value, FORM_LEN.text)
    if (tooLong(placeholder, FORM_LEN.placeholder)) return lenError(at, 'placeholder', placeholder, FORM_LEN.placeholder)

    return { type, value, ...(placeholder ? { placeholder } : {}) }
  }
  const value = typeof x.value === 'string' ? cleanPara(x.value) : ''
  if (!value) return `${at}: preview 는 value(보여 줄 본문)가 필요합니다`
  if (value.split('\n').length > FORM_PREVIEW_LINES_MAX) return `${at}: preview 는 ${FORM_PREVIEW_LINES_MAX}줄까지입니다`
  const longLine = value.split('\n').find(l => tooLong(l, FORM_LEN.previewLine))
  if (longLine !== undefined) return lenError(at, 'preview 한 줄', longLine, FORM_LEN.previewLine)

  return { type: 'preview', value }
}

// WHY: 참고 문서 칸은 다른 글 칸처럼 정리(clean)해 받지 않고 거부한다. 줄바꿈 · 제어 문자는 clean 이 « / » 로 바꾸는 줄 구분 문자(LINE_BREAK)와
// 지우는 문자(DROP)다. clean 결과와 견주지 않는 까닭은 clean 이 « / / » 같은 글도 줄여 바꾸기 때문이다
// (docs/superpowers/plans/2026-12-15-form-reference-docs-tab.md 3절 1번 · 4절 3번).
function formRefs(v: unknown): FormRef[] | string {
  if (v === undefined) return []
  if (!Array.isArray(v) || v.length > FORM_REFS_MAX) return `refs 는 0~${FORM_REFS_MAX}개의 배열이어야 합니다`
  const out: FormRef[] = []
  for (const [i, r] of v.entries()) {
    const at = `refs ${i + 1}번`
    if (!isObj(r)) return `${at}: 객체가 아닙니다`
    const extra = Object.keys(r).find(k => !(REF_KEYS as readonly string[]).includes(k))
    if (extra !== undefined) return `${at}: 모르는 키가 있습니다: «${clean(extra)}»(path · what · how · why 만 받습니다)`
    const row = {} as FormRef
    for (const k of REF_KEYS) {
      const s = own(r, k)
      if (typeof s !== 'string' || !s.trim()) return `${at}: ${k} 칸에 비어 있지 않은 한 줄 글이 있어야 합니다`
      if ([...s].some(ch => LINE_BREAK(ch.codePointAt(0) ?? 0) || DROP(ch.codePointAt(0) ?? 0))) return `${at}: ${k} 칸에 줄바꿈이나 제어 문자를 쓸 수 없습니다`
      if (tooLong(s.trim(), FORM_REF_LEN)) return lenError(at, k, s.trim(), FORM_REF_LEN)
      row[k] = s.trim()
    }
    out.push(row)
  }

  return out
}

export function validateForm(raw: unknown): FormRequest | string {
  if (!isObj(raw)) return '입력이 객체가 아닙니다'
  const title = str(raw.title)
  if (!title) return 'title(비어 있지 않은 글)이 필요합니다'
  if (tooLong(title, FORM_LEN.title)) return lenError('양식', 'title', title, FORM_LEN.title)
  if (raw.kind !== undefined && raw.kind !== 'plan') return "kind 는 'plan'(계획 확인 꼴)만 받습니다"
  const plan = raw.kind === 'plan'
  if (!Array.isArray(raw.fields) || raw.fields.length === 0 || raw.fields.length > FORM_FIELDS_MAX) return `fields 는 1~${FORM_FIELDS_MAX}개의 배열이어야 합니다`
  const fields: FormField[] = []
  for (const [i, x] of raw.fields.entries()) {
    if (!isObj(x)) return `${i + 1}번 칸: 객체가 아닙니다`
    const id = typeof x.id === 'string' ? x.id : ''
    if (!FORM_ID.test(id)) return `${i + 1}번 칸: id 는 영문으로 시작하는 영문 · 숫자 · _ 1~32자여야 합니다`
    const at = `${i + 1}번 칸(${id})`
    if (fields.some(f => f.id === id) || (plan && id === PLAN_FIX.id)) return `${at}: 칸 id 가 겹칩니다${plan && id === PLAN_FIX.id ? '(계획 확인 꼴의 fix 는 mod 가 붙이는 «고칠 곳» 칸)' : ''}`
    const label = str(x.label)
    if (!label) return `${at}: label 이 필요합니다`
    if (tooLong(label, FORM_LEN.label)) return lenError(at, 'label', label, FORM_LEN.label)
    const type = typeof x.type === 'string' && (FORM_TYPES as readonly string[]).includes(x.type) ? x.type : ''
    if (!type) return `${at}: type 은 ${FORM_TYPES.join(' · ')} 가운데 하나여야 합니다`
    if (plan && type !== 'multi' && type !== 'preview') return `${at}: 계획 확인 꼴에는 계획 목록(multi) 하나와 본문 미리보기(preview)만 둡니다. «고칠 곳» 글 칸과 버튼은 mod 가 붙입니다`
    let showWhen: FormField['showWhen']
    if (x.showWhen !== undefined) {
      const s = x.showWhen
      const ref = isObj(s) && typeof s.field === 'string' ? fields.find(f => f.id === s.field) : undefined
      if (!isObj(s) || !ref) return `${at}: showWhen.field 가 앞에 있는 칸을 가리키지 않습니다(없는 칸이거나 뒤에 있는 칸)`
      if ((s.includes === undefined) === (s.equals === undefined)) return `${at}: showWhen 에는 includes 와 equals 가운데 하나만 적습니다`
      if (s.includes !== undefined) {
        if (ref.type !== 'multi' || !ref.options.includes(str(s.includes))) return `${at}: showWhen.includes 는 앞 여러 개 고르기 칸의 선택지 하나여야 합니다`
        showWhen = { field: ref.id, includes: str(s.includes) }
      } else {
        if (ref.type !== 'choice' || !ref.options.includes(str(s.equals))) return `${at}: showWhen.equals 는 앞 하나 고르기 칸의 선택지 하나여야 합니다`
        showWhen = { field: ref.id, equals: str(s.equals) }
      }
    }
    const body = type === 'rows' ? formRows(at, x) : formField(at, x, type, plan)
    if (typeof body === 'string') return body
    fields.push({ ...body, id, label, ...(showWhen ? { showWhen } : {}) } as FormField)
  }
  if (plan && fields.filter(f => f.type === 'multi').length !== 1) return '계획 확인 꼴에는 계획 목록(여러 개 고르기 칸)이 정확히 하나 있어야 합니다'
  let buttons = PLAN_BUTTONS
  if (!plan) {
    if (!Array.isArray(raw.buttons) || raw.buttons.length === 0 || raw.buttons.length > FORM_BUTTONS_MAX) return `buttons 는 1~${FORM_BUTTONS_MAX}개의 배열이어야 합니다`
    buttons = raw.buttons.map(str)
    if (buttons.some(b => !b)) return 'buttons 의 이름은 비어 있지 않은 글이어야 합니다'
    if (new Set(buttons).size !== buttons.length) return 'buttons 에 같은 이름이 두 번 있습니다'
    const longButton = buttons.find(b => tooLong(b, FORM_LEN.button))
    if (longButton !== undefined) return lenError('buttons', '이름', longButton, FORM_LEN.button)
    // WHY: 일반 양식의 답은 확정이 아니라서(2026-12-08 1차 검수 반송 결정 B) 확정처럼 보이는 버튼 이름을 받지 않는다
    if (buttons.some(b => b.startsWith(CONFIRM_PREFIX))) return `buttons 의 이름은 «${CONFIRM_PREFIX}» 으로 시작할 수 없습니다(계획 확정은 kind: plan 의 mod 버튼으로만 받습니다)`
  }
  const note = typeof raw.note === 'string' ? cleanPara(raw.note) : ''
  if (tooLong(note, FORM_LEN.note)) return lenError('양식', 'note', note, FORM_LEN.note)
  const refs = formRefs(raw.refs)
  if (typeof refs === 'string') return refs
  const form: FormRequest = { title, ...(note ? { note } : {}), plan, fields: plan ? [...fields, { ...PLAN_FIX }] : fields, buttons }
  // NEVER: 모델이 정한 글에 «직접 입력)» 을 받지 않는다. scripts/correction-detect.sh 가 «: 직접 입력) » 뒤를 사용자 글로 읽는다(2026-12-08 둘째 판 검수 비차단 P2).
  if (JSON.stringify(form).includes(DIRECT_MARK)) return `양식의 글(제목 · 안내 · 칸 이름 · 선택지 · 버튼 · 처음 글 · 미리보기 · 설명)에 «${DIRECT_MARK}» 을 쓸 수 없습니다(사용자가 직접 적은 글의 표시입니다)`

  // WHY: refs 와 prior 는 답 글에 실리지 않아 위 «직접 입력)» 검사 밖에 둔다. prior 는 «직접 입력)» 이 든 옛 답도 원문으로 인용한다(개정 4).
  // 빈 배열이면 refs 를 두지 않고 일반 양식에서 칸을 뺐으면 prior 를 두지 않아 화면이 종전과 같다.
  const checked = plan || raw.prior !== undefined ? checkPrior('양식 맨 위', raw.prior) : {}
  if (typeof checked === 'string') return plan ? checked : `${checked}. 일반 양식은 이 칸을 빼도 됩니다`

  return { ...form, ...checked, ...(refs.length > 0 ? { refs } : {}) }
}

function initialFormValues(req: FormRequest): Record<string, FormValue> {
  return Object.fromEntries(req.fields.map(f => [f.id,
    f.type === 'rows' ? Object.fromEntries(f.rows.map(r => [r.id, { ...r.value }])) : f.type === 'multi' ? [...f.value] : f.value]))
}

// WHY: 숨은 칸을 가리키는 칸도 숨는다. 가리키는 칸은 validateForm 이 늘 앞 칸으로 강제해 재귀가 되돌아 돌지 않는다(2026-12-08 성공 기준 5 «사라진 칸의 값은 답에 들어가지 않는다»).
function formVisible(req: FormRequest, vals: Record<string, FormValue>, f: FormField): boolean {
  const s = f.showWhen
  if (!s) return true
  const ref = req.fields.find(x => x.id === s.field)
  if (!ref || !formVisible(req, vals, ref)) return false
  const v = own(vals, ref.id)

  return s.includes !== undefined ? Array.isArray(v) && v.includes(s.includes) : v === s.equals
}

const formText = (v: FormValue | undefined) => (typeof v === 'string' ? clean(v).trim() : '')
// WHY: 계획 확정은 고른 계획이 하나 이상일 때만 받는다. 아무것도 안 고른 확정은 무엇을 진행할지 비어 있다(2026-12-08 둘째 판 검수 비차단 P1).
const planPicked = (req: FormRequest, vals: Record<string, FormValue>) => req.fields.some(f => {
  const v = f.type === 'multi' ? own(vals, f.id) : undefined

  return Array.isArray(v) && v.length > 0
})
const cellText = (x: FormCell | undefined) => (x === null || x === undefined ? '(미선택)' : String(x))
const formCells = (v: FormValue | undefined) => (isObj(v) ? v : {}) as Record<string, Record<string, FormCell>>

// NEVER: 머리 줄(첫 줄)과 계획 확인 꼴의 표시 · 누른 버튼 · 적은 글 줄의 자리와 글꼴을 바꾸지 않는다. scripts/plan-confirm-gate.py 의 form_verdict 가 이 자리로 확정을 판정한다.
// WHY: 모든 칸 이름 · 선택지 · 버튼은 받을 때 clean(줄 구분 문자 → « / ») 했고 사용자 글도 clean 해, 값으로 줄을 더 만들어 앞 줄들을 꾸밀 수 없다(2026-12-08 의뢰서 성공 기준 8).
// 고친 글 칸은 «직접 입력) 글» 로 적어 scripts/correction-detect.sh 가 사용자 글만 골라 본다(결정 팝업의 직접 입력과 같은 꼴, 1차 검수 반송 결정 I).
export function formAnswerText(req: FormRequest, vals: Record<string, FormValue>, button: string): string {
  const shown = req.fields.filter(f => formVisible(req, vals, f))
  const written = shown.filter(f => f.type === 'text' && formText(own(vals, f.id)) !== f.value).length
  const lines = [`[양식 팝업 확인] ${oneLine(req.title)}`, ...(req.plan ? [PLAN_MARK] : []), `- 누른 버튼: ${oneLine(button)}`,
    `- 적은 글: ${written > 0 ? `있음(${written}칸)` : '없음'}`]
  for (const f of shown) {
    const v = own(vals, f.id)
    if (f.type === 'rows') {
      const cells = formCells(v)
      for (const r of f.rows) {
        lines.push(`- ${f.label} · ${r.label}: ${f.columns.map(c => `${f.columns.length > 1 ? `${c.label} ` : ''}${cellText(own(own(cells, r.id) ?? {}, c.id))}`).join(' · ')}`)
      }
    } else if (f.type === 'multi') lines.push(`- ${f.label}: ${Array.isArray(v) && v.length > 0 ? v.join(', ') : '(없음)'}`)
    else if (f.type === 'text') {
      const t = formText(v)
      lines.push(`- ${f.label}: ${!t ? '(없음)' : t !== f.value ? `직접 입력) ${t}` : t}`)
    } else if (f.type !== 'preview') lines.push(`- ${f.label}: ${v === null || v === undefined ? '(미선택)' : String(v)}`)
  }

  return lines.join('\n')
}

// WHY: 양식 창 높이 = 머리 · 안내 문단 · 앞선 지시(있으면 이름 1 + 문단 수) · 빈 줄 + 칸마다(이름 1 · 빈 줄 1 + 본문) + 버튼 2줄, 결정 화면과 같은 14 ~ 40줄(2026-12-08).
function wantedFormRows(req: FormRequest): number {
  let rows = 2 + paragraphs(req.note).length + (req.prior ? paragraphs(req.prior).length + 1 : 0) + 2
  for (const f of req.fields) {
    rows += 2 + (f.type === 'multi' ? f.options.length + (f.details ? 9 : 0)
      : f.type === 'rows' ? f.rows.length * (1 + f.columns.length)
        : f.type === 'preview' ? f.value.split('\n').length + 2 : 1)
  }
  // WHY: 참고 문서가 있으면 탭 줄 · 빈 줄 2줄을 더하고, 참고 문서 탭(머리 1 · 탭 2 · 문서마다 4줄과 사이 빈 줄 · 빈 줄 1 · 버튼 2 = 5 + 5N)보다 낮지 않게 둔다.
  if (req.refs) rows = Math.max(rows + 2, 5 + 5 * req.refs.length)

  return Math.min(40, Math.max(14, rows))
}

// WHY: 모바일 아티팩트 기록은 세션 파일 한 줄 = «날짜(ISO) · 주소 · 제목», 같은 주소는 한 줄만 MOBILE_ARTIFACT_MAX 줄까지다. 기록을 세션 상태가 아니라 파일에 두는 까닭은 모바일 모드가 재시작 뒤에도 상태 파일로 복원되기 때문이다(2026-11-10 실사고, 위 «모바일 모드» 머리 주석).
const MOBILE_ARTIFACT_MAX = 50
// NEVER: 이 자리 표시는 적는 곳(recordMobileArtifact)과 읽는 곳(정리 질문)이 같이 쓴다. 한쪽만 바꾸면 그 줄이 묻지도 지워지지도 않고 남는다.
const NO_URL = '(주소 모름)'
const ARTIFACT_URL_IN_TEXT = /claude\.ai\/(?:code\/)?artifact\/[A-Za-z0-9_-]{1,128}(?![A-Za-z0-9_-])/
async function mobileArtifactPath($: MobileFileApi): Promise<string | null> {
  const home = String((await $.env.get('HOME')) || '')
  const sid = String(await $.session.id())

  return home.startsWith('/') && home !== '/' && SESSION_ID_OK.test(sid) ? `${home}/.claude/_usage/decision-popup/mobile-artifacts/${sid}` : null
}
const mobileArtifactRows = (text: string) => text.split('\n').map(l => l.split('\t')).filter(c => c.length >= 3)
// WHY: 게시 결과 꼴은 claude-code-tools 타입 선언의 Artifact 결과(url · title 칸)를 따르되, 결과가 글로 오는 경우를 위해 글 속 첫 링크 · 입력 url 차례로 찾는다.
export function publishedArtifactUrl(result: unknown, inputUrl: unknown): string {
  const direct = isObj(result) && typeof result.url === 'string' ? normArtifactUrl(result.url) : ''
  if (ARTIFACT_URL.test(direct)) return direct
  let text = ''
  try {
    text = typeof result === 'string' ? result : JSON.stringify(result ?? '')
  } catch {
    text = ''
  }
  const hit = ARTIFACT_URL_IN_TEXT.exec(text)
  if (hit) return hit[0]
  const u = normArtifactUrl(typeof inputUrl === 'string' ? inputUrl : '')

  return ARTIFACT_URL.test(u) ? u : ''
}
async function recordMobileArtifact($: MobileFileApi, url: string, title: string): Promise<void> {
  try {
    const file = await mobileArtifactPath($)
    if (!file) return
    const prev = String(await $.fs.read(file).catch(() => ''))
    const rows = mobileArtifactRows(prev)
    const cell = tsvCell(url) || NO_URL
    const name = [...tsvCell(clean(title))].slice(0, 80).join('')
    // WHY: 자리 표시 줄은 주소로 겹침을 가릴 수 없어 같은 제목이면 다시 적지 않는다(50줄 상한을 같은 줄로 채우지 않게, 2026-12-08 main 지시 보완 P4-3)
    if (rows.some(c => c[1] === cell && (cell !== NO_URL || c[2] === name)) || rows.length >= MOBILE_ARTIFACT_MAX) return
    const date = new Date()
    const local = `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}-${String(date.getDate()).padStart(2, '0')}`
    await $.fs.write(file, `${prev}${prev && !prev.endsWith('\n') ? '\n' : ''}${local}\t${cell}\t${name}\n`)
  } catch {
    // WHY: 기록 실패는 게시 결과를 바꾸지 않는다(2026-12-08 의뢰서 성공 기준 9 는 정리 질문이지 차단이 아니다)
  }
}
// WHY: 정리 질문 꼴은 2026-12-08 1차 검수 반송 결정 A(제목 · 항목마다 아티팩트 하나 · 선택지 둘 · 최대 17개)와 디자인 견본 판 5 의 화면 3 을 따른다.
// 17 = 열린 팝업에 붙일 때의 합계 상한 MAX_ITEMS(18) 에서 한 자리를 남긴 값이다.
const CLEANUP_TITLE = '모바일 모드에서 만든 아티팩트 정리'
const CLEANUP_MAX = 17
function cleanupItems(rows: string[][], used: Set<string>): { items: DecisionItem[]; lines: Array<[string, string]> } {
  const items: DecisionItem[] = []
  const lines: Array<[string, string]> = []
  for (const c of rows) {
    const url = c[1] ?? ''
    let id = ''
    for (let k = 1; !id || used.has(id); k++) id = `A${k}`
    used.add(id)
    // NEVER: 제목의 «: » 를 그대로 두지 않는다. «: 1) » · «: 직접 입력) » 꼴이 생기면 scripts/plan-confirm-gate.py 의 ANSWER_PART 가 답 구간을 둘로 읽어
    // 살아 있던 계획 확정을 ambiguous 로 지운다(2026-12-08 둘째 판 검수 비차단 P3). 괄호 안은 호스트 뒤 경로라 답만으로 주소를 되살린다(P5).
    // NEVER: 제목의 반각 «)» 도 그대로 두지 않는다. scripts/correction-detect.sh 51줄은 결정 팝업 답에서 «: » 없이 «직접 입력)» 뒤를 사용자 글로 읽어
    // 모델이 정한 제목이 사용자 교정으로 둔갑한다(2026-12-08 셋째 판 검수 security 차단 R1). mod 가 뒤에 붙이는 괄호는 바꾸지 않는다.
    const title = (clean(c[2] ?? '') || '(제목 없음)').replace(/:/g, '：').replace(/\)/g, '）')
    const where = url === NO_URL ? '주소 모름' : url.slice('claude.ai/'.length)
    items.push({
      id, title: `${title} (${where})`, problem: '모바일 모드에서 게시한 아티팩트입니다. 지울지 고르십시오.',
      scenario: `${clean(c[0] ?? '')} 에 게시한 ${url === NO_URL ? '주소 모름' : url}`,
      // NEVER: 정리 선택지 이름을 «확정:» 으로 시작하지 않는다. popup_verdict 가 그 답을 계획 확정으로 부여한다(2026-12-08 main 지시 교정 M1)
      options: [{ label: '지움', example: url === NO_URL ? '주소를 기록하지 못했습니다. 지우려면 제목으로 아티팩트 목록에서 찾아 확인한 뒤 지웁니다.'
        : '이 아티팩트를 지웁니다. 지우면 링크가 열리지 않고, 지우기 전에 한 번 더 확인합니다.' },
        { label: '둠', example: '지우지 않고 그대로 둡니다. 링크는 계속 열립니다.' }],
    })
    lines.push([id, c.join('\t')])
  }

  return { items, lines }
}
// WHY: 답이 확정된 정리 항목의 기록 줄만 지운다(같은 줄이 둘이면 하나씩). 바뀐 것이 없으면 쓰지 않는다. 실패해도 답 전달은 그대로다.
async function dropMobileArtifactLines($: MobileFileApi, lines: string[]): Promise<void> {
  try {
    const file = await mobileArtifactPath($)
    if (!file || lines.length === 0) return
    const prev = String(await $.fs.read(file).catch(() => ''))
    const want = [...lines]
    const kept = prev.split('\n').filter(l => {
      const i = want.indexOf(l)
      if (i < 0) return true
      want.splice(i, 1)

      return false
    }).join('\n')
    if (kept !== prev) await $.fs.write(file, kept)
  } catch {
    // WHY: 기록이 남으면 다음 끄기 때 다시 묻는 쪽으로 틀린다(아티팩트를 지우는 길은 아니다)
  }
}

// 월간 피드백 검토 물음 창(intent/2026-12-08-monthly-feedback-review.md 2절 «시점 물음»). 하네스 띠가 차례가 온 세션에서 `/feedback-review` 를 부른다.
// 상태는 scripts/feedback_review.py 로만 읽고 쓴다. 이 세션이 맡지 않았으면 claim 으로 맡은 뒤(세션 목록은 띠 캐시 _cache/band/server.json, 120초 안 것만) 창을 연다.
// 고르는 셋: 지금 이 세션에서 진행(start 뒤 세션에 시작 글) · 다른 세션에서 진행(assign, 그 세션의 띠가 쉬는 때 같은 창을 연다) · 미룸(defer 수량 단위).
// 고르지 않고 Esc 로 닫으면 release(맡김을 풀고 retry_at 까지 쉰 뒤 다시 묻는다, 사용자가 고른 미룸과는 다른 칸). 모바일 모드면 창 대신 물음 글 한 줄을 명령 출력으로 돌려주고 띠가 그 글을 넣는다
// (명령 처리 안에서는 $.prompt.submit 이 거부된다, 아래 mobile-mode 처리의 주석). 답이 안 온 결정 팝업 · 양식이 있으면 맡지 않고 돌아간다(띠가 1분 뒤 다시 부른다).
// 이 세션이 맡았어도 맡김이 만료됐으면(status 의 owner_expired, 상한은 스크립트에만 있다) 다시 claim 해 owner_at 을 새로 받는다. 창이 이미 열려 있으면 고르던 값은 그대로 둔다.
// 생존 표시: 창을 열거나 모바일 글을 돌려주는 순간 beat 로 3600초를 새로 센다. 그 뒤 띠가 10분마다 `/feedback-review beat` 를 부르면 창이 실제로 열려 있을 때만(reviewView 가 있음) beat 를 부른다.
// beat 가 3(맡은 세션 아님)이면 옛 창을 release 없이 닫는다.
// 창이 어떤 출처로 닫히든 reviewView 를 지워(사람이 닫을 때만 release) «reviewView 있음 = 창 열림» 을 지킨다.
const REVIEW_PANE = 'feedback-review'
const REVIEW_SID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
// NEVER: 아래 세 문구를 한쪽만 바꾸지 않는다. 하네스 띠(mods/harness-mod/hooks/band/review.js 의 같은 이름 상수)가 명령 출력의 첫머리로 «띄움» 을 판정하고 생존 표시 인자로 부른다.
// 어긋나면 창이 1분마다 다시 열리거나 생존 표시가 가지 않는다(시험: scripts/tests/test_feedback_review.py 의 test_mod_contract_strings_match 가 두 소스를 대조).
export const REVIEW_OPENED = '피드백 검토 창을 띄웠습니다'
export const REVIEW_ASK_HEAD = '[피드백 검토 물음]'
export const REVIEW_BEAT_ARG = 'beat'
// WHY: 2026-12-08 검수 3회차 차단 2: 맡김을 잃은 옛 창의 버튼(미룸 · 다른 세션 · 지금 진행)이 스크립트의 3(맡은 세션 아님)을 받고도 «수량을 확인하십시오» 같은 알림만 띄우고 남았다. 3 이면 이 문구로 release 없이 닫는다.
const REVIEW_LOST = '다른 세션이 물음을 맡아 이 창을 닫았습니다.'
// WHY: claim 에 넘기는 생존 목록은 자르지 않는다(잘린 목록 밖의 살아 있는 맡은 세션을 죽은 것으로 보지 않게, 2026-12-08 검수 비차단 4). 200개를 넘으면 명령 줄이 길어져 목록 없이 맡는다(남의 선점을 풀지 않는 쪽). 창에 그리는 목록만 40개로 줄인다(창 높이 16줄).
const REVIEW_ALIVE_MAX = 200
const REVIEW_LIST_MAX = 40
const REVIEW_NOW_TEXT = '[피드백 검토] 월간 피드백 검토를 이 세션에서 시작합니다. /learn-from-feedback 의 «월간 보고» 절차대로 이번 달 후보를 정리해 보고하고 반영할 것을 결정 팝업으로 물어 주십시오.'
const REVIEW_UNITS: Array<[ReviewUnit, string, number]> = [['minute', '분', 999], ['hour', '시간', 999], ['day', '일', 365], ['month', '월', 12]]
const reviewView = atom({ plugin: 'decision-popup', key: 'review' } as const, null as ReviewView | null)
type ReviewApi = MobileFileApi & { process: { run(argv: readonly string[], init?: { timeoutMs?: number }): Promise<{ exitCode: number; stdout: string }> } }

const nat = (v: unknown) => (typeof v === 'number' && Number.isInteger(v) && v >= 0 ? v : 0)
const shortText = (v: unknown, max: number) => (typeof v === 'string' ? [...oneLine(v)].slice(0, max).join('') : '')
export function parseReviewStatus(text: string): ReviewStatus | null {
  let o: unknown
  try {
    o = JSON.parse(text)
  } catch {
    return null
  }
  if (!isObj(o) || o.state !== 'ok' || typeof o.ask_remaining !== 'number' || !Number.isFinite(o.ask_remaining)) return null
  const p = isObj(o.pending) ? o.pending : null
  const f = isObj(o.families) ? o.families : null

  return {
    due: o.ask_remaining <= 0,
    dueLocal: shortText(o.due_local, 40),
    askLocal: shortText(o.ask_local, 40),
    lastLocal: shortText(o.last_local, 40),
    timezone: shortText(o.timezone, 64),
    owner: typeof o.owner === 'string' && REVIEW_SID.test(o.owner) ? o.owner : null,
    ownerExpired: o.owner_expired === true,
    phase: o.phase === 'asking' || o.phase === 'running' ? o.phase : null,
    retrySeconds: nat(o.retry_seconds),
    pending: p ? { correction: nat(p.correction), pattern: nat(p.pattern), agent: nat(p.agent), other: nat(p.other), aggRows: nat(p.agg_rows), aggTotal: nat(p.agg_total), total: nat(p.total) } : null,
    families: f ? { targets: nat(f.targets), processed: nat(f.processed), unassigned: nat(f.unassigned), unattached: nat(f.unattached) } : null,
  }
}

// WHY: 2026-12-08 개정 1(intent/2026-12-08-monthly-feedback-review.md 개-6)로 판정 단위는 계열이다. 계열 건수(판정 대상 · 처리됨 · 계열 밖)를 첫 줄에 두고 대장의 미결 줄 수(교정 · 반복 패턴 · 에이전트 신호)는 보조로 보인다.
//   자동 집계 줄의 횟수 합은 역할과 축의 합계라 2026-12-24(intent/2026-12-24-feedback-fires-per-cause.md)에 뺐다. 대신 계열 건수가 올 때 원인을 안 붙인 새 실패의 수를 끝줄에 보인다.
export function reviewCountLines(p: ReviewPending | null, fam?: ReviewFamilies | null): string[] {
  const head = fam ? [`판정 대상 ${fam.targets}계열 · 처리됨 ${fam.processed}계열 · 계열 밖 후보 ${fam.unassigned}건`] : []
  const rows = p ? `교정 ${p.correction}건 · 반복 패턴 ${p.pattern}건 · 에이전트 신호 ${p.agent}건${p.other ? ` · 그 밖 ${p.other}건` : ''}` : '대기 후보를 세지 못했습니다(후보 대장을 읽지 못함)'

  return [...head, rows, ...(fam ? [`원인을 안 붙인 새 실패 ${fam.unattached}건`] : [])]
}

export function reviewMobileText(st: ReviewStatus, sid: string): string {
  return `${REVIEW_ASK_HEAD} 월간 피드백 검토 시점입니다. 쌓인 대기 후보: ${reviewCountLines(st.pending, st.families).join(' · ')}. ` +
    '1) 지금 이 세션에서 진행 2) 다른 세션에서 진행 3) 미룸(분 · 시간 · 일 · 월 단위로 얼마나) 가운데 하나를 AskUserQuestion 으로 물어 주십시오. ' +
    `이 세션 id 는 ${sid} 이고(미룸은 defer <수량> <단위> --sid ${sid}) 답 처리는 skills/learn-from-feedback/SKILL.md § 월간 보고의 «모바일 물음» 입니다.`
}

async function reviewRun($: ReviewApi, args: string[]): Promise<{ code: number; status: ReviewStatus | null }> {
  try {
    const home = String((await $.env.get('HOME')) || '')
    if (!home.startsWith('/') || home === '/') return { code: -1, status: null }
    const r = await $.process.run(['python3', '-I', `${home}/.claude/scripts/feedback_review.py`, ...args], { timeoutMs: 5000 })

    return { code: r.exitCode, status: r.exitCode === 0 ? parseReviewStatus(String(r.stdout)) : null }
  } catch {
    return { code: -1, status: null }
  }
}

// WHY: 띠 캐시는 5~15초마다 다시 쓰인다(scripts/band_server_collect.py). 120초보다 낡은 목록으로는 남의 맡김을 풀지 않는다(claim 에 --alive 를 넘기지 않는다).
async function reviewSessions($: MobileFileApi): Promise<ReviewSession[] | null> {
  try {
    const home = String((await $.env.get('HOME')) || '')
    if (!home.startsWith('/') || home === '/') return null
    const o: unknown = JSON.parse(String(await $.fs.read(`${home}/.claude/_cache/band/server.json`)))
    if (!isObj(o) || typeof o.ts !== 'number' || Math.abs(Date.now() / 1000 - o.ts) > 120 || !Array.isArray(o.sessions)) return null

    return o.sessions.filter(isObj).filter(s => typeof s.sid === 'string' && REVIEW_SID.test(s.sid))
      .map(s => ({ sid: String(s.sid), name: shortText(s.name, 40), status: shortText(s.status, 12) }))
  } catch {
    return null
  }
}

export function reviewAliveArgs(sessions: ReviewSession[] | null): string[] {
  return sessions && sessions.length && sessions.length <= REVIEW_ALIVE_MAX ? ['--alive', sessions.map(s => s.sid).join(',')] : []
}

export function reviewWait(secs: number): string {
  return secs >= 3600 && secs % 3600 === 0 ? `${secs / 3600}시간` : secs >= 60 ? `${Math.round(secs / 60)}분` : '잠시'
}

// REF: 창이 닫힐 때(ui.close)의 처리. 시험 도구의 $ 에는 사람 출처 ui.close 도 $.state 도 없어(2026-12-08 실측) 기억 · 실행을 인자로 받아 직접 시험한다.
// 어느 출처로 닫혀도 창 기억을 지우고(생존 표시가 멈춰 맡김이 만료되게), 사람이 닫았을 때만 release 한다. 돌려주는 값은 release 를 불렀는지다.
type ReviewCloseDeps = { isOpen(): Promise<boolean>; clear(): Promise<unknown>; release(): Promise<unknown> }
export async function releaseReviewOnClose(d: ReviewCloseDeps, id: string, origin: string): Promise<boolean> {
  if (id !== REVIEW_PANE || !(await d.isOpen())) return false
  await d.clear()
  if (origin !== 'person') return false
  await d.release()

  return true
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    await $.tool.register({
      name: TOOL,
      description:
        '사용자에게 결정 항목(각 2~5개 선택지)을 팝업으로 띄운다. 항목 화면은 «선택» · «예시» · «용어» 탭(실험 칸이 있으면 «실험» 탭)이고 장단점 표는 늘 맨 아래에서 커서를 댄 선택지 줄(커서가 선택지 밖이면 고른 선택지 줄)이 강조된다. 항목마다 prior(앞선 지시)는 필수이고 선택 탭 맨 위에 보인다: 관련된 사용자 원문을 찾아 « » 안에 그대로 옮기고, 찾아봐도 없으면 «없음» 으로 시작해 찾아본 곳을 적는다. ' +
        '항목마다 scenario(문제 자체의 구체 예시)는 필수이고, ' +
        '선택지 example 은 그 장면에서 고르면 어떻게 되는지 적는다(예시 탭에 «예시(문제)» 와 그 하위 선택지별 예시로 보인다). 항목마다 사용자가 글로 답하는 «직접 입력» 칸이 ' +
        '번호 선택지 바로 뒤에 붙는다(답 메시지에 «직접 입력) 글» 로 들어온다). 사용자가 항목마다 고른 뒤 확인하면 ' +
        '답이 «[결정 팝업 확인]» 메시지로 이 세션에 들어온다. 호출한 뒤에는 턴을 끝내고 그 메시지를 기다린다. ' +
        '답이 오지 않은 팝업이 열려 있으면 새 항목은 그 팝업의 다음 페이지로 붙는다(합계 18개까지). ' +
        '선택지 순서는 문서·합의 등장 순으로 두고 추천 표시를 넣지 않는다. 기존 실험(판) 가운데 하나를 고르게 할 때는 ' +
        '선택지마다 example 에 그 실험이 무엇을·어떻게·왜 한 것인지 두 줄 요약을 « / » 로 이어 적는다(판 이름만 적지 않는다). ' +
        '항목에 등장하는 모든 실험·판·별칭은 experiments 칸에 무엇을·어떻게·왜 각 한 줄(실험 탭에 표로 보인다). ' +
        '등록된 판 이름 꼴이 나오는데 칸에 없으면 거부된다. 별칭(P·Q·R3)은 자동으로 못 찾으니 빠짐없이 적는다. ' +
        '원문자 숫자(①) · 원문자 알파벳은 쓰지 않는다(넣으면 (1) 로 바뀌고 T41 에 적힌다). 처음 나오는 줄임말은 풀어 쓴다. ' +
        '문서 고유 용어(채점·통과·음성·관문 등)는 terms 칸에 용어마다 한 줄(용어 탭에 «용어 | 설명» 표로 보인다, 설명 열에 뜻 + 예시 수치 하나)로 적고, problem 은 문단을 줄바꿈으로 나눈다. ' +
        '답이 오지 않은 양식 팝업(form)이 열려 있으면 거부된다.',
      inputSchema: INPUT_SCHEMA,
      isDeferred: false,
    })
    await $.tool.register({
      name: FORM_TOOL,
      description:
        '양식 화면을 띄운다(값 입력 · 승인 · 목록 고르기. 장단점이 필요한 결정은 ask). 칸: rows · choice · multi · number · text · preview, ' +
        'showWhen 으로 앞 칸 값에 따라 숨김(숨은 칸은 답에서 빠짐). buttons 이름은 «확정:» 으로 시작할 수 없다. ' +
        '계획 확인은 kind: plan 에 계획 목록(multi) 하나를 두고 계획마다 details 에 who · when · where · what · how · why · example 을 적는다(버튼과 «고칠 곳» 칸은 mod 가 붙인다). ' +
        '계획 확인은 맨 위 칸 prior(앞선 지시)도 필수다: 관련된 사용자 원문을 찾아 « » 안에 그대로 옮기고, 찾아봐도 없으면 «없음» 으로 시작해 찾아본 곳을 적는다. ' +
        '참고 문서는 안내 글(note)에 적지 말고 refs 에 넣는다. 화면의 참고 문서 탭에 문서마다 경로와 무엇을 · 어떻게 · 왜 세 줄로 보인다(계획 확인 꼴에서도 받는다). ' +
        '버튼을 누르면 «[양식 팝업 확인]» 답이 온다. 부른 뒤 턴을 끝내고 기다린다. 열린 결정 팝업 · 양식이 있거나 모바일 모드면 거부된다.',
      inputSchema: FORM_SCHEMA,
      isDeferred: false,
    })
    await $.command.register({
      name: 'decision',
      description: '열려 있던 결정 팝업을 다시 띄운다',
    })
    await $.command.register({
      name: 'mobile-mode',
      description: '이 세션의 모바일 모드를 켜고 끕니다(켜면 결정 팝업 대신 선택 질문, 인자 없으면 뒤집기)',
      argumentHint: '[on|off|켜기|끄기]',
      immediate: true,
    })
    await $.command.register({
      name: 'feedback-review',
      description: '월간 피드백 검토 물음 창을 엽니다(시점이 지났거나 이 세션이 맡았을 때)',
      immediate: true,
    })
    // 재시작 복원: 상태 파일이 on 이면 되살린 뒤, 띠 버튼이 처음부터 맞는 글자를 보이게 현재 상태를 한 번 써 둔다
    if (await readMobileFile($)) await update($, mobileMode, () => true)
    await writeMobileFile($, await read($, mobileMode))

    return next(e)
  })

  // 메인 대화가 아닌 곳(서브 에이전트 · teammate · 워크플로 에이전트 · 엔진 포크)의 호출은 팝업을 열지 않고 거부한다(사용자 결정 S1y, 2026-11-03).
  // 근거: 한 학습 세션에서 그 세션이 부르지 않은 팝업(«다음 입력 제안 칸 형식 확인»)이 11-02 · 11-03 두 번 사용자에게 떴다. 입력창 «다음 입력 제안»을
  // 만드는 엔진 포크가 대화 사본으로 돌며 «고르는 것은 전부 결정 팝업» 규칙을 따라 이 도구를 불러 열린 팝업의 다음 쪽에 붙은 것으로 추정한다.
  // 판정: tool.call 입력의 AgentLoop.agentId 는 메인 루프에는 없고 서브 에이전트 · teammate · 워크플로 에이전트 · 엔진 포크(압축 · 메모리)에는 있다.
  // 막은 호출은 blocked.tsv 에 한 줄 남겨 원인이 엔진 포크인지 나중에 확인한다(기록 실패는 거부를 막지 않는다).
  on('tool.call', { tool: `mcp__${PLUGIN}__${TOOL}` }, async ($, e) => {
    const agentId = (e as { agentId?: unknown }).agentId
    if (typeof agentId === 'string' && agentId !== '') {
      try {
        const home = String((await $.env.get('HOME')) || '')
        if (home.startsWith('/')) {
          const path = `${home}/.claude/_usage/decision-popup/blocked.tsv`
          // 탭 · 줄 구분 문자(LINE_BREAK)는 한 칸으로: 한 줄 · 네 칸 꼴을 지킨다.
          const title = Array.from(String((e as { title?: unknown }).title ?? ''), ch => (ch === '\t' || LINE_BREAK(ch.codePointAt(0) ?? 0) ? ' ' : ch)).join('').slice(0, 80)
          const prev = await $.fs.read(path).catch(() => '')
          await $.fs.write(path, `${prev}${new Date().toISOString()}\t${await $.session.id()}\t${agentId}\t${title}\n`)
        }
      } catch {
        // 기록 실패는 거부를 막지 않는다
      }

      return { deny: AGENT_DENY }
    }
    try {
      if (await read($, mobileMode)) return { deny: MOBILE_DENY }
    } catch {
      // 기억 읽기 실패는 팝업을 막지 않는다
    }
    // WHY: 열린 양식이 있으면 덧붙이지 않고 거부한다(2026-12-08 의뢰서 전제 «양식은 한 번에 하나만 연다»). 두 창이 겹치면 한쪽 답이 가려진다.
    const openForm = await read($, formRequest)
    if (openForm) {
      return { deny: `결정 팝업 입력 오류: 답이 오지 않은 양식 팝업(«${openForm.title}»)이 열려 있어 결정 팝업을 띄우지 않았습니다. 양식 답을 받은 뒤 다시 띄우십시오.` }
    }
    const fixed = replaceSmallNumbers(e)
    let runNames: RegExp[] = []
    let runOff: string[] = []
    try {
      const home = String((await $.env.get('HOME')) || '')
      if (home.startsWith('/') && home !== '/') {
        const got = await loadRunNamePatterns(p => $.fs.list(p), p => $.fs.read(p), `${home}/.claude/config/projects`)
        runNames = got.patterns
        runOff = got.off
      } else {
        runOff = ['HOME 을 알 수 없음']
      }
    } catch {
      runOff = ['등록부를 읽지 못함']   // 판 이름 검사만 끄고 팝업은 띄운다
    }
    const req = validate(fixed.value, runNames)
    if (typeof req === 'string') {
      return { deny: `결정 팝업 입력 오류: ${req}` }
    }
    // 열린 팝업에 붙일 때의 항목 상한은 T41 적립보다 먼저 본다: 거부된 호출이 T41 을 남기지 않게(2026-10-27 qa FAIL 수정).
    const cur = await read($, request)
    if (cur && cur.items.length + req.items.length > MAX_ITEMS) {
      return {
        deny: `결정 팝업 입력 오류: 열린 팝업(«${cur.title}»)에 답을 받기 전이라 항목을 더 붙일 수 없습니다(합계 ${cur.items.length + req.items.length}개 > ${MAX_ITEMS}). 열린 팝업의 답을 받은 뒤 다시 띄우십시오.`,
      }
    }
    // 판 이름 검사가 꺼졌거나 꼴 일부가 빠졌으면 모델에게 돌아가는 결과에만 한 줄 알린다(팝업 본문은 그대로).
    // 쓸 수 있는 꼴이 0개면 «꺼져 있음», 남은 꼴이 있으면 그 꼴로 검사했다고 버린 건수와 함께 알린다(R6).
    let note = runOff.length === 0 ? ''
      : runNames.length === 0 ? ` 판 이름 검사가 꺼져 있음: ${runOff.join(' · ')}.`
        : ` 판 이름 꼴 ${runOff.length}건을 버리고 남은 꼴 ${runNames.length}개로 검사함: ${runOff.join(' · ')}.`
    // WHY: prior 는 사용자 원문을 옮긴 글이라 그 안의 원문자는 화면에서만 바꾸고 main 의 실패로 세지 않는다(2026-12-25 개정 4)
    const small = fixed.count - replaceSmallNumbers((e as unknown as { items: DecisionItem[] }).items.map(i => i.prior)).count
    if (small > 0) {
      note += ` 작은 번호 글자 ${small}건을 (n) 꼴로 바꿔 띄웠습니다. 다음부터 1) · 판1 처럼 일반 글자로 쓰십시오(rules-lazy/answer-detail.md § 원문자 금지).`
      // T41 적립(역할 main, 차원 지시 준수). 실제로 띄운 팝업만, 세션당 T41_CAP 회까지 적는다:
      // 거부된 입력이나 일부러 반복한 호출이 T41 반복 문턱을 헛되이 넘기지 않게(2026-10-27 security 낮음).
      // 실패·시간 초과는 팝업을 막지 않는다(fail-open), 3초 상한.
      try {
        const logged = await read($, t41Logged)
        const home = String((await $.env.get('HOME')) || '')
        if (logged < T41_CAP && home.startsWith('/')) {
          await update($, t41Logged, n => n + 1)
          await $.process.run(
            ['bash', `${home}/.claude/scripts/t41-append.sh`, 'main', '지시 준수', `결정 팝업에 작은 번호 글자 ${small}건(자동 치환): ${clean(req.title).slice(0, 40)}`],
            { timeoutMs: 3000 },
          )
        }
      } catch {
        // 기록 실패는 팝업을 막지 않는다
      }
    }
    // 답이 오지 않은 팝업(request 가 남아 있음)이 있으면 새 항목을 그 뒤 페이지로 붙인다(intent/2026-10-27-popup-append-to-open.md).
    // 덮어쓰면 앞 팝업의 답이 사라지는 실사고(2026-10-27). 답·직접 입력·보는 페이지는 그대로 둔다.
    let shown: DecisionRequest = req
    const renamed: string[] = []
    // 쓰기 직전에 다시 읽는다: 위의 T41 기록(await)을 기다리는 사이 같은 턴의 다른 호출이 붙였거나 사용자가 확인했을 수 있다(security 낮음).
    const live = cur ? await read($, request) : null
    if (live) {
      if (live.items.length + req.items.length > MAX_ITEMS) {
        return { deny: `결정 팝업 입력 오류: 열린 팝업(«${live.title}»)에 항목을 더 붙일 수 없습니다(합계 ${live.items.length + req.items.length}개 > ${MAX_ITEMS}). 열린 팝업의 답을 받은 뒤 다시 띄우십시오.` }
      }
      const used = new Set(live.items.map(i => i.id))
      const added = req.items.map(i => {
        let id = i.id
        for (let k = 2; used.has(id); k++) id = `${i.id}-${k}`
        used.add(id)
        if (id !== i.id) renamed.push(`${i.id} → ${id}`)

        return id === i.id ? i : { ...i, id }
      })
      // 이어 붙인 제목은 TITLE_MAX 자로 자른다: 창 제목·확인 메시지 머리줄·안내 문구에 되풀이해 실린다(security 낮음).
      const title = `${live.title} · ${req.title}`
      shown = { ...live, title: title.length > TITLE_MAX ? `${title.slice(0, TITLE_MAX - 1)}…` : title, items: [...live.items, ...added] }
      await update($, request, () => shown)
    } else {
      await update($, request, () => req)
      await update($, answers, () => ({}))
      await update($, texts, () => ({}))
      await update($, page, () => 0)
      await update($, tab, () => 'pick')
      await update($, termsSeen, () => [])
      await update($, cursor, () => '')
      await update($, cleanup, () => ({}))
    }
    const opened = await $.ui.open({
      id: PANE,
      title: `결정: ${shown.title}`,
      focus: true,
      closeOnEscape: true,
      holdToasts: true,
      rows: wantedRows(shown),
    })
    await update($, unplaced, () => !opened.isPlaced)
    const lead = live
      ? `열린 결정 팝업(«${live.title}»)에 답이 아직 없어 새 항목 ${req.items.length}개를 그 팝업의 다음 페이지로 붙였습니다. ` +
        (renamed.length ? `겹친 항목 이름은 바꿨습니다(${renamed.join(', ')}). 답 메시지에서는 바뀐 이름으로 읽으십시오. ` : '') +
        '사용자가 확인하면 두 묶음의 답이 «[결정 팝업 확인]» 메시지 하나로 들어옵니다. '
      : ''
    if (!opened.isPlaced) {
      return {
        result: `${lead}팝업을 아직 그리지 못했습니다(${opened.reason}). 터미널을 넓히거나 /decision 으로 다시 열 수 있습니다. ` +
          '확인되면 «[결정 팝업 확인]» 메시지가 들어옵니다.' + note,
      }
    }
    if (live) return { result: `${lead}지금 턴을 끝내고 기다리십시오.${note}` }

    return {
      result: `결정 팝업을 띄웠습니다(${req.items.length}개 항목). 사용자가 모두 고르고 확인하면 «[결정 팝업 확인]» 메시지가 새로 들어옵니다. 지금 턴을 끝내고 기다리십시오.${note}`,
    }
  })

  // REF: 양식 도구 판정 차례(main 만 · 모바일 모드 거부 · 한 번에 하나 · 입력 검사)는 파일 머리 «양식 화면» 과 의뢰서 제약 4.
  on('tool.call', { tool: `mcp__${PLUGIN}__${FORM_TOOL}` }, async ($, e) => {
    const agentId = (e as { agentId?: unknown }).agentId
    if (typeof agentId === 'string' && agentId !== '') return { deny: FORM_AGENT_DENY }
    try {
      if (await read($, mobileMode)) return { deny: MOBILE_DENY }
    } catch {
      // WHY: 결정 팝업과 같이 기억 읽기 실패는 띄우기를 막지 않는다(위 ask 훅과 같은 fail-open)
    }
    const busy = await read($, request)
    if (busy) return { deny: `양식 팝업 입력 오류: 답이 오지 않은 결정 팝업(«${busy.title}»)이 열려 있어 양식을 띄우지 않았습니다. 그 답을 받은 뒤 다시 띄우십시오.` }
    const open = await read($, formRequest)
    if (open) return { deny: `양식 팝업 입력 오류: 답이 오지 않은 양식 팝업(«${open.title}»)이 열려 있어 새 양식을 띄우지 않았습니다. 그 답을 받은 뒤 다시 띄우십시오.` }
    const fixed = replaceSmallNumbers(e)
    const req = validateForm(fixed.value)
    if (typeof req === 'string') return { deny: `양식 팝업 입력 오류: ${req}` }
    await update($, formRequest, () => req)
    await update($, formValues, () => initialFormValues(req))
    await update($, formFocus, () => ({}))
    await update($, formTab, () => 'form')
    const opened = await $.ui.open({ id: FORM_PANE, title: `양식: ${req.title}`, focus: true, closeOnEscape: true, holdToasts: true, rows: wantedFormRows(req) })
    const small = fixed.count - replaceSmallNumbers((e as { prior?: unknown }).prior).count
    let note = small > 0 ? ` 작은 번호 글자 ${small}건을 (n) 꼴로 바꿔 띄웠습니다. 다음부터 1) · 판1 처럼 일반 글자로 쓰십시오(rules-lazy/answer-detail.md § 원문자 금지).` : ''
    if (req.plan && (e as { buttons?: unknown }).buttons !== undefined) note += ' 계획 확인 꼴의 버튼은 mod 가 정하므로 보낸 buttons 는 쓰지 않았습니다.'
    if (!opened.isPlaced) {
      return { result: `양식 팝업을 아직 그리지 못했습니다(${opened.reason}). 터미널을 넓히거나 /decision 으로 다시 열 수 있습니다. 버튼을 누르면 «[양식 팝업 확인]» 메시지가 들어옵니다.${note}` }
    }

    return { result: `양식 팝업을 띄웠습니다(칸 ${req.fields.length}개). 사용자가 버튼을 누르면 «[양식 팝업 확인]» 메시지가 새로 들어옵니다. 지금 턴을 끝내고 기다리십시오.${note}` }
  })

  // 마지막 «사용자 메시지» 판정 기억: 글은 바꾸지 않고 그대로 통과시킨다.
  // 사람이 쓴 글(직접 입력 composer · Remote Control bridge)만 센다. 피어 세션·작업 알림·예약 실행·플러그인 글이
  // 모바일 예외를 거짓으로 켜거나 진짜 예외를 지우지 않게 한다(2026-10-27 security 낮음).
  on('prompt.submit', async ($, e, next) => {
    try {
      const said = hiddenFromPrompt((e as { origin?: { kind?: string } }).origin?.kind, e.text)
      if (said !== null) await update($, userSaidHidden, () => said)
    } catch {
      // 기억 실패는 글 전달을 막지 않는다
    }
    // 두 상태는 따로 돌려 한쪽 쓰기가 실패해도 다른 쪽은 돌아간다. 언어 상태를 먼저 거짓으로 한다(그릴 주체 답이 지워진 뒤 언어 답만 남는 틈이 없게).
    if (isHumanPrompt((e as { origin?: { kind?: string } }).origin?.kind, e.text)) {
      try {
        await update($, langAnsweredSinceHuman, () => false)
      } catch {
        // 기억 실패는 글 전달을 막지 않는다
      }
      try {
        await update($, answeredSinceHuman, () => false)
      } catch {
        // 기억 실패는 글 전달을 막지 않는다
      }
    }

    return next(e)
  })

  // AskUserQuestion 사전 차단: 예외 셋(게시 승인 · 직전 사용자 글의 모바일/안 보임 · 마지막 팝업이 안 놓임) 외에는 팝업으로 돌려보낸다.
  // 판정 중 오류가 나면 통과(fail-open)시켜 도구 호출 자체를 깨뜨리지 않는다.
  on('tool.call', { tool: 'AskUserQuestion' }, async ($, e, next) => {
    try {
      const exempt =
        PUBLISH_APPROVAL.test(askText(e)) ||
        (await read($, userSaidHidden)) ||
        (await read($, unplaced)) ||
        (await read($, mobileMode))
      if (!exempt) return { deny: ASK_DENY }
    } catch {
      // fail-open
    }
    const res = await next(e)
    // AskUserQuestion 이 답을 받고 끝나면 팝업 확인과 같이 그릴 주체 답의 근거로 친다(거부 · 오류는 제외).
    try {
      if (!res.deny && !res.isError) {
        if (askLangAnswered(res.result)) await update($, langAnsweredSinceHuman, () => true)
        await update($, answeredSinceHuman, () => true)
      }
    } catch {
      // 기억 실패는 결과 전달을 막지 않는다
    }
    // 고른 선택지 이름이 «잘못된 막힘» 과 같으면 표시 파일을 남긴다(writeWrongBlockMarker). 실패해도 결과 전달은 그대로다.
    try {
      if (!res.deny && !res.isError && askPickedWrongBlock(res.result)) await writeWrongBlockMarker($)
    } catch {
      // 표시 실패는 결과 전달을 막지 않는다
    }

    return res
  })

  // 그릴 주체 사전 차단(대상 1~4, 입력 칸은 .claude-plugin/types/claude-code-tools 의 Skill · Artifact · Write · Edit · Bash 입력):
  // 1) Skill: skill 을 정규화(대소문자 · 앞뒤 공백 · 앞의 / 여러 개 무시, 이름공간 꼴은 마지막 토막)해 DRAWING_SKILLS 에 있을 때
  // 2) Artifact: action 이 없거나 publish 이고 asset 업로드가 아닌 게시 전부(files 맵만 있는 게시 · type_url 생성 포함) 3) Write · Edit: file_path 가 isVisualPath 4) Bash: runsFigureScript.
  // 대상 판정은 문자열 검사만 하고 대상일 때만 근거 상태를 읽는다(모든 Write · Edit · Bash 에 걸리므로). 사람 글 뒤 팝업 답(또는 AskUserQuestion 답)이 있어야 통과한다(2026-12-02부터 그림 안 글자 언어 답도 필요, 머리 주석).
  // 근거 상태는 세션 단위 값($.state 는 «held by the host for the session», 주소에 에이전트 칸 없음)이라 메인이 답을 받은 뒤 부른 서브에이전트의 호출도 통과한다.
  // 서브에이전트(입력에 agentId 있음)는 사용자에게 물을 수 없으므로 따로 된 문구로 거부한다. 판정 중 오류가 나면 통과(fail-open)시켜 도구 호출 자체를 깨뜨리지 않는다.
  const drawTargets: Array<[string, (e: Record<string, unknown>) => boolean]> = [
    ['Skill', e => typeof e.skill === 'string' && DRAWING_SKILLS.includes((e.skill.toLowerCase().split(':').pop() ?? '').trim().replace(/^\/+/, ''))],
    ['Artifact', e => (e.action === undefined || e.action === 'publish') && e.asset !== true],
    ['Write', e => typeof e.file_path === 'string' && isVisualPath(e.file_path)],
    ['Edit', e => typeof e.file_path === 'string' && isVisualPath(e.file_path)],
    ['Bash', e => typeof e.command === 'string' && runsFigureScript(e.command)],
  ]
  for (const [tool, isTarget] of drawTargets) {
    on('tool.call', { tool }, async ($, e, next) => {
      try {
        if (isTarget(e as unknown as Record<string, unknown>)) {
          // 그릴 주체 답이 없으면 종전 거부 글, 있는데 그림 안 글자 언어 답이 없으면 언어 거부 글(2026-12-02)
          const answered = await read($, answeredSinceHuman)
          if (!answered || !(await read($, langAnsweredSinceHuman))) {
            const agentId = (e as { agentId?: unknown }).agentId
            const sub = typeof agentId === 'string' && agentId !== ''
            if (!answered) return { deny: sub ? SUBAGENT_FIGURE_DENY : FIGURE_DENY }

            return { deny: sub ? SUBAGENT_LANG_DENY : LANG_DENY }
          }
        }
      } catch {
        // fail-open
      }

      return next(e)
    })
  }

  // 생성형 그림 명령(gen_gptimg.sh · grok-ask.sh --image) 사전 차단(2026-12-02, 위 머리 주석): 그릴 주체 답은 따로 보지 않고 그림 안 글자 언어 답만 본다.
  // 대상 판정(runsGenerativeImage)은 문자열 검사만 하고 대상일 때만 상태를 읽는다. 판정 중 오류가 나면 통과(fail-open)시킨다.
  on('tool.call', { tool: 'Bash' }, async ($, e, next) => {
    try {
      const command = (e as { command?: unknown }).command
      if (typeof command === 'string' && runsGenerativeImage(command) && !(await read($, langAnsweredSinceHuman))) {
        const agentId = (e as { agentId?: unknown }).agentId

        return { deny: typeof agentId === 'string' && agentId !== '' ? SUBAGENT_LANG_DENY : LANG_DENY }
      }
    } catch {
      // fail-open
    }

    return next(e)
  })

  // 모바일 모드 중 Artifact 삭제 미루기(W6, 위 addPendingDelete 머리 주석): delete 가 아닌 호출은 그대로 넘기고, 모드가 꺼져 있으면 지금과 똑같이 실행한 뒤
  // 성공했을 때만 대기 줄을 지운다(결과는 바꾸지 않는다). 모드 읽기에 실패하면 꺼짐으로 본다(삭제를 막지 않는다).
  // 모바일 모드의 url · path 는 꼴 검사(isDeleteTarget)를 원문 그대로 하고(다듬지 않음) 어긋나면 기록하지 않는다. 서브에이전트(agentId 있음)에는 한 구절을 붙인다.
  on('tool.call', { tool: 'Artifact' }, async ($, e, next) => {
    const a = e as { action?: unknown; url?: unknown; path?: unknown; agentId?: unknown }
    if (a.action !== 'delete') return next(e)
    let mobile = false
    try {
      mobile = await read($, mobileMode)
    } catch {
      mobile = false
    }
    if (mobile) {
      const url = normArtifactUrl(typeof a.url === 'string' ? a.url : '')
      const path = typeof a.path === 'string' ? a.path : ''
      const sub = typeof a.agentId === 'string' && a.agentId !== '' ? SUBAGENT_DELETE_NOTE : ''
      if (!isDeleteTarget(url, path)) return { deny: MOBILE_DELETE_BAD_LINK + sub }

      return { deny: mobileDeleteDeny(await addPendingDelete($, url, path)) + sub }
    }
    const res = await next(e)
    if (!res.deny && !res.isError) await dropPendingDelete($, tsvCell(a.url), tsvCell(a.path))

    return res
  })

  // WHY: 모바일 모드 동안 main 이 게시한 아티팩트를 적어 모드를 끌 때 정리 질문의 재료로 쓴다(2026-12-08 의뢰서 성공 기준 9).
  // 게시 = action 이 없거나 publish 이고 asset 업로드가 아닌 호출(그릴 주체 사전 차단의 Artifact 대상과 같은 판정). 거부 · 오류 결과는 적지 않는다.
  on('tool.call', { tool: 'Artifact' }, async ($, e, next) => {
    const a = e as { action?: unknown; asset?: unknown; agentId?: unknown; url?: unknown; title?: unknown; file_path?: unknown }
    if (!((a.action === undefined || a.action === 'publish') && a.asset !== true) || (typeof a.agentId === 'string' && a.agentId !== '')) return next(e)
    let mobile = false
    try {
      mobile = await read($, mobileMode)
    } catch {
      mobile = false
    }
    const res = await next(e)
    if (mobile && !res.deny && !res.isError) {
      const result = (res as { result?: unknown }).result
      const title = (isObj(result) && typeof result.title === 'string' && result.title) || (typeof a.title === 'string' && a.title)
        || (typeof a.file_path === 'string' ? a.file_path.split('/').pop() ?? '' : '')
      await recordMobileArtifact($, publishedArtifactUrl(result, a.url), title)
    }

    return res
  })

  on('command.run', { command: 'decision' }, async $ => {
    const req = await $.state.get(REQUEST_REF)
    if (!req.value) {
      // WHY: 양식 창이 놓이지 못했을 때 다시 여는 길도 /decision 하나로 둔다(양식 도구 결과 글이 이 명령을 안내한다, 2026-12-08)
      const form = await $.state.get(FORM_REF)
      if (form.value) {
        await $.ui.open({ id: FORM_PANE, title: `양식: ${form.value.title}`, focus: true, closeOnEscape: true, holdToasts: true, rows: wantedFormRows(form.value) })

        return { text: '양식 팝업을 다시 띄웠습니다.' }
      }

      return { text: '열려 있는 결정 팝업이 없습니다.' }
    }
    await update($, cursor, () => '')
    const opened = await $.ui.open({ id: PANE, title: `결정: ${req.value.title}`, focus: true, closeOnEscape: true, holdToasts: true, rows: wantedRows(req.value) })
    await update($, unplaced, () => !opened.isPlaced) // 다시 열어 놓이면 «팝업 안 보임» 예외도 끝난다(2026-10-27 qa 관찰)

    return { text: '결정 팝업을 다시 띄웠습니다.' }
  })

  // /mobile-mode [on|off|켜기|끄기]: 이 세션의 모바일 모드를 켜고 끈다(인자 없으면 뒤집기). 상태 파일도 같이 갱신한다. 모드를 바꾸는 유일한 길이다(사람 글로는 바뀌지 않는다).
  on('command.run', { command: 'mobile-mode' }, async ($, e) => {
    const next = mobileModeFromArg(String(e.args ?? ''), await read($, mobileMode))
    await update($, mobileMode, () => next)
    await writeMobileFile($, next)
    // WHY: 켜는 순간 열려 있던 결정 팝업 · 양식 · 피드백 검토 창을 닫는다(머리 주석 «모바일 모드» 의 2026-12-08 항). 결정 팝업 · 양식은 사람이 닫을 때(ui.close)와 같이
    // 상태를 비우고 닫힘 글을 처리가 끝난 뒤 넣는다(submitAfterCommand). 닫기가 거부된 창은 상태를 그대로 두고 알리지 않는다(물음이 조용히 사라지지 않게).
    // 피드백 검토 창은 release 없이 닫고(맡김을 잃은 옛 창 닫기와 같음) 창이 들고 있던 상태로 만든 모바일 물음 글을 같은 글에 붙인다.
    if (next) {
      const shut = (id: string) => $.ui.close({ id }).then(() => true, () => false)
      const lines: string[] = []
      const req = await read($, request)
      if (req && (await shut(PANE))) {
        await update($, request, () => null)
        await update($, cursor, () => '')
        await update($, cleanup, () => ({}))
        lines.push(`[결정 팝업 닫힘] ${oneLine(req.title)}: 모바일 모드로 바뀌어 닫았습니다. 선택은 반영되지 않았습니다.`)
      }
      const form = await read($, formRequest)
      if (form && (await shut(FORM_PANE))) {
        await update($, formRequest, () => null)
        lines.push(`[양식 팝업 닫힘] ${oneLine(form.title)}: 모바일 모드로 바뀌어 닫았습니다. 입력은 반영되지 않았습니다.`)
      }
      const view = await read($, reviewView)
      if (view && (await shut(REVIEW_PANE))) {
        await update($, reviewView, () => null)
        lines.push(reviewMobileText(view.status, String(await $.session.id())))
      }
      if (lines.length) submitAfterCommand($, lines.join('\n'))
    }
    // WHY: 끌 때 모바일 모드 동안 게시한 아티팩트 기록이 있으면 mod 가 바로 결정 화면에 정리 질문을 띄운다(머리 주석 «모바일 아티팩트 정리 질문»).
    // $.prompt.submit 은 command.run 안에서 엔진이 거부하고(2026-12-08 claude plugin test 실측 «called from a command.run hook, it would wait on the turn»),
    // 띠 버튼은 명령 출력을 모델에게 넘기지 않으므로 출력 대신 창으로 묻는다. 이미 열린 정리 항목의 줄은 다시 싣지 않는다.
    let asked = 0
    if (!next) {
      try {
        const file = await mobileArtifactPath($)
        const pending = new Set(Object.values(await read($, cleanup)))
        // WHY: 기록 파일은 손으로 고칠 수 있어 읽을 때 다시 거른다. 주소 꼴도 mod 의 자리 표시(NO_URL)도 아닌 줄은 묻지 않고 기록에서도 지우지 않는다
        // (2026-12-08 둘째 판 검수 비차단 P4 · main 지시 보완 P4-1 · P4-2)
        const rows = file ? mobileArtifactRows(String(await $.fs.read(file).catch(() => ''))).filter(c => (ARTIFACT_URL.test(c[1] ?? '') || c[1] === NO_URL) && !pending.has(c.join('\t'))) : []
        const live = await read($, request)
        const room = Math.min(CLEANUP_MAX, MAX_ITEMS - (live?.items.length ?? 0))
        if (rows.length > 0 && room > 0 && !(await read($, formRequest))) {
          const { items, lines } = cleanupItems(rows.slice(0, room), new Set(live?.items.map(i => i.id) ?? []))
          if (live) {
            // WHY: 이미 정리 제목이 붙은 팝업에 다시 덧붙일 때 제목을 겹쳐 늘리지 않는다(2026-12-08 둘째 판 검수 비차단 P6)
            const title = live.title.includes(CLEANUP_TITLE) ? live.title : `${live.title} · ${CLEANUP_TITLE}`
            await update($, request, () => ({ ...live, title: title.length > TITLE_MAX ? `${title.slice(0, TITLE_MAX - 1)}…` : title, items: [...live.items, ...items] }))
            await update($, cleanup, m => ({ ...m, ...Object.fromEntries(lines) }))
          } else {
            await update($, request, () => ({ title: CLEANUP_TITLE, items }))
            await update($, answers, () => ({}))
            await update($, texts, () => ({}))
            await update($, page, () => 0)
            await update($, tab, () => 'pick')
            await update($, termsSeen, () => [])
            await update($, cursor, () => '')
            await update($, cleanup, () => Object.fromEntries(lines))
          }
          const shown = await read($, request)
          if (shown) {
            const opened = await $.ui.open({ id: PANE, title: `결정: ${shown.title}`, focus: true, closeOnEscape: true, holdToasts: true, rows: wantedRows(shown) })
            await update($, unplaced, () => !opened.isPlaced)
          }
          asked = items.length
        }
      } catch {
        // WHY: 정리 질문을 못 띄워도 모드 전환은 그대로 하고 기록은 남긴다(다음 끄기 때 다시 묻는다)
      }
    }

    // 끌 때는 이 세션이 미룬 아티팩트 삭제를 붙인다(0건이면 지금 출력 그대로). 띠 버튼(harness-mod)도 이 출력을 그대로 알림으로 띄운다.
    // WHY: 정리 질문 안내는 고정 문구 한 줄만 둔다(명령 출력이 출처 없는 user 줄로 남은 기록이 있어 모델 글을 싣지 않는다, 2026-12-08 1차 검수 확인).
    const cleanupLine = asked > 0 ? `\n모바일 모드에서 만든 아티팩트 ${asked}건의 정리 질문을 결정 팝업으로 띄웠습니다.` : ''

    return { text: next ? '모바일 모드를 켰습니다.' : `모바일 모드를 껐습니다.${await pendingDeleteNotice($)}${cleanupLine}` }
  })

  // REF: 출력 첫머리 REVIEW_OPENED · REVIEW_ASK_HEAD 와 인자 REVIEW_BEAT_ARG 는 하네스 띠와의 계약이다(위 세 상수의 NEVER 주석).
  on('command.run', { command: 'feedback-review' }, async ($, e) => {
    const sid = String(await $.session.id())
    if (!REVIEW_SID.test(sid)) return { text: '피드백 검토: 이 세션 id 를 알 수 없어 열지 않았습니다.' }
    const args = String(e.args ?? '').trim()
    const closeLost = async () => {
      if (!(await read($, reviewView))) return
      await update($, reviewView, () => null)
      await $.ui.close({ id: REVIEW_PANE })
    }
    if (args === REVIEW_BEAT_ARG) {
      if (!(await read($, reviewView))) return { text: '피드백 검토: 열린 창이 없어 생존 표시를 보내지 않았습니다.' }
      const r = await reviewRun($, ['beat', sid])
      if (r.code !== 3) return { text: '피드백 검토: 창이 열려 있음을 알렸습니다.' }
      await closeLost()

      return { text: `피드백 검토: ${REVIEW_LOST}` }
    }
    if ((await read($, request)) || (await read($, formRequest))) return { text: '피드백 검토: 답이 오지 않은 결정 팝업 · 양식이 있어 지금은 열지 않았습니다.' }
    let st = (await reviewRun($, ['status'])).status
    if (!st) return { text: '피드백 검토: 상태가 없어 열지 않았습니다.' }
    if (st.owner !== sid || st.ownerExpired) {
      if (!st.due) return { text: `피드백 검토 시점이 아닙니다(다음 물음 ${st.askLocal}${st.timezone ? ` ${st.timezone}` : ''}).` }
      st = (await reviewRun($, ['claim', sid, ...reviewAliveArgs(await reviewSessions($))])).status
      if (!st || st.owner !== sid) return { text: '피드백 검토: 다른 세션이 물음을 맡았습니다.' }
    }
    // WHY: 2026-12-08 검수 3회차 차단 1: 넘겨받은 세션이 55분 뒤에야 창을 열면 넘긴 시각부터 센 3600초가 5분만 남아 다른 세션이 다시 물었다.
    // 물음을 실제로 내는 순간(창 · 모바일 글) beat 로 owner_seen 을 지금으로 당긴다. 3(맡은 세션 아님)이면 열지 않는다. running 은 beat 대상이 아니라 종전대로 연다.
    if (st.phase === 'asking') {
      const b = await reviewRun($, ['beat', sid])
      if (b.code === 3) {
        await closeLost()

        return { text: '피드백 검토: 다른 세션이 물음을 맡았습니다.' }
      }
      if (b.status) st = b.status
    }
    if (await read($, mobileMode)) return { text: reviewMobileText(st, sid) }
    const fresh = st
    await update($, reviewView, v => (v ? { ...v, status: fresh } : { status: fresh, sessions: [], mode: 'main', amount: 1, unit: 'day' }))
    try {
      await $.ui.open({ id: REVIEW_PANE, title: '피드백 검토', focus: true, closeOnEscape: true, holdToasts: true, rows: 16 })
    } catch {
      await update($, reviewView, () => null)
      await reviewRun($, ['release', sid])

      return { text: '피드백 검토: 창을 띄우지 못해 맡김을 풀었습니다.' }
    }

    return { text: `${REVIEW_OPENED}.` }
  })

  on('ui.close', async ($, e, next) => {
    // NEVER: 이 부름을 지우지 않는다. 시험 도구로 닫힘 이벤트를 만들 수 없어 이 한 줄은 시험이 지키지 못한다(처리 함수 releaseReviewOnClose 만 review.test.tsx 가 지킨다, 2026-12-08 실측).
    await releaseReviewOnClose({
      isOpen: async () => !!(await read($, reviewView)),
      clear: () => update($, reviewView, () => null),
      release: async () => reviewRun($, ['release', String(await $.session.id())]),
    }, e.id, e.origin.kind)
    if (e.id === PANE && e.origin.kind === 'person') {
      const req = await $.state.get(REQUEST_REF)
      if (req.value) {
        await update($, request, () => null)
        await update($, cursor, () => '')
        await update($, cleanup, () => ({}))
        // 제목은 모델 글이라 한 줄로 만든다(가짜 «[결정 팝업 확인]» · «- » 줄 차단, security 2026-10-21).
        void $.prompt.submit({ text: `[결정 팝업 닫힘] ${oneLine(req.value.title)}: 사용자가 확정하지 않고 닫았습니다. 선택은 반영되지 않았습니다.` })
      }
    }
    if (e.id === FORM_PANE && e.origin.kind === 'person') {
      const form = await $.state.get(FORM_REF)
      if (form.value) {
        await update($, formRequest, () => null)
        void $.prompt.submit({ text: `[양식 팝업 닫힘] ${oneLine(form.value.title)}: 사용자가 버튼을 누르지 않고 닫았습니다. 입력은 반영되지 않았습니다.` })
      }
    }

    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const el = $.ui.resolve(e)
    const { Box, Text, Button } = el
    // 모바일 화면 요소 표에는 Input 이 없다. 그 화면에서는 직접 입력 칸 대신 안내 한 줄을 그린다.
    const Input = 'Input' in el ? el.Input : undefined
    const req = await read($, request)
    const chosen = await read($, answers)
    const free = await read($, texts)
    const at = await read($, page)

    if (!req) {
      return <Text dimColor>열려 있는 결정이 없습니다.</Text>
    }

    let c = PALETTES.dark
    try {
      const row = (await $.config.list()).find(r => r.key === 'theme')
      if (row && typeof row.value === 'string' && row.value.startsWith('light')) c = PALETTES.light
    } catch {
      c = PALETTES.dark
    }

    // 표 행 사이 가로 구분선: Box 에는 한쪽 테두리 속성이 없어 높이 1 · 넘침 숨김 Box 에 «─» 한 줄을 잘라 그린다(Text wrap='truncate').
    const rule = (key: string) => (
      <Box key={key} height={1} overflow="hidden"><Text color={c.border} wrap="truncate">{'─'.repeat(240)}</Text></Box>
    )
    const n = req.items.length
    const goto = async (p: number) => {
      await update($, tab, () => 'pick')
      await update($, cursor, () => '')
      await update($, page, () => Math.max(0, Math.min(n, p)))
    }

    const it = at < n ? req.items[at] : undefined
    if (it) {
      const pick = chosen[it.id]
      const terms = it.terms ?? []
      const exps = it.experiments ?? []
      const tabs: Array<[string, string, string]> = [['pick', '선택', 's'], ['ex', '예시', 'e'], ['terms', `용어 ${terms.length}`, 't'],
        ...(exps.length > 0 ? [['exp', `실험 ${exps.length}`, 'x'] as [string, string, string]] : [])]
      const savedTab = await read($, tab)
      const cur = tabs.some(([k]) => k === savedTab) ? savedTab : 'pick'
      const fresh = terms.length > 0 && cur !== 'terms' && !(await read($, termsSeen)).includes(at)
      // WHY: 줄 강조는 커서를 댄 선택지 → 없으면 고른 선택지 → 없으면 없음(개정 2 개-7). 처음 고르면 바로 다음 항목으로 넘어가 고른 줄 강조는 볼 틈이 없었다.
      // 커서 key 는 이 항목의 선택지 버튼 key 와 통째로 같을 때만 친다(앞 항목 · 탭 · 이동 줄 · 직접 입력 칸이면 고른 줄로 돌아간다).
      const aimed = await read($, cursor)
      const aim = it.options.findIndex((_, k) => aimed === `pick-${it.id}-${k}`)
      const lit = aim >= 0 ? aim : pick
      const hitText = (k: number, fg: string) => (lit === k ? { color: c.hitFg, backgroundColor: c.hitBg } : { color: fg })
      // WHY: 포인터는 엔진의 올려놓기 묶음으로 선택지와 그 줄을 함께 밝힌다(훅이 돌지 않음). 묶음 이름은 1 ~ 64자 · 제어 문자 없음이라
      // 모델이 정한 항목 id 대신 페이지 번호와 선택지 번호로 만든다.
      const scope = (k: number) => `dp-${at}-${k}`
      const hotText = (k: number) => ({ scope: scope(k), color: c.hitFg, backgroundColor: c.hitBg })

      return (
        <Box flexDirection="column">
          <Box flexDirection="row">
            <Text color={c.id} bold>{`${at + 1}/${n}  ${it.id}  `}</Text>
            <Text color={c.title} bold>{it.title}</Text>
          </Box>
          <Box key={`tabs-${it.id}`} flexDirection="row" columnGap={2}>
            {tabs.map(([k, label, hotkey]) => (
              <Button key={`tab-${k}`} plain hotkey={hotkey} onPress={async () => {
                if (k === 'terms') await update($, termsSeen, s => (s.includes(at) ? s : [...s, at]))
                await update($, tab, () => k)
              }}>
                {k === 'terms' && fresh
                  ? <Text color={c.freshFg} backgroundColor={c.freshBg} bold>{` ${label} `}</Text>
                  : <Text color={cur === k ? c.picked : c.unpicked} bold={cur === k}>{cur === k ? `[${label}]` : ` ${label} `}</Text>}
              </Button>
            ))}
          </Box>
          <Text> </Text>
          {cur === 'pick' ? (<Box key={`body-pick-${it.id}`} flexDirection="column">
          {it.prior ? (
            <Box key={`prior-${it.id}`} flexDirection="column">
              <Text color={c.id} bold>앞선 지시</Text>
              {paragraphs(it.prior).map((para, k) => <Text key={`prior-${it.id}-${k}`} color={c.label}>{para}</Text>)}
              <Text> </Text>
            </Box>
          ) : null}
          {paragraphs(it.problem).map((para, k) => (
            <Box key={`pa-${it.id}-${k}`} flexDirection="column">
              {k > 0 ? <Text> </Text> : null}
              <Text color={c.problem}>{para}</Text>
            </Box>
          ))}
          <Text> </Text>
          {it.options.map((o, k) => (
            <Box key={`o-${it.id}-${k}`} flexDirection="column" hover={{ scope: scope(k) }}>
              <Button
                key={`pick-${it.id}-${k}`}
                plain
                hotkey={String(k + 1)}
                hover={hotText(k)}
                variant={pick === k ? 'primary' : undefined}
                onPress={async () => {
                  await update($, answers, a => ({ ...a, [it.id]: k }))
                  await update($, texts, t => {
                    const { [it.id]: _drop, ...rest } = t

                    return rest
                  })
                  // WHY: 처음 고를 때만 다음 항목으로 넘어가고, 답을 바꿀 때는 이 페이지에 남아 장단점 표 강조가 따라 바뀌는 것을 보인다(머리 주석, 2026-12-08)
                  // WHY: 남을 때는 강조를 누른 선택지로 옮긴다. 커서가 다른 선택지에 있는 채 단축키로 고르면 강조와 ● 가 갈라졌다(개정 2 개-7 검수 비차단 지적 N1)
                  if (pick === undefined) await goto(at + 1)
                  else await update($, cursor, () => `pick-${it.id}-${k}`)
                }}
              >
                <Text color={pick === k ? c.picked : c.unpicked} bold>{pick === k ? '● ' : '○ '}</Text>
                <Text color={pick === k ? c.picked : c.label} bold={pick === k}>{o.label}</Text>
              </Button>
              {o.detail ? (
                <Box key={`d-${it.id}-${k}`} flexDirection="row">
                  <Text>{'   '}</Text>
                  <Box paddingX={1} backgroundColor={c.detailBg}>
                    <Text color={c.detailFg} backgroundColor={c.detailBg}>{o.detail}</Text>
                  </Box>
                </Box>
              ) : null}
            </Box>
          ))}
          <Box key={`free-row-${it.id}`} flexDirection="row">
            <Text color={pick === FREE ? c.picked : c.unpicked} bold>{pick === FREE ? '● ' : '○ '}</Text>
            {Input ? <Input
              key={`free-${it.id}`}
              label={`${it.options.length + 1}) 직접 입력: `}
              placeholder="글로 답하려면 ↓·Tab 으로 이 칸에 와서 적고 Enter"
              value={free[it.id] ?? ''}
              submitLabel="이 답으로"
              onSubmit={async (value: string) => {
                const text = value.trim()
                if (!text) return
                await update($, texts, t => ({ ...t, [it.id]: text }))
                await update($, answers, a => ({ ...a, [it.id]: FREE }))
                await goto(at + 1)
              }}
            /> : <Text color={c.detail}>{`${it.options.length + 1}) 직접 입력은 터미널·데스크톱 화면에서 쓸 수 있습니다`}</Text>}
          </Box>
          </Box>) : null}
          {cur === 'terms' && terms.length === 0 ? <Text key={`tm-none-${it.id}`} color={c.detail}>용어 없음</Text> : null}
          {cur === 'terms' && terms.length > 0 ? (
            <Box key={`tm-${it.id}`} flexDirection="column">
              <Box flexDirection="column" borderStyle="single" borderColor={c.border}>
                <Box flexDirection="row">
                  <Box width="30%" paddingX={1}><Text color={c.id} bold>용어</Text></Box>
                  <Box width="70%" paddingX={1}><Text color={c.id} bold>설명</Text></Box>
                </Box>
                {terms.flatMap((t, k) => [
                  rule(`tm-rule-${it.id}-${k}`),
                  <Box key={`tm-${it.id}-${k}`} flexDirection="row">
                    <Box width="30%" paddingX={1}><Text color={c.picked} bold>{t.term}</Text></Box>
                    <Box width="70%" paddingX={1}><Text color={c.label}>{t.meaning}</Text></Box>
                  </Box>,
                ])}
              </Box>
            </Box>
          ) : null}
          {cur === 'exp' ? (
            <Box key={`xp-${it.id}`} flexDirection="column">
              <Text color={c.title} bold>실험 정리</Text>
              <Box flexDirection="column" borderStyle="single" borderColor={c.border}>
                <Box flexDirection="row">
                  <Box width="16%" paddingX={1}><Text color={c.id} bold>판</Text></Box>
                  <Box width="28%" paddingX={1}><Text color={c.id} bold>무엇을</Text></Box>
                  <Box width="28%" paddingX={1}><Text color={c.id} bold>어떻게</Text></Box>
                  <Box width="28%" paddingX={1}><Text color={c.id} bold>왜</Text></Box>
                </Box>
                {exps.flatMap((x, k) => [
                  rule(`xr-rule-${it.id}-${k}`),
                  <Box key={`xr-${it.id}-${k}`} flexDirection="row">
                    <Box width="16%" paddingX={1}><Text color={c.picked} bold>{x.name}</Text></Box>
                    <Box width="28%" paddingX={1}><Text color={c.label}>{x.what}</Text></Box>
                    <Box width="28%" paddingX={1}><Text color={c.label}>{x.how}</Text></Box>
                    <Box width="28%" paddingX={1}><Text color={c.label}>{x.why}</Text></Box>
                  </Box>,
                ])}
              </Box>
            </Box>
          ) : null}
          {cur === 'ex' ? (<Box key={`body-ex-${it.id}`} flexDirection="column">
          <Box key={`sc-${it.id}`} flexDirection="column">
            <Text color={c.title} bold>예시(문제)</Text>
            {it.scenario ? <Text color={c.problem}>{it.scenario}</Text> : null}
          </Box>
          <Box key={`ex-${it.id}`} flexDirection="column">
            <Box flexDirection="row">
              <Text color={c.detail}>{'  └ '}</Text>
              <Text color={c.title} bold>선택지별 예시</Text>
            </Box>
            {it.options.map((o, k) => {
              // 줄 꼴은 «번호) 예시 글»(2026-10-21 사용자 지시: «1) (예시) 2) (예시) 이렇게»). 이름은 위 선택지·표에 이미 있어 되풀이하지 않는다.
              // 예시가 없는 요청(예시 필수 전 코드로 열린 요청)은 빈칸 대신 «(예시 없음)» 을 경고색으로 보인다.
              const ex = typeof o.example === 'string' ? o.example.trim() : ''

              return (
                <Box key={`ex-${it.id}-${k}`} flexDirection="row" backgroundColor={lit === k ? c.hitBg : undefined} hover={{ scope: scope(k), backgroundColor: c.hitBg }}>
                  <Text>{'      '}</Text>
                  <Text {...hitText(k, c.id)} bold hover={hotText(k)}>{`${k + 1}) `}</Text>
                  <Text {...hitText(k, ex ? c.problem : c.missing)} hover={hotText(k)}>{ex || '(예시 없음: 이 요청은 예시 없이 만들어졌습니다)'}</Text>
                </Box>
              )
            })}
          </Box>
          </Box>) : null}
          <Text> </Text>
          {it.options.some(o => o.pros || o.cons) ? (
            <Box key={`t-${it.id}`} flexDirection="column" borderStyle="single" borderColor={c.border}>
              <Box flexDirection="row">
                <Box width="30%" paddingX={1}><Text color={c.id} bold>선택지</Text></Box>
                <Box width="35%" paddingX={1}><Text color={c.pros} bold>장점</Text></Box>
                <Box width="35%" paddingX={1}><Text color={c.cons} bold>단점</Text></Box>
              </Box>
              {it.options.flatMap((o, k) => [
                rule(`tr-rule-${it.id}-${k}`),
                <Box key={`tr-${it.id}-${k}`} flexDirection="row" backgroundColor={lit === k ? c.hitBg : undefined} hover={{ scope: scope(k), backgroundColor: c.hitBg }}>
                  <Box width="30%" paddingX={1}>
                    <Text {...hitText(k, c.label)} bold={lit === k} hover={hotText(k)}>{`${k + 1}) ${o.label}`}</Text>
                  </Box>
                  <Box width="35%" paddingX={1}><Text {...hitText(k, c.label)} hover={hotText(k)}>{o.pros ?? '-'}</Text></Box>
                  <Box width="35%" paddingX={1}><Text {...hitText(k, c.label)} hover={hotText(k)}>{o.cons ?? '-'}</Text></Box>
                </Box>,
              ])}
            </Box>
          ) : null}
          <Text> </Text>
          <Box flexDirection="row">
            <Button key="prev" plain hotkey="p" onPress={() => goto(at - 1)}>
              <Text color={c.nav}>← 이전</Text>
            </Button>
            <Text>   </Text>
            <Button key="next" plain hotkey="n" onPress={() => goto(at + 1)}>
              <Text color={c.nav}>다음 →</Text>
            </Button>
            <Text color={c.detail}>{`   (${Object.keys(chosen).length}/${n} 고름 · Esc 닫기)`}</Text>
          </Box>
        </Box>
      )
    }

    const missing = req.items.filter(it => pickedText(it, chosen[it.id], free[it.id]) === undefined)

    return (
      <Box flexDirection="column">
        <Box flexDirection="row">
          <Text color={c.id} bold>{'확인  '}</Text>
          <Text color={c.title} bold>{req.title}</Text>
        </Box>
        <Text> </Text>
        {req.items.map((it, i) => {
          const shown = pickedText(it, chosen[it.id], free[it.id])

          return (
            <Button key={`sum-${it.id}`} plain onPress={() => goto(i)}>
              <Text color={c.id} bold>{`${it.id} `}</Text>
              <Text color={c.label}>{`${it.title}: `}</Text>
              <Text color={shown === undefined ? c.missing : c.picked} bold>{shown ?? '(미선택)'}</Text>
            </Button>
          )
        })}
        <Text> </Text>
        {missing.length > 0 ? (
          <Text color={c.missing}>{`아직 고르지 않은 항목: ${missing.map(it => it.id).join(', ')} (항목을 눌러 이동)`}</Text>
        ) : (
          <Button
            key="confirm"
            plain
            hotkey="y"
            variant="primary"
            onPress={async () => {
              const text = answerText(req, chosen, free)
              const cleaned = await read($, cleanup)
              const others = req.items.filter(it => own(cleaned, it.id) === undefined)
              const doneLines = req.items.map(it => own(cleaned, it.id)).filter((l): l is string => typeof l === 'string')
              await update($, request, () => null)
              await update($, cleanup, m => Object.fromEntries(Object.entries(m).filter(([k]) => !req.items.some(it => it.id === k))))
              // «잘못된 막힘» 표시는 답 메시지보다 먼저 쓴다: 메시지를 받은 모델이 곧바로 훅 수정을 시도할 때 표시가 이미 있어야 한다.
              // 요청을 비운 뒤라 이 사이에 들어온 새 팝업 호출은 새 요청으로 열리고 아래 «다시 읽기» 가 그 창을 지킨다. 실패해도 확정은 그대로 진행한다.
              if (req.items.some(it => pickedWrongBlock(it, chosen[it.id]))) await writeWrongBlockMarker($)
              await $.prompt.submit({ text })
              // WHY: 정리 항목의 기록 줄은 답이 세션에 들어간 뒤에만 지운다(2026-12-08 1차 검수 반송 결정 A-3)
              await dropMobileArtifactLines($, doneLines)
              // 언어 상태를 먼저 참으로 한다: 사이 틈에 온 호출이 «그릴 주체는 답했는데 언어는 아직» 으로 LANG_DENY 를 받지 않게(2026-12-02 보안 검수).
              if (popupLangAnswered(others.map(it => ({ title: it.title, answer: pickedAnswer(it, chosen[it.id], free[it.id]) })))) await update($, langAnsweredSinceHuman, () => true)
              // WHY: mod 가 띄운 정리 항목만의 답은 그릴 주체 사전 차단의 «팝업 답» 이 아니다(2026-12-08 1차 검수 반송 결정 A-4)
              if (others.length > 0) await update($, answeredSinceHuman, () => true)
              // 2026-11-11 실사고: 위 prompt.submit 을 기다리는 사이 모델이 팝업 도구를 다시 불러 새 요청이 떴다(열린 요청이 비어 있어 새 팝업으로 뜸).
              // 그 뒤에 실행된 이 ui.close 가 새 팝업의 창을 닫아 요청은 남았는데 창만 사라졌다(사용자가 /decision 을 쳐야 보임).
              // 그래서 닫기 직전에 요청을 다시 읽어 비어 있을 때만 닫고, 새 요청이 있으면 닫지 않고 그 제목 · 줄 수로 창을 다시 맞춘다.
              const now = await read($, request)
              if (!now) {
                await $.ui.close({ id: PANE })
              } else {
                const reopened = await $.ui.open({ id: PANE, title: `결정: ${now.title}`, focus: true, closeOnEscape: true, holdToasts: true, rows: wantedRows(now) })
                await update($, unplaced, () => !reopened.isPlaced)
              }
            }}
          >
            <Text color={c.picked} bold>이대로 확정</Text>
          </Button>
        )}
        <Box flexDirection="row">
          <Button key="back" plain hotkey="p" onPress={() => goto(n - 1)}>
            <Text color={c.nav}>← 이전</Text>
          </Button>
          <Text>   </Text>
          <Button key="restart" plain hotkey="r" onPress={() => goto(0)}>
            <Text color={c.nav}>처음부터 다시 보기</Text>
          </Button>
        </Box>
      </Box>
    )
  })

  // WHY: 결정 화면 줄 강조는 키보드 커서를 따라간다(개정 2 개-7). 이동은 next(e) 로 그대로 넘기고, 실제로 옮겨 갔을 때(deny 없음)만
  // 그 요소 key 를 적는다. 엔진 자체 자리(닫기 표시 등)는 element 가 없어 빈 값으로 적는다(고른 줄 강조로 돌아간다).
  on('ui.focus', { requestId: PANE }, async ($, e, next) => {
    const res = await next(e)
    try {
      if (!res.deny) await update($, cursor, () => e.element ?? '')
    } catch {
      // WHY: 강조 갱신 실패는 커서 이동 결과를 바꾸지 않는다(답과 화면 이동에는 영향이 없다)
    }

    return res
  })

  // WHY: 계획 설명은 커서를 따라간다. 엔진 타입 선언(.claude-plugin/types/claude-code/index.d.ts 의 'ui.focus')이 «Fires before a site's focus ring
  // moves: the person's Tab, arrows or click» 로 커서 이동을 알려 준다(의뢰서 열린 질문, 2026-12-08 확인). 체크 버튼(c) · 이름 버튼(n) 어느 쪽에 와도 바뀐다.
  on('ui.focus', { requestId: FORM_PANE }, async ($, e, next) => {
    try {
      const m = /^f-([A-Za-z][A-Za-z0-9_]{0,31})-[cn](\d+)$/.exec(e.element ?? '')
      const id = m?.[1] ?? ''
      const at = Number(m?.[2])
      const f = id ? (await read($, formRequest))?.fields.find(x => x.id === id) : undefined
      if (f?.type === 'multi' && f.details && at < f.options.length) await update($, formFocus, x => ({ ...x, [id]: at }))
    } catch {
      // WHY: 설명 갱신 실패는 커서 이동을 막지 않는다(양식 값과 답에는 영향이 없다)
    }

    return next(e)
  })

  on('ui.render', { component: 'Pane', requestId: FORM_PANE }, async ($, e) => {
    const el = $.ui.resolve(e)
    const { Box, Text, Button } = el
    const Input = 'Input' in el ? el.Input : undefined
    const req = await read($, formRequest)
    if (!req) return <Text dimColor>열려 있는 양식이 없습니다.</Text>
    const vals = await read($, formValues)
    const focus = await read($, formFocus)
    let c = PALETTES.dark
    try {
      const row = (await $.config.list()).find(r => r.key === 'theme')
      if (row && typeof row.value === 'string' && row.value.startsWith('light')) c = PALETTES.light
    } catch {
      c = PALETTES.dark
    }
    const set = (id: string, put: (old: FormValue | undefined) => FormValue) => update($, formValues, x => ({ ...x, [id]: put(own(x, id)) }))
    const setCell = (fid: string, rid: string, cid: string, v: FormCell) => set(fid, old => {
      const cells = formCells(old)

      return { ...cells, [rid]: { ...own(cells, rid), [cid]: v } }
    })
    const cellOf = (cells: Record<string, Record<string, FormCell>>, rid: string, cid: string) => own(own(cells, rid) ?? {}, cid)
    const choiceRow = (key: string, options: string[], cur: FormCell | undefined, pick: (o: string) => Promise<unknown>) => (
      <Box key={`b-${key}`} flexDirection="row" flexWrap="wrap" columnGap={2}>
        {options.map((o, i) => (
          <Button key={`${key}-${i}`} plain onPress={() => pick(o)}>
            <Text color={cur === o ? c.picked : c.unpicked} bold>{cur === o ? '● ' : '○ '}</Text>
            <Text color={cur === o ? c.picked : c.label} bold={cur === o}>{o}</Text>
          </Button>
        ))}
      </Box>
    )
    // WHY: 숫자는 직접 입력과 − + 둘 다 받고, 한도는 입력에 min · max 가 있을 때만 건다(2026-12-08 사용자 결정, 의뢰서 성공 기준 5).
    // 글자를 치는 동안(onInput)은 한도 안의 값만 담고, Enter · − + 는 한도로 잘라 담는다(치는 도중 «5» 가 하한 8 로 바뀌어 «50» 을 못 치는 일을 막는다).
    const numberCtl = (key: string, lim: NumberLimits, cur: number, put: (n: number) => Promise<unknown>) => {
      const clamp = (x: number) => Math.min(lim.max ?? Infinity, Math.max(lim.min ?? -Infinity, x))
      const parse = (v: string) => (v.trim() === '' ? undefined : finite(Number(v.trim())))

      return (
        <Box key={`b-${key}`} flexDirection="row" columnGap={1}>
          <Button key={`${key}-m`} plain onPress={() => put(clamp(cur - lim.step))}><Text color={c.nav} bold>−</Text></Button>
          {Input ? (
            <Input
              key={`${key}-in`}
              value={String(cur)}
              submitLabel="적용"
              onInput={async (v: string) => {
                const x = parse(v)
                if (x !== undefined && inRange(x, lim)) await put(x)
              }}
              onSubmit={async (v: string) => {
                const x = parse(v)
                if (x !== undefined) await put(clamp(x))
              }}
            />
          ) : <Text color={c.label}>{String(cur)}</Text>}
          <Button key={`${key}-p`} plain onPress={() => put(clamp(cur + lim.step))}><Text color={c.nav} bold>+</Text></Button>
          <Text color={c.detail}>{lim.min === undefined && lim.max === undefined ? '(직접 입력)' : `(${lim.min ?? ''} ~ ${lim.max ?? ''})`}</Text>
        </Box>
      )
    }
    const body = (f: FormField) => {
      const v = own(vals, f.id)
      if (f.type === 'choice') return choiceRow(`f-${f.id}`, f.options, typeof v === 'string' ? v : null, o => set(f.id, () => o))
      if (f.type === 'number') return numberCtl(`f-${f.id}`, f, typeof v === 'number' ? v : f.value, n => set(f.id, () => n))
      if (f.type === 'text') {
        // WHY: 받는 순간 clean 해 담는다. 제어 문자가 남으면 엔진이 그리기를 거부한다(«a text child holds a control character», 2026-12-08 1차 검수 반송 결정 H)
        // WHY: 사용자 글도 FORM_LEN.text 까지만 담고 넘는 글은 자른다(2026-12-08 둘째 판 검수 비차단 P8). 앞쪽 공백을 먼저 떼야 공백 500자 뒤의 글이
        // 버려져 «적은 글: 없음» 이 되지 않는다(셋째 판 검수 R2). 뒤쪽 공백은 치는 도중이라 둔다.
        const put = (t: string) => set(f.id, () => [...clean(t).replace(/^\s+/, '')].slice(0, FORM_LEN.text).join(''))
        const full = typeof v === 'string' && [...v].length >= FORM_LEN.text

        return Input ? (
          <Box key={`b-f-${f.id}-text`} flexDirection="column">
            <Input key={`f-${f.id}`} value={typeof v === 'string' ? v : ''} placeholder={f.placeholder ?? ''} submitLabel="적용" onInput={put} onSubmit={put} />
            {full ? <Text key={`f-${f.id}-cut`} color={c.missing}>{`글은 ${FORM_LEN.text}자까지 담습니다. ${FORM_LEN.text}자를 넘는 부분은 담기지 않습니다`}</Text> : null}
          </Box>
        ) : <Text color={c.detail}>글 입력은 터미널·데스크톱 화면에서 쓸 수 있습니다</Text>
      }
      if (f.type === 'preview') {
        return (
          <Box key={`b-f-${f.id}-pv`} flexDirection="column" borderStyle="single" borderColor={c.border} paddingX={1}>
            {f.value.split('\n').map((ln, k) => <Text key={`pv-${f.id}-${k}`} color={c.label}>{ln || ' '}</Text>)}
          </Box>
        )
      }
      if (f.type === 'rows') {
        const cells = formCells(v)

        return (
          <Box key={`b-f-${f.id}-rows`} flexDirection="column">
            {f.rows.map(r => (
              <Box key={`b-f-${f.id}-${r.id}`} flexDirection="column">
                <Text color={c.label} bold>{r.label}</Text>
                {f.columns.map(col => (
                  <Box key={`b-f-${f.id}-${r.id}-${col.id}-cell`} flexDirection="row">
                    <Text color={c.detail}>{`  ${col.label}: `}</Text>
                    {col.type === 'choice'
                      ? choiceRow(`f-${f.id}-${r.id}-${col.id}`, col.options, cellOf(cells, r.id, col.id), o => setCell(f.id, r.id, col.id, o))
                      : numberCtl(`f-${f.id}-${r.id}-${col.id}`, col, Number(cellOf(cells, r.id, col.id) ?? numberDefault(col)), n => setCell(f.id, r.id, col.id, n))}
                  </Box>
                ))}
              </Box>
            ))}
          </Box>
        )
      }
      const sel = Array.isArray(v) ? v : []
      const details = f.details
      const hi = details ? Math.min(own(focus, f.id) ?? 0, f.options.length - 1) : -1
      const hiLabel = hi >= 0 ? f.options[hi] : undefined
      const d = details && hiLabel !== undefined ? own(details, hiLabel) : undefined
      const toggle = (o: string) => set(f.id, old => {
        const was = Array.isArray(old) ? old : []

        return was.includes(o) ? was.filter(x => x !== o) : f.options.filter(x => x === o || was.includes(x))
      })
      const check = (o: string) => <Text color={sel.includes(o) ? c.picked : c.unpicked} bold>{sel.includes(o) ? '[x]' : '[ ]'}</Text>

      // WHY: 설명이 있는 목록은 견본(판 5 계획 확인)처럼 체크 버튼과 이름 버튼을 가른다. 이름을 눌러도 체크는 바뀌지 않는다(2026-12-08 1차 검수 반송 결정 G).
      return (
        <Box key={`b-f-${f.id}-multi`} flexDirection="column">
          {f.options.map((o, i) => (details ? (
            <Box key={`b-f-${f.id}-o${i}`} flexDirection="row" columnGap={1}>
              <Text color={hi === i ? c.title : c.detail} bold>{hi === i ? '▸' : ' '}</Text>
              <Button key={`f-${f.id}-c${i}`} plain onPress={() => toggle(o)}>{check(o)}</Button>
              <Button key={`f-${f.id}-n${i}`} plain onPress={() => update($, formFocus, x => ({ ...x, [f.id]: i }))}>
                <Text color={sel.includes(o) ? c.picked : c.label} bold={hi === i}>{o}</Text>
              </Button>
            </Box>
          ) : (
            <Button key={`f-${f.id}-c${i}`} plain onPress={() => toggle(o)}>
              {check(o)}
              <Text color={sel.includes(o) ? c.picked : c.label}>{` ${o}`}</Text>
            </Button>
          )))}
          {d ? (
            <Box key={`b-f-${f.id}-detail`} flexDirection="column" borderStyle="single" borderColor={c.border} paddingX={1}>
              <Text color={c.title} bold>{hiLabel}</Text>
              {W6.map(([k, name]) => (
                <Box key={`b-f-${f.id}-d-${k}`} flexDirection="row">
                  <Box width={8}><Text color={c.id} bold>{name}</Text></Box>
                  <Text color={c.label}>{d[k]}</Text>
                </Box>
              ))}
              <Text color={c.problem}>{`예시: ${d.example}`}</Text>
            </Box>
          ) : null}
        </Box>
      )
    }

    const refs = req.refs ?? []
    const onRefs = refs.length > 0 && (await read($, formTab)) === 'refs'
    const tabs: Array<[string, string]> = [['form', '양식'], ['refs', `참고 문서 ${refs.length}`]]

    // WHY: 탭 버튼은 결정 화면 탭과 같은 Button 이되 단축키가 없다(글 칸 입력과 겹친다, 계획 3절 4번). 하위 세 줄은 상자의 왼쪽 여백 4칸으로 들여
    // 줄 앞 공백처럼 화면에서 지워지지 않게 한다(2026-12-15 사용자 직접 입력 «무엇을/어떻게/왜는 각각 Tab을 하나씩 주도록», 계획 3절 3번).
    return (
      <Box flexDirection="column">
        <Box flexDirection="row">
          <Text color={c.id} bold>{req.plan ? '계획 확인  ' : '양식  '}</Text>
          <Text color={c.title} bold>{req.title}</Text>
        </Box>
        {refs.length > 0 ? (
          <Box key="ftabs" flexDirection="column">
            <Box flexDirection="row" columnGap={2}>
              {tabs.map(([k, label]) => {
                const lit = (k === 'refs') === onRefs

                return (
                  <Button key={`ftab-${k}`} plain onPress={() => update($, formTab, () => k)}>
                    <Text color={lit ? c.picked : c.unpicked} bold={lit}>{lit ? `[${label}]` : ` ${label} `}</Text>
                  </Button>
                )
              })}
            </Box>
            <Text> </Text>
          </Box>
        ) : null}
        {onRefs ? null : paragraphs(req.note).map((p, k) => <Text key={`note-${k}`} color={c.problem}>{p}</Text>)}
        {onRefs || !req.prior ? null : (
          <Box key="b-prior" flexDirection="column">
            <Text color={c.id} bold>앞선 지시</Text>
            {paragraphs(req.prior).map((p, k) => <Text key={`prior-${k}`} color={c.label}>{p}</Text>)}
          </Box>
        )}
        {onRefs ? null : <Text> </Text>}
        {onRefs ? (
          <Box key="b-refs" flexDirection="column">
            {refs.map((r, k) => (
              <Box key={`b-ref-${k}`} flexDirection="column">
                {k > 0 ? <Text> </Text> : null}
                <Text color={c.title} bold>{`• ${r.path}`}</Text>
                <Box key={`b-ref-${k}-sub`} flexDirection="column" paddingLeft={4}>
                  {([['what', '무엇을'], ['how', '어떻게'], ['why', '왜']] as const).map(([w, name]) => (
                    <Text key={w} color={c.label}>{`◦ ${name}: ${r[w]}`}</Text>
                  ))}
                </Box>
              </Box>
            ))}
            <Text> </Text>
          </Box>
        ) : req.fields.filter(f => formVisible(req, vals, f)).map(f => (
          <Box key={`b-field-${f.id}`} flexDirection="column">
            <Text color={c.title} bold>{f.type === 'multi' ? `${f.label} (여러 개 선택)` : f.label}</Text>
            {body(f)}
            <Text> </Text>
          </Box>
        ))}
        <Box key="b-actions" flexDirection="row" columnGap={3}>
          {req.buttons.map((b, i) => (req.plan && i === 0 && !planPicked(req, vals) ? (
            <Text key={`act-${i}`} color={c.missing}>계획을 하나 이상 고르면 확정할 수 있습니다</Text>
          ) : (
            <Button key={`act-${i}`} plain onPress={async () => {
              const now = await read($, formRequest)
              if (!now) return
              const nowVals = await read($, formValues)
              if (now.plan && i === 0 && !planPicked(now, nowVals)) return
              const text = formAnswerText(now, nowVals, now.buttons[i] ?? b)
              await update($, formRequest, () => null)
              await $.prompt.submit({ text })
              // WHY: 결정 팝업 확정과 같은 2026-11-11 실사고 대비: 전송을 기다리는 사이 새 양식이 열렸으면 창을 닫지 않고 새 양식으로 다시 맞춘다
              const after = await read($, formRequest)
              if (!after) await $.ui.close({ id: FORM_PANE })
              else await $.ui.open({ id: FORM_PANE, title: `양식: ${after.title}`, focus: true, closeOnEscape: true, holdToasts: true, rows: wantedFormRows(after) })
            }}>
              <Text color={c.nav} bold>{b}</Text>
            </Button>
          )))}
        </Box>
        <Text color={c.detail}>버튼을 누르면 한 번에 보냅니다 · Esc 닫기</Text>
      </Box>
    )
  })

  // REF: 월간 피드백 검토 물음 창의 차례와 스크립트 명령은 위 «월간 피드백 검토 물음 창» 머리 주석.
  on('ui.render', { component: 'Pane', requestId: REVIEW_PANE }, async ($, e) => {
    const el = $.ui.resolve(e)
    const { Box, Text, Button } = el
    const Input = 'Input' in el ? el.Input : undefined
    const v = await read($, reviewView)
    if (!v) return <Text dimColor>열려 있는 피드백 검토 물음이 없습니다.</Text>
    let c = PALETTES.dark
    try {
      const row = (await $.config.list()).find(r => r.key === 'theme')
      if (row && typeof row.value === 'string' && row.value.startsWith('light')) c = PALETTES.light
    } catch {
      c = PALETTES.dark
    }
    const sid = String(await $.session.id())
    const toast = (t: string) => {
      try {
        $.ui.toast(t)
      } catch {
        // WHY: 알림을 못 띄워도 고른 결과(상태 파일)는 이미 바뀌었다. 창 닫기를 막지 않는다
      }
    }
    const finish = async (msg: string) => {
      await update($, reviewView, () => null)
      await $.ui.close({ id: REVIEW_PANE })
      toast(msg)
    }
    const set = (put: (x: ReviewView) => ReviewView) => update($, reviewView, x => (x ? put(x) : x))
    const btn = (key: string, label: string, onPress: () => Promise<unknown>) => (
      <Button key={key} plain onPress={onPress}><Text color={c.nav} bold>{label}</Text></Button>
    )
    const unit = REVIEW_UNITS.find(u => u[0] === v.unit) ?? REVIEW_UNITS[2]
    const clampAmount = (n: number) => Math.min(unit[2], Math.max(1, Math.round(n)))
    let body
    if (v.mode === 'other') {
      const others = v.sessions.filter(s => s.sid !== sid).slice(0, REVIEW_LIST_MAX)
      body = (
        <Box key="rv-other-box" flexDirection="column">
          <Text color={c.title} bold>넘길 세션</Text>
          {others.length ? others.map((s, i) => btn(`rv-to-${i}`, `${s.name || '(이름 없음)'} · ${s.sid.slice(0, 8)} · ${s.status || '?'}`, async () => {
            const r = await reviewRun($, ['assign', sid, s.sid])
            if (r.code === 0) await finish(`«${s.name || s.sid.slice(0, 8)}» 세션에 넘겼습니다. 그 세션이 쉴 때 창이 뜹니다.`)
            else if (r.code === 3) await finish(REVIEW_LOST)
            else toast('넘기지 못했습니다(이 세션이 물음을 맡고 있지 않습니다).')
          })) : <Text color={c.detail}>넘길 수 있는 다른 세션이 없습니다(세션 목록을 읽지 못했거나 이 세션뿐입니다).</Text>}
          {btn('rv-back', '뒤로', () => set(x => ({ ...x, mode: 'main' })))}
        </Box>
      )
    } else if (v.mode === 'defer') {
      body = (
        <Box key="rv-defer-box" flexDirection="column">
          <Text color={c.title} bold>얼마나 미룰까요</Text>
          <Box key="rv-amount" flexDirection="row" columnGap={1}>
            {btn('rv-minus', '−', () => set(x => ({ ...x, amount: clampAmount(x.amount - 1) })))}
            {Input ? (
              <Input key="rv-amount-in" value={String(v.amount)} submitLabel="적용"
                onInput={async (t: string) => {
                  const n = Number(t.trim())
                  if (Number.isInteger(n) && n >= 1 && n <= unit[2]) await set(x => ({ ...x, amount: n }))
                }}
                onSubmit={async (t: string) => {
                  const n = Number(t.trim())
                  if (Number.isFinite(n)) await set(x => ({ ...x, amount: clampAmount(n) }))
                }} />
            ) : <Text color={c.label}>{String(v.amount)}</Text>}
            {btn('rv-plus', '+', () => set(x => ({ ...x, amount: clampAmount(x.amount + 1) })))}
            <Text color={c.detail}>{`(1 ~ ${unit[2]})`}</Text>
          </Box>
          <Box key="rv-units" flexDirection="row" columnGap={2}>
            {REVIEW_UNITS.map(([u, label, max]) => (
              <Button key={`rv-unit-${u}`} plain onPress={() => set(x => ({ ...x, unit: u, amount: Math.min(max, x.amount) }))}>
                <Text color={v.unit === u ? c.picked : c.unpicked} bold>{v.unit === u ? '● ' : '○ '}</Text>
                <Text color={v.unit === u ? c.picked : c.label} bold={v.unit === u}>{label}</Text>
              </Button>
            ))}
          </Box>
          <Box key="rv-defer-acts" flexDirection="row" columnGap={3}>
            {btn('rv-defer-ok', `${v.amount}${unit[1]} 미루기`, async () => {
              const now = await read($, reviewView)
              if (!now) return
              const r = await reviewRun($, ['defer', String(now.amount), now.unit, '--sid', sid])
              const label = REVIEW_UNITS.find(u => u[0] === now.unit)?.[1] ?? ''
              if (r.code === 0) await finish(`피드백 검토를 ${now.amount}${label} 미뤘습니다${r.status ? `(다음 물음 ${r.status.dueLocal})` : ''}.`)
              else if (r.code === 3) await finish(REVIEW_LOST)
              else toast('미루지 못했습니다(수량을 확인하십시오).')
            })}
            {btn('rv-back', '뒤로', () => set(x => ({ ...x, mode: 'main' })))}
          </Box>
        </Box>
      )
    } else {
      body = (
        <Box key="rv-acts" flexDirection="row" flexWrap="wrap" columnGap={3}>
          {btn('rv-now', '지금 이 세션에서 진행', async () => {
            const r = await reviewRun($, ['start', sid])
            if (r.code !== 0) {
              await finish(r.code === 3 ? REVIEW_LOST : '이 세션이 물음을 맡고 있지 않아 시작하지 않았습니다.')

              return
            }
            await update($, reviewView, () => null)
            await $.ui.close({ id: REVIEW_PANE })
            await $.prompt.submit({ text: REVIEW_NOW_TEXT })
          })}
          {btn('rv-other', '다른 세션에서 진행', async () => {
            const sessions = (await reviewSessions($)) ?? []
            await set(x => ({ ...x, mode: 'other', sessions }))
          })}
          {btn('rv-defer', '미룸', () => set(x => ({ ...x, mode: 'defer' })))}
        </Box>
      )
    }

    return (
      <Box flexDirection="column">
        <Box flexDirection="row">
          <Text color={c.id} bold>피드백 검토  </Text>
          <Text color={c.title} bold>월간 피드백 검토 시점입니다</Text>
        </Box>
        <Text color={c.problem}>{`예정 시각 ${v.status.dueLocal}${v.status.timezone ? ` (${v.status.timezone})` : ''} · 마지막 검토 ${v.status.lastLocal}`}</Text>
        <Text> </Text>
        <Text color={c.title} bold>쌓인 대기 후보</Text>
        {reviewCountLines(v.status.pending, v.status.families).map((l, k) => <Text key={`rv-count-${k}`} color={c.label}>{`  ${l}`}</Text>)}
        <Text> </Text>
        {body}
        <Text color={c.detail}>{`Esc 로 닫으면 맡김을 풀고 ${reviewWait(v.status.retrySeconds)} 뒤에 다시 묻습니다`}</Text>
      </Box>
    )
  })
}
