// 월간 피드백 검토 칸과 물음 차례(intent/2026-12-08-monthly-feedback-review.md). 순수 함수만 둔다(시험: tests/review.test.ts).
// 입력은 scripts/feedback_review.py status 의 JSON 한 줄뿐이다(상태 파일을 직접 읽지 않는다). 칸 글자는 due_at(띠 칸이 보이는 시각),
// 물음 차례는 ask_at(닫은 뒤 잠깐 쉬는 시각까지 더한, 물음이 허용되는 시각)과 지금의 차로 정한다.
// 시간 상한(맡김 만료)의 수는 스크립트에만 있고, 여기서는 status 가 준 owner_expires_at 과 지금을 견준다.
// 물음 차례: 만료 전의 맡은 세션이 살아 있으면 그 세션만(받은 뒤 아직 창을 안 띄웠을 때), 없으면 이름이 정확히 MANAGER 인 세션만(작업 중이면 쉴 때까지 기다림),
// 그것도 없으면 쉬는 세션 아무나. 여럿이 동시에 나서도 상태 스크립트의 claim 이 잠금 안에서 하나만 맡긴다.
// 띠가 없는 세션(spare · 백그라운드)은 세션 목록에 자기가 없거나 이 코드가 돌지 않아 나서지 않는다.
// 알려진 한계: 매니저 이름의 세션이 띠 없이 떠 있으면 다른 세션도 묻지 않는다. 그때도 모든 세션의 띠에 «피드백 검토 시점» 이 보이고, 사용자가 아무 세션에서 /feedback-review 를 직접 부르면 그 세션이 맡는다.
const SID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
export const MANAGER = '[Harness] Manager'
// NEVER: 아래 세 문구를 한쪽만 바꾸지 않는다. 결정 팝업 mod(mods/decision-popup/hooks/register.tsx 의 같은 이름 상수)가 /feedback-review 출력 첫머리 · 생존 표시 인자로 쓰고 띠가 그대로 읽는다.
// 어긋나면 창이 1분마다 다시 열리거나 생존 표시가 가지 않는다(시험: scripts/tests/test_feedback_review.py 의 test_mod_contract_strings_match 가 두 소스를 대조).
export const REVIEW_OPENED = '피드백 검토 창을 띄웠습니다'
export const REVIEW_ASK_HEAD = '[피드백 검토 물음]'
export const REVIEW_BEAT_ARG = 'beat'
const DAY = 86400
const HOUR = 3600
const isTs = v => Number.isInteger(v) && v > 0 && v < 1e11

export function parseReview(text) {
  let o
  try { o = JSON.parse(String(text)) } catch { return null }
  if (!o || typeof o !== 'object' || o.state !== 'ok' || !isTs(o.due_at) || !isTs(o.ask_at) || (o.source !== 'file' && o.source !== 'marker')) return null
  const owner = o.owner === null ? null : typeof o.owner === 'string' && SID.test(o.owner) ? o.owner : undefined
  const ownerAt = o.owner_at === null ? null : isTs(o.owner_at) ? o.owner_at : undefined
  const expiresAt = o.owner_expires_at === null ? null : isTs(o.owner_expires_at) ? o.owner_expires_at : undefined
  const phase = o.phase === null || o.phase === 'asking' || o.phase === 'running' ? o.phase : undefined
  if ([owner, ownerAt, expiresAt, phase].includes(undefined) || (owner === null) !== (ownerAt === null) || (owner === null) !== (expiresAt === null)) return null
  return { dueAt: o.due_at, askAt: o.ask_at, owner, ownerAt, expiresAt, phase, source: o.source }
}

export function isNoState(text) {
  try { const o = JSON.parse(String(text)); return !!o && typeof o === 'object' && o.state === null } catch { return false }
}

export function reviewLabel(review, nowMs) {
  if (!review || typeof nowMs !== 'number') return null
  const left = Math.floor((review.dueAt * 1000 - nowMs) / 1000)
  if (left <= 0) return { text: '피드백 검토 시점', tone: 'warn' }
  const d = Math.floor(left / DAY), h = Math.floor((left % DAY) / HOUR), m = Math.floor((left % HOUR) / 60)
  const text = d >= 1 ? `피드백 검토 ${d}일 ${h}시간 후` : h >= 1 ? `피드백 검토 ${h}시간 후` : `피드백 검토 ${Math.max(1, m)}분 후`
  return { text, tone: 'dim' }
}

export function holds(review, sid, nowMs) {
  return !!review && review.owner === sid && nowMs < review.expiresAt * 1000
}

export function shouldAsk({ review, sessions, selfSid, selfIdle, shownAt, nowMs }) {
  if (!review || selfIdle !== true || !SID.test(String(selfSid)) || !Array.isArray(sessions)) return false
  const live = new Set(sessions.map(s => s && s.sid))
  if (!live.has(selfSid)) return false
  if (review.owner && live.has(review.owner) && holds(review, review.owner, nowMs)) return review.owner === selfSid && review.phase === 'asking' && shownAt !== review.ownerAt
  if (nowMs < review.askAt * 1000) return false
  const managers = sessions.filter(s => s && s.name === MANAGER && SID.test(String(s.sid))).map(s => s.sid).sort()
  return managers.length ? managers[0] === selfSid : true
}
