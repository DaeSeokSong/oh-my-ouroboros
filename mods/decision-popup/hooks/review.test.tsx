import { expect, test } from 'claude-code/testing'
import { parseReviewStatus, releaseReviewOnClose, reviewAliveArgs, reviewCountLines, reviewMobileText, reviewWait } from './register'

// 월간 피드백 검토 물음 창(intent/2026-12-08-monthly-feedback-review.md). scripts/feedback_review.py 는 가짜 process.run 이 흉내 낸다(실제 ~/.claude 는 읽지도 쓰지도 않는다).
const SELF = '11111111-1111-4111-8111-111111111111'
const PEER = '22222222-2222-4222-8222-222222222222'
const GONE = '33333333-3333-4333-8333-333333333333'
const SERVER = '/home/test/.claude/_cache/band/server.json'
const RPANE = {
  plugin: 'decision-popup', component: 'Pane', requestId: 'feedback-review',
  props: { title: '피드백 검토', isFocused: true, bodyColumns: 100, placement: 'dock', scroll: { offset: 0, bodyRows: 30 }, view: {} },
} as const
const PENDING = { correction: 3, pattern: 1, agent: 2, other: 0, agg_rows: 4, agg_total: 17, total: 10 }

// WHY: now · seen 은 스크립트의 owner_seen 을 흉내 낸 초 값이다(beat 가 seen = now). 만료는 scripts/feedback_review.py 처럼 seen + 3600 으로 센다.
type Sim = { owner: string | null; due: boolean; claimOk: boolean; expired?: boolean; beatCode?: number; retry?: number; now?: number; seen?: number; refuse?: string[] }
function statusJson(s: Sim) {
  return JSON.stringify({ state: 'ok', source: 'file', now: 1000, last_review: 1, next_due: 2, deferred_until: null, retry_at: null, due_at: 3, remaining: -5,
    ask_at: 3, ask_remaining: s.due ? -5 : 3600, owner: s.owner, owner_at: s.owner ? 900 : null, owner_seen: s.owner ? 900 : null, phase: s.owner ? 'asking' : null,
    owner_expires_at: s.owner ? 4500 : null, owner_expired: !!s.owner && !!s.expired, retry_seconds: s.retry ?? 3600,
    due_local: '2027-01-07 14:21', ask_local: '2027-01-07 15:21', last_local: '2026-12-08 14:21', timezone: 'Asia/Seoul', pending: PENDING })
}

async function startReview($: any, on: any, sim: Sim, opts: { serverTs?: number; mobile?: boolean; openThrows?: boolean; managerIdle?: boolean; sid?: string } = {}) {
  const runs: string[][] = []
  const events: string[] = []
  const opens: any[] = []
  const closes: any[] = []
  const sent: string[] = []
  const files = new Map<string, string>([[SERVER, JSON.stringify({ ts: opts.serverTs ?? Date.now() / 1000, sessions: [
    { sid: SELF, name: '나', status: 'idle' }, { sid: PEER, name: '[Harness] Manager', status: opts.managerIdle ? 'idle' : 'busy' }, { sid: 'bad id', name: 'x', status: 'idle' }] })]])
  on('env.get', () => ({ value: '/home/test' }))
  on('session.id', () => ({ value: opts.sid ?? SELF }))
  on('fs.read', (_: unknown, e: { path: string }) => ({ value: files.get(e.path) ?? '' }))
  on('fs.write', (_: unknown, e: { path: string; text: string }) => { files.set(e.path, e.text); return { value: undefined } })
  on('tool.register', () => ({ value: { tool: 'mcp__decision-popup__ask' } }))
  on('command.register', (_: unknown, e: { name: string }) => ({ value: { command: e.name } }))
  on('ui.open', (_: unknown, e: any) => {
    if (opts.openThrows && e.id === 'feedback-review') throw new Error('no room')
    opens.push(e)
    events.push(`open:${e.id}`)

    return { value: { isPlaced: true } }
  })
  on('ui.close', (_: unknown, e: any) => { closes.push(e); return { value: undefined } })
  on('prompt.submit', (_: unknown, e: { text: string }) => { sent.push(e.text); return { text: e.text } })
  on('process.run', (_: unknown, e: { argv: string[] }) => {
    const args = e.argv.slice(3)
    runs.push(args)
    const ok = (o: Sim) => ({ value: { exitCode: 0, stdout: statusJson(o), stderr: '' } })
    if (args[0] === 'status') return ok(sim)
    events.push(`run:${args[0]}`)
    if (sim.refuse?.includes(args[0])) return { value: { exitCode: 3, stdout: '', stderr: '' } }
    if (args[0] === 'beat') {
      if (sim.beatCode) return { value: { exitCode: sim.beatCode, stdout: '', stderr: '' } }
      sim.seen = sim.now

      return ok(sim)
    }
    if (args[0] === 'claim') {
      if (!sim.claimOk) return { value: { exitCode: 3, stdout: '', stderr: '' } }
      sim.owner = args[1]
      sim.expired = false

      return ok(sim)
    }
    if (args[0] === 'defer') return ok({ ...sim, owner: null, due: false })

    return ok(sim)
  })
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  if (opts.mobile) await $.command.run({ command: 'mobile-mode', args: 'on' })

  return { runs, events, opens, closes, sent, files }
}
const reviewOpens = (opens: any[]) => opens.filter(o => o.id === 'feedback-review').length

test('parseReviewStatus: 정상 JSON 만 받고 물음 시각 · 맡은 세션 · 건수를 정화한다', () => {
  const st = parseReviewStatus(statusJson({ owner: SELF, due: true, claimOk: true }))
  expect(st?.due).toBe(true)
  expect(st?.owner).toBe(SELF)
  expect(st?.askLocal).toBe('2027-01-07 15:21')
  expect(st?.pending).toEqual({ correction: 3, pattern: 1, agent: 2, other: 0, aggRows: 4, aggTotal: 17, total: 10 })
  expect(parseReviewStatus(statusJson({ owner: SELF, due: false, claimOk: true }))?.due).toBe(false)
  expect(parseReviewStatus('{"state":null}')).toBeNull()
  expect(parseReviewStatus('garbage')).toBeNull()
  expect(parseReviewStatus(JSON.stringify({ state: 'ok', remaining: -5 }))).toBeNull()
  const odd = parseReviewStatus(JSON.stringify({ state: 'ok', ask_remaining: 5, owner: '../x', phase: 'evil', due_local: 'a\nb', pending: { correction: -1, agent: 1.5 } }))
  expect(odd?.owner).toBeNull()
  expect(odd?.phase).toBeNull()
  expect(odd?.dueLocal).toBe('a / b')
  expect(odd?.pending?.correction).toBe(0)
  expect(odd?.pending?.agent).toBe(0)
})

test('세션 id: 끝 줄바꿈 · 앞 공백이 붙은 id 는 맡은 세션으로 받지 않는다', () => {
  for (const bad of [`${SELF}\n`, ` ${SELF}`, `${SELF} `]) {
    expect(parseReviewStatus(JSON.stringify({ ...JSON.parse(statusJson({ owner: SELF, due: true, claimOk: true })), owner: bad }))?.owner).toBeNull()
  }
})

test('/feedback-review: 이 세션 id 끝에 줄바꿈이 붙어 있으면 스크립트를 부르지 않는다', async ($, on) => {
  const { runs } = await startReview($, on, { owner: null, due: true, claimOk: true }, { sid: `${SELF}\n` })
  expect((await $.command.run({ command: 'feedback-review' })).text).toContain('세션 id 를 알 수 없어')
  expect(runs.length).toBe(0)
})

test('건수 줄: 유형별 건수만 보이고 자동 집계의 횟수 합은 없으며, 모바일 글은 한 줄에 세 선택지와 미룸 명령을 싣는다', () => {
  const p = parseReviewStatus(statusJson({ owner: null, due: true, claimOk: true }))!.pending
  expect(reviewCountLines(p)).toEqual(['교정 3건 · 반복 패턴 1건 · 에이전트 신호 2건'])
  expect(reviewCountLines(null)[0]).toContain('세지 못했습니다')
  const t = reviewMobileText(parseReviewStatus(statusJson({ owner: SELF, due: true, claimOk: true }))!, SELF)
  expect(t.startsWith('[피드백 검토 물음]')).toBe(true)
  expect(t.includes('\n')).toBe(false)
  for (const s of ['교정 3건', '지금 이 세션에서 진행', '다른 세션에서 진행', '미룸', '분 · 시간 · 일 · 월', `--sid ${SELF}`]) expect(t).toContain(s)
})

test('건수 줄(2026-12-08 개정 1 개-6): 계열 건수가 오면 첫 줄에 판정 대상 · 처리됨 · 계열 밖을, 끝줄에 원인을 안 붙인 새 실패를 보이고, 없으면 유형별 건수 한 줄', () => {
  const raw = JSON.parse(statusJson({ owner: SELF, due: true, claimOk: true }))
  const st = parseReviewStatus(JSON.stringify({ ...raw, families: { targets: 4, processed: 1, unassigned: 2, unattached: 5 } }))!
  expect(st.families).toEqual({ targets: 4, processed: 1, unassigned: 2, unattached: 5 })
  expect(reviewCountLines(st.pending, st.families)).toEqual(['판정 대상 4계열 · 처리됨 1계열 · 계열 밖 후보 2건', '교정 3건 · 반복 패턴 1건 · 에이전트 신호 2건', '원인을 안 붙인 새 실패 5건'])
  const t = reviewMobileText(st, SELF)
  expect(t).toContain('판정 대상 4계열 · 처리됨 1계열')
  expect(t).toContain('원인을 안 붙인 새 실패 5건')
  expect(/자동 집계|횟수 합|17/.test(t)).toBe(false)
  expect(parseReviewStatus(JSON.stringify({ ...raw, families: null }))!.families).toBeNull()
  expect(parseReviewStatus(JSON.stringify({ ...raw, families: { targets: -1, processed: 'x' } }))!.families).toEqual({ targets: 0, processed: 0, unassigned: 0, unattached: 0 })
  expect(reviewCountLines(null, st.families)).toEqual(['판정 대상 4계열 · 처리됨 1계열 · 계열 밖 후보 2건', '대기 후보를 세지 못했습니다(후보 대장을 읽지 못함)', '원인을 안 붙인 새 실패 5건'])
})

test('/feedback-review: 시점이 지났고 맡은 세션이 없으면 살아 있는 세션 목록으로 맡은 뒤 창을 열고 건수를 보인다', async ($, on) => {
  const { runs, opens } = await startReview($, on, { owner: null, due: true, claimOk: true })
  const res = await $.command.run({ command: 'feedback-review' })
  expect(res.text).toBe('피드백 검토 창을 띄웠습니다.')
  expect(runs[1]).toEqual(['claim', SELF, '--alive', `${SELF},${PEER}`])
  expect(reviewOpens(opens)).toBe(1)
  const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /교정 3건 · 반복 패턴 1건 · 에이전트 신호 2건/ })).toBeTruthy()
  expect(await ui.find({ type: 'Text', text: /자동 집계|횟수 합/ })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /2027-01-07 14:21 \(Asia\/Seoul\)/ })).toBeTruthy()
  await ui.unmount()
})

test('/feedback-review: 사용자가 직접 부르면 매니저 세션이 쉬고 있어도 이 세션이 맡는다', async ($, on) => {
  const { runs } = await startReview($, on, { owner: null, due: true, claimOk: true }, { managerIdle: true })
  expect((await $.command.run({ command: 'feedback-review' })).text).toBe('피드백 검토 창을 띄웠습니다.')
  expect(runs[1][0]).toBe('claim')
})

test('/feedback-review: 다른 세션이 이미 맡았으면 창을 열지 않고, 물음 시각 전이면 맡으려 하지도 않는다', async ($, on) => {
  const sim = { owner: null as string | null, due: true, claimOk: false }
  const { runs, opens } = await startReview($, on, sim)
  expect((await $.command.run({ command: 'feedback-review' })).text).toContain('다른 세션이 물음을 맡았습니다')
  sim.due = false
  runs.length = 0
  expect((await $.command.run({ command: 'feedback-review' })).text).toContain('피드백 검토 시점이 아닙니다(다음 물음 2027-01-07 15:21 Asia/Seoul)')
  expect(runs.map(r => r[0])).toEqual(['status'])
  expect(reviewOpens(opens)).toBe(0)
})

test('/feedback-review: 낡은 세션 목록이면 --alive 없이 맡는다(남의 맡김을 풀지 않는다)', async ($, on) => {
  const { runs } = await startReview($, on, { owner: GONE, due: true, claimOk: true }, { serverTs: Date.now() / 1000 - 600 })
  await $.command.run({ command: 'feedback-review' })
  expect(runs[1]).toEqual(['claim', SELF])
})

test('/feedback-review: 이 세션이 넘겨받았으면(맡은 세션 = 이 세션) 맡기 없이 생존 표시만 보내고 창을 연다', async ($, on) => {
  const { runs } = await startReview($, on, { owner: SELF, due: false, claimOk: false })
  expect((await $.command.run({ command: 'feedback-review' })).text).toBe('피드백 검토 창을 띄웠습니다.')
  expect(runs.map(r => r[0])).toEqual(['status', 'beat'])
})

for (const mobile of [false, true]) {
  test(`차단 1: 넘긴 뒤 55분에 물음을 내면(${mobile ? '모바일 글' : '창'}) 그 순간 생존 표시가 가서 3600초를 물음 낸 시각부터 센다`, async ($, on) => {
    const sim: Sim = { owner: SELF, due: true, claimOk: false, now: 3300, seen: 0 }
    const { events } = await startReview($, on, sim, { mobile })
    const res = await $.command.run({ command: 'feedback-review' })
    expect(res.text.startsWith(mobile ? '[피드백 검토 물음]' : '피드백 검토 창을 띄웠습니다')).toBe(true)
    const expiresAt = (sim.seen ?? 0) + 3600
    expect(expiresAt > 3600).toBe(true)
    expect(expiresAt).toBe(3300 + 3600)
    const beat = events.indexOf('run:beat')
    expect(beat).toBeGreaterThan(-1)
    if (!mobile) expect(beat).toBeLessThan(events.indexOf('open:feedback-review'))
  })
}

test('차단 1: 물음을 내는 순간 beat 가 «맡은 세션 아님»(3)이면 창 · 글을 내지 않는다', async ($, on) => {
  const { opens } = await startReview($, on, { owner: SELF, due: true, claimOk: false, beatCode: 3 })
  expect((await $.command.run({ command: 'feedback-review' })).text).toContain('다른 세션이 물음을 맡았습니다')
  expect(reviewOpens(opens)).toBe(0)
})

for (const [label, key, cmd] of [['미룸', 'rv-defer-ok', 'defer'], ['다른 세션', 'rv-to-0', 'assign'], ['지금 진행', 'rv-now', 'start']] as const) {
  test(`차단 2: 옛 창의 «${label}» 이 3 을 받으면 release 없이 창을 닫는다`, async ($, on) => {
    const sim: Sim = { owner: SELF, due: true, claimOk: true }
    const { runs, closes, sent } = await startReview($, on, sim)
    await $.command.run({ command: 'feedback-review' })
    sim.refuse = [cmd]
    const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
    if (key === 'rv-defer-ok') await ui.press({ key: 'rv-defer' })
    if (key === 'rv-to-0') await ui.press({ key: 'rv-other' })
    await ui.press({ key })
    await ui.unmount()
    expect(runs[runs.length - 1][0]).toBe(cmd)
    expect(runs.some(r => r[0] === 'release')).toBe(false)
    expect(closes.some(c => c.id === 'feedback-review')).toBe(true)
    expect(sent.length).toBe(0)
    const ui2 = await $.ui.mount({ ...RPANE, surface: 'terminal' })
    expect(await ui2.find({ type: 'Text', text: /열려 있는 피드백 검토 물음이 없습니다/ })).toBeTruthy()
    await ui2.unmount()
  })
}

test('/feedback-review: 답이 오지 않은 결정 팝업이 있으면 스크립트를 부르지 않고 돌아간다', async ($, on) => {
  const { runs } = await startReview($, on, { owner: null, due: true, claimOk: true })
  await $.tool.call({ tool: 'mcp__decision-popup__ask', title: '열린 팝업', items: [{ id: 'Q1', title: 't', prior: '없음', scenario: 's', options: [{ label: '가', example: 'e' }, { label: '나', example: 'e' }] }] })
  expect((await $.command.run({ command: 'feedback-review' })).text).toContain('결정 팝업 · 양식이 있어')
  expect(runs.length).toBe(0)
})

test('/feedback-review: 모바일 모드면 창 대신 물음 글 한 줄을 출력으로 돌려준다(글 넣기는 띠가 한다)', async ($, on) => {
  const { opens, sent } = await startReview($, on, { owner: null, due: true, claimOk: true }, { mobile: true })
  const res = await $.command.run({ command: 'feedback-review' })
  expect(res.text.startsWith('[피드백 검토 물음]')).toBe(true)
  expect(res.text).toContain('교정 3건')
  expect(reviewOpens(opens)).toBe(0)
  expect(sent.length).toBe(0)
})

test('생존 표시: 창이 열려 있을 때만 beat 를 부르고, 창이 없으면(모바일 · 닫힘) 아무것도 하지 않는다', async ($, on) => {
  const { runs } = await startReview($, on, { owner: SELF, due: true, claimOk: true })
  expect((await $.command.run({ command: 'feedback-review', args: 'beat' })).text).toContain('열린 창이 없어')
  expect(runs.length).toBe(0)
  await $.command.run({ command: 'feedback-review' })
  runs.length = 0
  expect((await $.command.run({ command: 'feedback-review', args: 'beat' })).text).toContain('창이 열려 있음을 알렸습니다')
  expect(runs).toEqual([['beat', SELF]])
})

test('생존 표시: beat 가 «맡은 세션 아님»(3)이면 옛 창을 release 없이 닫고 창 기억을 지운다', async ($, on) => {
  const sim: Sim = { owner: SELF, due: true, claimOk: true }
  const { runs, closes } = await startReview($, on, sim)
  await $.command.run({ command: 'feedback-review' })
  sim.beatCode = 3
  runs.length = 0
  expect((await $.command.run({ command: 'feedback-review', args: 'beat' })).text).toContain('이 창을 닫았습니다')
  expect(runs).toEqual([['beat', SELF]])
  expect(closes.some(c => c.id === 'feedback-review')).toBe(true)
  const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /열려 있는 피드백 검토 물음이 없습니다/ })).toBeTruthy()
  await ui.unmount()
  runs.length = 0
  await $.command.run({ command: 'feedback-review', args: 'beat' })
  expect(runs.length).toBe(0)
})

test('창: «지금 이 세션에서 진행» 은 start 뒤 세션에 월간 보고 시작 글을 넣는다', async ($, on) => {
  const { runs, sent } = await startReview($, on, { owner: SELF, due: true, claimOk: true })
  await $.command.run({ command: 'feedback-review' })
  const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  await ui.press({ key: 'rv-now' })
  await ui.unmount()
  expect(runs[runs.length - 1]).toEqual(['start', SELF])
  expect(sent.length).toBe(1)
  expect(sent[0]).toContain('/learn-from-feedback 의 «월간 보고»')
})

test('창: «다른 세션에서 진행» 은 이 세션을 뺀 목록을 보이고 고른 세션에 넘긴다', async ($, on) => {
  const { runs, sent } = await startReview($, on, { owner: SELF, due: true, claimOk: true })
  await $.command.run({ command: 'feedback-review' })
  const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  await ui.press({ key: 'rv-other' })
  expect(await ui.find({ type: 'Text', text: /\[Harness\] Manager · 22222222 · busy/ })).toBeTruthy()
  expect(await ui.find({ key: 'rv-to-1' })).toBeFalsy()
  await ui.press({ key: 'rv-to-0' })
  await ui.unmount()
  expect(runs[runs.length - 1]).toEqual(['assign', SELF, PEER])
  expect(sent.length).toBe(0)
})

test('창: «미룸» 은 단위와 수량을 고르면 defer <수량> <단위> --sid <이 세션> 을 부르고, 수량은 단위의 한도 안에 머문다', async ($, on) => {
  const { runs } = await startReview($, on, { owner: SELF, due: true, claimOk: true })
  await $.command.run({ command: 'feedback-review' })
  const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  await ui.press({ key: 'rv-defer' })
  await ui.press({ key: 'rv-unit-hour' })
  await ui.press({ key: 'rv-plus' })
  await ui.press({ key: 'rv-plus' })
  await ui.press({ key: 'rv-minus' })
  await ui.press({ key: 'rv-defer-ok' })
  expect(runs[runs.length - 1]).toEqual(['defer', '2', 'hour', '--sid', SELF])
  await ui.unmount()
  await $.command.run({ command: 'feedback-review' })
  const ui2 = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  await ui2.press({ key: 'rv-defer' })
  await ui2.press({ key: 'rv-unit-month' })
  for (let i = 0; i < 15; i++) await ui2.press({ key: 'rv-plus' })
  await ui2.press({ key: 'rv-minus' })
  await ui2.press({ key: 'rv-minus' })
  for (let i = 0; i < 5; i++) await ui2.press({ key: 'rv-minus' })
  await ui2.press({ key: 'rv-unit-minute' })
  await ui2.press({ key: 'rv-defer-ok' })
  await ui2.unmount()
  expect(runs[runs.length - 1]).toEqual(['defer', '5', 'minute', '--sid', SELF])
})

test('/feedback-review: 이 세션의 맡김이 만료됐으면 다시 claim 하고, 창이 열려 있으면 고르던 미룸 값을 그대로 둔다', async ($, on) => {
  const sim: Sim = { owner: SELF, due: true, claimOk: true }
  const { runs } = await startReview($, on, sim)
  await $.command.run({ command: 'feedback-review' })
  const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  await ui.press({ key: 'rv-defer' })
  await ui.press({ key: 'rv-unit-hour' })
  await ui.press({ key: 'rv-plus' })
  await ui.unmount()
  sim.expired = true
  runs.length = 0
  expect((await $.command.run({ command: 'feedback-review' })).text).toBe('피드백 검토 창을 띄웠습니다.')
  expect(runs.map(r => r[0])).toEqual(['status', 'claim', 'beat'])
  const ui2 = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  await ui2.press({ key: 'rv-defer-ok' })
  await ui2.unmount()
  expect(runs[runs.length - 1]).toEqual(['defer', '2', 'hour', '--sid', SELF])
})

test('/feedback-review: 창을 띄우지 못하면 맡김을 푼다(release)', async ($, on) => {
  const { runs } = await startReview($, on, { owner: SELF, due: true, claimOk: true }, { openThrows: true })
  expect((await $.command.run({ command: 'feedback-review' })).text).toContain('창을 띄우지 못해 맡김을 풀었습니다')
  expect(runs[runs.length - 1]).toEqual(['release', SELF])
})

test('창 닫힘: 어느 출처로 닫혀도 창 기억을 지우고, 사람이 닫았을 때만 release 를 부른다', async () => {
  let open = false
  const calls: string[] = []
  const d = { isOpen: async () => open, clear: async () => { calls.push('clear'); open = false }, release: async () => { calls.push('release') } }
  expect(await releaseReviewOnClose(d, 'feedback-review', 'person')).toBe(false)
  open = true
  expect(await releaseReviewOnClose(d, 'decision', 'person')).toBe(false)
  expect(calls).toEqual([])
  expect(await releaseReviewOnClose(d, 'feedback-review', 'plugin')).toBe(false)
  expect(calls).toEqual(['clear'])
  open = true
  expect(await releaseReviewOnClose(d, 'feedback-review', 'person')).toBe(true)
  expect(calls).toEqual(['clear', 'clear', 'release'])
  expect(await releaseReviewOnClose(d, 'feedback-review', 'person')).toBe(false)
})

test('창 안내: 다시 묻는 간격은 status 의 retry_seconds 로 보인다(3600 이 아닌 값도)', async ($, on) => {
  await startReview($, on, { owner: SELF, due: true, claimOk: true, retry: 1800 })
  await $.command.run({ command: 'feedback-review' })
  const ui = await $.ui.mount({ ...RPANE, surface: 'terminal' })
  expect(await ui.find({ type: 'Text', text: /Esc 로 닫으면 맡김을 풀고 30분 뒤에 다시 묻습니다/ })).toBeTruthy()
  await ui.unmount()
  expect(reviewWait(3600)).toBe('1시간')
  expect(reviewWait(7200)).toBe('2시간')
  expect(reviewWait(90)).toBe('2분')
  expect(reviewWait(0)).toBe('잠시')
})

test('생존 목록: 40개를 넘어도 자르지 않고, 200개를 넘거나 없으면 --alive 없이 맡는다', () => {
  const many = (n: number) => Array.from({ length: n }, (_, i) => ({ sid: `${String(i).padStart(8, '0')}-0000-4000-8000-000000000000`, name: '', status: 'idle' }))
  const a = reviewAliveArgs(many(41))
  expect(a[0]).toBe('--alive')
  expect(a[1].split(',').length).toBe(41)
  expect(reviewAliveArgs(many(201))).toEqual([])
  expect(reviewAliveArgs([])).toEqual([])
  expect(reviewAliveArgs(null)).toEqual([])
})

// REF: intent/2026-10-29-mobile-choice-mode.md 개정 2(2026-12-08): 켜는 순간 열린 피드백 검토 창을 release 없이 닫고, 창의 상태로 만든 모바일 물음 글을 명령이 끝난 뒤 넣는다.
for (const [name, run] of [['직접 친 명령', { command: 'mobile-mode', args: 'on', origin: { kind: 'composer' } }], ['띠 버튼', { command: 'mobile-mode' }]] as const) {
  test(`모바일로 켤 때 닫기(${name}): 열린 피드백 검토 창을 release 없이 닫고 모바일 물음 글을 한 번 넣는다`, async ($, on) => {
    const { runs, closes, sent } = await startReview($, on, { owner: null, due: true, claimOk: true })
    expect((await $.command.run({ command: 'feedback-review' })).text).toBe('피드백 검토 창을 띄웠습니다.')
    runs.length = 0
    expect((await $.command.run(run as any)).text).toBe('모바일 모드를 켰습니다.')
    expect(closes.map(c => c.id)).toEqual(['feedback-review'])
    expect(runs.some(r => r[0] === 'release')).toBe(false)
    await new Promise(r => setTimeout(r, 50))
    expect(sent.length).toBe(1)
    expect(sent[0]).toBe(reviewMobileText(parseReviewStatus(statusJson({ owner: SELF, due: true, claimOk: true }))!, SELF))
    expect((await $.command.run({ command: 'feedback-review', args: 'beat' })).text).toContain('열린 창이 없어')   // 창 기억도 지웠다
  })
}
