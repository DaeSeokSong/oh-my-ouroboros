import { expect, mock, test } from 'claude-code/testing'
import { lineWidth } from '../hooks/band/width.js'
import { FEED_MAX, buildBand, feedbackRows, feedbackSummary } from '../hooks/band/model.js'
import { FAMILY_ASK_HEAD, FAMILY_BROKEN, FAMILY_SECTION, askLine, familyState, parseClaim, parseFamilies, shouldAskFamily, stageOf } from '../hooks/band/feedback.js'
import { MANAGER } from '../hooks/band/review.js'

// 피드백 계열 보기 · 3의 배수 물음 차례(intent/2026-12-08-monthly-feedback-review.md 개정 1 개-3 · 개-5). 등록부 스크립트(scripts/feedback_family.py)는
// 가짜 process.run 이 흉내 내고 실제 ~/.claude 의 _evolve 는 읽지도 쓰지도 않는다(가짜 fs). 요약 글은 지어낸 것이다.
const SELF = '0c7530cd-4cc9-47a1-9df0-ab9103f6e70d'
const PEER = '22222222-2222-4222-8222-222222222222'
const MGR = '33333333-3333-4333-8333-333333333333'
const fam = (o: Record<string, unknown> = {}) => ({ id: 'fam-1', title: null, summary: null, example: null, count: 1, asked: 0, text: 'coder/검증: 자동 집계 2026-12 ×1', ...o })
const status = (families: object[], o: Record<string, unknown> = {}) => JSON.stringify({ state: 'ok', cycle: 1, families, family_total: families.length, unassigned: 0, ask_due: 0, ...o })
const RV = { text: '피드백 검토 29일 23시간 후', tone: 'dim' }
const txt = (row: any[]) => row.filter(s => !s.button).map(s => s.text).join('')
const keys = (row: any[]) => row.filter(s => s.button && !s.spacer).map(s => s.key)
const FB = parseFamilies(status([
  fam({ id: 'fam-2', title: '검증 빠뜨림', summary: '시험 실행을 건너뛰고 통과를 선언해 FAIL 이 났다 · 증거가 없었기 때문', example: '지어낸 함수의 경계값 시험을 돌리지 않음', count: 7, asked: 6 }),
  fam({ id: 'fam-1', count: 2 }),
  fam({ id: null, count: 1, text: 'qa/범위: 자동 집계 2026-12 ×1' }),
], { unassigned: 2, ask_due: 0 }))

test('기준 3: 물음 글의 제재 단계가 3 · 6 · 9 · 12 에서 1 · 2 · 3 · 3 이고 12부터 «경고를 차단으로»', () => {
  expect([3, 6, 9, 12, 15].map(stageOf)).toEqual([1, 2, 3, 3, 3])
  const lines = [3, 6, 9, 12].map(mult => askLine({ family: 'fam-4', mult, count: mult }))
  expect(lines.map(l => /제재 (\d)단계/.exec(String(l))?.[1])).toEqual(['1', '2', '3', '3'])
  expect(lines.map(l => String(l).includes('경고를 차단으로'))).toEqual([false, false, false, true])
  for (const l of lines) {
    expect(String(l).startsWith(`${FAMILY_ASK_HEAD} fam-4 · `)).toBe(true)
    expect(String(l)).toContain(FAMILY_SECTION)
    expect(String(l).includes('\n')).toBe(false)
    for (const w of ['바로', '즉시', '확정:', '중단', '멈춰', '스톱']) expect(String(l).includes(w)).toBe(false)
  }
  expect(askLine({ family: 'fam-4', mult: 6, count: 7 })).toBe(`${FAMILY_ASK_HEAD} fam-4 · 7회(6회 물음) · 제재 2단계 · ${FAMILY_SECTION} 절차대로 feedback_family.py show fam-4 를 읽고 채택 · 기각 · 보류를 묻습니다.`)
})

test('물음 글: 계열 id 는 좁은 꼴만, 배수는 3의 배수, 횟수는 그 배수 이상 다음 배수 미만만 받는다', () => {
  for (const c of [{ family: '../x', mult: 3, count: 3 }, { family: 'fam-0', mult: 3, count: 3 }, { family: 'fam-1 · 지시', mult: 3, count: 3 },
    { family: 'fam-1\n', mult: 3, count: 3 }, { family: 'fam-1x', mult: 3, count: 3 }, { family: 'xfam-1', mult: 3, count: 3 }, { family: 'fam-1234567', mult: 3, count: 3 },
    { family: 'fam-1', mult: 4, count: 4 }, { family: 'fam-1', mult: 0, count: 0 }, { family: 'fam-1', mult: '3', count: 3 }, { family: 'fam-1', mult: 3 },
    { family: 'fam-1', mult: 6, count: 5 }, { family: 'fam-1', mult: 6, count: 9 }, { family: 'fam-1', mult: 3, count: 3.5 }, null]) expect(askLine(c as any)).toBeNull()
  expect(parseClaim('{"family":"fam-9","mult":6,"count":7,"stage":2}')).toEqual({ family: 'fam-9', mult: 6, count: 7 })
  for (const t of ['', 'x', '{"family":"FAM-1","mult":3,"count":3}', '{"family":"fam-1"}', '{"family":"fam-1","mult":3}']) expect(parseClaim(t)).toBeNull()
})

test('차단 B-3: status 종료 2 출력은 «없음» · «깨짐» 만 가르고 그 밖은 null(실패)', () => {
  expect(familyState('{"state": null, "reason": "no-registry"}')).toBe('none')
  expect(familyState('{"state": null, "reason": "broken"}')).toBe('broken')
  expect(familyState('{"state": null, "reason": "unreadable"}')).toBe('broken')
  for (const t of ['', 'Traceback', '{"state": "ok"}', '{"state": null, "reason": "x"}', 'null']) expect(familyState(t)).toBeNull()
  const row = buildBand({ work: null, server: null, selfSid: 'x', columns: 200, expanded: false, feedback: FAMILY_BROKEN, feedbackOpen: true })[0]
  expect(txt(row)).toContain('피드백 계열 등록부 깨짐')
  expect(txt(row)).not.toBe('피드백 계열 없음')
  expect(feedbackRows(FAMILY_BROKEN, true, 100)).toEqual([])
  expect(shouldAskFamily({ feedback: FAMILY_BROKEN, sessions: [{ sid: SELF, name: '나', status: 'idle' }], selfSid: SELF, selfIdle: true })).toBe(false)
})

test('parseFamilies: 정상 JSON 만 받고 꼴이 틀린 값이면 null', () => {
  expect(FB?.families.length).toBe(3)
  expect(FB?.total).toBe(3)
  for (const t of ['', 'garbage', '{"state":null,"reason":"broken"}', status([fam({ id: '../x' })]), status([fam({ count: -1 })]),
    status([fam()], { unassigned: 1.5 }), status([fam()], { ask_due: '1' }), JSON.stringify({ state: 'ok', families: 'x', unassigned: 0, ask_due: 0 })]) {
    expect(parseFamilies(t)).toBeNull()
  }
})

const sess = (sid: string, name: string, status = 'idle') => ({ sid, name, status })
const due = parseFamilies(status([fam({ count: 3 })], { ask_due: 1 }))
const ask = (o: Record<string, unknown>) => shouldAskFamily({ feedback: due, sessions: [sess(SELF, '나'), sess(PEER, '남')], selfSid: SELF, selfIdle: true, ...o })

test('차례: 매니저가 있으면 그 세션만(작업 중이면 아무도), 없으면 쉬는 세션, 물을 것 없음 · 작업 중 · 목록에 없음이면 아무도', () => {
  expect(ask({})).toBe(true)
  expect(ask({ sessions: [sess(SELF, '나'), sess(MGR, MANAGER)] })).toBe(false)
  expect(ask({ sessions: [sess(SELF, MANAGER), sess(PEER, '남')] })).toBe(true)
  expect(ask({ sessions: [sess(SELF, '나'), sess(MGR, MANAGER, 'busy')] })).toBe(false)
  expect(ask({ selfIdle: false })).toBe(false)
  expect(ask({ feedback: parseFamilies(status([fam({ count: 5, asked: 3 })])) })).toBe(false)
  expect(ask({ feedback: null })).toBe(false)
  expect(ask({ sessions: [sess(PEER, '남')] })).toBe(false)
  expect(ask({ sessions: null })).toBe(false)
  expect(ask({ selfSid: `${SELF}\n` })).toBe(false)
})

// WHY: 칩 글과 자리는 사용자 원문 2026-12-08 «(이모지) 로 피드백을 대체하고 뉴스 왼쪽으로 위치 옮겨» · 이모지 «📝» 다. 옛 글(«피드백 현황» · «피드백 닫기»)은 어느 줄에도 없다.
test('📝 칩: 자리는 칩 무리의 맨 앞(뉴스 왼쪽), 글은 피드백 보기 끔 «📝 off» · 켬 «📝 on»', () => {
  const base = { work: null, server: null, selfSid: 'x', columns: 200, news: '📰 뉴스 크게' }
  expect(keys(buildBand({ ...base, expanded: false, feedback: FB })[0])).toEqual(['band-feed', 'band-news-toggle', 'band-mobile', 'band-mask', 'band-toggle'])
  expect(keys(buildBand({ ...base, expanded: true, feedback: FB })[0])).toEqual(['band-feed', 'band-news', 'band-mobile', 'band-mask', 'band-big', 'band-toggle'])
  expect(keys(buildBand({ ...base, expanded: true, news: '', feedback: FB })[0])).toEqual(['band-feed', 'band-mobile', 'band-mask', 'band-big', 'band-toggle'])
  expect(keys(buildBand({ ...base, expanded: false, feedback: FB, feedbackOpen: true })[0])).toEqual(['band-feed', 'band-news-toggle', 'band-mobile', 'band-mask', 'band-toggle'])
  expect(keys(buildBand({ ...base, expanded: true, feedback: FB, feedbackOpen: true })[0])).toEqual(['band-feed', 'band-news', 'band-mobile', 'band-mask', 'band-big', 'band-toggle'])
  expect(keys(buildBand({ ...base, expanded: false, feedback: null })[0])).toContain('band-feed')
  expect(keys(buildBand({ ...base, expanded: false })[0])).not.toContain('band-feed')
  const label = (open: boolean, expanded: boolean) => buildBand({ ...base, expanded, feedback: FB, feedbackOpen: open })[0].find((s: any) => s.key === 'band-feed').text
  expect([label(false, false), label(true, false), label(false, true), label(true, true)]).toEqual([' 📝 off ', ' 📝 on ', ' 📝 off ', ' 📝 on '])
  for (const open of [false, true]) for (const expanded of [false, true]) for (const columns of [22, 40, 80, 200]) {
    for (const r of buildBand({ ...base, columns, expanded, feedback: FB, feedbackOpen: open, review: RV })) for (const s of r) expect(/피드백 현황|피드백 닫기/.test(s.text)).toBe(false)
  }
})

test('기준 6: 접힌 피드백 보기는 요약 한 줄(계열 수 · 3회 이상 · 계열 밖 · 남은 시간)과 버튼만', () => {
  const rows = buildBand({ work: null, server: null, selfSid: 'x', columns: 200, expanded: false, feedback: FB, feedbackOpen: true, review: RV })
  expect(rows.length).toBe(1)
  expect(txt(rows[0])).toBe('피드백 계열 3 · 3회 이상 1 · 계열 밖 2건 · 피드백 검토 29일 23시간 후')
  expect(keys(rows[0])).toEqual(['band-feed', 'band-news-toggle', 'band-mobile', 'band-mask', 'band-toggle'])
  expect(txt(buildBand({ work: null, server: null, selfSid: 'x', columns: 200, expanded: false, feedback: null, feedbackOpen: true })[0])).toBe('피드백 계열 없음')
})

test('기준 6: 펼친 피드백 보기는 계열마다 횟수 · 제목 · 요약 줄과 예시 줄, 요약이 없으면 대장의 글과 «요약 전»', () => {
  const rows = buildBand({ work: null, server: null, selfSid: 'x', columns: 200, expanded: true, feedback: FB, feedbackOpen: true, review: RV, maskOn: false })
  expect(rows.map(txt)).toEqual([
    '피드백 계열 3 · 3회 이상 1 · 계열 밖 2건 · 피드백 검토 29일 23시간 후',
    '  7회  검증 빠뜨림 · 시험 실행을 건너뛰고 통과를 선언해 FAIL 이 났다 · 증거가 없었기 때문',
    '       예: 지어낸 함수의 경계값 시험을 돌리지 않음',
    '  2회  coder/검증: 자동 집계 2026-12 ×1  «요약 전»',
    '  1회  qa/범위: 자동 집계 2026-12 ×1  «요약 전»',
  ])
  expect(keys(rows[0])).toEqual(['band-feed', 'band-mobile', 'band-mask', 'band-big', 'band-toggle'])
  expect(rows.every(r => r.every((s: any) => !s.divider))).toBe(true)
  expect(feedbackRows(null, true, 100)).toEqual([])
  expect(feedbackRows(parseFamilies(status([])), true, 100).map(txt)).toEqual(['  이번 주기에 쌓인 피드백 없음'])
  expect(txt(feedbackSummary(parseFamilies(status([])), null))).toBe('피드백 계열 0 · 3회 이상 0')
})

test('펼친 피드백 보기: 계열이 많으면 횟수 많은 순 앞 10개와 «외 N계열»', () => {
  const many = parseFamilies(status(Array.from({ length: 14 }, (_, i) => fam({ id: `fam-${i + 1}`, count: 20 - i })), { family_total: 120 }))
  const rows = feedbackRows(many, true, 100)
  expect(rows.length).toBe(FEED_MAX + 1)
  expect(txt(rows[0]).startsWith('  20회')).toBe(true)
  expect(txt(rows[rows.length - 1])).toBe('  외 110계열')
})

test('마스킹: 켜져 있으면 세션이 쓴 글의 이메일 · 토큰을 가리고, 꺼져 있으면 그대로', () => {
  const secret = parseFamilies(status([fam({ title: '제목', summary: '연락처 someone@example.com 을 보고에 실었다', example: '토큰 sk-abcdefghijklmnop 노출' })]))
  const on = feedbackRows(secret, true, 200).map(txt).join('\n')
  const off = feedbackRows(secret, false, 200).map(txt).join('\n')
  expect(on).toContain('«이메일 가림»')
  expect(on).toContain('«토큰 가림»')
  expect(off).toContain('someone@example.com')
})

// WHY: 칸 수 상한(160칸)에 걸친 토큰 꼴 글자를 자른 뒤 가리면 앞부분이 보였다(2026-12-08 검수 3회차 지적 2, 사용자 답 «지금 고침(가린 뒤 자르기)»).
//   한글 72자(144칸) + 빈칸 뒤의 토큰은 145칸째부터 시작해 상한을 넘는다. 토큰은 시험 안에서 이어 붙여 만든 지어낸 값이다.
test('마스킹 순서: 정화 → 가림 → 자르기라 상한에 걸친 토큰의 앞 조각도 보이지 않는다(요약 · 제목 · 예시 · 대장 글)', () => {
  const token = 'AKIA' + 'ZZZZ' + 'QQ' + '0123456789'
  expect(token.length).toBe(20)
  const long = '가'.repeat(72) + ' ' + token
  const pieces = Array.from({ length: token.length - 3 }, (_, i) => token.slice(0, i + 4))
  const seen = (t: string) => pieces.some(p => t.includes(p))
  for (const f of [{ title: '제목', summary: long, example: '예시' }, { title: long, summary: '요약', example: '예시' }, { title: '제목', summary: '요약', example: long }, { text: long }]) {
    const fb = parseFamilies(status([fam(f)]))
    const on = feedbackRows(fb, true, 400).map(txt).join('\n')
    const off = feedbackRows(fb, false, 400).map(txt).join('\n')
    expect([JSON.stringify(Object.keys(f)), seen(on), /가림/.test(on)]).toEqual([JSON.stringify(Object.keys(f)), false, true])
    expect(off).toContain(long.slice(0, 73 + 15))
    expect(off).not.toContain(token)
  }
  const split = token.slice(0, 10) + String.fromCodePoint(0x200b) + token.slice(10)
  const zw = feedbackRows(parseFamilies(status([fam({ title: '제목', summary: '짧은 글 ' + split, example: '예시' })])), true, 400).map(txt).join('\n')
  expect([seen(zw), zw.includes('«토큰 가림»')]).toEqual([false, true])   // 정화가 가림보다 먼저라 폭 없는 글자로 쪼갠 토큰도 가린다
})

// WHY: 피드백 보기의 최소 버튼(«📝 on» 칩 7 + 간격 2 + «상세 ▸» 칩 8 = 17칸)과 내용 간격 1 이 들어가는 가장 좁은 폭이 22열(쓸 수 있는 폭 18)이다.
//   📝 칩은 피드백 보기에서 되돌아갈 길이라 어느 폭에서도 빠지지 않고 맨 앞이다(2026-12-08 사용자 확정 계획 가)-4).
test('좁은 폭: 피드백 보기에서도 «📝 on»(맨 앞) · «상세» 는 남고 모든 줄이 한도 안', () => {
  for (const columns of [22, 30, 40, 60, 80, 120]) {
    for (const expanded of [false, true]) {
      const rows = buildBand({ work: null, server: null, selfSid: 'x', columns, expanded, feedback: FB, feedbackOpen: true, review: RV })
      expect(keys(rows[0])[0]).toBe('band-feed')
      expect(rows[0].find((s: any) => s.key === 'band-feed').text).toBe(' 📝 on ')
      expect(keys(rows[0])).toContain('band-toggle')
      for (const r of rows) expect(lineWidth(r)).toBeLessThanOrEqual(columns - 4)
    }
    for (const r of buildBand({ work: null, server: null, selfSid: 'x', columns, expanded: false, feedback: FB })) expect(lineWidth(r)).toBeLessThanOrEqual(columns - 4)
  }
})

test('차단 D: 접힌 피드백 보기는 100열 이상에서 계열 수 · 3회 이상 · 남은 시간을 온전히 보이고, 칩은 뉴스 · 모바일부터 뺀다', () => {
  const L0 = '피드백 계열 3 · 3회 이상 1 · 계열 밖 2건 · 피드백 검토 29일 23시간 후'
  const L1 = '피드백 계열 3 · 3회 이상 1 · 피드백 검토 29일 23시간 후'
  const want: Record<number, [string, string[]]> = {
    130: [L0, ['band-feed', 'band-mobile', 'band-mask', 'band-toggle']], 120: [L0, ['band-feed', 'band-mask', 'band-toggle']],
    110: [L0, ['band-feed', 'band-mask', 'band-toggle']], 100: [L1, ['band-feed', 'band-mask', 'band-toggle']],
    80: ['피드백 검토 29일 23시간 후', ['band-feed', 'band-mobile', 'band-mask', 'band-toggle']],
  }
  const got: Record<number, [string, string[]]> = {}
  for (const columns of Object.keys(want)) {
    const [row] = buildBand({ work: null, server: null, selfSid: 'x', columns: Number(columns), expanded: false, feedback: FB, feedbackOpen: true, review: RV })
    got[columns] = [txt(row), keys(row)]
    expect(lineWidth(row)).toBeLessThanOrEqual(Number(columns) - 4)
  }
  expect(got).toEqual(want)
  const normal = (columns: number) => keys(buildBand({ work: null, server: null, selfSid: 'x', columns, expanded: false, feedback: FB })[0])
  expect(normal(130)).toEqual(['band-feed', 'band-news-toggle', 'band-mobile', 'band-mask', 'band-toggle'])
  expect(normal(60)).toEqual(['band-feed', 'band-news-toggle', 'band-toggle'])   // 📝 는 늘 자리를 잡고(2026-12-08 «확정: 늘 자리를 잡음») 기존 칩은 51열의 출발 커밋 사다리(마스킹 → 모바일 순으로 뺌)를 따른다
})

// ---- register.js 배선: 등록부 · 대장 시각이 바뀔 때만 status 를 부르고, 차례가 오면 feedback_review.py family-claim 뒤 물음 글을 넣으며, 버튼으로 보기를 바꾼다 ----
const HOME = '/home/user'
const REG = `${HOME}/.claude/_evolve/feedback-families.json`
const SITE = {
  plugin: 'harness-mod', component: 'AbovePrompt', requestId: 'band', viewport: { columns: 200, rows: 40 },
  props: { hasSurvey: false, isWorking: false, maxRows: 30, bodyColumns: 200, scroll: { offset: 0, bodyRows: 29 }, view: {} },
} as const
type Sim = { status: string; mtime: number; exists: boolean; claimOut?: string; claimCode?: number; statusCode?: number }
type Log = { status: number; claims: string[][]; submits: string[]; families: string[][] }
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
    if (e.path !== REG || !sim.exists) throw new Error('ENOENT')
    return { value: { kind: 'file', size: 100, mtimeMs: sim.mtime, isLink: false } }
  })
  on('fs.read', (_$, e) => {
    if (e.path === `${HOME}/.claude/_cache/band/server.json`) return { value: server }
    throw new Error('ENOENT')
  })
  on('fs.write', () => ({ value: undefined }))
  on('process.run', (_$, e) => {
    const r = e.argv.findIndex(a => String(a).endsWith('feedback_review.py'))
    if (r >= 0 && e.argv[r + 1] === 'family-claim') {
      log.claims.push(e.argv.slice(r + 1).map(String))
      return { value: { exitCode: sim.claimCode ?? 0, stdout: sim.claimOut ?? '', stderr: '' } }
    }
    const i = e.argv.findIndex(a => String(a).endsWith('feedback_family.py'))
    if (i < 0) return { value: { exitCode: 1, stdout: '', stderr: '' } }
    log.families.push(e.argv.slice(i + 1).map(String))
    log.status++
    return { value: { exitCode: sim.statusCode ?? 0, stdout: sim.status, stderr: '' } }
  })
  on('prompt.submit', (_$, e) => { log.submits.push(e.text); return { text: e.text } })
  on('ui.render', () => ({ type: 'Text', props: {}, children: ['drawn by Claude Code'] }))
  return clock
}
const newLog = (): Log => ({ status: 0, claims: [], submits: [], families: [] })
const settle = async (clock) => { for (let i = 0; i < 20; i++) { await clock.settle(); await new Promise(r => setTimeout(r, 1)) } }
const begin = async ($, clock) => { await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work' }); await settle(clock) }
const ticks = async (clock, n) => { for (let i = 0; i < n; i++) { await clock.advance(5000); await settle(clock) } }
const DUE = status([fam({ count: 3 })], { ask_due: 1 })

test('배선: 버튼을 누르면 피드백 보기로 바뀌고 다시 누르면 원래 띠, status 는 파일 시각이 바뀔 때만', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: status([fam({ count: 2, title: '제목', summary: '지어낸 요약', example: '지어낸 예시' })]), mtime: 1, exists: true }
  const clock = stubs(on, sim, [sess(SELF, '나')], log)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
  expect((await ui.find({ key: 'band-feed' })).props.label).toBe('📝 off')
  expect(await ui.find({ type: 'Text', text: /피드백 계열/ })).toBeUndefined()
  await ui.press({ key: 'band-feed' })
  expect((await ui.find({ key: 'band-feed' })).props.label).toBe('📝 on')
  expect(await ui.find({ type: 'Text', text: '계열 1' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: ' 작업 ' })).toBeUndefined()
  await ui.press({ key: 'band-toggle' })
  expect(await ui.find({ type: 'Text', text: '지어낸 요약' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: '지어낸 예시' })).toBeDefined()
  await ui.press({ key: 'band-feed' })
  expect(await ui.find({ type: 'Text', text: '지어낸 요약' })).toBeUndefined()
  expect((await ui.find({ key: 'band-feed' })).props.label).toBe('📝 off')
  await ticks(clock, 4)
  expect(log.status).toBe(1)
  sim.mtime = 2
  await ticks(clock, 1)
  expect(log.status).toBe(2)
  expect(log.claims.length).toBe(0)
  await ui.unmount()
})

test('배선: 등록부가 없으면 스크립트를 부르지 않고 보기는 «피드백 계열 없음»', async ($, on) => {
  const log = newLog()
  const clock = stubs(on, { status: '', mtime: 1, exists: false }, [sess(SELF, '나')], log)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
  await ui.press({ key: 'band-feed' })
  expect(await ui.find({ type: 'Text', text: '피드백 계열 없음' })).toBeDefined()
  await ticks(clock, 2)
  expect(log.status).toBe(0)
  await ui.unmount()
})

for (const [code, out, text, calls] of [[0, 'Traceback', '피드백 계열 없음', 4], [124, '', '피드백 계열 없음', 4],
  [2, '{"state":null,"reason":"no-registry"}', '피드백 계열 없음', 1], [2, '{"state":null,"reason":"broken"}', /피드백 계열 등록부 깨짐/, 1]] as const) {
  test(`배선 · 차단 B-3: status 종료 ${code}(${out || '빈 출력'})에도 세션이 멈추지 않고 보기는 «${String(text)}», 종료 2 의 상태는 다시 부르지 않는다`, async ($, on) => {
    const log = newLog()
    const clock = stubs(on, { status: out, statusCode: code, mtime: 1, exists: true }, [sess(SELF, '나')], log)
    await begin($, clock)
    const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
    await ui.press({ key: 'band-feed' })
    expect(await ui.find({ type: 'Text', text })).toBeDefined()
    await ticks(clock, 3)
    expect(log.status).toBe(calls)
    await ui.unmount()
  })
}

test('기준 1(띠 쪽) · 차단 A: 물을 차례면 쉬는 이 세션이 feedback_review.py family-claim 한 번 뒤 물음 글 한 줄을 넣고, 기록용 통로로는 맡지 않는다', async ($, on) => {
  const log = newLog()
  const sim: Sim = { status: DUE, mtime: 1, exists: true, claimOut: '{"family":"fam-1","mult":6,"count":7,"stage":2,"block":false}' }
  const clock = stubs(on, sim, [sess(SELF, '나'), sess(PEER, '남')], log)
  await begin($, clock)
  await ticks(clock, 3)
  expect(log.claims).toEqual([['family-claim', SELF]])
  expect(log.families.every(a => a[0] === 'status')).toBe(true)
  expect(log.submits).toEqual([askLine({ family: 'fam-1', mult: 6, count: 7 })])
  expect(log.submits[0]).toContain('7회(6회 물음) · 제재 2단계')
  expect(log.status).toBe(2)
})

for (const [code, out] of [[3, ''], [0, '{"family":"../x","mult":3}'], [0, '{"family":"fam-1","mult":4}']] as const) {
  test(`배선: 맡지 못했거나 출력 꼴이 틀리면(종료 ${code} · ${out || '빈 출력'}) 글을 넣지 않는다`, async ($, on) => {
    const log = newLog()
    const clock = stubs(on, { status: DUE, mtime: 1, exists: true, claimCode: code, claimOut: out }, [sess(SELF, '나')], log)
    await begin($, clock)
    await ticks(clock, 2)
    expect(log.claims.length).toBe(1)
    expect(log.submits).toEqual([])
  })
}

for (const status of ['idle', 'busy']) {
  test(`배선: 매니저 세션이 따로 있으면(${status}) 이 세션은 맡지 않는다`, async ($, on) => {
    const log = newLog()
    const clock = stubs(on, { status: DUE, mtime: 1, exists: true, claimOut: '{"family":"fam-1","mult":3}' }, [sess(SELF, '나'), sess(MGR, MANAGER, status)], log)
    await begin($, clock)
    await ticks(clock, 3)
    expect(log.claims.length).toBe(0)
  })
}

test('배선: 이 세션이 작업 중이면 쉴 때까지 맡지 않는다', async ($, on) => {
  const log = newLog()
  const clock = stubs(on, { status: DUE, mtime: 1, exists: true, claimOut: '{"family":"fam-1","mult":3}' }, [sess(SELF, '나', 'busy')], log)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, props: { ...SITE.props, isWorking: true }, surface: 'terminal' })
  await ticks(clock, 3)
  expect(log.claims.length).toBe(0)
  expect(log.status).toBe(1)
  await ui.unmount()
})
