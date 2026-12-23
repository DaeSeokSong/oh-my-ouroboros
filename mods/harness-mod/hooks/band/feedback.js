// 피드백 계열 보기와 3의 배수 물음 차례(intent/2026-12-08-monthly-feedback-review.md 개정 1 개-3 · 개-5), 원인 표 읽기(intent/2026-12-23-band-cause-view.md). 순수 함수만 둔다(시험: tests/feedback.test.ts).
// 입력은 둘이다: scripts/feedback_family.py status 의 JSON 한 줄(등록부를 직접 읽지 않는다)과 원인 표 knowledge/harness/feedback-causes.md 의 글. 물음 차례는 앞의 것만 본다. 띠는 읽기만 하고, 물음을 맡는 쓰기는 게이트에 막히는 scripts/feedback_review.py family-claim 하나다.
// 물음 차례는 월간 검토 물음(band/review.js managerTurn)과 같은 규칙이다: 지정된 매니저 세션이 있으면 그 id 의 세션만(목록에 없으면 아무도),
// 지정이 없으면 이름이 정확히 MANAGER 인 세션이 떠 있을 때 그 세션만(작업 중이면 쉴 때까지 기다림), 없으면 쉬는 세션 아무나. 여럿이 나서도 family-claim 이 잠금 안에서 배수 하나를 한 세션에만 맡긴다.
// 물음 글에는 계열 id · 배수 · 제재 단계 · 스킬 절 이름만 싣는다. 세션이 쓴 제목 · 요약 · 예시는 싣지 않는다(세션이 show 로 읽는다).
import { managerTurn } from './review.js'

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

// WHY: 볼 차례가 아닌 계열마다 max(횟수, asked) 보다 큰 가장 작은 3의 배수까지 남은 건수다. 후보를 옮겨 횟수가 asked 보다 작아진 계열(4회 · 6까지 물음)은 다음 물음이 6 이 아니라 9 다(scripts/feedback_family.py build_status 의 due 와 같은 셈).
export function nextChecks(families) {
  const top = n => Math.floor(n / ASK_STEP) * ASK_STEP
  return families.filter(f => top(f.count) <= f.asked)
    .map(f => ({ f, left: top(Math.max(f.count, f.asked)) + ASK_STEP - f.count }))
    .sort((a, b) => a.left - b.left || b.f.count - a.f.count).slice(0, 3)
}

// REF: 원인 표의 칸 차례와 상태 첫머리는 skills/learn-from-feedback/SKILL.md § 계열 물음의 «고치는 기준» 1번이 정한다.
export const CAUSES_MAX = 2 ** 20 // WHY: stat 의 바이트로 잰다. 2026-12-23 의 표는 27 KB 다
export const CAUSES_BROKEN = Object.freeze({ broken: true })
export const CAUSE_AGAIN = '되풀이됨'
const CAUSE_STATES = [['되풀이됨', CAUSE_AGAIN], ['모여서 고침', '고치고 재는 중'], ['아직 모이지 않음', '아직 안 모임']]
const CAUSE_ID = /^C\d{1,6}$/
const CAUSE_NUM = /^[1-9]\d{0,5}$/

// WHY: «모인 원인» 은 상태 글이 아니라 건수(3 이상)와 일 수(2 이상)로 정한다. 상태는 사람이 손으로 적어 수와 어긋날 수 있다(docs/superpowers/plans/2026-12-23-band-cause-view.md 3절 3).
// NEVER: 문장을 여기서 자르지 않는다. 자른 뒤 가리면 경계에 걸친 토큰의 앞부분이 보인다(band/model.js feedText 가 가린 뒤 자른다).
// WHY: 번호 줄(첫 칸이 C + 숫자)은 어디에 있든 원인으로 읽거나 bad 로 센다. 소제목 뒤 · 앞 세로줄이 빠진 줄 · 두 절 밖의 줄을 건너뛰던 판은 그 줄을 말없이 버렸다(2026-12-23 검수 차단, docs/superpowers/plans/2026-12-23-band-cause-view.md 3절 2).
//   번호 줄이 아닌 표 줄은 두 절의 첫 소제목 앞에서만 bad 로 센다. 소제목 뒤에는 «고쳐서 멈춘 원인» 같은 다른 표가 온다. 1절 · 2절 제목 가운데 하나라도 없으면 CAUSES_BROKEN 이다.
// 알려진 한계: 같은 번호가 두 절에 있으면 양쪽에서 센다.
export function parseCauses(text) {
  const causes = [], seen = new Set()
  let once = 0, bad = 0, section = 0, sub = false
  for (const raw of text.split('\n')) {
    const line = raw.trim()
    const h = /^(#{1,6})\s+(?:([12])\.(?!\d))?/.exec(line)
    if (h) {
      sub = h[1].length > 2
      if (!sub) section = h[1].length === 2 ? Number(h[2] || 0) : 0
      seen.add(section)
      continue
    }
    const isRow = line.startsWith('|'), numbered = /^\|?\s*C\d+\s*\|/i.test(line.replace(/[*`]/g, ''))
    if (!numbered && (!section || sub || !isRow || (/^[-:|\s]+$/.test(line) && line.includes('-')))) continue
    const cells = line.split(/(?<!\\)\|/).slice(1).map(c => c.trim().replaceAll('\\|', '|'))
    if (cells[cells.length - 1] === '') cells.pop()
    if (!numbered && cells[0] === '번호') continue
    if (!section || !isRow || !CAUSE_ID.test(cells[0]) || cells.length !== (section === 1 ? 7 : 4)) { bad++; continue }
    if (section === 2) { once++; continue }
    const [, sentence, count, days, , , state] = cells
    if (!sentence || !CAUSE_NUM.test(count) || !CAUSE_NUM.test(days) || Number(count) < 2 || Number(days) > Number(count)) { bad++; continue }
    causes.push({ sentence, count: Number(count), days: Number(days), state: (CAUSE_STATES.find(([k]) => state.startsWith(k)) || [])[1] || '상태 모름' })
  }
  if (!seen.has(1) || !seen.has(2)) return CAUSES_BROKEN
  const isGathered = c => c.count >= 3 && c.days >= 2
  return { gathered: causes.filter(isGathered).sort((a, b) => (b.state === CAUSE_AGAIN) - (a.state === CAUSE_AGAIN) || b.count - a.count),
    twice: causes.filter(c => !isGathered(c)).sort((a, b) => b.count - a.count), once, bad }
}

export function shouldAskFamily({ feedback, sessions, selfSid, selfIdle, manager }) {
  if (!feedback || !(feedback.askDue > 0) || selfIdle !== true || !SID.test(String(selfSid)) || !Array.isArray(sessions)) return false
  if (!sessions.some(s => s && s.sid === selfSid)) return false
  return managerTurn(sessions, selfSid, manager)
}
