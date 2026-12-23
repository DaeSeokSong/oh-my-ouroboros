// 세션별 논문 목록(정독 · 참고)의 읽기와 묶기. 순수 함수만 둔다(시험: tests/papers.test.ts).
// 입력은 scripts/band_papers.py status 의 JSON 한 줄뿐이다(목록 파일을 직접 읽지 않는다). 꼴은 그 파일 머리의 «status» 에 있다.
// 설계: docs/superpowers/specs/2026-12-23-band-paper-list.md. 그리기는 band/model.js 의 paperRows · paperTotal, 링크 주소는 band/view.js 의 linkHref 가 한다.
export const PAPER_ID = /^[0-9a-f]{8}$/
const SID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/
const STATES = new Set(['ready', 'pending', 'blocked', 'none'])
// WHY: scripts/band_papers.py 의 상한(TOTAL_MAX 200건 · TITLE_MAX 200자)과 같다. 넘는 값은 그 스크립트가 낸 것이 아니다.
const TOTAL_MAX = 200
const TITLE_MAX = 200

function cleanItem(x) {
  if (!x || typeof x !== 'object' || typeof x.id !== 'string' || !PAPER_ID.test(x.id) || typeof x.sid !== 'string' || !SID.test(x.sid)) return null
  if ((x.kind !== 'read' && x.kind !== 'ref') || !STATES.has(x.state) || typeof x.title !== 'string' || !x.title.trim() || [...x.title].length > TITLE_MAX) return null
  if (x.doc !== null && typeof x.doc !== 'string') return null
  return { id: x.id, sid: x.sid, kind: x.kind, title: x.title, state: x.state, doc: x.state === 'ready' ? x.doc : null }
}

export function parsePapers(text) {
  let o
  try { o = JSON.parse(String(text)) } catch { return null }
  if (!o || typeof o !== 'object' || o.ok !== true || !Array.isArray(o.items)) return null
  const seen = new Set()
  // WHY: 버튼 key 가 항목 id 라 같은 id 가 둘이면 같은 key 의 버튼이 둘 생긴다. 뒤의 것은 버린다(시험: papers.test.ts «parsePapers»).
  return o.items.slice(0, TOTAL_MAX).map(cleanItem).filter(x => x && !seen.has(x.id) && seen.add(x.id))
}

export function isListProblem(text) {
  try { const o = JSON.parse(String(text)); return !!o && typeof o === 'object' && o.ok === false } catch { return false }
}

// REF: 종료 코드의 뜻은 scripts/band_papers.py 머리 «종료 코드», 124 는 timeout 명령이 시간 초과로 끊은 것이다.
const REMOVE_FAIL = {
  2: '목록 파일을 읽을 수 없어 빼지 못했습니다', 3: '이미 목록에 없는 논문입니다. 다른 논문은 빼지 않았습니다', 4: '목록의 잠금을 얻지 못해 빼지 못했습니다. 다시 누르십시오',
  5: '목록을 저장하지 못해 빼지 못했습니다', 124: '4초 안에 끝나지 않아 빠졌는지 알 수 없습니다. 목록을 다시 읽습니다',
}
export const removeNotice = code => (code === 0 ? '목록에서 뺐습니다(정리 문서는 남아 있습니다)'
  : Object.prototype.hasOwnProperty.call(REMOVE_FAIL, String(code)) ? REMOVE_FAIL[code] : `논문을 목록에서 빼지 못했습니다(${code == null ? '실행 실패' : `종료 코드 ${code}`})`)

export const cleanOpen = v => (Array.isArray(v) ? [...new Set(v.filter(x => typeof x === 'string' && SID.test(x)))].slice(-TOTAL_MAX) : [])

// WHY: 접힌 띠의 합계와 펼친 띠의 묶음이 같은 이 함수를 쓴다. 따로 세면 숨긴 세션 · 끝난 세션이 한쪽에만 들어간다(설계서 FR-1 «더하는 세션은 펼친 띠에 나오는 세션과 같다»).
//   차례는 이 세션 다음 이름 순이다. 세션 표의 상태 순은 세션이 일을 시작할 때마다 바뀌어 누르려던 줄이 움직인다.
export function paperGroups(papers, sessions, selfSid, hidden = new Set()) {
  if (!Array.isArray(papers) || !papers.length || !Array.isArray(sessions)) return []
  const groups = new Map()
  for (const s of sessions) {
    if (s && typeof s === 'object' && typeof s.sid === 'string' && (s.sid === selfSid || !hidden.has(s.sid))) groups.set(s.sid, { sid: s.sid, name: typeof s.name === 'string' ? s.name : '', read: [], ref: [] })
  }
  for (const p of papers) if (groups.has(p.sid)) groups.get(p.sid)[p.kind].push(p)
  const rank = g => (g.sid === selfSid ? 0 : 1)
  return [...groups.values()].filter(g => g.read.length + g.ref.length)
    .sort((a, b) => rank(a) - rank(b) || (a.name < b.name ? -1 : a.name > b.name ? 1 : a.sid < b.sid ? -1 : 1))
}
