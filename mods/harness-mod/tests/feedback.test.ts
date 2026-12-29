import { expect, mock, test } from 'claude-code/testing'
import { lineWidth } from '../hooks/band/width.js'
import { BIG_HEIGHT, CAUSE_ROWS, FEED_MAX, buildBand, causeRows, feedbackRows, feedbackSummary, padRows, windowBand } from '../hooks/band/model.js'
import { treeRows } from '../hooks/band/view.js'
import { CAUSES_BROKEN, CAUSES_MAX, FAMILY_ASK_HEAD, FAMILY_BROKEN, FAMILY_SECTION, SIGNAL_HEAD, SIGNAL_SECTION, askLine, familyState, nextCauses, parseCauses, parseClaim, parseFamilies, shouldAskFamily, stageOf } from '../hooks/band/feedback.js'
import { MANAGER, MANAGER_REASK } from '../hooks/band/review.js'
import { CAUSE_CASES } from './cause-cases.js'

// 피드백 계열 보기 · 3의 배수 물음 차례(intent/2026-12-08-monthly-feedback-review.md 개정 1 개-3 · 개-5). 등록부 스크립트(scripts/feedback_family.py)는
// 가짜 process.run 이 흉내 내고 실제 ~/.claude 의 _evolve 는 읽지도 쓰지도 않는다(가짜 fs). 요약 글은 지어낸 것이다.
const SELF = '0c0c0c0c-0c0c-4c0c-8c0c-0c0c0c0c0c0c'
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

// REF: 신호 · 원인 물음의 글자는 docs/superpowers/plans/2026-12-24-feedback-fires-per-cause.md 2.3 이 정한다.
test('원인 물음 · 신호: 번호와 건수만 실은 정해진 글이고, 확정 · 중단으로 읽히는 낱말이 없다', () => {
  const cause = (count: number, mult = count) => askLine(parseClaim(JSON.stringify({ family: 'fam-31', mult, count, stage: 1, block: false, cause: 'C028' })))
  expect(cause(6)).toBe('[피드백 계열 물음] 원인 C028 · 6회(6회 물음) · 제재 2단계 · skills/learn-from-feedback/SKILL.md § 계열 물음 절차대로 feedback_family.py show fam-31 출력과 원인 표의 C028 줄을 읽고 고칠지 정합니다.')
  expect(cause(14, 12)).toContain(' · 14회(12회 물음) · 제재 3단계 · 경고를 차단으로 올리는 안 포함 · ')
  expect([3, 6, 9, 12].map(n => /제재 (\d)단계/.exec(String(cause(n)))?.[1])).toEqual(['1', '2', '3', '3'])
  const signal = askLine(parseClaim('{"family":"fam-2","signal":3}'))
  expect(signal).toBe('[원인 붙이기] fam-2 · 새 실패 3건 · skills/learn-from-feedback/SKILL.md § 원인 붙이기 절차대로 원인 표에 더합니다. 사용자에게 묻지 않습니다.')
  expect(String(signal).startsWith(`${SIGNAL_HEAD} `) && String(signal).includes(SIGNAL_SECTION)).toBe(true)
  for (const l of [cause(12), signal]) for (const w of ['바로', '즉시', '확정:', '중단', '멈춰', '스톱', '\n']) expect(String(l).includes(w)).toBe(false)
})

test('원인 물음 · 신호: 꼴이 틀리거나 두 가지가 섞인 출력은 보통 계열 물음으로도 나가지 않는다', () => {
  const ok = { family: 'fam-2', mult: 3, count: 3 }
  for (const signal of [4, 0, -3, 1, 2, 1000002, 3.5, '3', null, true]) expect([signal, askLine(parseClaim(JSON.stringify({ family: 'fam-2', signal })))]).toEqual([signal, null])
  for (const o of [{ mult: 3 }, { count: 3 }, { cause: 'C028' }, { mult: 3, count: 3 }]) expect([o, parseClaim(JSON.stringify({ family: 'fam-2', signal: 3, ...o }))]).toEqual([o, null])
  for (const cause of ['C1x', 'c028', 'C', 'C1234567', 'C028\n', ' C028', '', null, 28, ['C028']]) {
    expect([cause, parseClaim(JSON.stringify({ ...ok, cause }))]).toEqual([cause, null])
    expect([cause, askLine({ ...ok, cause })]).toEqual([cause, null])
  }
  for (const o of [{ mult: 4 }, { count: 2 }, { count: 6 }, { mult: 0, count: 0 }]) expect([o, askLine({ ...ok, cause: 'C028', ...o })]).toEqual([o, null])
  expect(askLine({ family: 'fam-2', signal: 999999 })).toContain('새 실패 999999건')
  expect(askLine({ family: '../x', signal: 3 })).toBeNull()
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

test('parseFamilies: 새 칸(cause · signal_due · unattached)이 없거나 꼴이 틀리면 null · 0 · 0 이고 나머지는 그대로 읽는다', () => {
  const at = (f: object, o: Record<string, unknown>) => { const p = parseFamilies(status([fam(f)], o)) as any; return [p.families[0].cause, p.signalDue, p.unattached, p.families[0].count] }
  expect(at({ cause: 'C028' }, { signal_due: 2, unattached: 5 })).toEqual(['C028', 2, 5, 1])
  expect(at({}, {})).toEqual([null, 0, 0, 1])
  for (const [cause, n] of [['C1x', -1], [28, 1.5], [null, '3'], ['', null]]) expect(at({ cause }, { signal_due: n, unattached: n })).toEqual([null, 0, 0, 1])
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
  for (const [ask_due, signal_due, want] of [[0, 1, true], [1, 1, true], [0, 0, false]] as const) expect(ask({ feedback: parseFamilies(status([], { ask_due, signal_due })) })).toBe(want)
  expect(ask({ sessions: [sess(PEER, '남')] })).toBe(false)
  expect(ask({ sessions: null })).toBe(false)
  expect(ask({ selfSid: `${SELF}\n` })).toBe(false)
})

// 매니저 세션 지정(docs/superpowers/plans/2026-12-15-manager-direct-family-fix.md 묶음 가): 계열 물음도 지정 id 로 고른다.
test('지정: 지정된 세션만 나서고(이름이 MANAGER 인 다른 세션은 아님), 지정된 세션이 목록에 없으면 아무도, 모르는 꼴은 «지정 없음»', () => {
  const gone = '44444444-4444-4444-8444-444444444444'
  expect(ask({ manager: SELF, sessions: [sess(SELF, '나'), sess(MGR, MANAGER)] })).toBe(true)
  expect(ask({ manager: PEER, sessions: [sess(SELF, MANAGER), sess(PEER, '남')] })).toBe(false)
  expect(ask({ manager: SELF, selfIdle: false })).toBe(false)
  expect(ask({ manager: SELF, feedback: parseFamilies(status([fam({ count: 5, asked: 3 })])) })).toBe(false)
  expect(ask({ manager: gone })).toBe(false)
  expect(ask({ manager: gone, sessions: [sess(SELF, MANAGER)] })).toBe(false)
  for (const sessions of [[sess(SELF, '나'), sess(PEER, '남')], [sess(SELF, '나'), sess(MGR, MANAGER)], [sess(SELF, MANAGER), sess(PEER, '남')]]) {
    for (const manager of [undefined, null, '', 'abc', `${SELF}\n`, SELF.slice(0, 8), 5]) expect(ask({ sessions, manager })).toBe(ask({ sessions }))
  }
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
const CAUSE_FILE = `${HOME}/.claude/knowledge/harness/feedback-causes.md`
// WHY: causes 는 원인 표 시험만 쓴다(글 · 수정 시각 · 읽기 실패 · 읽기를 붙잡는 약속 · 읽은 횟수). 크기는 실제 파일처럼 바이트로 준다. 주지 않으면 종전처럼 파일이 없다.
type CauseFile = { text: string; mtime: number; fail?: boolean; gate?: Promise<void>; reads: number }
type Sim = { status: string; mtime: number; exists: boolean; claimOut?: string; claimCode?: number; statusCode?: number; causes?: CauseFile }
type Log = { status: number; claims: string[][]; submits: string[]; families: string[][] }
// WHY: more 는 매니저 지정 시험만 쓴다(server.json 의 manager 칸 · 모든 세션 공통 $.store 를 Map 으로 · toast 기록). 주지 않으면 종전 그대로다.
type More = { server?: object; kv?: Map<string, unknown>; toasts?: string[]; writes?: Map<string, string> }
function stubs(on, sim: Sim, sessions: object[], log: Log, more: More = {}) {
  const clock = mock.clock(on, { now: Date.now() })
  const server = JSON.stringify({ ts: Date.now() / 1000, sessions, ...more.server })
  on('store.get', (_$, e) => ({ value: more.kv ? more.kv.get(e.key) : undefined }))
  on('store.set', (_$, e) => { more.kv?.set(e.key, e.value); return { value: undefined } })
  on('ui.toast', (_$, e) => { more.toasts?.push(e.text); return { value: undefined } })
  on('session.start', () => ({ cwd: '/work' }))
  on('command.register', () => ({ value: undefined }))
  on('session.surfaces', () => ({ value: ['terminal'] }))
  on('env.get', (_$, e) => ({ value: (e.name === 'HOME' || e.key === 'HOME') ? HOME : undefined }))
  on('session.id', () => ({ value: SELF }))
  on('session.cwd', () => ({ value: '/work' }))
  on('fs.stat', (_$, e) => {
    if (e.path === CAUSE_FILE && sim.causes) return { value: { kind: 'file', size: new TextEncoder().encode(sim.causes.text).length, mtimeMs: sim.causes.mtime, isLink: false } }
    if (e.path !== REG || !sim.exists) throw new Error('ENOENT')
    return { value: { kind: 'file', size: 100, mtimeMs: sim.mtime, isLink: false } }
  })
  on('fs.read', async (_$, e) => {
    if (e.path === `${HOME}/.claude/_cache/band/server.json`) return { value: server }
    if (e.path === CAUSE_FILE && sim.causes) {
      const { text, fail, gate } = sim.causes
      sim.causes.reads++
      if (gate) await gate
      if (fail) throw new Error('EIO')
      return { value: text }
    }
    throw new Error('ENOENT')
  })
  on('fs.write', (_$, e) => { more.writes?.set(e.path, e.content ?? e.data ?? e.text); return { value: undefined } })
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

test('배선 · 지정: 지정된 세션이 이 세션이면 이름이 MANAGER 인 다른 세션이 쉬고 있어도 이 세션이 맡는다', async ($, on) => {
  const log = newLog()
  const toasts: string[] = []
  const clock = stubs(on, { status: DUE, mtime: 1, exists: true, claimOut: '{"family":"fam-1","mult":3,"count":3}' }, [sess(SELF, '나'), sess(MGR, MANAGER)], log,
    { server: { manager: SELF }, kv: new Map(), toasts })
  await begin($, clock)
  await ticks(clock, 3)
  expect(log.claims).toEqual([['family-claim', SELF]])
  expect(toasts).toEqual([])
})

test('배선 · 지정: 지정된 세션이 없으면 이름이 MANAGER 인 이 세션도 맡지 않고 «다시 지정» 알림을 한 번 띄운다', async ($, on) => {
  const log = newLog()
  const toasts: string[] = []
  const clock = stubs(on, { status: DUE, mtime: 1, exists: true, claimOut: '{"family":"fam-1","mult":3,"count":3}' }, [sess(SELF, MANAGER)], log,
    { server: { manager: '44444444-4444-4444-8444-444444444444' }, kv: new Map(), toasts })
  await begin($, clock)
  await ticks(clock, 6)
  expect(log.claims.length).toBe(0)
  expect(log.submits).toEqual([])
  expect(toasts).toEqual([MANAGER_REASK])
})

// ---- 2026-12-15 «상세 + 크게» 의 피드백 보기: 긴 요약 · 예시를 폭에 맞춰 여러 줄로 펴고, 그리는 줄이 엔진 창보다 많으면 넘김 모드로 그린다 ----
// WHY: 글 칸 상한이 160칸이라 한글만 100자(200칸)는 80자로 잘린다. 한글 50자 + 영문 50자 = 100자(150칸)로 상한 안에 둔다.
const SUM100 = ('가나다라마바사아자차' + 'abcdefghij').repeat(5)
const bandRows = (fb: any, columns: number, o: Record<string, unknown> = {}) =>
  buildBand({ work: null, server: null, selfSid: 'x', columns, expanded: true, big: true, feedback: fb, feedbackOpen: true, ...o })
// 이어 붙인 글: 첫 줄은 앞 칸(prefix) 뒤, 이어지는 줄은 같은 폭의 들여쓰기 뒤를 떼고 잇는다
const joined = (lines: string[], prefix: string, indent: number) => [lines[0].slice(prefix.length), ...lines.slice(1).map(l => l.slice(indent))].join('')

test('크게: 폭 60 에서 요약 100자는 여러 줄로 펴지고 모든 줄이 폭 안이며 이으면 원래 요약, 이어진 줄은 머리 폭만큼 들여 쓴다', () => {
  const rows = bandRows(parseFamilies(status([fam({ count: 3, summary: SUM100 })])), 64).slice(1)
  const lines = rows.map(txt)
  expect(rows.length).toBeGreaterThanOrEqual(2)
  for (const r of rows) expect(lineWidth(r)).toBeLessThanOrEqual(60)
  expect(lines[0].startsWith('  3회  ')).toBe(true)
  expect(lines.slice(1).every(l => l.startsWith(' '.repeat(7)) && l[7] !== ' ')).toBe(true)
  expect(joined(lines, '  3회  ', 7)).toBe(SUM100)
})

test('크게가 아니면(작게 · 접힘) 같은 입력이 지금과 글자까지 같은 한 줄이다', () => {
  const fb = parseFamilies(status([fam({ count: 3, title: null, summary: SUM100, example: SUM100 })]))
  const off = bandRows(fb, 64, { big: false }).slice(1).map(txt)
  expect(off).toEqual(['  3회  ' + SUM100.slice(0, 32) + '…', '       예: ' + SUM100.slice(0, 29) + '…'])
  expect(feedbackRows(fb, true, 60).map(txt)).toEqual(off)
  expect(bandRows(fb, 64, { expanded: false }).length).toBe(1)
})

test('크게: 요약 전 계열 · 폭이 머리 폭 이하 · 다 들어가는 폭은 펴지 않은 줄과 같고, 예시 머리 폭 이하만 예시를 자른다', () => {
  const long = parseFamilies(status([fam({ count: 3, text: 'x'.repeat(100) })]))
  expect(feedbackRows(long, true, 60, true)).toEqual(feedbackRows(long, true, 60, false))
  expect(feedbackRows(long, true, 60, true).length).toBe(1)
  expect(feedbackRows(FB, true, 400, true)).toEqual(feedbackRows(FB, true, 400, false))
  const one = parseFamilies(status([fam({ count: 3, summary: SUM100, example: SUM100 })]))
  expect(feedbackRows(one, true, 7, true)).toEqual(feedbackRows(one, true, 7, false))    // 머리 폭 7 = 남는 폭 0
  expect(feedbackRows(one, true, 8, true)).toEqual(feedbackRows(one, true, 8, false))    // 남는 폭 1 < 2(전각 한 글자)
  const part = feedbackRows(one, true, 11, true).map(txt)                                 // 요약은 폭 4 로 펴지고 예시(머리 11)는 자른다
  expect(part.length).toBeGreaterThan(3)
  expect(part.filter(l => l.startsWith('       예:')).length).toBe(1)
  expect(part[part.length - 1]).toBe('       예:…')
})

test('크게: 남는 폭이 정확히 2칸(폭 9 · 머리 7)이면 전각 글자를 한 줄에 한 자씩 펴고 모든 줄이 폭 9 이하다', () => {
  const rows = feedbackRows(parseFamilies(status([fam({ count: 3, summary: '가나다라마바' })])), true, 9, true)
  expect(rows.map(txt)).toEqual(['  3회  가', '       나', '       다', '       라', '       마', '       바'])
  for (const r of rows) expect(lineWidth(r)).toBeLessThanOrEqual(9)
})

test('크게: 예시 줄도 펴고(들여쓰기 11),글 160칸 상한 · 마스킹은 편 줄에도 그대로다', () => {
  const rows = feedbackRows(parseFamilies(status([fam({ count: 3, summary: '요약', example: SUM100 })])), true, 60, true).map(txt)
  expect(rows[0]).toBe('  3회  요약')
  expect(rows.length).toBeGreaterThanOrEqual(3)
  expect(rows[1].startsWith('       예: ')).toBe(true)
  expect(rows.slice(2).every(l => l.startsWith(' '.repeat(11)) && l[11] !== ' ')).toBe(true)
  expect(joined(rows.slice(1), '       예: ', 11)).toBe(SUM100)
  const longer = feedbackRows(parseFamilies(status([fam({ count: 3, summary: '가'.repeat(200) })])), true, 60, true).map(txt)
  expect(joined(longer, '  3회  ', 7)).toBe('가'.repeat(80))                                   // 160칸 상한
  const secret = feedbackRows(parseFamilies(status([fam({ count: 3, summary: '가'.repeat(25) + ' someone@example.com 연락 sk-abcdefghijklmnop' })])), true, 40, true).map(txt)
  const all = joined(secret, '  3회  ', 7)
  expect([all.includes('someone'), all.includes('example.com'), all.includes('sk-abc'), all.includes('«이메일 가림»'), all.includes('«토큰 가림»')]).toEqual([false, false, false, true, true])
})

test('크게: 펴는 함수가 예외를 내면 그 계열만 지금처럼 자른 한 줄로 그리고 다음 계열은 편다', () => {
  let n = 0
  const width = { valueOf() { if (n++ === 0) throw new Error('boom'); return 40 } }
  const rows = feedbackRows(parseFamilies(status([fam({ id: 'fam-1', count: 3, summary: SUM100 }), fam({ id: 'fam-2', count: 2, summary: SUM100 })])), true, width as any, true).map(txt)
  expect(rows[0]).toBe('  3회  ' + SUM100.slice(0, 21) + '…')
  expect(rows.length).toBeGreaterThanOrEqual(3)
  expect(joined(rows.slice(1), '  2회  ', 7)).toBe(SUM100)
})

test('크게: 계열 9개 · 화면 칸 8줄에서 넘길 수 있는 줄이 한 줄 판보다 많다', () => {
  const fb = parseFamilies(status(Array.from({ length: 9 }, (_, i) => fam({ id: `fam-${i + 1}`, count: 20 - i, title: '제목', summary: SUM100, example: SUM100 }))))
  const offset = (big: boolean) => windowBand(bandRows(fb, 124, { big }), { height: BIG_HEIGHT, maxRows: 8 }).maxOffset
  expect(offset(false)).toBeGreaterThan(0)
  expect(offset(true)).toBeGreaterThan(offset(false))
})

// WHY: 진단 파일은 10초에 한 번만 쓰고(실제 시각 기준) 시험마다 처음 쓰기만 통과하므로, 판마다 시험을 따로 둔다.
//   계열 9개 · 한 줄씩 = 머리 포함 10줄. 다른 그림(시험의 엔진 글) 1줄이라 칸 fits 11 · 엔진 창 vis = bodyRows − 1(10) 이면 그린 11줄 > 10 이다.
for (const [bodyRows, scrolls, drawn] of [[11, true, 14], [12, false, 12]] as const) {
  test(`배선 · 넘김: 피드백 보기(상세) 칸 12 · 엔진 창 ${bodyRows} 는 ${scrolls ? '엔진 창보다 한 줄 커서 넘김 모드(트리 maxRows + 2)' : '칸과 같아 지금과 같은 그림(넘김 모드 아님)'}이고 진단 파일에 feed 칸이 있다`, async ($, on) => {
    const log = newLog()
    const writes = new Map<string, string>()
    const sim: Sim = { status: status(Array.from({ length: 9 }, (_, i) => fam({ id: `fam-${i + 1}`, count: 20 - i }))), mtime: 1, exists: true }
    const clock = stubs(on, sim, [sess(SELF, '나')], log, { writes })
    await begin($, clock)
    // WHY: 엔진 그림 자리표시({type:'engine'})를 빼야 판마다 줄 수가 같다(draw.test.ts 넘김 시험과 같은 방식, 2026-12-14 세 판 실측).
    const refs = (n: any): number => (!n || typeof n !== 'object' ? 0 : (n.type === 'engine' ? 1 : 0) + (n.children ?? []).reduce((a: number, c: any) => a + refs(c), 0))
    const ui = await $.ui.mount({ ...SITE, surface: 'terminal', props: { ...SITE.props, maxRows: 12, scroll: { offset: 0, bodyRows } } })
    await ui.press({ key: 'band-feed' })
    await ui.press({ key: 'band-toggle' })
    await settle(clock)
    const label = String((await ui.find({ key: 'band-height' })).props.props.label)
    expect(/스크롤 1~/.test(label)).toBe(scrolls)                                                   // 넘길 거리가 1 이상인지
    const d = await ui.drawn()
    expect(treeRows(d) - refs(d)).toBe(drawn)
    expect(JSON.parse(writes.get(`${HOME}/.claude/_usage/band-diag-${SELF}.json`) ?? '{}').feed).toBe(true)
    await ui.unmount()
  })
}

// WHY: 한 열(피드백 보기)의 채움 줄이 빈 글자면 화면 배치에서 0줄로 접혀 트리가 maxRows 를 넘지 못하고, 엔진이 휠을 띠에 넘기지 않았다
//   (2026-12-15 사용자 보고 «피드백 상세 상태창은 가만히 있어», 공백 한 칸으로 고친 뒤 같은 세션에서 휠 신호 55번 · 위치 0 → 13 확인).
//   시험 도구의 treeRows 는 빈 글자도 1줄로 세어 이 차이를 못 보므로 채움 줄의 글자를 직접 고정한다.
test('한 열 채움 줄은 빈 글자가 아니라 공백 한 칸이고, 두 열 채움 줄은 구분선을 지닌 지금 꼴이다', () => {
  const one = padRows(3, false)
  expect(one.length).toBe(3)
  for (const r of one) {
    expect(r.length).toBe(1)
    expect(r[0].text).toBe(' ')
  }
  const two = padRows(2, true)
  expect(two.length).toBe(2)
  for (const r of two) {
    expect(r[0].text).toBe('')
    expect(r[1].divider).toBe(true)
  }
  expect(padRows(0, false)).toEqual([])
  expect(padRows(-2, false)).toEqual([])
})

// ---- 2026-12-23 원인 기준 보기(intent/2026-12-23-band-cause-view.md): 원인 표가 있으면 원인을 먼저, 남은 일과 다음 물음은 맨 아래 한 줄(글자는 2026-12-24 계획) ----
// WHY: 표의 머리 줄 · 칸 모양 · 절 제목은 knowledge/harness/feedback-causes.md(2026-12-23)를 따르고 내용은 지어냈다. 실제 표에는 비공개 프로젝트 이름이 있다.
const AGAIN = '되풀이됨. 다음은 글이 아니라 결과를 보는 검사', FIXING = '모여서 고침(fam-90). 앞 1/9', OPEN = '아직 모이지 않음'
const c1 = (id: string, sentence: string, count: unknown, days: unknown, state = OPEN) => `| ${id} | ${sentence} | ${count} | ${days} | 지어낸 일 12-01 | 없음 | ${state} |`
const c2 = (id: string) => `| ${id} | 12-02 | 지어낸 일 | 지어낸 실패 한 줄 |`
const table = (one: string[], two: string[]) => ['# 피드백 원인 표', '', '- 쓰는 법: 지어낸 글머리', '', '## 1. 두 번 이상 난 원인', '',
  '| 번호 | 그 실패를 막았을 문장 | 건수 | 일 | 지난 건 | 이미 있는 글 | 상태 |', '|---|---|---|---|---|---|---|', ...one, '', '- C901(2절)은 지어낸 글머리다', '',
  '### 고쳐서 멈춘 원인', '', '| 계열 | 문장 | 앞 | 뒤 |', '|---|---|---|---|', '| fam-91 | 지어낸 문장 | 6/52 | 0/66 |', '', '지어낸 문단.', '',
  '## 2. 한 번 난 원인', '', '지어낸 문단.', '', '| 번호 | 날짜 | 일 | 실패한 경우 |', '|---|---|---|---|', ...two, '',
  '## 3. 쌓인 글을 정리한 기록', '', '| 문서 | 정리한 날 | 결과 |', '|---|---|---|', '| (아직 없음) | | |', ''].join('\n')
const ONE = [c1('C901', '조건마다 그 조건만 어긴 입력을 시험에 넣는다', 10, 4, AGAIN), c1('C902', '기존 시험을 다른 묶음까지 찾는다', 4, 4, AGAIN), c1('C903', '원자료의 줄 전체에서 확인한다', 5, 4, FIXING),
  c1('C904', '순서도 견주는 값에 넣는다', 2, 2), c1('C905', '한 일에서만 세 번 났다', 3, 1)]
const TABLE = table(ONE, [c2('C906'), c2('C907')])
const CAUSES = parseCauses(TABLE)
const said = (p: any) => [...p.gathered, ...p.twice].map((c: any) => c.sentence)
const causeBand = (causes: any, o: Record<string, unknown> = {}) =>
  buildBand({ work: null, server: null, selfSid: 'x', columns: 200, expanded: true, maskOn: false, feedback: FB, causes, feedbackOpen: true, review: RV, ...o })
const yellow = (rows: any[]) => rows.flat().filter(s => s.tone === 'warn' || s.tone === 'ask').map(s => s.text.trim())

test('원인 표: 1절은 모인 원인과 두 번 난 원인으로, 2절은 수로 읽고 «고쳐서 멈춘 원인» 표 · 3절 · 글머리 · 문단은 세지 않는다', () => {
  expect(CAUSES).toEqual({
    gathered: [{ id: 'C901', sentence: '조건마다 그 조건만 어긴 입력을 시험에 넣는다', count: 10, days: 4, state: '되풀이됨' }, { id: 'C902', sentence: '기존 시험을 다른 묶음까지 찾는다', count: 4, days: 4, state: '되풀이됨' },
      { id: 'C903', sentence: '원자료의 줄 전체에서 확인한다', count: 5, days: 4, state: '고치고 재는 중' }],
    twice: [{ id: 'C905', sentence: '한 일에서만 세 번 났다', count: 3, days: 1, state: '아직 안 모임' }, { id: 'C904', sentence: '순서도 견주는 값에 넣는다', count: 2, days: 2, state: '아직 안 모임' }],
    once: 2, bad: 0 })
  expect(parseCauses(TABLE.replaceAll('\n', '\r\n'))).toEqual(CAUSES)
  expect(parseCauses(TABLE.replaceAll(' | ', '|').replaceAll('| ', '|').replaceAll(' |', '|'))).toEqual(CAUSES)
  const pipe = parseCauses(table([c1('C901', '`a\\|b` 꼴도 한 칸이다', 2, 2)], [c2('C902').replace('한 줄', 'x\\|y')]))
  expect([said(pipe), (pipe as any).once, (pipe as any).bad]).toEqual([['`a|b` 꼴도 한 칸이다'], 1, 0])
})

// REF: 파이썬 쪽은 scripts/tests/test_feedback_family.py 가 같은 입력으로 parse_causes 를 돌린다. 띠는 모인 원인부터 정렬하므로 번호로 맞춰 견준다.
test('원인 표: 두 언어의 공유 입력이 모두 적힌 값과 같다', () => {
  expect(CAUSE_CASES.length).toBeGreaterThan(30)
  for (const { name, text, want } of CAUSE_CASES as any[]) {
    const p = parseCauses(text) as any
    const got = p === CAUSES_BROKEN ? 'broken' : { rows: [...p.gathered, ...p.twice].map((c: any) => [c.id, c.count, c.days]).sort(), once: p.once, bad: p.bad }
    expect([name, got]).toEqual([name, want === 'broken' ? want : { ...want, rows: [...want.rows].sort() }])
  }
})

test('원인 표: 1절에 같은 번호의 바른 줄이 둘이면 둘 다 못 읽은 줄이고, 2절과 겹치거나 한 줄이 틀리면 바른 줄은 남는다', () => {
  const again = c1('C901', '다른 문장', 3, 2)
  expect(parseCauses(table([...ONE, again], [c2('C906'), c2('C907')]))).toEqual({ ...(CAUSES as any), gathered: (CAUSES as any).gathered.slice(1), bad: 2 })
  expect((parseCauses(table([...ONE, again, again], [])) as any).bad).toBe(3)
  expect(parseCauses(table([...ONE, c1('C901', '다른 문장', 3, 9)], [c2('C906'), c2('C901')]))).toEqual({ ...(CAUSES as any), bad: 1 })
})

test('원인 표: 모인 원인은 3건 이상이고 2곳 이상(상태 글과 무관), 나머지는 두 번 난 원인', () => {
  for (const [count, days, want] of [[3, 2, true], [3, 1, false], [2, 2, false], [10, 4, true], [2, 1, false], [10, 1, false]] as const) for (const state of [AGAIN, OPEN]) {
    const p = parseCauses(table([c1('C901', '문장', count, days, state)], [])) as any
    expect([count, days, p.gathered.length, p.twice.length, p.bad]).toEqual([count, days, want ? 1 : 0, want ? 0 : 1, 0])
  }
})

test('원인 표: 상태는 칸의 첫머리로만 정하고 모르는 글 · 빈칸 · 글 중간의 «되풀이됨» 은 «상태 모름» 이며 원문을 싣지 않는다', () => {
  const states = [AGAIN, '되풀이됨', FIXING, OPEN + '(12-23)', '', '지켜봄', '아직 되풀이됨', '모여서 봄']
  expect(states.map(s => (parseCauses(table([c1('C901', '문장', 3, 2, s)], [])) as any).gathered[0].state))
    .toEqual(['되풀이됨', '되풀이됨', '고치고 재는 중', '아직 안 모임', '상태 모름', '상태 모름', '상태 모름', '상태 모름'])
  const rows = causeBand(parseCauses(table([c1('C901', '문장', 3, 2, '아직 되풀이됨')], [])))
  expect(txt(rows[1])).toBe('  3건 2곳  상태 모름  문장')
  expect(yellow(rows)).toEqual([])
})

test('원인 표: 모인 원인은 되풀이됨 먼저 · 건수 큰 순 · 표 차례, 두 번 난 원인은 건수 큰 순 · 표 차례', () => {
  const p = parseCauses(table([c1('C901', '가', 9, 2, OPEN), c1('C902', '나', 3, 2, AGAIN), c1('C903', '다', 2, 2), c1('C904', '라', 5, 2, FIXING), c1('C905', '마', 5, 2, AGAIN),
    c1('C906', '바', 4, 1, OPEN), c1('C907', '사', 5, 2, OPEN), c1('C908', '아', 5, 3, AGAIN), c1('C909', '자', 2, 1, AGAIN)], []))
  expect(said(p)).toEqual(['마', '아', '나', '가', '라', '사', '바', '다', '자'])
})

const BAD_ONE: [string, string][] = [['칸 하나 모자람', '| C901 | 문장 | 3 | 2 | 일 | 없음 |'], ['칸 하나 많음', '| C901 | 문장 | 3 | 2 | 일 | 없음 | 되풀이됨 | 더 |'], ['굵은 번호', c1('**C901**', '문장', 3, 2)],
  ['소문자 번호', c1('c901', '문장', 3, 2)], ['번호 빈칸', c1('', '문장', 3, 2)], ['번호 뒤 글', c1('C901a', '문장', 3, 2)], ['건수 빈칸', c1('C901', '문장', '', 2)], ['건수 1e3', c1('C901', '문장', '1e3', 2)],
  ['건수에 단위', c1('C901', '문장', '3건', 2)], ['건수 음수', c1('C901', '문장', -1, 2)], ['건수 소수', c1('C901', '문장', '3.0', 2)], ['건수 1', c1('C901', '문장', 1, 1)], ['건수 0', c1('C901', '문장', 0, 1)],
  ['일 0', c1('C901', '문장', 3, 0)], ['일이 건수보다 큼', c1('C901', '문장', 3, 4)], ['일 빈칸', c1('C901', '문장', 3, '')], ['문장 빈칸', c1('C901', '', 3, 2)], ['세로줄 하나', '|'], ['빈 칸뿐', '| | | | | | | |']]
const BAD_TWO: [string, string][] = [['2절 칸 모자람', '| C901 | 12-02 | 일 |'], ['2절 칸 많음', '| C901 | 12-02 | 일 | 글 | 더 |'], ['2절 번호 꼴', '| **C901** | 12-02 | 일 | 글 |'], ['2절 풀린 세로줄', '| C901 | 12-02 | 일 | a|b |']]
test('원인 표: 절 안에서 꼴이 틀린 표 줄은 모두 «못 읽은 줄» 하나로 세고 나머지 줄은 그대로 읽는다', () => {
  for (const [why, line] of BAD_ONE) expect([why, parseCauses(table([...ONE, line], [c2('C906'), c2('C907')]))]).toEqual([why, { ...(CAUSES as any), bad: 1 }])
  for (const [why, line] of BAD_TWO) expect([why, parseCauses(table(ONE, [c2('C906'), line, c2('C907')]))]).toEqual([why, { ...(CAUSES as any), bad: 1 }])
  expect((parseCauses(table(ONE, [])) as any).bad).toBe(0)
})

// WHY: 번호 줄이 원인에도 «못 읽은 줄» 에도 없이 사라지면 안 된다(2026-12-23 검수 차단 셋, 의뢰서 성공 기준 5). 아래 자리마다 깨는 줄과 지나야 하는 줄을 함께 본다.
const SEVEN = c1('C920', '소제목 뒤의 문장', 6, 2, OPEN), FOUR = c2('C921')
test('원인 표: 소제목 뒤의 번호 줄도 그 절의 꼴로 읽고 틀리면 못 읽은 줄로 세며, 번호 줄이 아닌 표 줄은 소제목 뒤에서 세지 않는다', () => {
  const at = (one: string, two: string) => parseCauses(['## 1. 두 번', ONE[0], '### 고쳐서 멈춘 원인', '| 계열 | 문장 |', '|---|---|', '| fam-91 | 지어낸 문장 |', one, '## 2. 한 번', c2('C906'), '### 12월', '| 다른 | 표 |', '|---|---|', '| fam-92 | 글 |', two].join('\n')) as any
  const got = (p: any) => [said(p).length, p.once, p.bad]
  expect(got(at('', ''))).toEqual([1, 1, 0])
  expect([said(at(SEVEN, '')), got(at(SEVEN, ''))]).toEqual([['조건마다 그 조건만 어긴 입력을 시험에 넣는다', '소제목 뒤의 문장'], [2, 1, 0]])
  expect(got(at('', FOUR))).toEqual([1, 2, 0])
  for (const line of [FOUR, SEVEN.replace(' | 6 | ', ' | 여섯 | '), SEVEN.slice(2), SEVEN.replace('C920', '`C920`')]) expect([line, got(at(line, ''))]).toEqual([line, [1, 1, 1]])
  for (const line of [SEVEN, FOUR.slice(2), FOUR.replace('C921', 'c921')]) expect([line, got(at('', line))]).toEqual([line, [1, 1, 1]])
})

test('원인 표: 앞 세로줄이 빠지거나 번호에 별표 · 백틱 · 소문자가 든 번호 줄은 두 절 모두에서 못 읽은 줄이고, 글머리와 문단은 번호 줄이 아니다', () => {
  const both = (one: string, two: string) => parseCauses(table([...ONE, one], [c2('C906'), c2('C907'), two]))
  for (const id of ['*C002*', '**C002**', '`C002`', 'c002', '** C002 **', 'C1234567']) {
    expect([id, both(c1(id, '문장', 3, 2), '')]).toEqual([id, { ...(CAUSES as any), bad: 1 }])
    expect([id, both('', c2(id))]).toEqual([id, { ...(CAUSES as any), bad: 1 }])
  }
  for (const line of [SEVEN.slice(2), '   ' + SEVEN.slice(2) + '  ', 'C002|나|4', 'C002 | 번호 | 4 |', '*C002* | 나 |']) expect([line, both(line, line)]).toEqual([line, { ...(CAUSES as any), bad: 2 }])
  expect(both('C002 ' + SEVEN, 'C002 ' + FOUR)).toEqual({ ...(CAUSES as any), bad: 2 })   // 둘째 칸도 번호 꼴이면 첫 칸을 버리고 읽지 않는다
  for (const line of ['- C039(2절)는 C074 의 문장으로도 막힌다', '- C039 | 글머리', 'C039 는 문단이다 | 끝', 'C039', 'C039a | 글', '번호 C039 | 글']) expect([line, both(line, line)]).toEqual([line, CAUSES])
  expect(both('   ' + SEVEN + '  ', '\t' + FOUR + ' ')).toEqual({ ...(CAUSES as any), once: 3, gathered: [...(CAUSES as any).gathered.slice(0, 2), { id: 'C920', sentence: '소제목 뒤의 문장', count: 6, days: 2, state: '아직 안 모임' }, (CAUSES as any).gathered[2]] })
})

test('원인 표: 두 절 밖(첫 `##` 앞 · 3절 · 다른 절)의 번호 줄은 꼴이 맞아도 못 읽은 줄이고, 그 자리의 다른 표 줄은 세지 않는다', () => {
  for (const [line, bad] of [[SEVEN, 1], [FOUR, 1], [SEVEN.slice(2), 1], ['| `c920` | 글 |', 1], ['| C920 | 문장 | 3 | 2 |', 1], ['| fam-91 | 글 |', 0], ['| C920a | 글 |', 0], ['- C920 글머리', 0]] as const) {
    const want = { ...(CAUSES as any), bad }
    expect([line, 'head', parseCauses(TABLE.replace('- 쓰는 법', line + '\n\n- 쓰는 법'))]).toEqual([line, 'head', want])
    expect([line, '3', parseCauses(TABLE + line + '\n')]).toEqual([line, '3', want])
    expect([line, 'other', parseCauses(TABLE + '\n## 참고\n### 소제목\n' + line)]).toEqual([line, 'other', want])
  }
  expect(txt(causeBand(parseCauses(TABLE + SEVEN))[6])).toBe('  원인 표에서 못 읽은 줄 1')
})

test('원인 표: 1절 · 2절 제목 가운데 하나라도 없으면 못 읽음이다', () => {
  const without = (h: string) => TABLE.split('\n').filter(l => !l.startsWith(h)).join('\n')
  for (const [why, t] of [['1절 제목 없음', without('## 1.')], ['2절 제목 없음', without('## 2.')], ['1절까지만 쓰임', TABLE.slice(0, TABLE.indexOf('## 2.'))], ['2절이 소제목', TABLE.replace('## 2.', '### 2.')], ['1절에 마침표 없음', TABLE.replace('## 1.', '## 1')]]) expect([why, parseCauses(t)]).toEqual([why, CAUSES_BROKEN])
  expect(parseCauses(TABLE.slice(0, TABLE.indexOf('## 3.')))).toEqual(CAUSES)
  expect(parseCauses('  ## 1. 두 번  \r\n\r\n## 2. 한 번\r\n')).toEqual({ gathered: [], twice: [], once: 0, bad: 0 })
})

test('원인 표: 1절 · 2절 제목이 모두 없으면 못 읽음, 제목만 있으면 0 · 0 · 0 이고 `### 1.` · `## 10.` 은 절 제목이 아니다', () => {
  for (const t of ['', '# 피드백 원인 표\n\n쓰는 도중', ONE.join('\n'), '### 1. 두 번\n' + ONE[0], '## 10. 열\n' + ONE[0], '## 1.5 반\n' + ONE[0], '##1. 붙임\n' + ONE[0], '## 3. 기록\n' + ONE[0]]) expect(parseCauses(t)).toBe(CAUSES_BROKEN)
  const zero = { gathered: [], twice: [], once: 0, bad: 0 }
  expect(parseCauses('## 1. 두 번 이상 난 원인\n\n## 2. 한 번 난 원인\n')).toEqual(zero)
  expect(parseCauses(table([], []))).toEqual(zero)
  expect(parseCauses('## 2. 한 번\n## 1. 두 번\n' + ONE[0] + '\n## 10. 열\n' + ONE[1])).toEqual({ ...zero, gathered: [(CAUSES as any).gathered[0]], bad: 1 })
  expect(parseCauses('## 2. 한 번\n## 1. 두 번\n' + ONE[0] + '\n## 참고\n' + ONE[1])).toEqual({ ...zero, gathered: [(CAUSES as any).gathered[0]], bad: 1 })
  expect((parseCauses('## 1. 두 번\n## 2. 한 번\n### 12월\n' + c2('C901')) as any).once).toBe(1)
  expect(causeBand(parseCauses(table([], [])), { feedback: null }).map(txt)).toEqual(['피드백 모인 원인 0 · 두 번 난 원인 0 · 한 번 난 원인 0 · 피드백 검토 29일 23시간 후', '  피드백 계열 없음'])
})

// WHY: 상한 1 MiB 까지는 띠가 그대로 읽으므로 되풀이 글자가 가득한 글에서도 길이에 비례해야 한다. 100만 자 문장을 한 자씩 정화하던 판은 그리기 한 번에 7.3초였고(2026-12-23 측정) 그 판에서 이 시험이 실패했다. 문턱은 3000 ms 다.
test('원인 표: 상한 크기의 되풀이 글자도 짧은 시간에 읽고 그린다', () => {
  const n = 1000000
  for (const body of ['|'.repeat(n), '\\|'.repeat(n / 2), '|' + ' '.repeat(n) + 'x', '|' + '-'.repeat(n) + 'x', '#'.repeat(n), '## ' + ' '.repeat(n) + 'x', '## ' + '1'.repeat(n), '|\n'.repeat(n / 2),
    'C' + '1'.repeat(n), '*'.repeat(n), 'C1' + ' '.repeat(n) + 'x', c1('C901', 'a@'.repeat(n / 2), 3, 2), (c1('C901', '문장', 3, 2, AGAIN) + '\n').repeat(12000)]) {
    const t = Date.now()
    const p = parseCauses('## 2. 한 번\n## 1. 두 번\n' + body)
    causeBand(p, { maskOn: true, big: true })
    expect(p).not.toBe(CAUSES_BROKEN)
    expect([body.slice(0, 12), Date.now() - t < 3000]).toEqual([body.slice(0, 12), true])
  }
})

test('원인 보기: 접은 줄은 원인 수와 남은 시간 하나, 펼친 줄은 모인 원인 → 두 번 난 원인 → 다음 물음 한 줄이고 칸이 맞는다', () => {
  const head = '피드백 모인 원인 3 · 두 번 난 원인 2 · 한 번 난 원인 2 · 피드백 검토 29일 23시간 후'
  expect(causeBand(CAUSES, { expanded: false }).map(txt)).toEqual([head])
  expect(causeBand(CAUSES).map(txt)).toEqual([head,
    '  10건 4곳  되풀이됨        조건마다 그 조건만 어긴 입력을 시험에 넣는다',
    '  4건 4곳   되풀이됨        기존 시험을 다른 묶음까지 찾는다',
    '  5건 4곳   고치고 재는 중  원자료의 줄 전체에서 확인한다',
    '  3건 1곳   아직 안 모임    한 일에서만 세 번 났다',
    '  2건 2곳   아직 안 모임    순서도 견주는 값에 넣는다',
    '  원인을 안 붙인 새 실패 0건 · 계열 밖 2건 · 다음 물음: 1건 뒤 C904 순서도 견주는 값에 넣는다'])
  expect(keys(causeBand(CAUSES)[0])).toEqual(keys(causeBand(undefined)[0]))
  expect(txt(causeBand(CAUSES, { expanded: false, review: null })[0])).toBe('피드백 모인 원인 3 · 두 번 난 원인 2 · 한 번 난 원인 2')
})

test('원인 표가 없으면(넘기지 않음 · null) 접힘 · 펼침 · 크게 · 등록부 상태마다 계열 보기 그대로다', () => {
  for (const feedback of [FB, null, FAMILY_BROKEN, parseFamilies(status([]))]) for (const expanded of [false, true]) for (const big of [false, true]) for (const columns of [22, 60, 120, 200]) {
    const o = { feedback, expanded, big, columns }
    expect(causeBand(null, o)).toEqual(causeBand(undefined, o))
    const rows = causeBand(null, o).map(txt).join('\n')
    expect(/모인 원인|원인 표/.test(rows)).toBe(false)
  }
})

test('노란색: «되풀이됨» 과 «지금 볼 차례» 에만 붙고, 횟수 3 이상인 계열만 있으면 하나도 없다(월간 검토 칸의 원래 색은 따로)', () => {
  const over = parseFamilies(status([fam({ count: 9, asked: 9 }), fam({ id: 'fam-2', count: 4, asked: 3 })]))
  const calm = parseCauses(table(ONE.slice(2), []))
  for (const big of [false, true]) {
    expect(yellow(causeBand(calm, { feedback: over, big }))).toEqual([])
    expect(yellow(causeBand(CAUSES, { feedback: over, big }))).toEqual(['되풀이됨', '되풀이됨'])
    expect(yellow(causeBand(CAUSES, { feedback: parseFamilies(status([fam({ count: 6, asked: 3 })], { ask_due: 1 })), big }))).toEqual(['되풀이됨', '되풀이됨', '지금 볼 차례 1'])
  }
  expect(yellow(causeBand(calm, { feedback: over, expanded: false }))).toEqual([])
  expect(yellow(causeBand(calm, { feedback: over, expanded: false, review: { text: '피드백 검토 시점', tone: 'warn' } }))).toEqual(['피드백 검토 시점'])
  expect(yellow(causeBand(undefined, { feedback: over, expanded: false }))).toEqual(['3회 이상 2'])
})

const causeFam = (cause: string, count: number, asked: number, i = 1) => fam({ id: `fam-${i}`, cause, count, asked })
test('다음 물음: 원인마다 max(건수, asked) 위의 3의 배수까지 남은 건수이고, 물을 차례인 것과 일이 1곳인 것(2건도)은 뺀다', () => {
  const left = ([count, days, asked]: number[]) => nextCauses(parseCauses(table([c1('C901', '문장', count, days)], [])), parseFamilies(status([causeFam('C901', count, asked)]))!.families).map(x => x.left)
  expect([[2, 2, 0], [5, 3, 3], [11, 5, 9], [3, 2, 3], [2, 2, 3], [3, 1, 0], [3, 2, 0], [2, 1, 0], [6, 2, 3], [7, 2, 6], [4, 2, 6], [3, 1, 3], [2, 1, 3]].map(left)).toEqual([[1], [1], [1], [3], [4], [], [], [], [], [2], [5], [], []])
  expect(causeBand(parseCauses(table([c1('C901', '한 일에서 두 번', 2, 1)], [])), { feedback: parseFamilies(status([])) }).map(txt).pop()).toBe('  원인을 안 붙인 새 실패 0건')
})

test('다음 물음: 남은 건수가 적은 순 · 건수 큰 순으로 셋이고, asked 는 같은 번호의 원인 계열에서만 읽는다(없으면 0)', () => {
  const p = parseCauses(table([c1('C901', '가', 2, 2), c1('C902', '나', 7, 2), c1('C903', '다', 5, 2, AGAIN), c1('C904', '라', 8, 2), c1('C905', '마', 9, 2)], []))
  const got = (fs: object[]) => nextCauses(p, parseFamilies(status(fs))!.families).map(x => [x.c.id, x.left])
  const fs = [causeFam('C902', 7, 6, 1), causeFam('C903', 5, 3, 2), causeFam('C904', 8, 6, 3), causeFam('C905', 9, 9, 4)]
  expect(got(fs)).toEqual([['C904', 1], ['C903', 1], ['C901', 1]])
  expect(got([...fs].reverse())).toEqual(got(fs))
  expect(got([fam({ id: 'fam-5', count: 7, asked: 6, text: 'C902' })])).toEqual([['C901', 1]])
  expect(nextCauses(parseCauses(table([], [])), [])).toEqual([])
})

const lastRow = (feedback: any, o: Record<string, unknown> = {}) => { const r = causeBand(CAUSES, { feedback, ...o }).map(txt); return r[r.length - 1] }
test('맨 아래 줄: 지금 볼 차례(0 이면 뺌) · 안 붙인 새 실패(늘) · 계열 밖(0 이면 뺌) · 다음 물음(없으면 뺌) 차례이고 역할과 축의 합계 · 계열 수는 없다', () => {
  const calm = parseCauses(table([c1('C905', '한 일에서만', 3, 1)], []))
  const next = ' · 다음 물음: 1건 뒤 C904 순서도 견주는 값에 넣는다'
  for (const ask_due of [0, 2]) for (const unattached of [0, 5]) for (const unassigned of [0, 3]) for (const causes of [CAUSES, calm]) {
    const fb = parseFamilies(status([fam({ count: 105, asked: 0 })], { ask_due, unattached, unassigned, family_total: 120, signal_due: 1 }))
    const rows = causeBand(causes, { feedback: fb }).map(txt)
    expect(rows[rows.length - 1]).toBe('  ' + (ask_due ? '지금 볼 차례 2 · ' : '') + `원인을 안 붙인 새 실패 ${unattached}건` + (unassigned ? ' · 계열 밖 3건' : '') + (causes === CAUSES ? next : ''))
    expect(/105|120|새로 쌓인|계열 \d/.test(rows.join('\n').replace('계열 밖', ''))).toBe(false)
  }
  const long = parseCauses(table([c1('C901', '긴 문장 '.repeat(60), 2, 2)], []))
  const due = parseFamilies(status([], { ask_due: 1, unattached: 2 }))
  for (const columns of [50, 60, 80]) expect(causeBand(long, { columns, feedback: due }).map(txt).pop()!.startsWith('  지금 볼 차례 1 · 원인을 안 붙인 새 실패 ')).toBe(true)
})

test('맨 아래 줄: 물은 배수는 원인 계열에서 읽어 이미 물은 원인의 다음 배수를 보이고, 옛 스크립트의 status 도 그린다', () => {
  const asked = [causeFam('C901', 10, 9, 1), causeFam('C902', 4, 3, 2), causeFam('C903', 5, 3, 3), causeFam('C904', 0, 3, 4)]
  expect(lastRow(parseFamilies(status(asked)))).toBe('  원인을 안 붙인 새 실패 0건 · 다음 물음: 1건 뒤 C903 원자료의 줄 전체에서 확인한다 · 2건 뒤 C901 조건마다 그 조건만 어긴 입력을 시험에 넣는다 · 2건 뒤 C902 기존 시험을 다른 묶음까지 찾는다')
  expect(lastRow(parseFamilies(status([])))).toBe('  원인을 안 붙인 새 실패 0건 · 다음 물음: 1건 뒤 C904 순서도 견주는 값에 넣는다')
})

test('등록부가 없거나 깨짐: 원인 줄은 그대로 보이고 맨 아래는 «피드백 계열 없음», 깨지면 첫 줄 경고는 종전 그대로이고 맨 아래 줄이 없다', () => {
  const causes = causeBand(CAUSES).slice(1, 6).map(txt)
  expect(causeBand(CAUSES, { feedback: null }).slice(1).map(txt)).toEqual([...causes, '  피드백 계열 없음'])
  expect(txt(causeBand(CAUSES, { feedback: null })[0]).startsWith('피드백 모인 원인 3 · ')).toBe(true)
  const broken = causeBand(CAUSES, { feedback: FAMILY_BROKEN })
  expect(broken.slice(1).map(txt)).toEqual(causes)
  expect(broken[0]).toEqual(causeBand(undefined, { feedback: FAMILY_BROKEN })[0])
  expect(causeBand(CAUSES, { feedback: FAMILY_BROKEN, expanded: false })).toEqual(causeBand(undefined, { feedback: FAMILY_BROKEN, expanded: false }))
})

test('원인 줄: 두 묶음을 합쳐 12개까지이고 나머지는 «외 N개», 못 읽은 줄은 그 뒤 · 맨 아래 줄 앞에 빨갛게 나오고 접은 줄에는 없다', () => {
  const last = '  원인을 안 붙인 새 실패 0건 · 계열 밖 2건 · 다음 물음: 1건 뒤 C50 두번0 · 1건 뒤 C51 두번1 · 1건 뒤 C52 두번2'
  const rows = (n: number, m: number, bad: string[] = []) => causeBand(parseCauses(table([...Array.from({ length: n }, (_, i) => c1(`C${i + 1}`, `모임${i}`, 3, 2)), ...Array.from({ length: m }, (_, i) => c1(`C${i + 50}`, `두번${i}`, 2, 2)), ...bad], []))).map(txt)
  expect(CAUSE_ROWS).toBe(12)
  expect(rows(4, 8).length).toBe(1 + 12 + 1)
  expect(rows(4, 8).some(l => l.startsWith('  외 '))).toBe(false)
  expect(rows(4, 9).slice(13)).toEqual(['  외 1개', last])
  expect(rows(14, 3).slice(12)).toEqual(['  3건 2곳  아직 안 모임  모임11', '  외 5개', last])
  expect(rows(14, 3, ['| C99 | 짧음 |', '| c98 | 짧음 |']).slice(13)).toEqual(['  외 5개', '  원인 표에서 못 읽은 줄 2', last])
  const bad = parseCauses(table([...ONE, '| C99 | 짧음 |'], []))
  for (const feedback of [FB, null, FAMILY_BROKEN]) expect(causeBand(bad, { feedback }).flat().filter(s => /못 읽은 줄/.test(s.text)).map(s => [s.text, s.tone])).toEqual([['원인 표에서 못 읽은 줄 1', 'hot']])
  expect(txt(causeBand(bad, { expanded: false })[0]).includes('못 읽')).toBe(false)
})

test('못 읽음: 계열 보기를 그대로 두고 첫 줄의 계열 칸 뒤 · 남은 시간 앞에 빨간 칸 하나, 펼치면 어느 폭 · 어느 등록부 상태에서도 끝줄에 남는다', () => {
  expect(causeBand(CAUSES_BROKEN, { expanded: false }).map(txt)).toEqual(['피드백 계열 3 · 3회 이상 1 · 계열 밖 2건 · 원인 표 못 읽음 · 피드백 검토 29일 23시간 후'])
  expect(txt(causeBand(CAUSES_BROKEN, { expanded: false, feedback: null })[0])).toBe('피드백 계열 없음 · 원인 표 못 읽음')
  expect(txt(causeBand(CAUSES_BROKEN, { expanded: false, feedback: FAMILY_BROKEN })[0])).toBe('피드백 계열 등록부 깨짐(계열 물음 · 알림 멈춤, 세션 시작 경고 참고) · 원인 표 못 읽음')
  expect(causeBand(CAUSES_BROKEN)[0].filter((s: any) => s.tone === 'hot').map((s: any) => s.text)).toEqual(['원인 표 못 읽음'])
  for (const feedback of [FB, null, FAMILY_BROKEN, parseFamilies(status([]))]) for (const columns of [22, 40, 80, 120, 200]) for (const big of [false, true]) {
    const o = { feedback, columns, big }
    const rows = causeBand(CAUSES_BROKEN, o)
    expect(rows.slice(1, -1)).toEqual(causeBand(undefined, o).slice(1))
    expect(rows[rows.length - 1].map((s: any) => [s.text, s.tone])).toEqual([['  ', 'base'], ['원인 표 못 읽음', 'hot']])
  }
  expect(txt(causeBand(CAUSES_BROKEN, { expanded: false, columns: 100 })[0])).toBe(txt(causeBand(undefined, { expanded: false, columns: 100 })[0]))
})

test('원인 보기의 폭: 어느 폭에서도 줄이 한도 안이고 📝 · 상세가 남으며, 접은 줄은 한 번 난 원인 → 두 번 난 원인 → 머리 낱말 차례로 빠지고 남은 시간은 끝까지 남는다', () => {
  const secs = parseCauses(table([...ONE, c1('C908', '긴 문장 '.repeat(60), 120, 100, '모르는 글'), '| C99 | 짧음 |'], [c2('C906')]))
  for (const causes of [CAUSES, secs, CAUSES_BROKEN]) for (let columns = 22; columns <= 200; columns++) for (const [expanded, big] of [[false, false], [true, false], [true, true]]) {
    const rows = causeBand(causes, { columns, expanded, big, news: '📰 뉴스 크게' })
    if (rows.some(r => lineWidth(r) > columns - 4) || keys(rows[0])[0] !== 'band-feed' || !keys(rows[0]).includes('band-toggle')) throw new Error(`폭 ${columns} · 펼침 ${expanded} · 크게 ${big}`)
  }
  const tail = '피드백 검토 29일 23시간 후'
  const heads = ['피드백 모인 원인 3 · 두 번 난 원인 2 · 한 번 난 원인 2 · ', '피드백 모인 원인 3 · 두 번 난 원인 2 · ', '피드백 모인 원인 3 · ', '모인 원인 3 · ', '']
  const seen: string[] = []
  for (let columns = 200; columns >= 64; columns--) {
    const t = txt(causeBand(CAUSES, { columns, expanded: false })[0])
    expect(t.endsWith(tail)).toBe(true)
    if (seen[seen.length - 1] !== t.slice(0, -tail.length)) seen.push(t.slice(0, -tail.length))
  }
  expect(seen).toEqual(heads)
  expect([80, 100, 120, 200].map(columns => txt(causeBand(CAUSES, { columns, expanded: false })[0]))).toEqual([3, 2, 1, 0].map(i => heads[i] + tail))
})

test('원인 문장은 원인 줄에서도 맨 아래 줄에서도 정화 → 가림 → 자르기라 상한에 걸친 토큰의 앞 조각이 보이지 않는다', () => {
  const token = 'AKIA' + 'ZZZZ' + 'QQ' + '0123456789'
  const seen = (t: string) => Array.from({ length: token.length - 3 }, (_, i) => token.slice(0, i + 4)).some(p => t.includes(p))
  const long = '가'.repeat(72) + ' ' + token
  const split = '짧은 글 ' + token.slice(0, 10) + String.fromCodePoint(0x200b) + token.slice(10)
  for (const s of [long, split]) for (const big of [false, true]) {
    const rows = causeBand(parseCauses(table([c1('C901', s, 2, 2)], [])), { big, columns: 400, maskOn: true }).map(txt)
    expect([rows.length, rows[2].includes('다음 물음: 1건 뒤 C901 ')]).toEqual([3, true])
    for (const r of rows.slice(1)) expect([seen(r), /가림/.test(r)]).toEqual([false, true])
  }
  expect(seen(causeBand(parseCauses(table([c1('C901', split, 3, 2)], [])), { columns: 400 }).map(txt).join(''))).toBe(true)   // 가림을 끄면 보인다
})

test('크게: 원인 문장과 맨 아래 줄이 폭에 맞춰 여러 줄로 펴지고, 작게는 한 줄씩이다', () => {
  const causes = parseCauses(table([c1('C901', SUM100, 2, 2, AGAIN)], [])) as any
  const fb = parseFamilies(status([]))
  const small = causeRows(causes, fb, true, 60).map(txt), rows = causeRows(causes, fb, true, 60, true).map(txt)
  expect(small.length).toBe(2)
  const at = rows.findIndex(l => l.startsWith('  원인을 안 붙인'))
  expect(joined(rows.slice(0, at), '  2건 2곳  되풀이됨  ', 21)).toBe(SUM100)
  expect(joined(rows.slice(at), '  원인을 안 붙인 새 실패 0건 · 다음 물음: 1건 뒤 C901 ', 2)).toBe(SUM100)
  expect(at).toBeGreaterThan(1)
})

// ---- 원인 표 읽기 배선 ----
const FAM_OK = status([fam({ count: 2, title: '제목', summary: '지어낸 요약', example: '지어낸 예시' })])
const OTHER = table([c1('C901', '바뀐 문장', 3, 2)], [])
const file = (text: string, mtime = 1): CauseFile => ({ text, mtime, reads: 0 })
async function openBand($, on, sim: Sim, more: More = {}) {
  const log = newLog()
  const clock = stubs(on, sim, [sess(SELF, '나')], log, more)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' })
  await ui.press({ key: 'band-feed' })
  await ui.press({ key: 'band-toggle' })
  const view = async () => {
    if (await ui.find({ type: 'Text', text: '원인 표 못 읽음' })) return (await ui.find({ type: 'Text', text: '지어낸 요약' })) ? '못 읽음' : '못 읽음(계열 없음)'
    const g = await ui.find({ type: 'Text', text: /^모인 원인 \d+$/ })
    return g ? String(g.children[0]) : (await ui.find({ type: 'Text', text: '지어낸 요약' })) ? '계열' : '계열 없음'
  }
  return { log, clock, ui, view }
}

test('배선 · 원인: 표가 없으면 읽지 않고 계열 보기, 생기면 5초 안에 원인 보기, 서명이 그대로면 10분에 한 번만 다시 읽고, 지워지면 계열 보기로 돌아간다', async ($, on) => {
  const sim: Sim = { status: FAM_OK, mtime: 1, exists: true }
  const { clock, ui, view, log } = await openBand($, on, sim)
  expect(await view()).toBe('계열')
  const f = sim.causes = file(TABLE)
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 1])
  expect(await ui.find({ type: 'Text', text: '조건마다 그 조건만 어긴 입력을 시험에 넣는다' })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: '지어낸 요약' })).toBeUndefined()
  await ticks(clock, 3)
  expect(f.reads).toBe(1)
  await clock.advance(600000)
  await settle(clock)
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 2])
  f.text = OTHER
  f.mtime = 2
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['모인 원인 1', 3])
  sim.causes = undefined
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['계열', 3])
  expect(log.claims.length).toBe(0)
  await ui.unmount()
})

test('배선 · 원인: 읽기 실패는 값이 없으면 계열 보기, 있으면 직전 값, 못 읽음이면 못 읽음을 그대로 두고 다음 주기마다 다시 읽는다', async ($, on) => {
  const f = file(TABLE)
  f.fail = true
  const { clock, ui, view } = await openBand($, on, { status: FAM_OK, mtime: 1, exists: true, causes: f })
  expect([await view(), f.reads]).toEqual(['계열', 1])
  await ticks(clock, 2)
  expect([await view(), f.reads]).toEqual(['계열', 3])
  f.fail = false
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 4])
  Object.assign(f, { fail: true, mtime: 2, text: OTHER })
  await ticks(clock, 2)
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 6])
  Object.assign(f, { fail: false, text: '쓰는 도중' })
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['못 읽음', 7])
  Object.assign(f, { fail: true, mtime: 3, text: TABLE })
  await ticks(clock, 2)
  expect([await view(), f.reads]).toEqual(['못 읽음', 9])
  f.fail = false
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 10])
  await ui.unmount()
})

test('배선 · 원인: 두 절 제목이 없으면 못 읽음이고 서명이 바뀌거나 10분이 지나야 다시 읽으며, 지워지면 계열 보기다', async ($, on) => {
  const f = file('쓰는 도중')
  const sim: Sim = { status: FAM_OK, mtime: 1, exists: true, causes: f }
  const { clock, ui, view } = await openBand($, on, sim)
  await ticks(clock, 3)
  expect([await view(), f.reads]).toEqual(['못 읽음', 1])
  await clock.advance(600000)
  await settle(clock)
  expect([await view(), f.reads]).toEqual(['못 읽음', 2])
  Object.assign(f, { text: TABLE, mtime: 2 })
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 3])
  Object.assign(f, { text: '다시 쓰는 도중', mtime: 3 })
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['못 읽음', 4])
  sim.causes = undefined
  await ticks(clock, 1)
  expect(await view()).toBe('계열')
  await ui.unmount()
})

// WHY: 상한은 글자 수가 아니라 stat 의 바이트다. 한글은 한 자가 3바이트라 상한을 한 바이트 넘긴 글도 글자 수로는 상한의 절반이 안 된다.
test('배선 · 원인: 크기 상한은 바이트로 재어 정확히 1 MiB 는 읽고 한 바이트 넘으면 읽지 않고 못 읽음이다', async ($, on) => {
  const bytes = (t: string) => new TextEncoder().encode(t).length
  const han = '한'.repeat(Math.floor((CAUSES_MAX - bytes(TABLE)) / 3))
  const at = TABLE + han + 'x'.repeat(CAUSES_MAX - bytes(TABLE) - bytes(han))
  expect([CAUSES_MAX, bytes(at), at.length < CAUSES_MAX / 2]).toEqual([1048576, 1048576, true])
  const f = file(at)
  const { clock, ui, view } = await openBand($, on, { status: FAM_OK, mtime: 1, exists: true, causes: f })
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 1])
  Object.assign(f, { text: at + 'x', mtime: 2 })
  await ticks(clock, 3)
  expect([await view(), f.reads]).toEqual(['못 읽음', 1])
  Object.assign(f, { text: at, mtime: 3 })
  await ticks(clock, 1)
  expect([await view(), f.reads]).toEqual(['모인 원인 3', 2])
  await ui.unmount()
})

test('배선 · 원인: 등록부가 없거나 깨져도 원인 표를 읽어 보인다', async ($, on) => {
  const f = file(TABLE)
  const sim: Sim = { status: '{"state":null,"reason":"broken"}', statusCode: 2, mtime: 1, exists: false, causes: f }
  const { clock, ui, view } = await openBand($, on, sim)
  expect(await view()).toBe('모인 원인 3')
  expect(await ui.find({ type: 'Text', text: '피드백 계열 없음' })).toBeDefined()
  sim.exists = true
  await ticks(clock, 1)
  expect(await ui.find({ type: 'Text', text: /피드백 계열 등록부 깨짐/ })).toBeDefined()
  expect(await ui.find({ type: 'Text', text: '조건마다 그 조건만 어긴 입력을 시험에 넣는다' })).toBeDefined()
  await ui.unmount()
})

for (const [name, late] of [['성공', {}], ['실패', { fail: true }]] as const) {
  test(`배선 · 원인 · 늦게 온 옛 읽기(${name}): 먼저 시작한 읽기가 나중에 끝나도 새 값을 덮거나 다시 읽게 하지 않고, 그동안 띠의 다른 칸은 멈추지 않는다`, async ($, on) => {
    let release = () => {}
    const f = file(TABLE)
    const sim: Sim = { status: FAM_OK, mtime: 1, exists: true, causes: f }
    const { clock, ui, view, log } = await openBand($, on, sim)
    Object.assign(f, { mtime: 2, gate: new Promise<void>(r => { release = r }), ...late })
    await ticks(clock, 1)
    expect([await view(), f.reads]).toEqual(['모인 원인 3', 2])
    Object.assign(f, { text: OTHER, mtime: 3, gate: undefined, fail: false })
    sim.mtime = 2
    await ticks(clock, 1)
    expect([await view(), f.reads, log.status]).toEqual(['모인 원인 1', 3, 3])
    release()
    await settle(clock)
    await ticks(clock, 2)
    expect([await view(), f.reads]).toEqual(['모인 원인 1', 3])
    await ui.unmount()
  })
}

for (const [name, want, change] of [['지워짐', '계열', (sim: Sim) => { sim.causes = undefined }],
  ['상한 초과', '못 읽음', (sim: Sim) => { sim.causes = file('x'.repeat(CAUSES_MAX + 1), 2) }]] as const) {
  test(`배선 · 원인 · 읽는 도중 표가 ${name}: 늦게 끝난 옛 읽기가 옛 값을 되살리지 않는다`, async ($, on) => {
    let release = () => {}
    const f = file(TABLE)
    f.gate = new Promise<void>(r => { release = r })
    const sim: Sim = { status: FAM_OK, mtime: 1, exists: true, causes: f }
    const { clock, ui, view } = await openBand($, on, sim)
    expect([await view(), f.reads]).toEqual(['계열', 1])
    change(sim)
    await ticks(clock, 1)
    expect(await view()).toBe(want)
    release()
    await settle(clock)
    expect(await view()).toBe(want)
    await ticks(clock, 2)
    expect([await view(), f.reads]).toEqual([want, 1])
    await ui.unmount()
  })
}

// WHY: 원인의 횟수는 표에만 있다. 표를 고친 뒤 등록부 · 대장이 그대로라고 status 를 부르지 않으면 물을 차례를 10분 뒤에야 안다(계획 2026-12-24-feedback-fires-per-cause.md 3.5).
test('배선 · 원인: 표의 수정 시각만 바뀌어도 5초 안에 status 를 한 번 더 부르고, 그대로면 부르지 않는다', async ($, on) => {
  const f = file(TABLE)
  const { clock, ui, log } = await openBand($, on, { status: FAM_OK, mtime: 1, exists: true, causes: f })
  await ticks(clock, 2)
  expect(log.status).toBe(1)
  f.mtime = 2
  await ticks(clock, 1)
  expect(log.status).toBe(2)
  await ticks(clock, 2)
  expect(log.status).toBe(2)
  await ui.unmount()
})

for (const [name, due, claimOut, text] of [
  ['신호만 있음', { signal_due: 1 }, '{"family":"fam-2","signal":3}', '[원인 붙이기] fam-2 · 새 실패 3건 · '],
  ['원인 물음', { ask_due: 1 }, '{"family":"fam-31","mult":6,"count":6,"stage":2,"block":false,"cause":"C028"}', '[피드백 계열 물음] 원인 C028 · 6회(6회 물음) · '],
  ['원인 번호의 꼴이 틀림', { ask_due: 1 }, '{"family":"fam-31","mult":6,"count":6,"stage":2,"block":false,"cause":"C1x"}', null],
  ['신호 건수가 3의 배수가 아님', { signal_due: 1 }, '{"family":"fam-2","signal":4}', null]] as const) {
  test(`배선 · 원인 · 맡기: ${name} 이면 한 번 맡고 ${text ? '그 글을 한 번 넣는다' : '글을 넣지 않는다'}`, async ($, on) => {
    const log = newLog()
    const clock = stubs(on, { status: status([], due), mtime: 1, exists: true, claimOut }, [sess(SELF, '나')], log)
    await begin($, clock)
    await ticks(clock, 3)
    expect(log.claims).toEqual([['family-claim', SELF]])
    expect(log.submits.map(t => text !== null && t.startsWith(text))).toEqual(text ? [true] : [])
  })
}

for (const [name, make] of [['원인 표 있음', () => file(TABLE)], ['못 읽음', () => file('쓰는 도중')], ['읽기 실패', () => ({ ...file(TABLE), fail: true })]] as const) {
  test(`배선 · 원인 · 물음: ${name} 에서도 계열 물음은 종전처럼 한 번 맡고 같은 글을 넣는다`, async ($, on) => {
    const { clock, ui, log } = await openBand($, on, { status: DUE, mtime: 1, exists: true, claimOut: '{"family":"fam-1","mult":6,"count":7,"stage":2,"block":false}', causes: make() })
    await ticks(clock, 3)
    expect(log.claims).toEqual([['family-claim', SELF]])
    expect(log.submits).toEqual([askLine({ family: 'fam-1', mult: 6, count: 7 })])
    await ui.unmount()
  })
}
