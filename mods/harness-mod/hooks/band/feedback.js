// 피드백 계열 보기와 3의 배수 물음 차례(intent/2026-12-08-monthly-feedback-review.md 개정 1 개-3 · 개-5). 순수 함수만 둔다(시험: tests/feedback.test.ts).
// 입력은 scripts/feedback_family.py status 의 JSON 한 줄뿐이다(등록부를 직접 읽지 않는다). 띠는 읽기만 하고, 물음을 맡는 쓰기는 게이트에 막히는 scripts/feedback_review.py family-claim 하나다.
// 물음 차례는 월간 검토 물음(band/review.js shouldAsk)과 같은 규칙이다: 이름이 정확히 MANAGER 인 세션이 떠 있으면 그 세션만(작업 중이면 쉴 때까지 기다림),
// 없으면 쉬는 세션 아무나. 여럿이 나서도 family-claim 이 잠금 안에서 배수 하나를 한 세션에만 맡긴다.
// 물음 글에는 계열 id · 배수 · 제재 단계 · 스킬 절 이름만 싣는다. 세션이 쓴 제목 · 요약 · 예시는 싣지 않는다(세션이 show 로 읽는다).
import { MANAGER } from './review.js'

const SID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
// NEVER: 이 꼴을 scripts/feedback_family.py 의 FAM_ID 와 따로 바꾸지 않는다. 물음 글에 들어가는 유일한 자유 값이라 좁은 꼴만 받는다.
export const FAM_ID = /^fam-[1-9][0-9]{0,5}$/
// NEVER: 머리 글에 «바로» · «즉시» · «확정:» · «중단» 같은 낱말을 넣지 않는다. 계획 확정 게이트(config/plan-confirm-gate.json)가 확정 · 소멸로 읽는다(시험: scripts/tests/test_plan_confirm_gate.py).
export const FAMILY_ASK_HEAD = '[피드백 계열 물음]'
export const FAMILY_SECTION = 'skills/learn-from-feedback/SKILL.md § 계열 물음'
// NEVER: scripts/feedback_family.py 의 ASK_STEP(묻는 간격 3회)과 따로 바꾸지 않는다.
export const ASK_STEP = 3
// WHY: 물음 글의 숫자는 배수 · 횟수 둘 다 1~999999 정수만 받는다(scripts/feedback_family.py 의 MULT 꼴 6자리와 같다).
const MAX_NUM = 999999
const isNat = v => Number.isInteger(v) && v >= 0 && v <= 1e9
const textOrNull = v => (typeof v === 'string' ? v : null)

export function stageOf(mult) {
  return Math.min(3, Math.floor(mult / ASK_STEP))
}

// WHY: 한 번에 여러 배수를 넘으면 가장 높은 배수 하나만 묻고(2026-12-08 main 설계 보정 1) 실제 횟수를 함께 싣는다: «7회(6회 물음)».
export function askLine(claim) {
  if (!claim || typeof claim !== 'object' || typeof claim.family !== 'string' || !FAM_ID.test(claim.family)) return null
  const m = claim.mult, c = claim.count
  if (!Number.isInteger(m) || m < ASK_STEP || m > MAX_NUM || m % ASK_STEP) return null
  if (!Number.isInteger(c) || c < m || c > MAX_NUM || c - m >= ASK_STEP) return null
  const block = m >= 4 * ASK_STEP ? ' · 경고를 차단으로 올리는 안 포함' : ''
  return `${FAMILY_ASK_HEAD} ${claim.family} · ${c}회(${m}회 물음) · 제재 ${stageOf(m)}단계${block} · ${FAMILY_SECTION} 절차대로 feedback_family.py show ${claim.family} 를 읽고 채택 · 기각 · 보류를 묻습니다.`
}

export function parseClaim(text) {
  let o
  try { o = JSON.parse(String(text)) } catch { return null }
  return o && typeof o === 'object' && typeof o.family === 'string' && FAM_ID.test(o.family) && Number.isInteger(o.mult) && Number.isInteger(o.count)
    ? { family: o.family, mult: o.mult, count: o.count } : null
}

// WHY: status 의 종료 2 출력만 «없음»(no-registry) · «깨짐»(broken · unreadable)으로 가른다(2026-12-08 1차 검수 차단 B-3). python 실행 실패 · 시간 초과는 null 이라 호출부가 실패로 보고 다시 읽는다.
export const FAMILY_BROKEN = Object.freeze({ broken: true })
export function familyState(text) {
  let o
  try { o = JSON.parse(String(text)) } catch { return null }
  if (!o || typeof o !== 'object' || o.state !== null) return null
  return o.reason === 'no-registry' ? 'none' : o.reason === 'broken' || o.reason === 'unreadable' ? 'broken' : null
}

export function parseFamilies(text) {
  let o
  try { o = JSON.parse(String(text)) } catch { return null }
  if (!o || typeof o !== 'object' || o.state !== 'ok' || !Array.isArray(o.families) || !isNat(o.unassigned) || !isNat(o.ask_due)) return null
  const families = []
  for (const f of o.families.slice(0, 100)) {
    if (!f || typeof f !== 'object' || !isNat(f.count) || !isNat(f.asked)) return null
    if (f.id !== null && !(typeof f.id === 'string' && FAM_ID.test(f.id))) return null
    families.push({ id: f.id, title: textOrNull(f.title), summary: textOrNull(f.summary), example: textOrNull(f.example), count: f.count, asked: f.asked,
      text: typeof f.text === 'string' ? f.text : '' })
  }
  const total = isNat(o.family_total) && o.family_total >= families.length ? o.family_total : families.length
  return { families, total, unassigned: o.unassigned, askDue: o.ask_due }
}

export function shouldAskFamily({ feedback, sessions, selfSid, selfIdle }) {
  if (!feedback || !(feedback.askDue > 0) || selfIdle !== true || !SID.test(String(selfSid)) || !Array.isArray(sessions)) return false
  if (!sessions.some(s => s && s.sid === selfSid)) return false
  const managers = sessions.filter(s => s && s.name === MANAGER && SID.test(String(s.sid))).map(s => s.sid).sort()
  return managers.length ? managers[0] === selfSid : true
}
