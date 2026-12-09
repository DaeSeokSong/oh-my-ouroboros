import { expect, mock, test } from 'claude-code/testing'
import { lineWidth } from '../hooks/band/width.js'
import { buildBand } from '../hooks/band/model.js'
import { MANAGER, REVIEW_ASK_HEAD, REVIEW_BEAT_ARG, REVIEW_OPENED, isNoState, parseReview, reviewLabel, shouldAsk } from '../hooks/band/review.js'

// 월간 피드백 검토 칸 · 물음 차례(intent/2026-12-08-monthly-feedback-review.md). 상태 스크립트(scripts/feedback_review.py)는 가짜 process.run 이 흉내 내고,
// 실제 ~/.claude 의 _usage · _cache 는 읽지도 쓰지도 않는다(가짜 fs).
const NOW = Date.UTC(2026, 11, 8, 5, 0, 0)
const S = Math.floor(NOW / 1000)
const DAY = 86400
const SELF = '0c7530cd-4cc9-47a1-9df0-ab9103f6e70d'
const PEER = '22222222-2222-4222-8222-222222222222'
const MGR = '33333333-3333-4333-8333-333333333333'
// WHY: 시험의 만료 시각은 스크립트 기본값(asking 은 owner_seen + 3600초, running 은 owner_at + 86400초, scripts/feedback_review.py)을 흉내 낸 것이다. mod 는 이 수를 모르고 status 가 준 시각만 쓴다.
function st(o: Record<string, any> = {}) {
  const b = { state: 'ok', source: 'file', due_at: S + 30 * DAY, owner: null, owner_at: null, phase: null, ...o }
  const seen = b.owner_seen ?? b.owner_at
  const exp = b.owner && Number.isInteger(b.owner_at) ? (b.phase === 'running' ? b.owner_at + DAY : seen + 3600) : null
  return JSON.stringify({ owner_expires_at: exp, ask_at: b.due_at, ...b })
}
const label = (dueAt: number, now = NOW) => reviewLabel(parseReview(st({ due_at: dueAt })), now)?.text

test('칸 글자: 일과 시간, 1시간 미만은 분(1분 미만도 1분), 지나면 «시점»', () => {
  expect(label(S + 30 * DAY - 60)).toBe('피드백 검토 29일 23시간 후')
  expect(label(S + DAY + 1800)).toBe('피드백 검토 1일 0시간 후')
  expect(label(S + DAY - 1)).toBe('피드백 검토 23시간 후')
  expect(label(S + 3600)).toBe('피드백 검토 1시간 후')
  expect(label(S + 3599)).toBe('피드백 검토 59분 후')
  expect(label(S + 30)).toBe('피드백 검토 1분 후')
  expect(label(S)).toBe('피드백 검토 시점')
  expect(label(S - 5 * DAY)).toBe('피드백 검토 시점')
  expect(reviewLabel(parseReview(st({ due_at: S - 1 })), NOW)?.tone).toBe('warn')
  expect(reviewLabel(parseReview(st()), NOW)?.tone).toBe('dim')
})

test('칸 글자: 미룬 시각은 due_at 으로 오고, 닫은 뒤 쉬는 시각(ask_at)은 칸 글자를 바꾸지 않는다', () => {
  expect(reviewLabel(parseReview(st({ due_at: S + 2 * 3600 + 120, deferred_until: S + 2 * 3600 + 120 })), NOW)?.text).toBe('피드백 검토 2시간 후')
  expect(reviewLabel(parseReview(st({ due_at: S - DAY, ask_at: S + 3000, retry_at: S + 3000 })), NOW)?.text).toBe('피드백 검토 시점')
})

test('상태 없음 · 깨진 상태 · 이상한 값이면 칸을 숨긴다', () => {
  for (const t of ['', 'garbage', '{"state":null,"reason":"no-state"}', st({ due_at: -1 }), st({ due_at: 1.5 }), st({ due_at: '1' }),
    st({ owner: '../x', owner_at: S, phase: 'asking' }), st({ owner: SELF, owner_at: null, phase: 'asking' }), st({ phase: 'evil' }), '[1]',
    st({ ask_at: null }), st({ source: 'other' }), st({ owner: SELF, owner_at: S, phase: 'asking', owner_expires_at: null }), st({ owner_expires_at: S }),
    st({ owner: `${SELF}\n`, owner_at: S, phase: 'asking' }), st({ owner: ` ${SELF}`, owner_at: S, phase: 'asking' })]) {
    expect(parseReview(t)).toBeNull()
    expect(reviewLabel(parseReview(t), NOW)).toBeNull()
  }
})

test('isNoState: «상태 없음» JSON 만 참이고 빈 출력 · 깨진 출력 · 정상 상태는 거짓', () => {
  expect(isNoState('{"state": null, "reason": "no-state"}')).toBe(true)
  for (const t of ['', 'Traceback', st(), '[]', 'null']) expect(isNoState(t)).toBe(false)
})

const sess = (sid: string, name: string, status = 'idle') => ({ sid, name, status })
const due = parseReview(st({ due_at: S - 10 }))
const ask = (o: Record<string, unknown>) => shouldAsk({ review: due, sessions: [sess(SELF, '나'), sess(PEER, '남')], selfSid: SELF, selfIdle: true, shownAt: null, nowMs: NOW, ...o })

test('차례: 매니저 세션이 있으면 그 세션만(작업 중이면 쉴 때까지 아무도), 없으면 쉬는 세션이 나서고, 시점 전 · 작업 중이면 아무도 나서지 않는다', () => {
  expect(ask({})).toBe(true)
  expect(ask({ sessions: [sess(SELF, '나'), sess(MGR, MANAGER)] })).toBe(false)
  expect(ask({ sessions: [sess(SELF, MANAGER), sess(PEER, '남')] })).toBe(true)
  expect(ask({ sessions: [sess(SELF, '나'), sess(MGR, MANAGER, 'busy')] })).toBe(false)
  expect(ask({ review: parseReview(st({ due_at: S - 30 * DAY })), sessions: [sess(SELF, '나'), sess(MGR, MANAGER, 'busy')] })).toBe(false)
  expect(ask({ selfIdle: false })).toBe(false)
  expect(ask({ review: parseReview(st({ due_at: S + 60 })) })).toBe(false)
  expect(ask({ sessions: null })).toBe(false)
  expect(ask({ sessions: [sess(PEER, '남')] })).toBe(false)
  expect(ask({ selfSid: 'not-a-sid' })).toBe(false)
  expect(ask({ selfSid: `${SELF}\n` })).toBe(false)
})

test('차례: 닫은 뒤 쉬는 시각(ask_at) 전에는 아무도 묻지 않고 그 뒤에는 다시 묻는다', () => {
  const r = (askAt: number) => parseReview(st({ due_at: S - DAY, ask_at: askAt, retry_at: askAt }))
  expect(ask({ review: r(S + 3600) })).toBe(false)
  expect(ask({ review: r(S + 1) })).toBe(false)
  expect(ask({ review: r(S) })).toBe(true)
})

test('차례: 살아 있는 세션이 맡았으면 그 세션만(받은 뒤 한 번), 맡은 세션이 목록에 없으면 선점이 풀린 것으로 본다', () => {
  const held = (owner: string, phase = 'asking') => parseReview(st({ due_at: S - 10, owner, owner_at: S - 5, phase }))
  expect(ask({ review: held(PEER) })).toBe(false)
  expect(ask({ review: held(SELF) })).toBe(true)
  expect(ask({ review: held(SELF), shownAt: S - 5 })).toBe(false)
  expect(ask({ review: held(SELF, 'running') })).toBe(false)
  expect(ask({ review: held(MGR) })).toBe(true)
  expect(ask({ review: held(MGR), sessions: [sess(SELF, '나'), sess(PEER, MANAGER)] })).toBe(false)
})

test('차례: asking 은 마지막 생존 표시 + 3600초, running 은 시작 + 86400초 뒤에 맡김이 없는 것으로 본다', () => {
  const asking = (seenAge: number) => parseReview(st({ due_at: S - 60, owner: PEER, owner_at: S - 2 * 3600, owner_seen: S - seenAge, phase: 'asking' }))
  expect(ask({ review: asking(600) })).toBe(false)
  expect(ask({ review: asking(3600 - 30) })).toBe(false)
  expect(ask({ review: asking(3600) })).toBe(true)
  const running = (age: number) => parseReview(st({ due_at: S - 60, owner: PEER, owner_at: S - age, phase: 'running' }))
  expect(ask({ review: running(DAY - 30) })).toBe(false)
  expect(ask({ review: running(DAY) })).toBe(true)
  expect(ask({ review: running(DAY + 30), sessions: [sess(SELF, '나'), sess(PEER, '남'), sess(MGR, MANAGER)] })).toBe(false)
  const mine = (age: number) => parseReview(st({ due_at: S - 60, owner: SELF, owner_at: S - age, phase: 'asking' }))
  expect(ask({ review: mine(3600 - 30), shownAt: S - (3600 - 30) })).toBe(false)
  expect(ask({ review: mine(3600 + 30), shownAt: S - (3600 + 30) })).toBe(true)
})

test('두 mod 를 잇는 문구: 띠가 쓰는 상수가 비어 있지 않다(결정 팝업과의 대조는 scripts/tests/test_feedback_review.py)', () => {
  expect(REVIEW_OPENED.length).toBeGreaterThan(0)
  expect(REVIEW_ASK_HEAD.startsWith('[')).toBe(true)
  expect(REVIEW_BEAT_ARG).toBe('beat')
})

test('buildBand: 접힌 띠는 서버 줄 뒤 남는 자리에만 칸을 붙이고, 모자라면 빼서 다른 칸을 밀어내지 않는다', () => {
  const base = { work: null, server: null, selfSid: 'x', expanded: false }
  const rv = { text: '피드백 검토 29일 23시간 후', tone: 'dim' }
  const wide = buildBand({ ...base, columns: 200, review: rv })
  expect(wide.length).toBe(2)
  expect(wide[1].map(s => s.text).join('')).toContain(' │ 피드백 검토 29일 23시간 후')
  expect(wide[0]).toEqual(buildBand({ ...base, columns: 200 })[0])
  for (const columns of [30, 44, 54]) {
    const narrow = buildBand({ ...base, columns, review: rv })
    expect(narrow).toEqual(buildBand({ ...base, columns }))
    expect(lineWidth(narrow[1])).toBeLessThanOrEqual(columns - 4)
  }
  expect(buildBand({ ...base, columns: 200, review: null })).toEqual(buildBand({ ...base, columns: 200 }))
})

test('buildBand: 펼친 보기는 서버 쪽 칸 끝에 칸을 두고, 없으면 종전과 같다', () => {
  const ex = { work: null, server: null, selfSid: 'x', expanded: true, columns: 120 }
  const rv = { text: '피드백 검토 시점', tone: 'warn' }
  const rows = buildBand({ ...ex, review: rv })
  expect(rows.some(r => r.some(s => s.text === '피드백 검토 시점' && s.tone === 'warn'))).toBe(true)
  expect(buildBand({ ...ex, review: null })).toEqual(buildBand(ex))
})

// ---- register.js 배선: 상태 파일 시각이 바뀔 때만 status 를 부르고, 차례가 오면 /feedback-review 를, 창을 띄운 뒤에는 10분마다 생존 표시를 부른다 ----
const HOME = '/home/user'
const STATE = `${HOME}/.claude/_usage/feedback-review.json`
const SITE = {
  plugin: 'harness-mod', component: 'AbovePrompt', requestId: 'band', viewport: { columns: 200, rows: 40 },
  props: { hasSurvey: false, isWorking: false, maxRows: 30, bodyColumns: 200, scroll: { offset: 0, bodyRows: 29 }, view: {} },
} as const
type Sim = { status: string; mtime: number; exists: boolean; afterCommand?: string | ((n: number) => string); commandText?: string; fail?: { code: number; out: string }; afterInit?: string
  onBeat?: (n: number) => string }
type Log = { status: number; init: number; commands: number; beats: number; submits: string[] }
const newLog = (): Log => ({ status: 0, init: 0, commands: 0, beats: 0, submits: [] })
function stubs(on, sim: Sim, sessions: object[], log: Log) {
  const clock = mock.clock(on, { now: Date.now() })
  const server = JSON.stringify({ ts: Date.now() / 1000, sessions })
  on('store.get', () => ({ value: undefined }))
  on('store.set', () => ({ value: undefined }))
  on('session.start', () => ({ cwd: '/work' }))
  on('command.register', () => ({ value: undefined }))
  on('session.surfaces', () => ({ value: ['terminal'] }))
  on('env.get', (_$, e) => ({ value: (e.name === 'HOME' || e.key === 'HOME') ? HOME : undefined }))
  on('session.id', () => ({ value: SELF }))
  on('session.cwd', () => ({ value: '/work' }))
  on('fs.stat', (_$, e) => {
    if (e.path !== STATE || !sim.exists) throw new Error('ENOENT')
    return { value: { kind: 'file', size: 100, mtimeMs: sim.mtime, isLink: false } }
  })
  on('fs.read', (_$, e) => {
    if (e.path === `${HOME}/.claude/_cache/band/server.json`) return { value: server }
    throw new Error('ENOENT')
  })
  on('fs.write', () => ({ value: undefined }))
  on('process.run', (_$, e) => {
    if (!e.argv.some(a => String(a).endsWith('feedback_review.py'))) return { value: { exitCode: 1, stdout: '', stderr: '' } }
    const cmd = e.argv[e.argv.length - 1]
    if (cmd === 'init') {
      log.init++
      if (sim.afterInit) { sim.status = sim.afterInit; sim.mtime++ }
      return { value: { exitCode: 0, stdout: sim.status, stderr: '' } }
    }
    log.status++
    return { value: sim.fail ? { exitCode: sim.fail.code, stdout: sim.fail.out, stderr: '' } : { exitCode: 0, stdout: sim.status, stderr: '' } }
  })
  on('command.run', (_$, e) => {
    if (e.command !== 'feedback-review') return {}
    if (e.args === 'beat') {
      log.beats++
      if (sim.onBeat) { sim.status = sim.onBeat(log.beats); sim.mtime++ }
      return { text: '피드백 검토: 창이 열려 있음을 알렸습니다.' }
    }
    log.commands++
    if (sim.afterCommand) { sim.status = typeof sim.afterCommand === 'function' ? sim.afterCommand(log.commands) : sim.afterCommand; sim.mtime++ }
    return { text: sim.commandText ?? '피드백 검토 창을 띄웠습니다.' }
  })
  on('prompt.submit', (_$, e) => { log.submits.push(e.text); return { text: e.text } })
  on('ui.render', () => ({ type: 'Text', props: {}, children: ['drawn by Claude Code'] }))
  return clock
}
const settle = async (clock) => { for (let i = 0; i < 20; i++) { await clock.settle(); await new Promise(r => setTimeout(r, 1)) } }
const begin = async ($, clock) => { await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work' }); await settle(clock) }
const ticks = async (clock, n) => { for (let i = 0; i < n; i++) { await clock.advance(5000); await settle(clock) } }
const nowS = () => Math.floor(Date.now() / 1000)
const mineAsking = () => st({ due_at: nowS() - 60, owner: SELF, owner_at: nowS(), phase: 'asking' })

test('배선: 남은 시간이 띠에 보이고, 파일 시각이 그대로면 status 를 다시 부르지 않는다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: st({ due_at: nowS() + 3 * DAY + 7200 }), mtime: 1, exists: true }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /피드백 검토 3일 [12]시간 후/ })).toBeDefined()
  await ticks(clock, 4)
  expect(log.status).toBe(1)
  sim.mtime = 2
  sim.status = st({ due_at: nowS() + 600 })
  await ticks(clock, 1)
  expect(log.status).toBe(2)
  expect(await ui.find({ type: 'Text', text: /피드백 검토 (9|10)분 후/ })).toBeDefined()
  expect(log.commands).toBe(0)
  await ui.unmount()
})

test('배선: 마커로 읽히면 init 으로 굳힌 뒤 다시 읽는다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: st({ source: 'marker', due_at: nowS() + 5 * DAY }), mtime: 1, exists: true, afterInit: st({ due_at: nowS() + 5 * DAY }) }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  expect(log.init).toBe(1)
  expect(log.status).toBe(2)
  await ticks(clock, 3)
  expect(log.init).toBe(1)
})

test('배선: 파일 시각이 그대로여도 10분이 지나면 status 를 한 번 다시 부른다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: st({ due_at: nowS() + 3 * DAY }), mtime: 1, exists: true }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  await clock.advance(590000)
  await settle(clock)
  expect(log.status).toBe(1)
  await clock.advance(20000)
  await settle(clock)
  expect(log.status).toBe(2)
  await ticks(clock, 4)
  expect(log.status).toBe(2)
})

for (const fail of [{ code: 124, out: '' }, { code: 2, out: 'python3: can\'t open file' }, { code: 0, out: 'garbage' }]) {
  test(`배선: status 가 실패하면(종료 ${fail.code}) 직전 칸을 두고 다음 주기에 다시 읽는다`, async ($, on) => {
    const log = newLog()
    const sim: Sim = { status: st({ due_at: nowS() + 3 * DAY + 7200 }), mtime: 1, exists: true }
    const clock = stubs(on, sim, [sess(SELF, '나')], log)
    await begin($, clock)
    const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
    sim.fail = fail
    sim.mtime = 2
    await ticks(clock, 1)
    expect(log.status).toBe(2)
    expect(await ui.find({ type: 'Text', text: /피드백 검토 3일 [12]시간 후/ })).toBeDefined()
    await ticks(clock, 1)
    expect(log.status).toBe(3)
    sim.fail = undefined
    sim.status = st({ due_at: nowS() + 600 })
    await ticks(clock, 1)
    expect(await ui.find({ type: 'Text', text: /피드백 검토 (9|10)분 후/ })).toBeDefined()
    await ticks(clock, 2)
    expect(log.status).toBe(4)
    await ui.unmount()
  })
}

test('배선: «상태 없음» JSON 의 종료 2 면 칸을 숨기고 다시 부르지 않는다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: st({ due_at: nowS() + 3 * DAY }), mtime: 1, exists: true }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
  sim.fail = { code: 2, out: '{"state": null, "reason": "broken"}' }
  sim.mtime = 2
  await ticks(clock, 1)
  expect(await ui.find({ type: 'Text', text: /피드백 검토/ })).toBeUndefined()
  await ticks(clock, 2)
  expect(log.status).toBe(2)
  await ui.unmount()
})

test('배선: 상태 파일 · 마커가 없으면 스크립트를 부르지 않고 칸도 없다', async ($, on) => {
  const log = newLog()
  const clock = stubs(on, { status: '', mtime: 1, exists: false }, [sess(SELF, '나')], log)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
  await ticks(clock, 2)
  expect(log.status).toBe(0)
  expect(await ui.find({ type: 'Text', text: /피드백 검토/ })).toBeUndefined()
  await ui.unmount()
})

test('배선: 시점이 지났고 매니저가 없으면 쉬는 이 세션이 한 번 나서고, 맡은 뒤에는 다시 부르지 않는다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: st({ due_at: nowS() - 60 }), mtime: 1, exists: true, afterCommand: mineAsking() }
  const clock = stubs(on, sim, [sess(SELF, '나'), sess(PEER, '남')], log)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
  await ticks(clock, 3)
  expect(log.commands).toBe(1)
  expect(log.submits.length).toBe(0)
  expect(await ui.find({ type: 'Text', text: /피드백 검토 시점/ })).toBeDefined()
  await ui.unmount()
})

test('배선: 창을 띄운 뒤에는 10분마다 생존 표시(beat)를 부르고, 2시간 동안 다시 나서지 않는다', { timeoutMs: 60000 }, async ($, on) => {
  const log = newLog()
  const t0 = nowS()
  const sim: Sim = { status: st({ due_at: t0 - 60 }), mtime: 1, exists: true, afterCommand: st({ due_at: t0 - 60, owner: SELF, owner_at: t0, phase: 'asking' }),
    onBeat: n => st({ due_at: t0 - 60, owner: SELF, owner_at: t0, owner_seen: t0 + 600 * n, phase: 'asking' }) }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  await ticks(clock, 2)
  expect(log.commands).toBe(1)
  expect(log.beats).toBe(0)
  await clock.advance(600000)
  await settle(clock)
  expect(log.beats).toBe(1)
  for (let i = 0; i < 11; i++) { await clock.advance(600000); await settle(clock) }
  expect(log.beats).toBe(12)
  expect(log.commands).toBe(1)
})

test('배선: 맡김이 다른 세션으로 가면 옛 창을 닫으라고 한 번 부르고 생존 표시를 멈춘다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: st({ due_at: nowS() - 60 }), mtime: 1, exists: true, afterCommand: mineAsking() }
  const clock = stubs(on, sim, [sess(SELF, '나'), sess(PEER, '남')], log)
  await begin($, clock)
  await ticks(clock, 2)
  expect(log.commands).toBe(1)
  sim.status = st({ due_at: nowS() - 60, owner: PEER, owner_at: nowS(), phase: 'asking' })
  sim.mtime++
  await ticks(clock, 2)
  expect(log.beats).toBe(1)
  await clock.advance(1200000)
  await settle(clock)
  expect(log.beats).toBe(1)
  expect(log.commands).toBe(1)
})

test('차단 2: 띠가 띄운 기록이 없어도(직접 부름 · 띠 다시 시작) 이 세션이 asking 을 맡았으면 10분마다 생존 표시를 보낸다', { timeoutMs: 60000 }, async ($, on) => {
  const log = newLog()
  const t0 = nowS()
  const sim: Sim = { status: st({ due_at: t0 - 60, owner: SELF, owner_at: t0, phase: 'asking' }), mtime: 1, exists: true,
    onBeat: n => st({ due_at: t0 - 60, owner: SELF, owner_at: t0, owner_seen: t0 + 600 * n, phase: 'asking' }) }
  const clock = stubs(on, sim, [sess(SELF, '나', 'busy')], log)
  await begin($, clock)
  await ticks(clock, 2)
  expect(log.beats).toBe(1)
  for (let i = 0; i < 3; i++) { await clock.advance(600000); await settle(clock) }
  expect(log.beats).toBe(4)
  expect(log.commands).toBe(0)
})

test('차단 2: 띠가 띄운 기록이 없어도 맡김이 이 세션에서 다른 세션으로 가면 옛 창을 닫으라고 한 번 부른다', { timeoutMs: 60000 }, async ($, on) => {
  const log = newLog()
  const t0 = nowS()
  const sim: Sim = { status: st({ due_at: t0 - 60, owner: SELF, owner_at: t0, phase: 'asking' }), mtime: 1, exists: true }
  const clock = stubs(on, sim, [sess(SELF, '나', 'busy'), sess(PEER, '남')], log)
  await begin($, clock)
  await ticks(clock, 2)
  const before = log.beats
  sim.status = st({ due_at: t0 - 60, owner: PEER, owner_at: t0 + 10, phase: 'asking' })
  sim.mtime++
  await ticks(clock, 2)
  expect(log.beats).toBe(before + 1)
  await clock.advance(1200000)
  await settle(clock)
  expect(log.beats).toBe(before + 1)
  expect(log.commands).toBe(0)
})

test('비용: 맡지 않은 세션은 생존 표시 · 명령을 주기마다 부르지 않는다', { timeoutMs: 60000 }, async ($, on) => {
  const log = newLog()
  const t0 = nowS()
  const clock = stubs(on, { status: st({ due_at: t0 - 60, owner: PEER, owner_at: t0, phase: 'asking' }), mtime: 1, exists: true }, [sess(SELF, '나'), sess(PEER, '남')], log)
  await begin($, clock)
  await clock.advance(1800000)
  await settle(clock)
  expect(log.beats).toBe(0)
  expect(log.commands).toBe(0)
})

for (const status of ['idle', 'busy']) {
  test(`배선: 매니저 세션이 따로 있으면(${status}) 이 세션은 나서지 않는다(시점 뒤 오래 지나도)`, async ($, on) => {
    const log = newLog()
    const clock = stubs(on, { status: st({ due_at: nowS() - 3 * DAY }), mtime: 1, exists: true }, [sess(SELF, '나'), sess(MGR, MANAGER, status)], log)
    await begin($, clock)
    await ticks(clock, 2)
    expect(log.status).toBe(1)
    expect(log.commands).toBe(0)
  })
}

test('배선: 모바일 모드의 물음 글(명령 출력)은 띠가 세션에 넣는다', async ($, on) => {
  const log = newLog()
  const text = '[피드백 검토 물음] 월간 피드백 검토 시점입니다. 쌓인 대기 후보: 교정 1건'
  const sim: Sim = { status: st({ due_at: nowS() - 60 }), mtime: 1, exists: true, commandText: text, afterCommand: mineAsking() }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  await ticks(clock, 3)
  expect(log.commands).toBe(1)
  expect(log.submits).toEqual([text])
})

test('배선: 모바일(창 없음)은 생존 표시가 맡김을 늘리지 않아 3600초 뒤 만료되고 다시 묻는다', { timeoutMs: 60000 }, async ($, on) => {
  const log = newLog()
  const t0 = nowS()
  const text = '[피드백 검토 물음] 월간 피드백 검토 시점입니다.'
  const sim: Sim = { status: st({ due_at: t0 - 60 }), mtime: 1, exists: true, commandText: text,
    afterCommand: n => st({ due_at: t0 - 60, owner: SELF, owner_at: t0 + (n - 1) * 3700, phase: 'asking' }) }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  await ticks(clock, 2)
  expect(log.commands).toBe(1)
  await clock.advance(3500000)
  await settle(clock)
  expect(log.commands).toBe(1)
  await clock.advance(200000)
  await settle(clock)
  expect(log.commands).toBe(2)
  expect(log.submits).toEqual([text, text])
})

test('배선: 명령이 못 맡았다고 돌아오면 글을 넣지 않는다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: st({ due_at: nowS() - 60 }), mtime: 1, exists: true, commandText: '피드백 검토: 다른 세션이 물음을 맡았습니다.',
    afterCommand: st({ due_at: nowS() - 60, owner: PEER, owner_at: nowS(), phase: 'asking' }) }
  const clock = stubs(on, sim, [sess(SELF, '나'), sess(PEER, '남')], log)
  await begin($, clock)
  await ticks(clock, 3)
  expect(log.commands).toBe(1)
  expect(log.submits.length).toBe(0)
  expect(log.beats).toBe(0)
})
