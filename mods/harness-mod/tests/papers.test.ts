import { expect, mock, test } from 'claude-code/testing'
import { buildBand } from '../hooks/band/model.js'
import { cleanOpen, isListProblem, paperGroups, parsePapers, removeNotice } from '../hooks/band/papers.js'
import { linkHref } from '../hooks/band/view.js'
import { lineWidth } from '../hooks/band/width.js'

// 세션별 논문 목록(docs/superpowers/specs/2026-12-23-band-paper-list.md). 시험 이름 앞에 요구 번호를 적는다.
const sidOf = (c: string) => `${c.repeat(8)}-${c.repeat(4)}-4${c.repeat(3)}-8${c.repeat(3)}-${c.repeat(12)}`
const ME = sidOf('0'), ABC = sidOf('a'), LAB = sidOf('b'), TWIN = sidOf('c'), GONE = sidOf('d')
const DOC = '/lt/papers/모델 붙이기/review.md'
const HREF = 'file:///lt/papers/%EB%AA%A8%EB%8D%B8%20%EB%B6%99%EC%9D%B4%EA%B8%B0/review.md'
let seq = 0
const paper = (sid: string, kind: string, title: string, more: object = {}) => ({ id: (++seq).toString(16).padStart(8, '0'), sid, kind, title, state: 'none', doc: null, ...more })
const SESSIONS = [
  { sid: LAB, name: '[Research] Benchmark Labs', status: 'busy' }, { sid: ME, name: '[Harness] Manager', status: 'busy' },
  { sid: ABC, name: '[PRJ] 2.0.0', status: 'idle' }, { sid: TWIN, name: '[PRJ] 2.0.0', status: 'idle' }]
const SERVER = { gpus: [{ i: 0, util: 96, used: 26419, total: 81920 }], mem: { total: 503 * 2 ** 30, avail: 212 * 2 ** 30 }, disk: { total: 931 * 2 ** 30, avail: 321 * 2 ** 30 }, sessions: SESSIONS }
const REVIEW = { text: '피드백 검토 15일 3시간 후', tone: 'dim' }
const LIST = [
  paper(LAB, 'ref', 'How transferable are features in deep neural networks'), paper(LAB, 'read', 'Revisiting Model Stitching', { state: 'ready', doc: DOC }),
  paper(LAB, 'read', 'BRECQ', { state: 'pending' }), paper(ABC, 'read', 'ZipIt!', { state: 'ready', doc: 'https://arxiv.org/abs/2305.03053' }),
  paper(TWIN, 'ref', 'Recon'), paper(GONE, 'read', '끝난 세션의 논문')]
const band = (o: object = {}) => buildBand({ work: null, server: SERVER, selfSid: ME, columns: 200, expanded: false, review: REVIEW, papers: LIST, ...o })
const txt = (row: any[]) => row.map(s => s.text).join('')
const right = (rows: any[][]) => rows.map(r => r.slice(r.findIndex(s => s.divider) + 1))
const section = (rows: any[][]) => { const r = right(rows).map(txt); const i = r.indexOf('논문'); return i < 0 ? [] : r.slice(i).filter(Boolean) }
const keys = (rows: any[][]) => rows.flat().filter(s => s.key).map(s => s.key)

test('NFR-1 parsePapers: 꼴이 맞는 항목만 남기고, 목록이 아니면 null, 막힌 문서의 주소는 버린다', () => {
  const ok = LIST[1]
  const out = (items: unknown) => parsePapers(JSON.stringify({ ok: true, items }))
  expect(out([ok])).toEqual([ok])
  for (const bad of [null, 1, 'x', [], {}, { ...ok, id: 'xyz' }, { ...ok, id: 1 }, { ...ok, sid: 'b' }, { ...ok, kind: 'skim' }, { ...ok, title: ' ' }, { ...ok, title: 3 }, { ...ok, title: 'x'.repeat(201) },
    { ...ok, state: 'constructor' }, { ...ok, doc: 1 }, (({ doc: _d, ...r }) => r)(ok), (({ state: _s, ...r }) => r)(ok)]) expect(out([bad, ok])).toEqual([ok])
  expect(out([ok, { ...ok, title: '같은 id' }])).toEqual([ok])
  expect(out([{ ...ok, state: 'blocked' }])[0].doc).toBe(null)
  expect(out(Array.from({ length: 300 }, () => paper(LAB, 'read', 'x'))).length).toBe(200)
  for (const t of ['', 'x', 'null', '[]', '{}', '{"ok":true}', '{"ok":true,"items":{}}', '{"ok":false,"reason":"broken"}', undefined]) expect(parsePapers(t)).toBe(null)
  expect(isListProblem('{"ok":false,"reason":"broken"}')).toBe(true)
  for (const t of ['', 'null', '{"ok":true,"items":[]}', '{}']) expect(isListProblem(t)).toBe(false)
})

test('NFR-2: 보일 논문이 없으면 접힌 띠와 펼친 띠가 논문을 모르는 때와 글자까지 같다', () => {
  for (const columns of [16, 24, 40, 58, 59, 80, 100, 120, 160, 200, 220]) for (const expanded of [false, true]) for (const review of [null, REVIEW]) {
    const o = { columns, expanded, review }
    const plain = band({ ...o, papers: undefined })
    for (const papers of [null, [], [LIST[5]], 'x', {}]) expect(band({ ...o, papers })).toEqual(plain)
    expect(band({ ...o, papers: [LIST[0]], hidden: new Set([LAB]) })).toEqual(band({ ...o, papers: undefined, hidden: new Set([LAB]) }))
    expect(band({ ...o, server: null })).toEqual(band({ ...o, server: null, papers: undefined }))
  }
})

test('FR-1: 접힌 띠의 서버 줄에서 검토 칸 오른쪽에 «참고 N건 · 정독 M건» 을 보이고 0건인 쪽은 뺀다', () => {
  expect(txt(band()[1]).endsWith(' │ 피드백 검토 15일 3시간 후 │ 참고 2건 · 정독 3건')).toBe(true)
  expect(txt(band({ review: null })[1]).endsWith('321/931G │ 참고 2건 · 정독 3건')).toBe(true)
  expect(txt(band({ papers: [LIST[0]] })[1]).endsWith('후 │ 참고 1건')).toBe(true)
  expect(txt(band({ papers: [LIST[1]] })[1]).endsWith('후 │ 정독 1건')).toBe(true)
  expect(band()[0]).toEqual(band({ papers: null })[0])
  expect(band().length).toBe(2)
})

test('FR-1: 폭이 모자라면 논문 칸이 가장 먼저 빠지고 다른 칸은 그대로다(20 ~ 220열)', () => {
  const seen = new Set<string>()
  for (let columns = 20; columns <= 220; columns++) for (const review of [REVIEW, null]) {
    const base = band({ columns, review, papers: null })[1], got = band({ columns, review })[1]
    const cut = !!review && !txt(base).includes(REVIEW.text)
    const added = txt(got).slice(txt(base).length)
    expect(got.slice(0, base.length)).toEqual(base)
    expect(['', ' │ 참고 2건 · 정독 3건']).toContain(added)
    expect(lineWidth(got)).toBeLessThanOrEqual(Math.max(lineWidth(base), columns - 4))
    if (cut) expect(added).toBe('')
    if (!cut && lineWidth(base) + 24 <= columns - 4) expect(added).not.toBe('')
    seen.add(cut ? '검토도 빠짐' : added ? '다 보임' : '논문만 빠짐')
  }
  expect([...seen].sort()).toEqual(['검토도 빠짐', '논문만 빠짐', '다 보임'].sort())
})

test('FR-2: 펼친 띠는 검토 줄 뒤 빈 줄 하나 다음에 «논문» 과 세션 머리 줄을 두고, 처음에는 모두 접혀 있다', () => {
  const r = right(band({ expanded: true })).map(txt)
  const at = r.indexOf('피드백 검토 15일 3시간 후')
  expect(r.slice(at, at + 6)).toEqual(['피드백 검토 15일 3시간 후', '', '논문', '[PRJ] 2.0.0 · 정독 1건 [펼치기]', '[PRJ] 2.0.0 · 참고 1건 [펼치기]', '[Research] Benchmark Labs · 참고 1건 · 정독 2건 [펼치기]'])
  const n = right(band({ expanded: true, review: null })).map(txt)
  const disk = n.findIndex(t => t.includes('321/931G'))
  expect(n.slice(disk + 1, disk + 3)).toEqual(['', '논문'])
  const disks = right(band({ expanded: true, review: null, server: { ...SERVER, disks: [{ dev: 'sda', kind: 'SSD', mount: '/', total: 931 * 2 ** 30, avail: 321 * 2 ** 30 }] } })).map(txt)
  expect(disks.slice(disks.findIndex(t => t.includes('sda')) + 1).slice(0, 2)).toEqual(['', '논문'])
})

test('FR-2 · FR-10: 한 세션만 펼치면 그 세션의 논문만 정독 → 참고 차례로 나오고, 이름이 같은 두 세션은 섞이지 않는다', () => {
  expect(section(band({ expanded: true, papersOpen: new Set([LAB]) })).slice(1)).toEqual(['[PRJ] 2.0.0 · 정독 1건 [펼치기]', '[PRJ] 2.0.0 · 참고 1건 [펼치기]', '[Research] Benchmark Labs · 참고 1건 · 정독 2건 [접기]',
    '[제거] 정독 Revisiting Model Stitching', '[제거] 정독 BRECQ 정리 전', '[제거] 참고 How transferable are features in deep neural networks 정리 전'])
  expect(section(band({ expanded: true, papersOpen: new Set([TWIN]) })).slice(1, 4)).toEqual(['[PRJ] 2.0.0 · 정독 1건 [펼치기]', '[PRJ] 2.0.0 · 참고 1건 [접기]', '[제거] 참고 Recon 정리 전'])
  const mine = [paper(ME, 'read', '내 논문'), ...LIST]
  expect(section(band({ expanded: true, papers: mine }))[1]).toBe('[Harness] Manager · 정독 1건 [펼치기]')
})

test('FR-6: 숨긴 세션 · 세션 표에 없는 세션은 묶음과 합계 둘 다에서 빠지고, 합계는 펼친 띠의 합과 같다', () => {
  for (const hidden of [new Set(), new Set([LAB]), new Set([ABC, TWIN]), new Set([ME, LAB])]) {
    const papers = [paper(ME, 'read', '내 논문'), ...LIST]
    const heads = section(band({ expanded: true, papers, hidden })).filter(t => t.includes('[펼치기]'))
    const sum = (w: string) => heads.reduce((n, t) => n + Number((t.match(new RegExp(`${w} (\\d+)건`)) || [0, 0])[1]), 0)
    const total = txt(band({ papers, hidden })[1])
    expect(total.includes(`참고 ${sum('참고')}건`)).toBe(sum('참고') > 0)
    expect(total.endsWith(`정독 ${sum('정독')}건`)).toBe(true)
    expect(heads.some(t => t.includes('Benchmark Labs'))).toBe(!hidden.has(LAB))
    expect(heads[0]).toContain('[Harness] Manager')
  }
  expect(paperGroups(LIST, [...SESSIONS, SESSIONS[0], null, { sid: 3 }], ME).map(g => g.sid)).toEqual([ABC, TWIN, LAB])
})

test('FR-2 · FR-10: 모든 폭에서 머리 줄은 한 줄이고 [펼치기] 가 온전하며, 같은 key 의 버튼이 둘 생기지 않는다(16 ~ 220열)', () => {
  // WHY: expect 를 폭마다 부르면 1,200번의 그리기에서 시험 상한 5초를 넘는다(2026-12-23 실측 57초). 어긋난 것만 모아 한 번에 견준다.
  const all = new Set([ABC, LAB, TWIN]), whole = new Set(['[펼치기]', '[접기]', '[제거]', '[확정]', '[취소]']), bad: string[] = []
  for (let columns = 16; columns <= 220; columns += columns < 70 ? 1 : 7) for (const split of [0, 40, -40]) for (const paperConfirm of [null, LIST[1].id]) {
    const rows = band({ expanded: true, columns, split, papersOpen: all, paperConfirm })
    const ks = keys(rows), at = `${columns}/${split}/${paperConfirm}`
    if (new Set(ks).size !== ks.length) bad.push(`${at} 겹친 key`)
    if (rows.flat().some(s => s.key?.startsWith('band-paper-') && !whole.has(s.text))) bad.push(`${at} 갈라진 버튼`)
    if (rows.slice(1).some(r => lineWidth(r) > columns - 4)) bad.push(`${at} 넘친 줄`)
    if (columns >= 40 && ![ABC, LAB, TWIN].every(x => ks.includes(`band-paper-open-${x}`))) bad.push(`${at} 머리 줄 버튼 없음`)
  }
  expect(bad).toEqual([])
})

test('FR-2: 폭이 모자라면 세션 이름을 먼저 줄이고 건수와 버튼은 남긴다', () => {
  const head = (columns: number) => section(band({ expanded: true, columns, papers: [LIST[0], LIST[1]] }))[1]
  expect(head(120)).toBe('[Research] Benchmark Labs · 참고 1건 · 정독 1건 [펼치기]')
  expect(head(100)).toBe('[Research] Eff… · 참고 1건 · 정독 1건 [펼치기]')
  expect(head(72)).toBe('[Researc… · 참고1 정독1 [펼치기]')
  expect(head(56)).toBe('[Res… · 참1 정1 [펼치기]')
})

test('FR-3 · FR-4: 문서가 있으면 제목에 링크를 달고, 아직 없으면 «정리 전», 막힌 문서는 제목만', () => {
  const papers = [LIST[1], LIST[2], paper(LAB, 'read', '막힘', { state: 'blocked' })]
  const rows = right(band({ expanded: true, papers, papersOpen: new Set([LAB]) }))
  expect(rows.flat().filter(s => s.link).map(s => [s.text, s.link])).toEqual([['Revisiting Model Stitching', DOC]])
  expect(rows.map(txt).filter(t => t.startsWith('[제거]'))).toEqual(['[제거] 정독 Revisiting Model Stitching', '[제거] 정독 BRECQ 정리 전', '[제거] 정독 막힘'])
})

test('FR-3 · NFR-3: 제목은 60칸까지이고, 둘째 줄로 넘어간 조각도 같은 링크이며 «정리 전» 은 잘리지 않는다', () => {
  const long = 'Revisiting 모델 붙이기를 다시 봄 '.repeat(6).trim()
  let wrapped = 0
  for (let columns = 40; columns <= 220; columns++) {
    const papers = [paper(LAB, 'read', long, { state: 'ready', doc: DOC }), paper(LAB, 'ref', long, { state: 'pending' })]
    const rows = right(band({ expanded: true, columns, papers, papersOpen: new Set([LAB]) }))
    const links = rows.flat().filter(s => s.link)
    expect(links.every(s => s.link === DOC && s.text)).toBe(true)
    expect(lineWidth(links)).toBeLessThanOrEqual(60)
    expect(links.length).toBeLessThanOrEqual(2)
    if (links.length === 2) wrapped++
    expect(rows.map(txt).join('\n')).toContain('정리 전')
  }
  expect(wrapped).toBeGreaterThan(20)
})

test('NFR-3: 마스킹이 켜져 있으면 제목과 세션 이름의 비밀을 가리고(자르기 경계에서도), 끄면 그대로이며, 주소는 글자로 나오지 않는다', () => {
  const token = 'sk-' + 'aB3'.repeat(12)
  const sessions = [{ sid: LAB, name: `${'가'.repeat(17)} ${token}`, status: 'idle' }]
  const papers = [paper(LAB, 'read', `${'나'.repeat(26)} ${token}`, { state: 'ready', doc: DOC }), paper(LAB, 'read', `sk-\u200b${'aB3'.repeat(12)}`)]
  for (const paperConfirm of [null, papers[0].id]) for (const columns of [60, 100, 220]) {
    const o = { expanded: true, columns, server: { ...SERVER, sessions }, papers, papersOpen: new Set([LAB]), paperConfirm }
    const on = section(band({ ...o, maskOn: true })).join('\n')
    expect(on).not.toContain('sk-')
    expect(on).not.toContain('/lt/')
  }
  const off = section(band({ expanded: true, columns: 220, server: { ...SERVER, sessions }, papers, papersOpen: new Set([LAB]), maskOn: false })).join('\n')
  expect(off).toContain('sk-aB3')
  expect(section(band({ expanded: true, papers: [paper(LAB, 'read', 'a\u202eb\u0007c')], papersOpen: new Set([LAB]) }))[2]).toBe('[제거] 정독 abc 정리 전')
})

test('FR-5: 확정 대기 줄은 [확정] · [취소] · 물음 · 제목이고 그 항목 하나만 바뀐다', () => {
  const rows = section(band({ expanded: true, papersOpen: new Set([LAB, ABC]), paperConfirm: LIST[1].id }))
  expect(rows.filter(t => t.startsWith('[확정]'))).toEqual(['[확정] [취소] 목록에서 뺄까요? Revisiting Model Stitching'])
  expect(rows.filter(t => t.startsWith('[제거]')).length).toBe(3)
})

// REF: 같은 표가 scripts/tests/test_band_papers.py 의 HTTPS_LEN 에 있다. [주소, 띠가 거는 글의 길이]이고 두 쪽이 같은 길이로 판정해야 한다(설계서 NFR-4).
const HTTPS_LEN: [string, number][] = [
  ['https://a.example/' + '가'.repeat(224), 2034], ['https://a.example/' + '가'.repeat(225), 2043], ['https://a.example/' + '가'.repeat(226), 2052], ['https://a.example/' + '가'.repeat(227), 2061],
  ['https://a.example/' + '😀'.repeat(169), 2046], ['https://a.example/' + '😀'.repeat(170), 2058], ['https://a.example/' + '%EA%B0%80'.repeat(225), 2043], ['https://a.example/' + '%EA%B0%80'.repeat(226), 2052],
  ['https://a.example/?q=' + '가'.repeat(225), 2046], ['https://a.example/?q=' + '가'.repeat(226), 2055], ['https://a.example/가' + 'x'.repeat(2021), 2048], ['https://a.example/가' + 'x'.repeat(2022), 2049],
  ['https://a.example/#é%zz' + 'x'.repeat(2020), 2048], ['https://a.example/#é%zz' + 'x'.repeat(2021), 2049]]

test('NFR-4 linkHref: 경로는 file:// + 부호화, https 는 ASCII 밖의 글자만 부호화, 2048자를 넘거나 다른 주소면 null', () => {
  expect(linkHref(DOC)).toBe(HREF)
  expect(linkHref('/a/b#c?d%e.md')).toBe('file:///a/b%23c%3Fd%25e.md')
  expect(linkHref('https://a.example/가%20?q=나😀#x')).toBe('https://a.example/%EA%B0%80%20?q=%EB%82%98%F0%9F%98%80#x')
  const ascii = 'https://a.example/' + Array.from({ length: 94 }, (_, i) => String.fromCharCode(33 + i)).join('')
  expect(linkHref(ascii)).toBe(ascii)
  expect(HTTPS_LEN.map(([u]) => linkHref(u)?.length ?? null)).toEqual(HTTPS_LEN.map(([, n]) => (n <= 2048 ? n : null)))
  for (const bad of ['https://a.example/\ud800', 'https://a.example/\udc00x', 'https://a.example/가\ud83d']) expect(linkHref(bad)).toBe(null)
  expect(linkHref('/' + 'x'.repeat(2040))?.length).toBe(2048)
  expect(linkHref('/' + 'x'.repeat(2041))).toBe(null)
  expect(linkHref('/' + '가'.repeat(227))).toBe(null)
  expect(linkHref('https://' + 'x'.repeat(2040))?.length).toBe(2048)
  expect(linkHref('https://' + 'x'.repeat(2041))).toBe(null)
  for (const bad of ['http://a/', 'javascript:alert(1)', 'file:///etc/passwd', 'a.md', '', null, undefined, 3, '/\ud800.md']) expect(linkHref(bad)).toBe(null)
})

test('cleanOpen · removeNotice: 저장값이 배열이 아니거나 꼴이 틀리면 버리고, 종료 코드마다 까닭을 말한다', () => {
  expect(cleanOpen([LAB, LAB, 'x', 1, null, ABC])).toEqual([LAB, ABC])
  for (const v of [undefined, null, 'x', 3, {}, true]) expect(cleanOpen(v)).toEqual([])
  expect(removeNotice(0)).toBe('목록에서 뺐습니다(정리 문서는 남아 있습니다)')
  expect(removeNotice(4)).toContain('잠금을 얻지 못해')
  expect(new Set([0, 2, 3, 4, 5, 124, 1, null].map(removeNotice)).size).toBe(8)
})

// ---- 배선: register.js 를 엔진에 얹어 그리고 누른다 ----
const HOME = '/home/user'
const FILE = `${HOME}/.claude/_usage/band-papers.json`
const SITE = { plugin: 'harness-mod', component: 'AbovePrompt', requestId: 'band', viewport: { columns: 200, rows: 60 },
  props: { hasSurvey: false, isWorking: false, maxRows: 50, bodyColumns: 200, scroll: { offset: 0, bodyRows: 49 }, view: {} } } as const
type Sim = { items: any[]; mtime: number | null; status: number; ran: string[][]; toasts: string[]; kv: Map<string, unknown>; answer?: () => any; remove?: number; sessions?: any[]; gate?: Promise<void>; holdRemove?: Promise<void>; holdOpen?: Promise<void>; holdStat?: Promise<void> }
const sim = (o: Partial<Sim> = {}): Sim => ({ items: LIST, mtime: 1, status: 0, ran: [], toasts: [], kv: new Map(), ...o })

function stubs(on, s: Sim) {
  const clock = mock.clock(on, { now: Date.now() })
  on('store.get', async (_$, e) => {
    const value = s.kv.get(e.key)
    if (e.key === 'band-papers-open' && s.holdOpen) await s.holdOpen
    return { value }
  })
  on('store.set', (_$, e) => { s.kv.set(e.key, e.value); return { value: undefined } })
  on('ui.toast', (_$, e) => { s.toasts.push(e.text); return { value: undefined } })
  on('session.start', () => ({ cwd: '/work' }))
  on('command.register', () => ({ value: undefined }))
  on('session.surfaces', () => ({ value: ['terminal'] }))
  on('env.get', (_$, e) => ({ value: (e.name === 'HOME' || e.key === 'HOME') ? HOME : undefined }))
  on('session.id', () => ({ value: ME }))
  on('session.cwd', () => ({ value: '/work' }))
  on('fs.stat', async (_$, e) => {
    if (e.path !== FILE || s.mtime === null) throw new Error('ENOENT')
    if (s.holdStat) await s.holdStat
    return { value: { kind: 'file', size: 100, mtimeMs: s.mtime, isLink: false } }
  })
  on('fs.read', (_$, e) => {
    if (e.path === `${HOME}/.claude/_cache/band/server.json`) return { value: JSON.stringify({ ts: Date.now() / 1000, ...SERVER, sessions: s.sessions ?? SESSIONS }) }
    throw new Error('ENOENT')
  })
  on('fs.write', () => ({ value: undefined }))
  on('process.run', async (_$, e) => {
    const argv = e.argv.map(String)
    const at = argv.findIndex(a => a.endsWith('/band_papers.py'))
    if (at < 0) return { value: { exitCode: 1, stdout: '', stderr: '' } }
    if (argv[at + 1] === 'status') {
      s.status++
      const out = JSON.stringify({ ok: true, items: s.items })
      if (s.gate) await s.gate
      const a = s.answer ? s.answer() : null
      if (a === 'throw') throw new Error('spawn')
      return { value: a ?? { exitCode: 0, stdout: out + '\n', stderr: '' } }
    }
    s.ran.push(argv)
    const code = s.remove ?? 0
    if (s.holdRemove) await s.holdRemove
    if (code < 0) throw new Error('spawn')
    if (code === 0) { s.items = s.items.filter(p => p.id !== argv[at + 2]); s.mtime!++ }
    return { value: { exitCode: code, stdout: '', stderr: '' } }
  })
  return clock
}
const settle = async (clock) => { for (let i = 0; i < 20; i++) { await clock.settle(); await new Promise(r => setTimeout(r, 1)) } }
const tick = async (clock, n = 1) => { for (let i = 0; i < n; i++) { await clock.advance(5000); await settle(clock) } }
const begin = async ($, clock) => { await $.session.start({ surface: 'terminal', isInteractive: true, cwd: '/work' }); await settle(clock) }
const has = async (ui, key) => !!(await ui.find({ key }))
const label = async (ui, key) => (await ui.find({ key }))?.props.label
const K = (act: string, id: string) => `band-paper-${act}-${id}`

test('FR-1 · FR-3 · FR-10: 터미널 · Desktop 에서 엔진 검증을 통과해 그려지고 링크 요소가 저마다의 주소를 가진다', async ($, on) => {
  const s = sim({ items: [...LIST, paper(LAB, 'ref', '아주 긴 주소', { state: 'ready', doc: '/' + '가'.repeat(300) + '.md' }), paper(LAB, 'read', '붙이기 '.repeat(40).trim(), { state: 'ready', doc: DOC })] })
  const clock = stubs(on, s)
  await begin($, clock)
  let first = true
  for (const surface of ['terminal', 'desktop'] as const) for (const columns of [200, 90, 60]) {
    const ui = await $.ui.mount({ ...SITE, surface, props: { ...SITE.props, bodyColumns: columns } } as never)
    if (first) {
      expect(await ui.find({ type: 'Text', text: '참고 3건' })).toBeDefined()
      expect(await ui.find({ type: 'Text', text: '정독 4건' })).toBeDefined()
      expect(await ui.findAll({ type: 'Link' })).toHaveLength(0)
      await ui.press({ key: 'band-toggle' })
      expect(await label(ui, K('open', LAB))).toBe('[펼치기]')
      await ui.press({ key: K('open', LAB) })
      await ui.press({ key: K('open', ABC) })
      await settle(clock)
      first = false
    }
    const hrefs = (await ui.findAll({ type: 'Link' })).map(l => l.props.href)
    // WHY: Desktop 과 원격 화면은 https 링크만 받고 서버 파일 링크는 엔진이 글자로 그린다(2.1.354 엔진 문구 «the desktop surface is sent no other link»). 설계서 1절 범위 밖이고 띠는 거부되지 않는다.
    expect(new Set(hrefs)).toEqual(new Set([...(surface === 'terminal' ? [HREF] : []), 'https://arxiv.org/abs/2305.03053']))
    expect(hrefs.filter(h => h === HREF).length).toBe(surface === 'terminal' ? { 200: 2, 90: 3, 60: 4 }[columns] : 0)
    expect(await ui.find({ type: 'Text', text: /Revisiting/ })).toBeDefined()
    expect(await ui.find({ type: 'Text', text: '아주 긴 주소' })).toBeDefined()
    expect(await ui.keepsBeneath()).toBe(true)
    await ui.unmount()
  }
})

test('NFR-1: 목록을 못 읽는 모든 경우에 띠 전체가 논문이 없을 때와 글자까지 같고, 읽은 뒤에 고장 나면 직전 목록을 둔다', { timeoutMs: 60000 }, async ($, on) => {
  const s = sim({ mtime: null })
  const clock = stubs(on, s)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  // WHY: 엔진은 다시 그릴 때마다 버튼의 press.handle 번호를 새로 매긴다(2.1.354 실측 2026-12-23). 화면에 나오지 않는 그 번호만 지우고 견준다.
  const shot = async () => JSON.stringify(await ui.drawn()).replace(/"handle":\d+/g, '"handle":0')
  const both = async () => { const a = await shot(); await ui.press({ key: 'band-toggle' }); const b = await shot(); await ui.press({ key: 'band-toggle' }); return [a, b] }
  const plain = await both()
  expect(plain[1]).not.toContain('논문')
  expect(s.status).toBe(0)
  const bad: [string, () => any][] = [
    ['깨짐', () => ({ exitCode: 2, stdout: '{"ok": false, "reason": "broken"}', stderr: '' })], ['너무 큼', () => ({ exitCode: 2, stdout: '{"ok": false, "reason": "too-big"}', stderr: '' })],
    ['스크립트 실패', () => ({ exitCode: 1, stdout: '', stderr: 'x' })], ['4초 초과', () => ({ exitCode: 124, stdout: '', stderr: '' })], ['JSON 아님', () => ({ exitCode: 0, stdout: 'Traceback', stderr: '' })],
    ['목록이 아닌 JSON', () => ({ exitCode: 0, stdout: '{"ok": true}', stderr: '' })], ['실행 못 함', () => 'throw'],
    ['꼴이 틀린 항목뿐', () => ({ exitCode: 0, stdout: JSON.stringify({ ok: true, items: [null, { id: 'x' }, { ...LIST[1], state: 'z' }] }), stderr: '' })]]
  for (const [name, answer] of bad) {
    s.answer = answer; s.mtime = (s.mtime ?? 0) + 1
    const n = s.status
    await tick(clock)
    expect([name, s.status > n, await both()]).toEqual([name, true, plain])
  }
  s.answer = undefined; s.mtime!++
  await tick(clock)
  const good = await both()
  expect(good[1]).toContain('논문')
  for (const [name, answer] of bad.slice(0, 7)) {
    s.answer = answer; s.mtime!++
    await tick(clock)
    expect([name, await both()]).toEqual([name, good])
  }
  s.mtime = null
  await tick(clock)
  expect(await both()).toEqual(good)
  await ui.unmount()
})

test('NFR-6: 파일이 그대로면 status 를 다시 부르지 않고, 바뀌면 한 번, 1분이 지나면 한 번 부르며, 시간 초과 뒤에는 다음 주기에 다시 읽는다', async ($, on) => {
  const s = sim()
  const clock = stubs(on, s)
  await begin($, clock)
  expect(s.status).toBe(1)
  await tick(clock, 5)
  expect(s.status).toBe(1)
  s.mtime = 2
  await tick(clock, 3)
  expect(s.status).toBe(2)
  await tick(clock, 12)
  expect(s.status).toBe(3)
  s.answer = () => ({ exitCode: 124, stdout: '', stderr: '' }); s.mtime = 3
  await tick(clock, 2)
  expect(s.status).toBe(5)
  s.answer = () => ({ exitCode: 2, stdout: '{"ok": false, "reason": "broken"}', stderr: '' }); s.mtime = 4
  await tick(clock, 3)
  expect(s.status).toBe(6)
})

test('FR-10: [펼치기] 는 그 세션만 바꾸고, 띠를 접었다 펴거나 다시 읽거나 다시 시작해도 남으며, 목록에서 사라진 세션의 상태는 지운다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', { broken: 1 }]]) })
  const clock = stubs(on, s)
  await begin($, clock)
  let ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  await ui.press({ key: 'band-toggle' })
  for (const x of [ABC, LAB, TWIN]) expect(await label(ui, K('open', x))).toBe('[펼치기]')
  await ui.press({ key: K('open', TWIN) })
  expect([await label(ui, K('open', ABC)), await label(ui, K('open', LAB)), await label(ui, K('open', TWIN))]).toEqual(['[펼치기]', '[펼치기]', '[접기]'])
  expect(s.kv.get('band-papers-open')).toEqual([TWIN])
  await ui.press({ key: 'band-toggle' })
  await ui.press({ key: 'band-toggle' })
  s.mtime = 2
  await tick(clock, 2)
  expect(await label(ui, K('open', TWIN))).toBe('[접기]')
  s.kv.set('band-papers-open', [TWIN, LAB])
  await ui.press({ key: K('open', ABC) })
  expect(s.kv.get('band-papers-open')).toEqual([TWIN, LAB, ABC])
  await ui.unmount()
  await begin($, clock)
  ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  expect([await label(ui, K('open', ABC)), await label(ui, K('open', LAB)), await label(ui, K('open', TWIN))]).toEqual(['[접기]', '[접기]', '[접기]'])
  s.items = s.items.filter(p => p.sid !== TWIN); s.mtime = 3
  await tick(clock)
  expect(s.kv.get('band-papers-open')).toEqual([LAB, ABC])
  s.answer = () => ({ exitCode: 124, stdout: '', stderr: '' }); s.mtime = 4; s.kv.set('band-papers-open', [LAB, ABC, TWIN])
  await tick(clock)
  expect(s.kv.get('band-papers-open')).toEqual([LAB, ABC, TWIN])
  await ui.unmount()
})

test('FR-5: [제거] → [확정] 만 remove <id> 를 한 번 부르고, 빠진 뒤 알림을 띄운다. [취소] 는 부르지 않는다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB, TWIN]]]) })
  const clock = stubs(on, s)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  await ui.press({ key: 'band-toggle' })
  const id = LIST[1].id, other = LIST[2].id
  await ui.press({ key: K('rm', id) })
  expect([await has(ui, K('rmok', id)), await has(ui, K('rmok', other)), await has(ui, K('rm', id))]).toEqual([true, false, false])
  await ui.press({ key: K('cancel', id) })
  expect([await has(ui, K('rm', id)), await has(ui, K('rmok', id))]).toEqual([true, false])
  await ui.press({ key: K('rm', id) })
  await ui.press({ key: K('rm', other) })
  expect([await has(ui, K('rmok', id)), await has(ui, K('rmok', other))]).toEqual([false, true])
  expect(s.ran).toEqual([])
  await ui.press({ key: K('rmok', other) })
  await settle(clock)
  expect(s.ran).toEqual([['timeout', '4', 'python3', '-I', `${HOME}/.claude/scripts/band_papers.py`, 'remove', other]])
  expect(s.toasts).toEqual(['목록에서 뺐습니다(정리 문서는 남아 있습니다)'])
  expect([await has(ui, K('rm', other)), await has(ui, K('rm', id))]).toEqual([false, true])
  await ui.unmount()
})

test('FR-5: 확정 순간에 이미 빠진 논문(종료 3)이면 다른 논문을 빼지 않고 까닭을 알리며, 저장 실패 · 시간 초과도 알린다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]) })
  const clock = stubs(on, s)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  await ui.press({ key: 'band-toggle' })
  const id = LIST[1].id
  for (const [code, word] of [[5, '저장'], [124, '알 수 없습니다'], [3, '이미 목록에 없는 논문입니다. 다른 논문은 빼지 않았습니다']] as const) {
    await ui.press({ key: K('rm', id) })
    s.remove = code
    if (code === 3) s.items = s.items.filter(p => p.id !== id)
    await ui.press({ key: K('rmok', id) })
    await settle(clock)
    expect(s.toasts[s.toasts.length - 1]).toContain(word)
    expect(await has(ui, K('rm', id))).toBe(code !== 3)
  }
  expect(s.ran.every(a => a[a.length - 1] === id)).toBe(true)
  expect(s.ran.length).toBe(3)
  expect(await has(ui, K('rm', LIST[2].id))).toBe(true)
  await ui.unmount()
})

test('FR-5: 15초가 지나면 [제거] 로 돌아가고, 낡은 화면에서 눌린 [확정] 은 실행하지 않고 알린다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]) })
  const clock = stubs(on, s)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  await ui.press({ key: 'band-toggle' })
  const id = LIST[1].id
  await ui.press({ key: K('rm', id) })
  await tick(clock, 2)
  expect(await has(ui, K('rmok', id))).toBe(true)
  await clock.advance(6000)
  await ui.press({ key: K('rmok', id) })
  await settle(clock)
  expect(s.ran).toEqual([])
  expect(s.toasts).toEqual(['확정 시간이 지났거나 대상이 바뀌었습니다. [제거] 를 다시 누르십시오'])
  await ui.press({ key: K('rm', id) })
  await tick(clock, 4)
  expect([await has(ui, K('rm', id)), await has(ui, K('rmok', id))]).toEqual([true, false])
  await ui.unmount()
})

test('확정 대기: 세션 접기 · 숨김 · 띠 접기에 풀리고, 세션 [제거] 와는 한 번에 하나만이다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB, ABC]]]), sessions: SESSIONS.map(x => (x.sid === TWIN ? { ...x, job: '9e0b4934', job_state: null } : x)) })
  const clock = stubs(on, s)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  await ui.press({ key: 'band-toggle' })
  const id = LIST[1].id, ok = K('rmok', id)
  const arm = async () => { await ui.press({ key: K('rm', id) }); expect(await has(ui, ok)).toBe(true) }
  await arm()
  await ui.press({ key: K('open', ABC) })
  expect(await has(ui, ok)).toBe(true)
  await ui.press({ key: K('open', LAB) })
  await ui.press({ key: K('open', LAB) })
  expect(await has(ui, ok)).toBe(false)
  await arm()
  await ui.press({ key: 'band-toggle' })
  await ui.press({ key: 'band-toggle' })
  expect(await has(ui, ok)).toBe(false)
  await arm()
  await ui.press({ key: `band-act-hide-${LAB}` })
  expect(await has(ui, K('open', LAB))).toBe(false)
  await ui.press({ key: 'band-act-unhide-all' })
  expect([await has(ui, K('rm', id)), await has(ui, ok)]).toEqual([true, false])
  await arm()
  await ui.press({ key: `band-act-rm-${TWIN}` })
  expect([await has(ui, ok), await has(ui, `band-act-rmok-${TWIN}`)]).toEqual([false, true])
  await arm()
  expect(await has(ui, `band-act-rmok-${TWIN}`)).toBe(false)
  s.kv.set('band-papers-open', [ABC])
  await tick(clock)
  s.kv.set('band-papers-open', [LAB])
  await tick(clock)
  expect([await has(ui, K('rm', id)), await has(ui, ok)]).toEqual([true, false])
  expect(s.ran).toEqual([])
  await ui.unmount()
})

const spin = async () => { for (let i = 0; i < 20; i++) await new Promise(r => setTimeout(r, 1)) }
const latch = () => { let open = () => {}; const wait = new Promise<void>(r => { open = r }); return { wait, open } }
const openBand = async ($, on, s: Sim) => {
  const clock = stubs(on, s)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  await ui.press({ key: 'band-toggle' })
  return { clock, ui }
}

test('NFR-1 · NFR-4: 길이 문턱의 주소와 ASCII 인쇄 글자 94개를 1,000번씩 되풀이한 주소를 걸어도 엔진이 띠를 거부하지 않고, 넘는 주소는 제목만 그린다', { timeoutMs: 20000 }, async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]), items: HTTPS_LEN.map(([doc], i) => paper(LAB, 'read', `문턱${i}.`, { state: 'ready', doc })) })
  const { clock, ui } = await openBand($, on, s)
  const hrefs = async () => (await ui.findAll({ type: 'Link' })).map(l => l.props.href)
  expect((await hrefs()).map(h => h.length)).toEqual(HTTPS_LEN.map(([, n]) => n).filter(n => n <= 2048))
  for (let i = 0; i < HTTPS_LEN.length; i++) expect(await ui.find({ type: 'Text', text: `문턱${i}.` })).toBeDefined()
  // WHY: 띠의 높이 창(이 시험의 maxRows 50)을 넘는 줄은 그려지지 않아 엔진이 재지 않는다. 24글자씩 나눠 건다.
  for (const head of ['https://a.example/', 'https://a.example/?', 'https://a.example/#']) for (let from = 33; from <= 126; from += 24) {
    const docs = Array.from({ length: Math.min(24, 127 - from) }, (_, i) => head + String.fromCharCode(from + i).repeat(1000))
    s.items = docs.map((doc, i) => paper(LAB, 'read', `글자${i}`, { state: 'ready', doc })); s.mtime!++
    await tick(clock)
    expect(await hrefs()).toEqual(docs)
  }
  expect(await ui.keepsBeneath()).toBe(true)
  await ui.unmount()
})

test('빼는 중: 같은 논문의 두 번째 [확정] · [제거] 는 실행도 알림도 없고, 다른 논문의 버튼은 그대로이며, 실행이 어떻게 끝나도 풀린다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]) })
  const { clock, ui } = await openBand($, on, s)
  const id = LIST[1].id, other = LIST[2].id
  for (const [n, code] of [5, 124, -1, 0].entries()) {
    const hold = latch()
    s.holdRemove = hold.wait; s.remove = code; s.toasts = []
    await ui.press({ key: K('rm', id) })
    await Promise.all([ui.press({ key: K('rmok', id) }), ui.press({ key: K('rmok', id) })])
    await spin()
    expect([code, s.ran.length, s.toasts]).toEqual([code, n + 1, []])
    await ui.press({ key: K('rm', id) })
    expect([await has(ui, K('rm', id)), await has(ui, K('rmok', id))]).toEqual([true, false])
    await ui.press({ key: K('rm', other) })
    await ui.press({ key: K('rm', id) })
    expect([await has(ui, K('rmok', other)), await has(ui, K('rmok', id))]).toEqual([true, false])
    s.mtime!++
    await tick(clock)
    expect([await has(ui, K('rm', id)), await has(ui, K('rmok', other)), s.toasts.length]).toEqual([true, true, 0])
    await ui.press({ key: K('cancel', other) })
    s.holdRemove = undefined
    hold.open()
    await settle(clock)
    expect([code, s.toasts.length, await has(ui, K('rm', id))]).toEqual([code, 1, code !== 0])
  }
  expect(s.toasts).toEqual(['목록에서 뺐습니다(정리 문서는 남아 있습니다)'])
  await ui.unmount()
})

test('빼는 중: 세션 접기 · 숨김 · 띠 접기 · 15초 경과 · 다시 읽기 실패가 끼어도 한 번만 실행되고 끝나면 빠진다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]) })
  const { clock, ui } = await openBand($, on, s)
  const id = LIST[1].id, hold = latch()
  s.holdRemove = hold.wait
  await ui.press({ key: K('rm', id) })
  await ui.press({ key: K('rmok', id) })
  for (const twice of [[K('open', LAB), K('open', LAB)], ['band-toggle', 'band-toggle'], [`band-act-hide-${LAB}`, 'band-act-unhide-all']]) {
    for (const key of twice) await ui.press({ key })
    await ui.press({ key: K('rm', id) })
    expect([twice[0], await has(ui, K('rm', id)), await has(ui, K('rmok', id))]).toEqual([twice[0], true, false])
  }
  s.answer = () => ({ exitCode: 124, stdout: '', stderr: '' }); s.mtime!++
  await tick(clock, 4)
  await ui.press({ key: K('rm', id) })
  expect([await has(ui, K('rm', id)), await has(ui, K('rmok', id)), s.ran.length, s.toasts]).toEqual([true, false, 1, []])
  hold.open()
  await settle(clock)
  expect([await has(ui, K('rm', id)), s.ran.length, s.toasts]).toEqual([false, 1, ['목록에서 뺐습니다(정리 문서는 남아 있습니다)']])
  await ui.unmount()
})

test('빼는 중: 두 논문을 함께 빼면 저마다 한 번씩 실행되고 하나가 끝나도 다른 하나는 빼는 중으로 남는다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]) })
  const { clock, ui } = await openBand($, on, s)
  const a = LIST[1].id, b = LIST[2].id, one = latch(), two = latch()
  for (const [id, hold] of [[a, one], [b, two]] as const) {
    s.holdRemove = hold.wait
    await ui.press({ key: K('rm', id) })
    await ui.press({ key: K('rmok', id) })
    await spin()
  }
  expect(s.ran.map(r => r[r.length - 1])).toEqual([a, b])
  one.open()
  await settle(clock)
  await ui.press({ key: K('rm', b) })
  expect([await has(ui, K('rm', a)), await has(ui, K('rm', b)), await has(ui, K('rmok', b)), s.toasts.length]).toEqual([false, true, false, 1])
  two.open()
  await settle(clock)
  expect([await has(ui, K('rm', b)), s.toasts.length]).toEqual([false, 2])
  await ui.unmount()
})

for (const code of [0, 3]) test(`제거와 읽기가 겹침: 종료 ${code} 으로 뺀 줄은 그보다 먼저 시작한 읽기가 되살리지 않는다(다시 읽기가 실패해도)`, async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]), remove: code })
  const { clock, ui } = await openBand($, on, s)
  const id = LIST[1].id, removing = latch(), reading = latch(), stat = latch()
  s.holdRemove = removing.wait
  await ui.press({ key: K('rm', id) })
  await ui.press({ key: K('rmok', id) })
  s.gate = reading.wait; s.mtime!++
  await clock.advance(5000)
  await spin()
  expect(s.status).toBe(2)
  s.gate = undefined; s.holdStat = stat.wait
  removing.open()
  await spin()
  expect(s.toasts.length).toBe(1)
  reading.open()
  await spin()
  s.answer = () => ({ exitCode: 124, stdout: '', stderr: '' })
  s.holdStat = undefined
  stat.open()
  await settle(clock)
  expect([await has(ui, K('rm', id)), await has(ui, K('rm', LIST[2].id))]).toEqual([false, true])
  await ui.unmount()
})

test('제거 실패와 다시 읽기 실패가 겹쳐도 논문 줄은 남는다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]) })
  const { clock, ui } = await openBand($, on, s)
  const id = LIST[1].id
  s.answer = () => ({ exitCode: 124, stdout: '', stderr: '' })
  for (const code of [2, 4, 5, 1, 124, -1]) {
    s.remove = code
    await ui.press({ key: K('rm', id) })
    await ui.press({ key: K('rmok', id) })
    await settle(clock)
    expect([code, await has(ui, K('rm', id))]).toEqual([code, true])
  }
  await ui.unmount()
})

test('확정 대기: 제거 뒤의 다시 읽기에서 목록에 없거나 다른 세션이 접은 것이 드러나면 다음 주기를 기다리지 않고 풀린다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]), remove: 5 })
  const { clock, ui } = await openBand($, on, s)
  const id = LIST[1].id, other = LIST[2].id, whole = s.items
  for (const [name, gone, back] of [['목록에서 빠짐', () => { s.items = whole.filter(p => p.id !== other) }, () => { s.items = whole }],
    ['접힘', () => { s.kv.set('band-papers-open', []) }, () => { s.kv.set('band-papers-open', [LAB]) }]] as const) {
    const hold = latch()
    s.holdRemove = hold.wait
    await ui.press({ key: K('rm', id) })
    await ui.press({ key: K('rmok', id) })
    await ui.press({ key: K('rm', other) })
    expect(await has(ui, K('rmok', other))).toBe(true)
    gone()
    hold.open()
    await settle(clock)
    back(); s.mtime!++
    await tick(clock)
    expect([name, await has(ui, K('rm', other)), await has(ui, K('rmok', other))]).toEqual([name, true, false])
  }
  await ui.unmount()
})

test('FR-10: 펼침 저장값을 읽는 주기와 [펼치기] · [접기] 누름이 겹치면 누른 결과가 남는다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [ABC]]]) })
  const { clock, ui } = await openBand($, on, s)
  for (const [sid, want] of [[LAB, '[접기]'], [ABC, '[펼치기]']] as const) {
    const hold = latch()
    s.holdOpen = hold.wait
    await clock.advance(5000)
    await spin()
    s.holdOpen = undefined
    await ui.press({ key: K('open', sid) })
    hold.open()
    await settle(clock)
    await ui.press({ key: 'band-toggle' })
    await ui.press({ key: 'band-toggle' })
    expect(await label(ui, K('open', sid))).toBe(want)
  }
  expect(s.kv.get('band-papers-open')).toEqual([LAB])
  await ui.unmount()
})

test('늦게 온 옛 읽기: 제거 뒤 새로 읽은 목록을 먼저 시작한 읽기의 옛 목록이 덮지 않는다', async ($, on) => {
  const s = sim({ kv: new Map<string, unknown>([['band-papers-open', [LAB]]]) })
  const clock = stubs(on, s)
  await begin($, clock)
  const ui = await $.ui.mount({ ...SITE, surface: 'terminal' } as never)
  await ui.press({ key: 'band-toggle' })
  const id = LIST[1].id
  await ui.press({ key: K('rm', id) })
  let release = () => {}
  s.gate = new Promise<void>(r => { release = r })
  s.mtime = 50
  await clock.advance(5000)
  for (let i = 0; i < 20; i++) await new Promise(r => setTimeout(r, 1))
  expect(s.status).toBe(2)
  s.gate = undefined
  await ui.press({ key: K('rmok', id) })
  for (let i = 0; i < 20; i++) await new Promise(r => setTimeout(r, 1))
  expect(s.status).toBe(3)
  expect(await has(ui, K('rm', id))).toBe(false)
  release()
  await settle(clock)
  expect(await has(ui, K('rm', id))).toBe(false)
  await ui.unmount()
})
