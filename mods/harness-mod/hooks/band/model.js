// 띠 데이터 → 줄(세그먼트 배열). 순수 함수만 둔다(시험: tests/band.test.ts).
// 세그먼트 = { text, tone }. tone: label base run runBold ok ask warn hot no noBadge workBadge srvBadge sep dim self btn (view.js 가 팔레트 색으로 바꾼다).
// 규칙의 정본: intent/2026-10-15-harness-mods.md 개정 5·6-3·7, 시안 .scratch/0a1b2c3d/band_design/design.md 최종본.
// REF: knowledge/harness/code-history/mods__harness-mod__hooks__band__model.js.md
import { ASK_STEP, CAUSE_AGAIN, nextChecks } from './feedback.js'
import { maskText } from './mask.js'
import { paperGroups } from './papers.js'
import { cellWidth, clip, lineWidth, splitAt } from './width.js'

const GB = 2 ** 30
// WHY: 켬/끔 버튼은 글자가 바뀌어도 폭이 같도록 «on» 은 뒤 여백 2, «off» 는 1을 둔다.
// 폭은 칩 여백을 포함한다: 📰 칩 7/8 · 📱 칩 14/15 · 🔒 칩 14/15 · «상세 ▸» 칩 8 (이모지 2칸, 한글 2칸).
export const NEWS_RESERVE = 9      // WHY: «📰 on»(칩 7)+2 / «📰 off»(칩 8)+1
export const MOBILE_RESERVE = 16   // WHY: «📱 모바일 on»(칩 14)+2 / «📱 모바일 off»(칩 15)+1
export const MASK_RESERVE = 16     // WHY: «🔒 마스킹 on»(칩 14)+2 / «🔒 마스킹 off»(칩 15)+1
export const TOGGLE_RESERVE = 9    // WHY: «상세 ▸»(칩 8) + 앞 간격 1. 가장 좁은 폭에서도 남는 최소 예약
export const BTN_RESERVE = NEWS_RESERVE + MOBILE_RESERVE + MASK_RESERVE + TOGGLE_RESERVE
export const DETAIL_BTN_RESERVE = MOBILE_RESERVE + MASK_RESERVE + 9 + TOGGLE_RESERVE // WHY: 펼친 보기 첫 줄 오른쪽 전체(뉴스 제외): 모바일 · 마스킹 · «크게 ⇱»(칩 8)+1 · «접기 ▾»(8) + 앞 간격 1. 오른쪽 반이 모자라면 detailButtons 가 줄인다
export const MIN_RESERVE = TOGGLE_RESERVE
export const CAUSE_ROWS = 12       // WHY: 펼친 피드백 보기의 원인은 모인 것과 두 번 난 것을 합쳐 12개까지, 나머지는 «외 N개» 한 줄이다(2026-12-23 계획 확인, intent/2026-12-23-band-cause-view.md 6절). 문장을 가리고 자르는 일도 이 12개에만 한다
export const FEED_MAX = 10         // WHY: 원인 표가 없거나 못 읽었을 때의 펼친 피드백 보기는 계열 10개까지 보이고(작게는 계열당 요약 · 예시 두 줄이라 줄 20, «크게» 는 긴 글을 펴서 그보다 많을 수 있다) 나머지는 «외 N계열» 한 줄로 줄인다. 더 많은 줄은 띠의 높이 · 스크롤 규칙(windowBand)이 맡는다
const FEED_TEXT = 160              // WHY: 피드백 보기의 글 칸 하나는 한 줄이다(2026-12-08 개정 1 개-5). 넓은 터미널(약 160열)에서도 한 칸 글이 한 줄을 넘지 않을 만큼만 남기고, 줄 폭 맞춤은 clip 이 다시 한다(«상세 + 크게» 는 spreadRow 가 같은 160자를 여러 줄로 편다)
const MIN_WORK = 14
const COLLAPSED_TIERS = [[true, true, true], [true, true, false], [true, false, false], [false, false, false]]
const tierReserve = ([n, m, k]) => TOGGLE_RESERVE + (n ? NEWS_RESERVE : 0) + (m ? MOBILE_RESERVE : 0) + (k ? MASK_RESERVE : 0)
const MAX_CELLS = 40
const MAX_DETAIL = 120

// WHY: 캐시·수집기 값은 신뢰하지 않는다(검수 security 1). 이 아래의 계산은 정화된 값만 받는다.
// NEVER: 지울 글자를 소스에 직접 넣지 않는다(코드 값으로 판정한다).
// NEVER: 수집기 band_work_collect.py 의 _STRIP_RANGES 와 따로 바꾸지 않는다(같은 집합이다, STRIP_RANGES 를 내보내 시험이 대조한다).
export const STRIP_RANGES = [[0x00, 0x1f], [0x7f, 0x9f], [0x2028, 0x202e], [0x2066, 0x2069], [0x200b, 0x200f], [0x2060, 0x2064], [0xfeff, 0xfeff], [0x061c, 0x061c],
  [0x00ad, 0x00ad], [0x206a, 0x206f], [0xfe00, 0xfe0f], [0xe0000, 0xe007f], [0x3164, 0x3164]]
const isStripped = c => STRIP_RANGES.some(([a, b]) => c >= a && c <= b)
const num = v => typeof v === 'number' && Number.isFinite(v)
const isObj = v => v !== null && typeof v === 'object'

function cut(s, max = MAX_CELLS) {
  let out = '', w = 0
  for (const ch of s) {
    if (isStripped(ch.codePointAt(0))) continue
    const cw = cellWidth(ch)
    if (w + cw > max) break
    out += ch
    w += cw
  }
  return out
}
const str = v => (typeof v === 'string' ? cut(v) : '')
const strOrNull = v => (typeof v === 'string' ? cut(v) : null)

function cleanGpus(list) {
  if (!Array.isArray(list)) return null
  const out = []
  for (const g of list) {
    if (!isObj(g) || ![g.i, g.util, g.used, g.total].every(num) || g.total <= 0) return null
    out.push({ i: g.i, util: g.util, used: g.used, total: g.total })
  }
  return out.length ? out : null
}

const cleanFree = f => (isObj(f) && num(f.total) && f.total > 0 && num(f.avail) ? { total: f.total, avail: f.avail } : null)

const DISK_KINDS = new Set(['SSD', 'HDD', '?'])
function cleanDisks(list) {
  if (!Array.isArray(list)) return null
  const out = []
  for (const d of list.slice(0, 8)) {
    if (!isObj(d) || !num(d.total) || d.total <= 0 || !num(d.avail) || d.avail < 0) continue
    const dev = str(d.dev)
    if (!dev) continue
    out.push({ dev, kind: DISK_KINDS.has(d.kind) ? d.kind : '?', mount: str(d.mount), total: d.total, avail: d.avail })
  }
  return out.length ? out : null
}

const JOB_STATE_OK = /^[a-z_]{1,20}$/
const JOB_OK = /^[0-9a-f]{8}$/   // WHY: «제거» 버튼이 `claude rm <잡 id>` 에 넘기는 값이라 8자리 16진만(개정 20)
const cleanSessions = list => (Array.isArray(list)
  ? list.filter(isObj).map(s => ({ sid: str(s.sid), name: str(s.name), status: str(s.status),
    job: typeof s.job === 'string' && JOB_OK.test(s.job) ? s.job : null,
    job_state: typeof s.job_state === 'string' && JOB_STATE_OK.test(s.job_state) ? s.job_state : null,
    job_detail: typeof s.job_detail === 'string' ? cut(s.job_detail, MAX_DETAIL) || null : null }))
  : null)

const cleanModels = list => (Array.isArray(list)
  ? list.filter(isObj).map(m => ({ model: strOrNull(m.model), effort: strOrNull(m.effort) }))
  : null)

function cleanTrain(t) {
  if (!isObj(t) || !Array.isArray(t.running) || !Array.isArray(t.ended)) return null
  const names = a => a.filter(x => typeof x === 'string').map(str)
  return { running: names(t.running), ended: names(t.ended) }
}

const int = v => (num(v) && Number.isInteger(v) && v >= 0 ? v : null)

function cleanTrainRuns(list) {
  if (!Array.isArray(list)) return null
  return list.filter(isObj).slice(0, 16).map(r => ({
    gpu: int(r.gpu), name: typeof r.name === 'string' ? cut(r.name, 60) : '', max_epochs: int(r.max_epochs), done: int(r.done), metric: str(r.metric),
    ckpts: (Array.isArray(r.ckpts) ? r.ckpts : []).filter(c => isObj(c) && int(c.epoch) !== null)
      .map(c => ({ epoch: c.epoch, value: num(c.value) ? c.value : null })).sort((a, b) => a.epoch - b.epoch).slice(-20),
    last: r.last === true,
    watcher: r.watcher === true ? true : r.watcher === false ? false : null,
  }))
}

const TODO_STATES = new Set(['doing', 'open'])
function cleanTodos(t) {
  if (!isObj(t)) return null
  const n = v => int(v) ?? 0
  const items = (Array.isArray(t.items) ? t.items : []).filter(x => isObj(x) && TODO_STATES.has(x.state) && typeof x.subject === 'string')
    .slice(0, 12).map(x => ({ state: x.state, subject: cut(x.subject, 60) }))
  return { done: n(t.done), doing: n(t.doing), open: n(t.open), items }
}

export function sanitize(server, work) {
  const sv = isObj(server) ? server : {}
  const wk = isObj(work) ? work : {}
  return {
    server: { gpus: cleanGpus(sv.gpus), mem: cleanFree(sv.mem), disk: cleanFree(sv.disk), disks: cleanDisks(sv.disks), sessions: cleanSessions(sv.sessions), train: cleanTrainRuns(sv.train) },
    work: { codex: cleanModels(wk.codex), grok: cleanModels(wk.grok), train: cleanTrain(wk.train), blocks: num(wk.blocks) ? wk.blocks : null, todos: cleanTodos(wk.todos) },
  }
}

const S = (text, tone = 'base') => ({ text, tone })
const SEP = () => S(' │ ', 'sep')
const TWO = () => S('  ')
const FAIL = () => S('(조회 실패)', 'dim')

const fmtG = bytes => Math.round(bytes / GB) + 'G'
const mibG = m => Math.round(m / 1024)
const fmtMiB = m => mibG(m) + 'G'

function joinSegs(groups, sep) {
  const out = []
  groups.forEach((g, i) => { if (i) out.push(sep()); out.push(...g) })
  return out
}

function fit(build, limit, maxLevel) {
  let segs
  for (let l = 0; l <= maxLevel; l++) {
    segs = build(l)
    if (lineWidth(segs) <= limit) return segs
  }
  return segs
}

const isIdleGpu = g => g.util < 5 && g.used < 2048
const gpuTone = g => { const r = g.used / g.total; return r >= 0.9 ? 'hot' : r >= 0.75 ? 'warn' : 'base' }
const freeTone = f => { const r = f.avail / f.total; return r < 0.1 ? 'hot' : r < 0.2 ? 'warn' : 'base' }

function gpuItem(g, level) {
  const t = gpuTone(g)
  if (level >= 8) return [S(String(g.i), t), S(' '), S(`${g.util}%`, t)]
  const mem = level >= 3 ? fmtMiB(g.used) : `${mibG(g.used)}/${fmtMiB(g.total)}`
  return [S(String(g.i)), S(' '), S(`${g.util}%`), S(' '), S(mem, t)]
}

function gpuCell(gpus, level) {
  const head = [S('GPU', 'label'), S(' ')]
  if (!gpus) return [...head, FAIL()]
  const sorted = [...gpus].sort((a, b) => a.i - b.i)
  const idle = sorted.filter(isIdleGpu)
  if (level >= 12) {
    const tones = sorted.filter(g => !isIdleGpu(g)).map(gpuTone)
    const t = tones.includes('hot') ? 'hot' : tones.includes('warn') ? 'warn' : 'base'
    const parts = []
    if (tones.length) parts.push(S(`사용${tones.length}`, t))
    if (idle.length) parts.push(S(`대기${idle.length}`, 'dim'))
    return [...head, ...joinSegs(parts.map(p => [p]), () => S(' '))]
  }
  const groups = []
  if (idle.length) groups.push([S(level >= 5 ? `대기${idle.length}` : idle.map(g => g.i).join('·') + ' 대기', 'dim')])
  for (const g of sorted.filter(g => !isIdleGpu(g))) groups.push(gpuItem(g, level))
  return [...head, ...joinSegs(groups, TWO)]
}

const own = (o, k) => Object.prototype.hasOwnProperty.call(o, k)
// WHY: blocked 는 2026-10-16 실측 값으로, 잡이 사용자 답을 기다리는 상태다(needs_input 과 같게 본다).
const JOB_KIND = { working: 'work', needs_input: 'ask', blocked: 'ask', done: 'idle', idle: 'idle', failed: 'fail' }
const STATUS_KIND = { busy: 'work', idle: 'idle' }
const JOB_LABEL = { working: '작업 중', needs_input: '입력 대기', blocked: '입력 대기', done: '끝남', idle: '쉼', failed: '실패' }
const STATUS_LABEL = { busy: '작업 중', idle: '쉼', shell: '셸 실행', waiting: '대기' }
const KIND_VIEW = { work: ['●', 'run'], ask: ['◐', 'warn'], idle: ['○', 'dim'], fail: ['✗', 'hot'] }

function sessionState(s) {
  const kind = own(JOB_KIND, s.job_state) ? JOB_KIND[s.job_state] : own(STATUS_KIND, s.status) ? STATUS_KIND[s.status] : 'ask'
  const label = own(JOB_LABEL, s.job_state) ? JOB_LABEL[s.job_state] : own(STATUS_LABEL, s.status) ? STATUS_LABEL[s.status] : s.status
  return { kind, label, mark: KIND_VIEW[kind][0], tone: KIND_VIEW[kind][1] }
}

function sessionCell(sessions, selfSid, hidden = new Set()) {
  const head = [S('세션', 'label'), S(' ')]
  if (!sessions) return [...head, FAIL()]
  const kinds = sessions.filter(s => s.sid !== selfSid && !hidden.has(s.sid)).map(s => sessionState(s).kind)
  const parts = ['work', 'idle', 'ask', 'fail'].map(k => [KIND_VIEW[k], kinds.filter(x => x === k).length])
    .filter(p => p[1]).map(([[m, t], c]) => [S(m + c, t)])
  return parts.length ? [...head, ...joinSegs(parts, () => S(' '))] : null
}

// NEVER: 세션 줄의 [숨김]·[제거] 버튼을 줄 끝에 두지 않는다. 줄 끝 detail 은 clip 으로 잘려 버튼이 사라질 수 있다(개정 20).
const ACT = (act, sid, text) => ({ text, tone: 'btn', act, sid })

function padCells(s, w) {
  const total = cellWidth(s)
  if (total <= w) return s + ' '.repeat(w - total)
  let out = '', cw = 0
  for (const ch of s) {
    const c = cellWidth(ch)
    if (cw + c > w - 1) break
    out += ch
    cw += c
  }
  return out + '…' + ' '.repeat(Math.max(0, w - cw - 1))
}

// NEVER: [제거] 조건을 register.js 의 확정 검사와 따로 바꾸지 않는다(같은 조건이다: 쉬는 중(status idle) · 잡이 작업 중 아님 · 잡 id 를 다른 세션과 같이 쓰지 않음).
const BTN_COL = 13 // WHY: «[숨김] [제거]» = 6 + 1 + 6
const NAME_MAX = 20
const NAME_MIN = 8
const STATE_KEEP = 16
const ACT_MIN = 6
function sessionRows(sessions, selfSid, hidden = new Set(), confirmSid = null, width = 200) {
  const rank = x => (x.self ? 0 : x.kind === 'work' ? 1 : x.kind === 'ask' ? 2 : 3)
  const shown = sessions.filter(s => !hidden.has(s.sid) || s.sid === selfSid)
  const items = shown.map(s => ({ s, self: s.sid === selfSid, ...sessionState(s) }))
    .sort((a, b) => rank(a) - rank(b) || (a.s.name < b.s.name ? -1 : a.s.name > b.s.name ? 1 : 0))
  const n = sessions.filter(s => s.sid !== selfSid && hidden.has(s.sid)).length
  if (!items.length && !n) return []
  const nameOf = x => (x.self ? x.s.name + '*' : x.s.name)
  const nameCell = (x, w) => (x.self && cellWidth(nameOf(x)) > w ? padCells(padCells(x.s.name, w - 1).trimEnd() + '*', w) : padCells(nameOf(x), w))
  const showBtn = width >= BTN_COL + 7
  const BC = showBtn ? BTN_COL : 4
  const natural = Math.min(NAME_MAX, Math.max(4, ...items.map(x => cellWidth(nameOf(x)))))
  const LW = Math.max(4, ...items.map(x => cellWidth(x.label || '')))
  const hasAct = items.some(x => x.s.job_detail || (!x.self && confirmSid === x.s.sid))
  const room = (withState, act) => width - BC - 3 - (act ? 2 + ACT_MIN : 0) - (withState ? 2 + LW : 0)
  const withState = room(true, hasAct) >= Math.min(STATE_KEEP, natural)
  const act = hasAct && room(withState, true) >= Math.min(NAME_MIN, natural)
  const NW = Math.max(4, Math.min(natural, room(withState, act)))
  const head = [S(padCells('세션', BC), 'label'), S('   '), S(padCells('이름', NW), 'label'),
    ...(withState ? [TWO(), S(padCells('상태', LW), 'label')] : []), ...(act ? [TWO(), S('활동', 'label')] : [])]
  const rows = items.map(x => {
    const { s, self, kind, label, mark, tone } = x
    const removable = s.job && s.status === 'idle' && s.job_state !== 'working' && !sessions.some(o => o.sid !== s.sid && o.job === s.job)
    const confirming = !self && confirmSid === s.sid
    const btns = !showBtn || self ? [S(' '.repeat(BC))]
      : confirming ? [ACT('rmok', s.sid, '[확정]'), S(' '), ACT('cancel', s.sid, '[취소]')]
        : [ACT('hide', s.sid, '[숨김]'), S(' '), removable ? ACT('rm', s.sid, '[제거]') : S('      ')]
    // WHY: 확정 대기 줄은 지울 잡 id 를 같이 보인다(security 2026-10-23: 앞부분이 같은 이름이 잘려 같아 보이면 엉뚱한 세션을 고를 수 있다).
    const detail = !act ? [] : confirming ? [S(`제거할까요? 잡 ${s.job || '?'}`, 'hot')] : s.job_detail ? [S(s.job_detail)] : []
    const cells = [...btns, S(' '), S(mark, tone), S(' '), S(nameCell(x, NW), self ? 'self' : kind === 'idle' ? 'dim' : 'base'),
      ...(withState ? [TWO(), S(padCells(label || '', LW), tone)] : []), ...(detail.length ? [TWO(), ...detail] : [])]
    const last = cells[cells.length - 1]
    if (!detail.length && last && !last.act) cells[cells.length - 1] = { ...last, text: last.text.trimEnd() }
    return clip(cells, width)
  })
  if (n && showBtn) rows.push([ACT('unhide', 'all', '[되돌리기]'), S(' '), S(`숨긴 세션 ${n}`, 'dim')])
  return [clip(head, width), ...rows]
}

function freeCell(mem, disk, level) {
  const head = [S('여유', 'label'), S(' ')]
  const showDisk = level < 9 || (!!disk && freeTone(disk) === 'hot')
  if (!mem && (!disk || !showDisk)) return [...head, FAIL()]
  const val = f => f
    ? [S(level >= 2 ? fmtG(f.avail) : `${Math.round(f.avail / GB)}/${fmtG(f.total)}`, freeTone(f))]
    : [FAIL()]
  if (level >= 11 && showDisk &&!(mem && freeTone(mem) !== 'base')) return [...head, S('디스크', 'label'), S(' '), ...val(disk)]
  const out = [...head, ...(level < 6 ? [S('메모리', 'label'), S(' ')] : []), ...val(mem)]
  if (showDisk) out.push(S(' · ', 'dim'), S('디스크', 'label'), S(' '), ...val(disk))
  return out
}

function modelCell(work, level, collapsed = false) {
  const items = [['Codex', work.codex], ['Grok', work.grok]].flatMap(([name, list]) => (list || []).map(m => [name, m]))
  if (!items.length) return null
  if (collapsed) return [S(`작업${items.length}`, 'runBold')]
  const groups = items.map(([name, m]) => {
    const model = level >= 2 && m.model ? m.model.replace(/^(gpt|grok)-/, '') : m.model
    const body = (level >= 5 ? [m.effort] : [model, m.effort]).filter(Boolean).join('/')
    return [S(name, 'runBold'), ...(body ? [S(' '), S(body)] : [])]
  })
  return joinSegs(groups, TWO)
}

export function shortName(name) {
  const parts = name.split('-')
  const i = parts.findIndex(p => /^[A-Za-z]\d/.test(p))
  return i < 0 ? name : parts.slice(i).join('-')
}

const doneOverMax = r => (r.done === null ? (r.max_epochs === null ? null : `?/${r.max_epochs}`)
  : r.max_epochs === null ? String(r.done) : `${r.done}/${r.max_epochs}`)

function groupRuns(runs) {
  const groups = [], byGpu = new Map()
  for (const r of runs) {
    let g = r.gpu === null ? null : byGpu.get(r.gpu)
    if (!g) { g = []; groups.push(g); if (r.gpu !== null) byGpu.set(r.gpu, g) }
    g.push(r)
  }
  return groups
}

const groupWatcher = g => (g.some(r => r.watcher === false) ? false : g.some(r => r.watcher === true) ? true : null)

function runItem(group, level) {
  const out = [S('GPU' + (group[0].gpu === null ? '?' : String(group[0].gpu))), S(' ' + group.length)]
  const w = groupWatcher(group)
  if (w === true) out.push(S(' ◉', 'ok'))
  else if (w === false) out.push(S(level >= 3 ? ' ✗' : ' 와쳐✗', 'hot'))
  return out
}

function trainCell(serverTrain, workTrain, level) {
  const head = [S('학습', 'label'), S(' ')]
  if (!serverTrain && !workTrain) return [...head, FAIL()]
  const e = level >= 3 || !workTrain ? 0 : workTrain.ended.length
  const parts = []
  if (serverTrain) {
    if (serverTrain.length) {
      parts.push(level >= 5 ? [S(`실행${serverTrain.length}`, 'run'), ...(serverTrain.some(r => r.watcher === false) ? [S(' ✗', 'hot')] : [])]
        : joinSegs(groupRuns(serverTrain).map(g => runItem(g, level)), TWO))
    }
  } else {
    const r = workTrain.running.length
    if (r) parts.push([S(level >= 1 ? `실행${r}` : `${r}판 실행`, 'run')])
  }
  if (e) parts.push([S(level >= 1 ? `종료${e}` : `${e}판 종료`, 'dim')])
  if (!parts.length) return null
  return [...head, ...joinSegs(parts, level >= 1 ? () => S(' ') : () => S(' · ', 'dim'))]
}

function blockCell(blocks, level) {
  if (typeof blocks !== 'number' || blocks < 1) return null
  if (level >= 4 && blocks < 10) return null
  return [S('차단', 'label'), S(' '), S(String(blocks), blocks >= 10 ? 'hot' : 'warn')]
}

// NEVER: ✔ ◼ ◻ 를 쓰지 않는다. 터미널이 두 칸으로 그리는데 셀 폭 계산은 한 칸이라 뒤 숫자를 덮었다(개정 23). 글자로 쓴다.
function todoCell(todos) {
  if (!todos || todos.doing + todos.open < 1) return null
  return [S('할 일', 'label'), S(' '), S('완료', 'dim'), S(String(todos.done), 'ok'), S(' '), S('진행', 'dim'), S(String(todos.doing), 'run'),
    S(' '), S('남음', 'dim'), S(String(todos.open), 'warn')]
}

function workRow(work, server, selfSid, limit, hidden) {
  return fit(level => {
    const cells = [modelCell(work, level, true), trainCell(server.train, work.train, level), blockCell(work.blocks, level)].filter(Boolean)
    if (!cells.length) cells.push([S('이상 없음', 'dim')])
    const tail = level < 6 ? [todoCell(work.todos), sessionCell(server.sessions, selfSid, hidden)].filter(Boolean) : []
    return [S(' 작업 ', 'workBadge'), S(' '), ...joinSegs([...cells, ...tail], SEP)]
  }, limit, 6)
}

function serverRow(server, limit) {
  return fit(level => {
    const gpu = gpuCell(server.gpus, level), free = freeCell(server.mem, server.disk, level)
    const front = level >= 13 && !!server.disk && freeTone(server.disk) === 'hot'
    return [S(' 서버 ', 'srvBadge'), S(' '), ...joinSegs(front ? [free, gpu] : [gpu, free], SEP)]
  }, limit, 13)
}

function chunk(arr, n) {
  const out = []
  for (let i = 0; i < arr.length; i += n) out.push(arr.slice(i, i + n))
  return out
}

function runRow(r, first) {
  const head = [...(first ? [S('학습', 'label'), S(' ')] : [S('     ')]), S('GPU' + (r.gpu === null ? '?' : r.gpu)), S(' '), S(shortName(r.name), 'run')]
  const ep = doneOverMax(r)
  if (ep !== null) head.push(TWO(), S(ep))
  if (r.watcher !== null) head.push(TWO(), r.watcher ? S('와쳐', 'ok') : S('와쳐 없음', 'hot'))
  head.push(TWO(), r.last ? S('last', 'ok') : S('last 없음', 'dim'))
  return head
}

const MIN_COL = 24
export function effectiveSplit(columns, split) {
  const half = Math.floor((columns - 4 - 3) / 2)
  if (!num(split) || half < MIN_COL) return 0
  return Math.max(MIN_COL - half, Math.min(half - MIN_COL, Math.round(split)))
}

function todoRows(todos, open, width) {
  if (!todos || todos.done + todos.doing + todos.open < 1) return []
  const btn = todos.items.length ? [S('  '), ACT('todos', 'toggle', open ? '[접기]' : '[펼치기]')] : []
  const head = [S('할 일', 'label'), S(' '), S('완료 ', 'dim'), S(String(todos.done), 'ok'), S(' · ', 'dim'), S('진행 ', 'dim'), S(String(todos.doing), 'run'),
    S(' · ', 'dim'), S('남음 ', 'dim'), S(String(todos.open), 'warn'), ...btn]
  const rows = [clip(head, width)]
  if (open) todos.items.forEach(x => rows.push(clip([S('      '), S(x.state === 'doing' ? '●' : '○', x.state === 'doing' ? 'run' : 'warn'), S(' '), S(x.subject)], width)))
  return rows
}

// WHY: 조회 결과(jira_comment.py mine --json)는 외부 글이라 입구에서 정화한다: 키는 JIRA_KEY 꼴만, 제목·상태는 제어 문자를 지우고 칸 수로 자른다.
// NEVER: 버튼 둘([작업]·[댓글 초안])로 게시·수정하지 않는다. 입력창을 채울 뿐이다(Jira 게시는 jira_comment.py preview → 사용자 승인 → post 절차 밖에서 하지 않는다).
export const JIRA_KEY = /^[A-Z][A-Z0-9]+-\d+$/
const MAX_JIRA = 10
export function cleanJira(j) {
  if (!isObj(j)) return null
  const items = (Array.isArray(j.items) ? j.items : []).filter(x => isObj(x) && typeof x.key === 'string' && JIRA_KEY.test(x.key))
    .slice(0, MAX_JIRA).map(x => ({ key: x.key, status: cut(typeof x.status === 'string' ? x.status : '', 20), summary: cut(typeof x.summary === 'string' ? x.summary.replace(/[«»]/g, '') : '', 80) }))
  return { open: j.open === true, loading: j.loading === true, error: typeof j.error === 'string' && j.error ? cut(j.error, 80) : null, items: Array.isArray(j.items) ? items : null }
}

const JIRA_BTN = (act, key, text) => ({ text, tone: 'btn', act, sid: key, key: `band-jira-${act}-${key}` })

function jiraRows(j, width) {
  if (!j) return []
  const n = j.items ? j.items.length : 0
  const info = !j.open ? '내 이슈' : j.error ? '' : j.items ? `내 이슈 ${n}` : j.loading ? '불러오는 중…' : ''
  const rows = [clip([S('Jira', 'label'), S(' '), ...(info ? [S(info, 'dim'), S('  ')] : []), ACT('jira', 'toggle', j.open ? '[접기]' : '[펼치기]')], width)]
  if (!j.open) return rows
  if (j.error) rows.push(clip([S('      '), S(`Jira 조회 실패: ${j.error}`, 'hot')], width))
  else if (j.items && !j.items.length) rows.push(clip([S('      '), S('배정된 미완료 이슈가 없습니다', 'dim')], width))
  else if (j.items) {
    const both = width >= 30, work = width >= 19
    j.items.forEach(x => rows.push(clip([
      ...(work ? [JIRA_BTN('work', x.key, '[작업]'), S(' ')] : []), ...(both ? [JIRA_BTN('draft', x.key, '[댓글 초안]'), S(' ')] : []),
      S(x.key, 'run'), S(' '), ...(x.status ? [S(`[${x.status}]`, 'dim'), S(' ')] : []), S(x.summary)], width)))
  }
  return rows
}

// REF: 세션별 논문 목록(docs/superpowers/specs/2026-12-23-band-paper-list.md FR-1 ~ FR-6 · FR-10). groups 는 band/papers.js 의 paperGroups 값이다.
const PAPER_TITLE = 60             // WHY: 제목은 60칸까지만 그린다(설계서 NFR-3)
const PAPER_BTN_MIN = 14           // WHY: «[확정] [취소]» 가 13칸이다. 더 좁으면 줄바꿈(wrap)이 버튼 하나를 둘로 갈라 같은 key 가 두 번 생기므로 버튼을 그리지 않는다
const PAPER_WORDS = [['참고 ', '정독 ', '건', ' · '], ['참고', '정독', '', ' '], ['참', '정', '', ' ']]
const PAPER_BTN = (act, id, text) => ({ text, tone: 'btn', act: `paper-${act}`, sid: id, key: `band-paper-${act}-${id}` })
const paperText = (v, maskOn, max) => clip([S(feedText(v, maskOn, Infinity))], max).map(s => s.text).join('')

function paperCount(ref, read, level = 0) {
  const [a, b, unit, sep] = PAPER_WORDS[level]
  return joinSegs([...(ref ? [[S(a + ref + unit)]] : []), ...(read ? [[S(b + read + unit)]] : [])], () => S(sep, 'dim'))
}
const paperTotal = groups => paperCount(groups.reduce((n, g) => n + g.ref.length, 0), groups.reduce((n, g) => n + g.read.length, 0))

function paperHead(g, open, self, maskOn, width) {
  const name = paperText(g.name || g.sid.slice(0, 8), maskOn, MAX_CELLS)
  const btn = width >= PAPER_BTN_MIN ? [S(' '), PAPER_BTN('open', g.sid, open ? '[접기]' : '[펼치기]')] : []
  const tone = self ? 'self' : 'base'
  // WHY: 폭이 모자라면 이름을 NAME_MIN(8칸)까지 줄인 뒤에야 건수의 글자를 줄인다. 이름이 아주 없으면 어느 세션인지 모른다. 버튼은 어느 폭에서도 줄이지 않는다(설계서 FR-2 · FR-10).
  for (const [level, least] of [[0, NAME_MIN], [1, NAME_MIN], [2, 2]]) {
    const tail = [S(' · ', 'dim'), ...paperCount(g.ref.length, g.read.length, level), ...btn]
    const room = width - lineWidth(tail)
    if (room >= Math.min(least, cellWidth(name))) return [S(paperText(g.name || g.sid.slice(0, 8), maskOn, Math.min(room, MAX_CELLS)), tone), ...tail]
  }
  return [...clip(paperCount(g.ref.length, g.read.length, 2), width - lineWidth(btn)), ...btn]
}

function paperRow(p, confirming, maskOn, width) {
  // WHY: 넘치는 줄은 detailRows 의 wrap 이 두 줄까지만 펴고 자른다. 둘째 줄 들여쓰기 2칸과 전각 글자 경계에서 비는 2칸을 빼고 제목을 줄여야 뒤의 «정리 전» 이 남는다.
  const two = 2 * width - 4
  const btns = width >= PAPER_BTN_MIN
  if (confirming && btns) {
    const head = [PAPER_BTN('rmok', p.id, '[확정]'), S(' '), PAPER_BTN('cancel', p.id, '[취소]'), S(' '), S('목록에서 뺄까요?', 'hot')]
    const room = Math.min(PAPER_TITLE, two - lineWidth(head) - 1)
    return room >= 2 ? [...head, S(' '), S(paperText(p.title, maskOn, room))] : head
  }
  const head = [...(btns ? [PAPER_BTN('rm', p.id, '[제거]'), S(' ')] : []), S(p.kind === 'read' ? '정독' : '참고', 'label'), S(' ')]
  const tail = p.state === 'pending' || p.state === 'none' ? [S(' '), S('정리 전', 'dim')] : []
  const fixed = lineWidth(head) + lineWidth(tail)
  let title = paperText(p.title, maskOn, Math.max(1, Math.min(PAPER_TITLE, two - fixed)))
  // WHY: 제목까지는 한 줄에 들고 «정리 전» 만 넘치면 wrap 이 그 낱말을 가운데서 가른다(«정 / 리 전», 2026-12-23 시험 papers.test.ts). 그 폭에서는 제목을 줄여 한 줄로 만든다.
  if (tail.length && lineWidth(head) + cellWidth(title) <= width && fixed + cellWidth(title) > width) title = paperText(p.title, maskOn, Math.max(1, width - fixed))
  return [...head, p.doc ? { ...S(title, 'run'), link: p.doc } : S(title), ...tail]
}

function paperRows(groups, { selfSid, papersOpen, paperConfirm, maskOn }, width) {
  if (!groups.length) return []
  return [[S('논문', 'label')], ...groups.flatMap(g => {
    const open = papersOpen.has(g.sid)
    return [paperHead(g, open, g.sid === selfSid, maskOn, width), ...(open ? [...g.read, ...g.ref].map(p => paperRow(p, p.id === paperConfirm, maskOn, width)) : [])]
  })]
}

function detailRows(work, server, selfSid, buttons, limit, split, hidden, confirmSid, todosOpen = false, jira = null, login = null, review = null, papers = () => []) {
  const half = Math.floor((limit - 3) / 2)
  const leftW = half + effectiveSplit(limit + 4, split), rightW = 2 * half - leftW
  const btns = typeof buttons === 'function' ? buttons(rightW) : buttons
  const RES = btns && btns.length ? lineWidth(btns) + 1 : 0
  const CONT = S('  ')
  const workBodies = []
  const m = modelCell(work, 0)
  if (m) workBodies.push(m)
  const tb = [blockCell(work.blocks, 0)]
  if (server.train && server.train.length) {
    server.train.forEach((r, i) => workBodies.push(runRow(r, i === 0)))
    const e = work.train ? work.train.ended.length : 0
    if (e) tb.unshift([S('     '), S(`${e}판 종료`, 'dim')])
  } else tb.unshift(trainCell(server.train, work.train, 0))
  if (tb.filter(Boolean).length) workBodies.push(joinSegs(tb.filter(Boolean), SEP))
  if (!workBodies.length) workBodies.push([S('이상 없음', 'dim')])
  const todo = todoRows(work.todos, todosOpen, leftW)
  if (todo.length) workBodies.push([], ...todo)
  const jr = jiraRows(jira, leftW)
  if (jr.length) workBodies.push([], ...jr)
  const table = server.sessions ? sessionRows(server.sessions, selfSid, hidden, confirmSid, leftW) : [[S('세션', 'label'), S(' '), FAIL()]]
  if (table.length) workBodies.push([], ...table)
  const lg = login && leftW - 7 >= 2 ? [S(' '), ...clip([S(login.text, login.tone)], leftW - 7)] : []
  const left = [[S(' 작업 ', 'workBadge'), ...lg], ...workBodies]

  const bodies = []
  if (!server.gpus) bodies.push([S('GPU', 'label'), S(' '), FAIL()])
  else {
    const items = [...server.gpus].sort((a, b) => a.i - b.i).map(g => isIdleGpu(g)
      ? [S(String(g.i), 'dim'), S(' ', 'dim'), S(`${g.util}%`, 'dim'), S(' ', 'dim'), S(`${mibG(g.used)}/${fmtMiB(g.total)}`, 'dim')]
      : gpuItem(g, 0))
    let per = 1
    for (const n of [3, 2]) if (chunk(items, n).every(c => 4 + lineWidth(joinSegs(c, TWO)) <= rightW)) { per = n; break }
    chunk(items, per).forEach((c, i) => bodies.push([...(i ? [S('    ')] : [S('GPU', 'label'), S(' ')]), ...joinSegs(c, TWO)]))
  }
  bodies.push([])
  if (server.disks) {
    bodies.push([S('여유', 'label'), S(' '), S('메모리', 'label'), S(' '), ...(server.mem
      ? [S(`${Math.round(server.mem.avail / GB)}/${fmtG(server.mem.total)}`, freeTone(server.mem))] : [FAIL()])])
    bodies.push([])
    server.disks.forEach((d, i) => bodies.push([i ? S('       ') : S('디스크 ', 'label'), S(d.kind, 'label'), S(' '), S(d.dev),
      ...(d.mount ? [S(' '), S(d.mount)] : []), S(' '), S(`${Math.round(d.avail / GB)}/${fmtG(d.total)}`, freeTone(d))]))
  } else bodies.push(freeCell(server.mem, server.disk, 0))
  if (review) bodies.push([], [S(review.text, review.tone)])
  const pr = papers(rightW)
  if (pr.length) bodies.push([], ...pr)
  const right = [rightW - RES >= 6 ? [S(' 서버 ', 'srvBadge')] : [], ...bodies]
  const wrap = (row, w, colW) => {
    const [head, rest] = splitAt(row, w)
    if (!rest.length) return [row]
    rest[0] = { ...rest[0], text: rest[0].text.trimStart() }
    return [head, clip([CONT, ...rest], colW)]
  }
  const rows = []
  for (let i = 0; i < Math.max(left.length, right.length); i++) {
    const ls = i < left.length ? wrap(left[i], leftW, leftW) : [], rs = i < right.length ? wrap(right[i], i === 0 ? rightW - RES : rightW, rightW) : []
    for (let j = 0; j < Math.max(ls.length, rs.length); j++) {
      const l = ls[j] || [], pad = leftW - lineWidth(l)
      rows.push([...l, ...(pad > 0 ? [S(' '.repeat(pad))] : []), { ...SEP(), divider: true }, ...(rs[j] || [])])
    }
  }
  if (btns && btns.length) rows[0] = [...rows[0], ...btns]
  return rows
}

// WHY: 띠 Box 의 좌우 여백 1칸씩 때문에 쓸 수 있는 폭은 columns - 4 다.
const GAP = n => ({ text: ' '.repeat(n), tone: 'base', button: true, spacer: true })
const CHIP = (text, key) => ({ text: ` ${text} `, tone: 'btn', button: true, key })
const onOffBlock = (label, on, key) => [CHIP(`${label} ${on ? 'on' : 'off'}`, key), GAP(on ? 2 : 1)]

// REF: 피드백 계열 보기(intent/2026-12-08-monthly-feedback-review.md 개정 1 개-5). feedback 은 band/feedback.js parseFamilies 의 값이고 null 이면 «피드백 계열 없음» 이다.
// WHY: 세션이 쓴 글이라 정화 → 가림(mask.js maskText, 응답 · 도구 출력과 같은 것) → 칸 수 상한 순이다(2026-12-08 검수 3회차 지적 2: 자른 뒤 가리면 경계에 걸친 토큰 앞부분이 보였다).
//   정화가 가림보다 먼저인 까닭: 폭 없는 글자(U+200B 등, STRIP_RANGES)로 토큰을 쪼개면 가림 정규식이 못 알아보고, 그 뒤 정화가 글자를 지워 온전한 토큰이 화면에 붙어 보인다.
// WHY: 정화를 한 자씩 도는 cut 이 아니라 정규식 하나로 한다. 원인 표의 문장은 1 MiB 까지 올 수 있고, mod 가 도는 엔진에서 100만 자를 한 자씩 돌면 그릴 때마다 7.3초였다(2026-12-23 claude plugin test 측정).
const STRIPPED = new RegExp('[' + STRIP_RANGES.map(r => r.map(c => `\\u{${c.toString(16)}}`).join('-')).join('') + ']', 'gu')
const feedText = (v, maskOn, max = FEED_TEXT) => { const t = typeof v === 'string' ? v.replace(STRIPPED, '') : ''; return cut(maskOn ? maskText(t).text : t, max) }
// WHY: 요약 한 줄을 긴 것부터 짧은 것까지 내놓는다. 폭이 모자라면 칩을 먼저 빼고, 그래도 모자라면 계열 밖 → 머리 낱말 → 횟수 칸 차례로 줄여 남은 시간이 끝까지 남는다(2026-12-08 1차 검수 차단 D).
//   causes(band/feedback.js parseCauses 의 값)가 있으면 계열 대신 원인 수를 보이고, 한 번 난 원인 → 두 번 난 원인 → 머리 낱말 → 모인 원인 차례로 줄인다. 못 읽은 표(causes.broken)의 표시는 «계열 밖» 과 함께 가장 먼저 빠지고 펼친 보기의 끝줄에는 늘 남는다(2026-12-23, intent/2026-12-23-band-cause-view.md).
export function feedbackLevels(fb, review, causes = null) {
  const sep = () => S(' · ', 'dim')
  const unread = causes && causes.broken ? [sep(), S('원인 표 못 읽음', 'hot')] : []
  const first = lv => (unread.length ? [[...lv, ...unread], lv] : [lv])
  if (fb && fb.broken) return [...first([S('피드백 계열 등록부 깨짐(계열 물음 · 알림 멈춤, 세션 시작 경고 참고)', 'hot')]), [S('피드백 계열 등록부 깨짐', 'hot')]]
  const rv = review ? [sep(), S(review.text, review.tone)] : []
  const head = [S('피드백', 'label'), S(' ')]
  const last = review ? [[S(review.text, review.tone)], [S(review.text.replace(/^피드백 검토 /, '검토 '), review.tone)]] : []
  if (causes && !causes.broken) {
    const gathered = [S(`모인 원인 ${causes.gathered.length}`)], twice = [sep(), S(`두 번 난 원인 ${causes.twice.length}`)], once = [sep(), S(`한 번 난 원인 ${causes.once}`)]
    return [[...head, ...gathered, ...twice, ...once, ...rv], [...head, ...gathered, ...twice, ...rv], [...head, ...gathered, ...rv], [...gathered, ...rv], ...last]
  }
  if (!fb) return first([S('피드백 계열 없음', 'dim')])
  const over = fb.families.filter(f => f.count >= ASK_STEP).length
  const counts = [S(`계열 ${fb.total}`), sep(), S(`3회 이상 ${over}`, over ? 'warn' : 'base')]
  return [[...head, ...counts, ...(fb.unassigned ? [sep(), S(`계열 밖 ${fb.unassigned}건`)] : []), ...unread, ...rv], [...head, ...counts, ...rv], [...counts, ...rv], ...last]
}
export const feedbackSummary = (fb, review) => feedbackLevels(fb, review)[0]
function feedHead(levels, sets, minSet, limit) {
  for (const lv of levels) for (const b of sets) if (lineWidth(lv) + lineWidth(b) + 1 <= limit) return [...lv, ...b]
  const b = lineWidth(sets[sets.length - 1]) + 1 <= limit ? sets[sets.length - 1] : minSet
  return [...clip(levels[levels.length - 1], Math.max(0, limit - lineWidth(b) - 1)), ...b]
}
// WHY: «상세 + 크게» 의 피드백 보기만 긴 글을 폭에 맞춰 여러 줄로 편다(2026-12-15 사용자 지시 «크게 보기 상태에서 스크롤… 화면 밖에 있는 것도 볼 수 있지»). 한 줄 결정(2026-12-08 개정 1 개-5)은 그 밖의 보기에서 그대로다.
//   앞 칸(prefix)이 차지한 폭만큼 이어지는 줄을 들여 쓴다. 남는 폭이 2칸(전각 한 글자) 미만이면 펴지 않고 자른다. 끊기는 표시 폭 기준이고 낱말 경계는 따지지 않는다.
function spreadRow(prefix, body, width) {
  const room = width - lineWidth(prefix)
  if (!(room >= 2)) return [clip([...prefix, ...body], width)]
  const indent = S(' '.repeat(lineWidth(prefix)))
  const out = []
  let lead = prefix, rest = body.filter(s => s.text)
  do {
    const [line, more] = splitAt(rest, room)
    out.push([...lead, ...line])
    lead = [indent]
    rest = more.filter(s => s.text)
  } while (rest.length)
  return out
}
function feedLines(prefix, body, width, wide) {
  let lines = null
  if (wide) { try { lines = spreadRow(prefix, body, width) } catch { lines = null } }
  return lines || [clip([...prefix, ...body], width)]
}
export function feedbackRows(fb, maskOn, width, spread = false) {
  if (!fb || fb.broken) return []
  if (!fb.families.length) return [clip([S('  '), S('이번 주기에 쌓인 피드백 없음', 'dim')], width)]
  const rows = []
  const shown = fb.families.slice(0, FEED_MAX)
  const put = (prefix, body, wide) => rows.push(...feedLines(prefix, body, width, wide))
  for (const f of shown) {
    const head = [S('  '), S(`${f.count}회`, f.count >= ASK_STEP ? 'warn' : 'base'), S('  ')]
    if (f.summary) put(head, [...(f.title ? [S(feedText(f.title, maskOn), 'runBold'), S(' · ', 'dim')] : []), S(feedText(f.summary, maskOn))], spread)
    else put(head, [S(feedText(f.text, maskOn)), S('  '), S('«요약 전»', 'dim')], false)
    if (f.summary && f.example) put([S('       '), S('예: ', 'label')], [S(feedText(f.example, maskOn), 'dim')], spread)
  }
  const rest = fb.total - shown.length
  if (rest > 0) rows.push(clip([S('  '), S(`외 ${rest}계열`, 'dim')], width))
  return rows
}
// WHY: 지금 볼 차례인 계열의 수는 askDue 로 센다. status 의 계열 배열은 100개에서 잘려 온다(scripts/feedback_family.py STATUS_MAX). 이름이 길어 줄이 잘려도 그 수가 남도록 이름보다 앞에 둔다.
function familyLine(fb, maskOn) {
  if (!fb) return [S('피드백 계열 없음', 'dim')]
  const fresh = fb.families.reduce((n, f) => n + Math.max(0, f.count - f.asked), 0)
  const name = f => [f.title, f.text, f.id].map(v => feedText(v, maskOn).trim()).find(Boolean) || '이름 없음'
  const next = nextChecks(fb.families).map(({ f, left }) => `${left}건 뒤 ${name(f)}`)
  return joinSegs([[S(`계열 ${fb.total}`)], ...(fb.askDue ? [[S(`지금 볼 차례 ${fb.askDue}`, 'warn')]] : []),
    ...(fb.total ? [[S(`새로 쌓인 ${fresh}건${fb.total > fb.families.length ? ' 이상' : ''}`)]] : []), ...(fb.unassigned ? [[S(`계열 밖 ${fb.unassigned}건`)]] : []),
    ...(next.length ? [[S(`다음 확인: ${next.join(' · ')}`, 'dim')]] : [])], () => S(' · ', 'dim'))
}
// REF: 원인을 먼저, 계열은 맨 아래 한 줄(2026-12-23 결정, intent/2026-12-23-band-cause-view.md 2절). causes 는 band/feedback.js parseCauses 의 값이다.
// NEVER: 노란색(warn · ask)을 «되풀이됨» 과 «지금 볼 차례» 밖에 쓰지 않는다(같은 의뢰서 성공 기준 4).
export function causeRows(causes, fb, maskOn, width, spread = false) {
  const all = [...causes.gathered, ...causes.twice], shown = all.slice(0, CAUSE_ROWS)
  const many = c => `${c.count}건 ${c.days}곳`
  const manyW = Math.max(0, ...shown.map(c => cellWidth(many(c)))), stateW = Math.max(0, ...shown.map(c => cellWidth(c.state)))
  const rows = shown.flatMap(c => feedLines([S('  '), S(padCells(many(c), manyW)), S('  '), S(padCells(c.state, stateW), c.state === CAUSE_AGAIN ? 'warn' : 'dim'), S('  ')],
    [S(feedText(c.sentence, maskOn))], width, spread))
  if (all.length > shown.length) rows.push(clip([S('  '), S(`외 ${all.length - shown.length}개`, 'dim')], width))
  if (causes.bad) rows.push(clip([S('  '), S(`원인 표에서 못 읽은 줄 ${causes.bad}`, 'hot')], width))
  return fb && fb.broken ? rows : [...rows, ...feedLines([S('  ')], familyLine(fb, maskOn), width, spread)]
}
// WHY: 피드백 보기(켬)의 버튼 사다리(2026-12-08 1차 검수 차단 D). 뉴스 · 모바일만 빼고 📝 · 마스킹 · 상세는 남긴다. 그래도 안 들어가는 폭에서만 📝 · 상세 둘이다.
//   📝 칩은 되돌아갈 길이라 어느 폭에서도 빼지 않는다. 놓는 차례는 📝 · 뉴스 · 모바일 · 마스킹 · 크게 · 접기다
//   (사용자 원문 2026-12-08 «(이모지) 로 피드백을 대체하고 뉴스 왼쪽으로 위치 옮겨», 이모지 «📝»).
const FEED_OPEN_TIERS = [['news', 'mobile', 'mask', 'feed'], ['mobile', 'mask', 'feed'], ['mask', 'feed']]
const FEED_OPEN_DETAIL = [['news', 'mobile', 'mask', 'feed', 'big'], ['mobile', 'mask', 'feed', 'big'], ['mask', 'feed', 'big'], ['mask', 'feed']]
const DETAIL_ORDER = ['feed', 'news', 'mobile', 'mask', 'big']
const feedBlock = on => onOffBlock('📝', on, 'band-feed') // WHY: 뉴스 켬/끔 칩과 같은 꼴(사용자 답 2026-12-08 «📝»). on 은 피드백 보기가 켜진 상태다
// WHY: 원래 띠(피드백 보기 끔)의 📝 칩 예약 «📝 off»(칩 8)+1 = 9칸(«📝 on» 은 칩 7+2 로 같은 폭). «상세» 처럼 늘 자리를 잡아 접힘 · 펼침 모든 폭에서 칩 무리 맨 앞에 남고,
//   기존 칩은 9칸 좁은 폭의 출발 커밋 순서대로 먼저 빠진다. 📝 + «상세» 도 안 들어가는 폭에서만 📝 를 뺀다(사용자 원문 2026-12-08 «확정: 늘 자리를 잡음»).
export const FEED_RESERVE = 9

export function buildBand(args) {
  const { work: rawWork, server: rawServer, selfSid, columns, expanded, split = 0, hidden = new Set(), confirmSid = null, big = false, todosOpen = false, maskOn = true, mobileOn = false, jira = null, news = '', newsState = 'max', login = null, review = null, feedback = undefined, causes = null, feedbackOpen = false, papers = null, papersOpen = new Set(), paperConfirm = null } = args
  const { work, server } = sanitize(rawServer, rawWork)
  // WHY: 정화한 server 가 아니라 rawServer 의 이름을 쓴다. sanitize 가 이름을 40칸에서 먼저 자르면 경계에 걸친 토큰의 앞부분이 가림을 피한다(feedText 의 WHY 와 같은 까닭).
  const groups = paperGroups(papers, isObj(rawServer) ? rawServer.sessions : null, selfSid, hidden)
  const limit = columns - 4
  const button = CHIP(expanded ? '접기 ▾' : '상세 ▸', 'band-toggle')
  const maskBlock = onOffBlock('🔒 마스킹', maskOn, 'band-mask')
  const mobileBlock = onOffBlock('📱 모바일', mobileOn, 'band-mobile')
  // NEVER: feedback 을 넘기지 않은 부름(undefined)에 버튼을 그리지 않는다. 등록부가 없을 때는 register.js 가 null 을 넘겨 버튼과 «피드백 계열 없음» 을 보인다.
  if (feedback !== undefined && feedbackOpen) return feedBand({ limit, expanded, maskOn, news, newsState, review, feedback, causes, big, button, maskBlock, mobileBlock })
  const withFeed = w => feedback !== undefined && FEED_RESERVE + TOGGLE_RESERVE <= w
  if (expanded) {
    const bigBlock = [CHIP(big ? '작게 ⇲' : '크게 ⇱', 'band-big'), GAP(1)]
    const newsBlock = news ? [CHIP(news, 'band-news'), GAP(1)] : []
    const detailButtons = w => {
      for (const [withNews, withMobile, withBig, withMask] of [[true, true, true, true], [false, true, true, true], [false, false, true, true], [false, false, false, true]]) {
        const b = [...(withNews ? newsBlock : []), ...(withMobile ? mobileBlock : []), ...(withMask ? maskBlock : []), ...(withBig ? bigBlock : []), button]
        if (lineWidth(b) + 1 <= w) return b
      }
      return [button]
    }
    const buttons = w => (withFeed(w) ? [...feedBlock(false), ...detailButtons(w - FEED_RESERVE)] : detailButtons(w))
    return detailRows(work, server, selfSid, buttons, limit, split, hidden, confirmSid, todosOpen, cleanJira(jira), login, review,
      w => paperRows(groups, { selfSid, papersOpen, paperConfirm, maskOn }, w))
  }
  const feed = withFeed(limit) ? feedBlock(false) : []
  const feedRes = feed.length ? FEED_RESERVE : 0
  const tier = COLLAPSED_TIERS.find(t => limit >= tierReserve(t) + feedRes + MIN_WORK) || COLLAPSED_TIERS[COLLAPSED_TIERS.length - 1]
  const reserve = tierReserve(tier) + feedRes
  const newsOnOff = onOffBlock('📰', newsState !== 'off', 'band-news-toggle')
  // WHY: 검토 칸은 서버 줄이 제 폭으로 그려진 뒤 남는 자리에만 붙인다(2026-12-08 의뢰서 제약 4 «다른 칸을 밀어내지 않게»). 모자라면 접힌 띠에서는 빼고 펼친 보기의 서버 쪽 칸에서 본다.
  const srv = clip(serverRow(server, limit), limit)
  const rv = review ? [SEP(), S(review.text, review.tone)] : []
  const rvFits = lineWidth(srv) + lineWidth(rv) <= limit
  const total = rvFits && groups.length ? [SEP(), ...paperTotal(groups)] : []
  // WHY: 논문 합계는 검토 칸까지 그린 뒤 남는 자리에만 붙는다. 폭이 모자라면 가장 먼저 빠지고, 검토 칸이 빠진 폭에서는 자리가 남아도 그리지 않는다(설계서 FR-1).
  const srvRow = !rvFits ? srv : lineWidth(srv) + lineWidth(rv) + lineWidth(total) <= limit ? [...srv, ...rv, ...total] : [...srv, ...rv]
  return [[...clip(workRow(work, server, selfSid, limit - reserve, hidden), limit - reserve), ...feed, ...(tier[0] ? newsOnOff : []), ...(tier[1] ? mobileBlock : []), ...(tier[2] ? maskBlock : []), button], srvRow, ...(login ? [clip([S(login.text, login.tone)], limit)] : [])]
}

function feedBand(o) {
  const { limit, expanded, maskOn, review, feedback, causes, button } = o
  const parts = {
    news: expanded ? (o.news ? [CHIP(o.news, 'band-news'), GAP(1)] : []) : onOffBlock('📰', o.newsState !== 'off', 'band-news-toggle'),
    mobile: o.mobileBlock, mask: o.maskBlock, feed: feedBlock(true),
    big: [CHIP(o.big ? '작게 ⇲' : '크게 ⇱', 'band-big'), GAP(1)],
  }
  const join = keys => DETAIL_ORDER.filter(k => keys.includes(k)).flatMap(k => parts[k])
  const minSet = [...parts.feed, button]
  const levels = feedbackLevels(feedback, review, causes)
  if (expanded) {
    const head = feedHead(levels, FEED_OPEN_DETAIL.map(ks => [...join(ks), button]), minSet, limit)
    if (causes && !causes.broken) return [head, ...causeRows(causes, feedback, maskOn, limit, o.big === true)]
    return [head, ...feedbackRows(feedback, maskOn, limit, o.big === true), ...(causes ? [clip([S('  '), S('원인 표 못 읽음', 'hot')], limit)] : [])]
  }
  return [feedHead(levels, FEED_OPEN_TIERS.map(ks => [...join(ks), button]), minSet, limit)]
}

export const MIN_HEIGHT = 4
// NEVER: maxRows 를 터미널 높이로 넓히지 않는다. 엔진은 maxRows 보다 큰 트리를 그 칸 크기 창으로 넘겨 보여 줘서 화면에 더 나오지 않고 고정한 첫 줄까지 밀렸다(개정 22 에서 넓혔다가 개정 23 에서 되돌림).
export function windowBand(rows, { height = 0, offset = 0, maxRows = 12 } = {}) {
  const cap = Math.max(1, num(maxRows) ? Math.floor(maxRows) : 12)
  const body = rows.slice(1)
  const auto = Math.min(cap, rows.length + 1)
  const H = num(height) && height > 0 ? Math.max(Math.min(MIN_HEIGHT, cap), Math.min(cap, Math.round(height))) : auto
  const handle = H >= 3
  const win = Math.max(0, H - 1 - (handle ? 1 : 0))
  const maxOff = Math.max(0, body.length - win)
  const off = Math.max(0, Math.min(maxOff, num(offset) ? Math.round(offset) : 0))
  const visible = body.slice(off, off + win)
  const pad = padRows(win - visible.length, isDivided(rows))
  return { rows: [rows[0], ...visible, ...pad], height: H, offset: off, maxOffset: maxOff, total: body.length, win, handle, cap,
    auto: !(num(height) && height > 0), big: num(height) && height >= BIG_HEIGHT }
}
// WHY: 피드백 보기(2026-12-08 개정 1 개-5)는 좌우 구분선이 없는 한 열이라 채움 줄에도 구분선을 넣지 않는다. 넣으면 view.js 가 한 열 그림에서 « │ » 글자로 그린다.
export const isDivided = rows => rows.some(r => Array.isArray(r) && r.some(s => s && s.divider))
// WHY: 한 열 채움 줄은 빈 글자가 아니라 공백 한 칸이다(2026-12-15 사용자 보고 «피드백 상세 상태창은 가만히 있어», 진단: 넘김 모드로 그렸는데 휠 신호 0번). 빈 글자 줄은 화면 배치에서 0줄로 접혀
//   트리가 maxRows 를 넘지 못하고, 그러면 엔진이 휠을 띠에 넘기지 않는다. 두 열 그림은 구분선 요소가 높이를 줄 수로 고정해 접히지 않는다.
export const padRows = (n, divided = true) => Array.from({ length: Math.max(0, n) }, () => (divided ? [S(''), { ...SEP(), divider: true }] : [S(' ')]))

// WHY: 상한보다 큰 수를 저장해 두면 windowBand 가 그때그때의 상한(이 세션의 최대 높이)으로 자른다(개정 21).
export const BIG_HEIGHT = 10000
