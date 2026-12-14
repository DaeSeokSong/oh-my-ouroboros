#!/usr/bin/env node
/*
 * 학습 계획서 견본(training-plan-skeleton.html)의 코드 표 접힘 · 누르면 확대 · 흐름 그림 칸 시험.
 *
 * 시험하는 것(의뢰서 intent/2026-11-19-plan-html-skeleton-and-grok-overwrite.md 개정 6 가-22 · 가-23 · 가-24 · 가-26):
 *   가) showCode: 코드 표가 처음 접힌 <details class="cdfold"> 이고 요약에 «실제 코드» · 경로 · 줄 범위 · 커밋이 있음.
 *       안내 문장(코드 없음 · 아직 없음 · 읽기 실패 · 그리기 실패)은 접지 않음. 줄 참고(.cdref)가 접힌 표를 열고 대표 줄로 감.
 *       이해용 그림 단추 안의 그림을 누르면 덮개(openImg)가 열림. goMemo 가 메모 자리를 감싼 펼치기를 엶.
 *   나) bindZoom(z, target, onTap): 3.9px 이동 누름 = onTap · 4px = 옮기기만 · 메모 모드 = 열지 않음 · 상자 포커스의 Enter · Space = 엶
 *       · 다른 요소 포커스의 Enter = 열지 않음 · onTap 이 없으면 종전과 같은 처리기만 붙음.
 *       showInfo 의 그림 누름과 «그림 크게 보기» 단추가 같은 인자로 openImg 를 부름.
 *       buildFig: 구조도 블록 누름은 설명 창(showInfo)만, 빈 자리 누름 · Enter 는 openBig, 크게 본 덮개 안에서는 열지 않음, «크게 보기» 단추는 그대로.
 *   다) renderPage 의 흐름 그림 칸: img 가 null · 빈 글 · 옛 꼴(글 · 배열)이면 자리값 그림(옛 글은 그리지 않음), 경로가 있으면 그 img.
 *       그림 누름과 «그림 크게 보기» 단추가 같은 인자로 openImg 를 부름.
 *
 * 실행: node skills/figure/templates/tests/test_zoom_fold_flow.js [견본 HTML 경로]
 *   인자가 없으면 이 파일 기준 ../training-plan-skeleton.html 을 읽는다.
 *   종료 코드: 0 전부 통과, 1 하나라도 실패, 2 견본을 읽지 못함 또는 스크립트를 올리지 못함.
 *   마지막 줄: RESULT: PASS <통과>/<전체> 또는 RESULT: FAIL <실패>/<전체>
 *
 * 원칙: 견본의 실제 코드를 올려 시험한다(test_memo_logic.js · test_pan_viewbox.js 와 같은 방식).
 *   WHY: 시험 파일에 논리를 다시 구현해 두면 견본이 망가져도 시험은 계속 통과한다(2026-11-30 의뢰서 intent/2026-11-30-plan-skeleton-memo-answers.md 성공 기준 7).
 * 가짜로 주는 것: 요소 흉내(El) · document.getElementById · getComputedStyle · window.matchMedia · setTimeout(곧바로 부름) ·
 *   openImg · openBig · draw · specFor · closeInfo · placeSoon · 메모 쪽 함수(byPath · closePinList · markAnchors · pinBtn · openPinList · setStat).
 *   이벤트 전파는 capture → 대상 → bubble 순서와 stopPropagation 만 흉내 낸다. 브라우저 실화면(배치 · details 의 기본 동작)은 시험하지 않는다.
 */
"use strict";
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const target = process.argv[2] || path.join(__dirname, "..", "training-plan-skeleton.html");
let html;
try {
  html = fs.readFileSync(target, "utf8");
} catch (e) {
  console.error("견본을 읽지 못했습니다: " + target + " (" + e.message + ")");
  process.exit(2);
}
const SCRIPT_RE = /<script\b([^>]*)>([\s\S]*?)<\/script\s*>/gi;
let js = "";
for (const m of html.matchAll(SCRIPT_RE)) {
  if (/\bsrc\s*=/i.test(m[1]) || /type\s*=\s*["']?application\/json/i.test(m[1])) continue;
  js += m[2] + "\n";
}
if (!js.trim()) {
  console.error("견본에서 인라인 <script> 본문을 찾지 못했습니다: " + target);
  process.exit(2);
}

// WHY: 선언의 끝은 «다음 줄이 0열에서 새로 시작하는 문장» 으로 판정한다(test_memo_logic.js 와 같은 방식)
function grab(src, name) {
  const lines = src.split("\n");
  const esc = name.replace(/[$]/g, "\\$&");
  const head = new RegExp("^(?:async\\s+)?(?:function\\s+" + esc + "(?![\\w$])|(?:const|let|var)\\s+" + esc + "(?![\\w$]))");
  const i = lines.findIndex((l) => head.test(l));
  if (i < 0) return null;
  let j = i;
  for (;;) {
    let k = j + 1;
    while (k < lines.length && !lines[k].trim()) k++;
    if (k >= lines.length || (/^\S/.test(lines[k]) && !/^[})\]]/.test(lines[k]))) break;
    j = k;
  }
  return { at: i, text: lines.slice(i, j + 1).join("\n") };
}

const NAMES = ["PLAN", "XNS", "KIND", "CODE", "$", "esc", "cardOf", "blockOf", "wwh", "tok", "phSrc", "imgTag", "zoomHtml", "panMoved", "bindZoom", "capHtml",
  "toInt", "pickCode", "codeRow", "showCode", "showInfo", "buildFig", "renderPage", "goMemo"];
const picked = NAMES.map((n) => grab(js, n)).filter(Boolean).sort((a, b) => a.at - b.at);
const expose = NAMES.map((n) => "try { __t[" + JSON.stringify(n) + "] = " + n + "; } catch (e) {}").join("\n");
const program = picked.map((p) => p.text).join("\n") + "\nvar __t = this.__t = {};\n" + expose +
  "\n__t.setCode = (c, bad) => { CODE = c; codeBad = bad; };\n__t.setPan = (v) => { panMoved = v; };\n";

class El {
  constructor(parent) {
    this.html = ""; this.q = {}; this.handlers = {}; this.attrs = {}; this.style = {}; this.dataset = {}; this.cl = {}; this.qa = {};
    this.classes = new Set(); this.added = []; this.captured = []; this.parentElement = parent === undefined ? null : parent; this.scrolled = 0; this.open = false;
  }
  get innerHTML() { return this.html; }
  set innerHTML(v) { this.html = String(v); this.q = {}; }
  get classList() {
    return { add: (x) => { this.classes.add(x); this.added.push(x); }, remove: (x) => this.classes.delete(x), contains: (x) => this.classes.has(x), toggle: (x, on) => (on ? this.classes.add(x) : this.classes.delete(x)) };
  }
  addEventListener(t, f, cap) { (this.handlers[t] = this.handlers[t] || []).push({ f, cap: cap === true }); }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  setPointerCapture(id) { this.captured.push(id); }
  querySelector(sel) { if (!(sel in this.q)) this.q[sel] = new El(new El()); return this.q[sel]; }
  querySelectorAll(sel) { return this.qa[sel] || []; }
  closest(sel) { return this.cl[sel] || null; }
  contains() { return true; }
  focus() {}
  scrollIntoView() { this.scrolled++; }
}
function dispatch(pathEls, type, props) {
  const ev = Object.assign({ pointerId: 1, isPrimary: true, pointerType: "mouse", button: 0, buttons: 1, clientX: 0, clientY: 0, pd: false, sp: false,
    preventDefault() { this.pd = true; }, stopPropagation() { this.sp = true; }, get defaultPrevented() { return this.pd; } }, props);
  const tgt = pathEls[pathEls.length - 1];
  if (!("target" in ev)) ev.target = tgt;
  const run = (el, pick) => (el.handlers[type] || []).filter(pick).forEach((h) => h.f(ev));
  for (const el of pathEls.slice(0, -1)) { if (ev.sp) return ev; run(el, (h) => h.cap); }
  if (ev.sp) return ev;
  run(tgt, () => true);
  for (const el of pathEls.slice(0, -1).reverse()) { if (ev.sp) return ev; run(el, (h) => !h.cap); }
  return ev;
}

const rec = { img: [], big: [], info: [] };
const ids = {};
const sandbox = {
  memoMode: false,
  openImg: (...a) => rec.img.push(a),
  openBig: (c, v) => rec.big.push([c.id, v]),
  draw: () => {}, specFor: () => ({}), closeInfo: () => {}, placeSoon: () => {},
  byPath: () => null, closePinList: () => {}, markAnchors: () => {}, pinBtn: () => null, openPinList: () => {}, setStat: () => {},
  setTimeout: (f) => { f(); return 0; }, clearTimeout: () => {},
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  window: { matchMedia: () => ({ matches: false }) },
  document: { documentElement: {}, getElementById: (id) => ids[id] || null },
  encodeURIComponent,
};
vm.createContext(sandbox);
try {
  new vm.Script(program, { filename: path.basename(target) + "#script" }).runInContext(sandbox);
} catch (e) {
  console.error("견본 스크립트를 올리지 못했습니다: " + e.message);
  process.exit(2);
}
const A = sandbox.__t;
const realShowInfo = sandbox.showInfo;

const results = [];
const show = (v) => JSON.stringify(v);
function check(name, fn) {
  let line, ok;
  try {
    const [want, got] = fn();
    ok = show(want) === show(got);
    line = ok ? "OK " + name : "FAIL " + name + ": 기대 " + show(want) + " / 실제 " + show(got);
  } catch (e) {
    ok = false;
    line = "FAIL " + name + ": 기대 정상 실행 / 실제 예외 " + (e && e.message);
  }
  results.push(ok);
  console.log(line);
}
const reset = () => { rec.img = []; rec.big = []; rec.info = []; sandbox.memoMode = false; A.setPan(false); };

const CODE1 = { blocks: { a: { path: "src/model.py", commit: "abc1234", lines: [
  { n: 8, src: "class Net:", what: "w", how: "h", why: "y" },
  { n: 10, src: "x = layer(x)", what: "w", how: "h", why: "y", covers: "L10 · L12", aid: { kind: "model", topic: "층", img: "img/aid.png" } },
  { n: 12, src: "x = layer(x)", ref: 10 },
] }, e: { none: "설정만 바뀝니다" }, g: { path: "p", commit: "c", lines: [] }, h: { path: "p", commit: "c", lines: [{ n: 1, src: { toString() { throw new Error("x"); } }, what: "w", how: "h", why: "y" }] } }, diffs: {} };
const mkPanel = () => { const p = new El(), fig = new El(); fig.dataset = { card: "c1", zid: "c1", view: "base" }; return { p, fig, host: p.querySelector(".cdsec") }; };
const code = (id, bad) => { reset(); A.setCode(CODE1, !!bad); const k = mkPanel(); A.showCode(k.p, k.fig, id, null, true); return k; };
const summaryOf = (h) => { const m = /<summary>([\s\S]*?)<\/summary>/.exec(h); return m ? m[1] : ""; };

check("코드 표: 처음에는 접힌 details.cdfold 하나 안에 표가 있다(open 없음)", () => {
  const h = code("a").host.innerHTML;
  return [[true, false, true], [h.startsWith('<details class="cdfold"><summary>'), /<details[^>]*\sopen/.test(h), h.indexOf('<div class="cdtab">') > h.indexOf("</summary>") && h.endsWith("</details>")]];
});
check("코드 표: 접힌 줄(요약)에 «실제 코드» · 경로 · 줄 범위 · 커밋이 있다", () => {
  const s = summaryOf(code("a").host.innerHTML);
  return [[true, true, true, true], [s.includes("<h4>실제 코드</h4>"), s.includes("src/model.py"), s.includes("L8 ~ L12"), s.includes("커밋 abc1234")]];
});
check("코드 표: 펼친 표는 종전 줄 꼴 그대로(머리 줄 · 줄 id · 참고 단추 · 이해용 그림 단추)", () => {
  const h = code("a").host.innerHTML;
  return [[true, true, true, true], [h.includes('<div class="cdln cdhd"><span>줄</span>'), h.includes('id="cl-c1-a-x-L10"'), h.includes('data-to="cl-c1-a-x-L10">L10 설명 참고'), h.includes('class="cdbtn" data-i="1"')]];
});
check("안내 문장: 코드 없음 · 아직 없음(항목 없음 · 빈 줄 목록) · 읽기 실패 · 그리기 실패는 접지 않는다", () => {
  const out = [["e"], ["zz"], ["g"], ["a", true], ["h"]].map((a) => { const h = code(a[0], a[1]).host.innerHTML; return [h.includes("<details"), (/<p class="cdmsg">([^<]*)/.exec(h) || [])[1]]; });
  return [[[false, "코드 없음: 설정만 바뀝니다"], [false, "이 블록의 코드가 아직 없습니다."], [false, "이 블록의 코드가 아직 없습니다."],
    [false, "코드 자료를 읽지 못했습니다(plan-code 의 JSON 형식을 확인하십시오)."], [false, "코드를 그리지 못했습니다(plan-code 의 내용을 확인하십시오)."]], out];
});
check("줄 참고: .cdref 를 누르면 접힌 표를 열고 대표 줄로 가서 강조한다", () => {
  const k = code("a"), row = new El(), fold = new El(), btn = new El(), t = new El();
  row.cl[".cdfold"] = fold;
  ids["cl-c1-a-x-L10"] = row;
  btn.dataset.to = "cl-c1-a-x-L10";
  t.cl[".cdref"] = btn;
  dispatch([k.host, t], "click", {});
  delete ids["cl-c1-a-x-L10"];
  return [[true, 1, true], [fold.open, row.scrolled, row.added.includes("cdhit")]];
});
check("이해용 그림: 단추 안의 작은 그림을 눌러도 덮개(openImg)가 그 줄 그림으로 열린다", () => {
  const k = code("a"), b = new El(), im = new El();
  b.dataset.i = "1";
  im.cl[".cdbtn"] = b;
  dispatch([k.host, b, im], "click", {});
  return [[["img/aid.png", "그림 자리 · L10", "이해용 그림 · L10"]], rec.img];
});
check("위치로(goMemo): 메모 자리를 감싼 펼치기(이유 펼치기 · 코드 표)를 모두 열고 그 자리로 간다", () => {
  reset();
  const card = new El(), fig = card.querySelector(".fig"), t = new El(), d1 = new El(new El()), d2 = new El(new El());
  fig.dataset.view = "this";
  t.cl.details = d1;
  d1.parentElement.cl.details = d2;
  ids["card-c1"] = card;
  sandbox.byPath = () => t;
  sandbox.showInfo = (f, id) => rec.info.push(id);
  try { A.goMemo({ card: "c1", path: "1/2", inInfo: true, node: "a", view: "this" }); } finally { sandbox.byPath = () => null; sandbox.showInfo = realShowInfo; delete ids["card-c1"]; }
  return [[true, true, 1, true, ["a"]], [d1.open, d2.open, t.scrolled, t.added.includes("mflash"), rec.info]];
});
check("위치로(goMemo): 펼치기 밖 자리는 그대로 간다(대조)", () => {
  reset();
  const t = new El();
  sandbox.byPath = () => t;
  try { A.goMemo({ path: "1/2" }); } finally { sandbox.byPath = () => null; }
  return [[1, false], [t.scrolled, t.open]];
});

const mkZoom = (onTap) => {
  reset();
  const z = new El(), r = z.querySelector("input"), img = new El(new El()), box = img.parentElement;
  r.value = "100";
  z.qa.button = [];
  A.bindZoom(z, img, onTap);
  return { box, img };
};
const tapper = () => { const n = { calls: 0 }; n.fn = () => { n.calls++; }; return n; };
const press = (b, dist, props) => {
  dispatch([b.box], "pointerdown", Object.assign({ clientX: 10, clientY: 10 }, props));
  dispatch([b.box], "pointermove", Object.assign({ clientX: 10 + dist, clientY: 10 }, props));
  dispatch([b.box], "pointerup", props || {});
  return dispatch([b.box, b.img], "click", {});
};
const types = (el) => Object.keys(el.handlers).sort().map((t) => t + ":" + el.handlers[t].map((h) => (h.cap ? "c" : "b")).join(""));

check("기존 갈래: onTap 없이 부르면 종전 처리기만 붙고(keydown 없음 · click 은 capture 하나) tabIndex 도 없다", () => {
  const b = mkZoom();
  return [[["click:c", "dragstart:b", "pointercancel:b", "pointerdown:b", "pointermove:b", "pointerup:b"], undefined], [types(b.box), b.box.tabIndex]];
});
check("기존 갈래: onTap 이 없으면 누름은 아무것도 열지 않고 끌기는 그대로다", () => {
  const b = mkZoom(), c = press(b, 2);
  const b2 = mkZoom();
  press(b2, 20);
  return [[false, "translate(20px,0px)"], [c.pd, b2.img.style.transform]];
});
check("누름: 3.9px 이동 뒤 click 이면 onTap 이 한 번 불린다 · 상자에 tabIndex 0", () => {
  const t = tapper(), b = mkZoom(t.fn);
  press(b, 3.9);
  return [[1, 0, ""], [t.calls, b.box.tabIndex, b.img.style.transform]];
});
check("누름: 4px 이동이면 옮기기만 되고 onTap 은 불리지 않는다", () => {
  const t = tapper(), b = mkZoom(t.fn);
  const c = press(b, 4);
  return [[0, "translate(4px,0px)", true], [t.calls, b.img.style.transform, c.sp]];
});
check("누름: 끈 뒤 상자 자체가 대상인 click 도(대상 단계) 열지 않는다", () => {
  const t = tapper(), b = mkZoom(t.fn);
  dispatch([b.box], "pointerdown", { clientX: 0 });
  dispatch([b.box], "pointermove", { clientX: 30 });
  dispatch([b.box], "pointerup", {});
  dispatch([b.box], "click", {});
  return [0, t.calls];
});
check("누름: 메모 모드가 켜져 있으면 열지 않는다(끄면 다시 연다)", () => {
  const t = tapper(), b = mkZoom(t.fn);
  sandbox.memoMode = true;
  press(b, 0);
  const on = t.calls;
  sandbox.memoMode = false;
  press(b, 0);
  return [[0, 1], [on, t.calls]];
});
check("키보드: 상자에 포커스가 있을 때 Enter · Space 는 열고 기본 동작을 막는다, 다른 글쇠는 무시", () => {
  const t = tapper(), b = mkZoom(t.fn);
  const e1 = dispatch([b.box], "keydown", { key: "Enter" }), e2 = dispatch([b.box], "keydown", { key: " " });
  dispatch([b.box], "keydown", { key: "a" });
  return [[2, true, true], [t.calls, e1.pd, e2.pd]];
});
check("키보드: 상자 안 다른 요소에 포커스가 있을 때 Enter 는 열지 않는다", () => {
  const t = tapper(), b = mkZoom(t.fn);
  dispatch([b.box, b.img], "keydown", { key: "Enter" });
  return [0, t.calls];
});

const PLAN = A.PLAN;
const mkFigFor = (view) => { const fig = new El(); fig.dataset = { card: "c1", zid: "c1", view }; fig.q[".info"] = new El(); fig.qa["svg .nd"] = []; return fig; };
check("설명 창: 그림을 누르면 «그림 크게 보기» 단추와 같은 인자로 openImg 가 열린다(기준판 블록)", () => {
  reset();
  A.setCode(CODE1, false);
  const fig = mkFigFor("base");
  realShowInfo(fig, "a");
  const p = fig.q[".info"], img = p.q[".imgbox img"];
  dispatch([img.parentElement, img], "click", {});
  dispatch([p.q[".bigimg"]], "click", {});
  return [[["그림 자리 · 블록 A 기준", "블록 A"], true, true, true], [rec.img[0].slice(1), show(rec.img[0]) === show(rec.img[1]), rec.img[0][0] === null, p.innerHTML.includes('class="imgbox" role="button" aria-label="블록 A 그림 크게 보기"')]];
});
check("설명 창: 달라진 블록의 후 그림도 누르면 열린다 · 설명 창의 코드 표는 접혀 있다", () => {
  reset();
  A.setCode({ blocks: {}, diffs: { c1: { b: { before: { none: "x" }, after: CODE1.blocks.a } } } }, false);
  const fig = mkFigFor("this");
  realShowInfo(fig, "b");
  const p = fig.q[".info"], img = p.q[".imgbox img"], host = p.q[".cdsec"];
  press({ box: img.parentElement, img }, 3);
  return [[["그림 자리 · 블록 B 후", "블록 B · 이 판"], true], [rec.img[0].slice(1), host.innerHTML.startsWith('<details class="cdfold">')]];
});

const card = PLAN.cards.find((c) => c.id === "c1");
const mkStructure = (big) => {
  reset();
  const fig = new El();
  A.buildFig(fig, card, "this", big);
  const svg = fig.q.svg, box = svg.parentElement, nd = new El(), bg = new El();
  nd.cl["g.nd"] = { dataset: { id: "b" } };
  return { fig, svg, box, nd, bg };
};
check("구조도: 블록을 누르면 설명 창(showInfo)만 열리고 크게 보기 덮개는 열리지 않는다", () => {
  const s = mkStructure(false);
  sandbox.showInfo = (f, id) => rec.info.push(id);
  try { dispatch([s.box, s.svg, s.nd], "click", {}); } finally { sandbox.showInfo = realShowInfo; }
  return [[["b"], 0], [rec.info, rec.big.length]];
});
check("구조도: 블록이 아닌 빈 자리를 누르면 지금 보기 그대로 크게 보기(openBig)가 열린다", () => {
  const s = mkStructure(false);
  sandbox.showInfo = (f, id) => rec.info.push(id);
  try { dispatch([s.box, s.svg, s.bg], "click", {}); } finally { sandbox.showInfo = realShowInfo; }
  return [[[["c1", "this"]], 0], [rec.big, rec.info.length]];
});
check("구조도: 4px 넘게 끌고 놓으면 열리지 않는다 · 메모 모드에서도 열리지 않는다", () => {
  const s = mkStructure(false);
  press({ box: s.box, img: s.bg }, 10);
  sandbox.memoMode = true;
  dispatch([s.box, s.svg, s.bg], "click", {});
  return [0, rec.big.length];
});
check("구조도: 상자 포커스의 Enter 는 열고, 블록 포커스의 Enter 는 설명 창만 연다", () => {
  const s = mkStructure(false);
  sandbox.showInfo = (f, id) => rec.info.push(id);
  try {
    dispatch([s.box], "keydown", { key: "Enter" });
    dispatch([s.box, s.svg, s.nd], "keydown", { key: "Enter" });
  } finally { sandbox.showInfo = realShowInfo; }
  return [[1, ["b"]], [rec.big.length, rec.info]];
});
check("구조도: 크게 본 덮개 안(big)에서는 누름 · Enter 가 열지 않고 tabIndex · 안내 이름표가 없다", () => {
  const s = mkStructure(true);
  dispatch([s.box, s.svg, s.bg], "click", {});
  dispatch([s.box], "keydown", { key: "Enter" });
  return [[0, undefined, false], [rec.big.length, s.box.tabIndex, s.fig.innerHTML.includes('class="figbox" role=')]];
});
check("기존 갈래: 카드의 «크게 보기» 단추는 그대로 openBig 을 부르고 카드 구조도에는 안내 이름표가 붙는다", () => {
  const s = mkStructure(false);
  dispatch([s.fig.q[".big"]], "click", {});
  return [[[["c1", "this"]], true], [rec.big, s.fig.innerHTML.includes('class="figbox" role="group" aria-label="설정 1 구조도')]];
});

const flowEl = () => {
  ["hd", "concl", "flow", "stages", "cards", "terms", "decisions", "brief"].forEach((k) => { ids[k] = new El(); });
  return ids.flow;
};
const render = (flow) => {
  reset();
  const keep = { flow: PLAN.flow, cards: PLAN.cards };
  PLAN.flow = flow;
  PLAN.cards = [];
  const f = flowEl();
  try { A.renderPage(); } finally { PLAN.flow = keep.flow; PLAN.cards = keep.cards; }
  return f;
};
const PH = 'data-ph="그림 자리 · 전체 흐름"';
check("흐름 칸: 견본 그대로(img null)이면 자리값 그림 · alt 는 설명 글 · 그림 아래 글이 보인다", () => {
  const h = render(PLAN.flow).innerHTML;
  return [[true, true, true, true], [h.includes(PH), h.includes('alt="' + A.esc(PLAN.flow.alt) + '"'), h.includes("<figcaption>" + A.esc(PLAN.flow.cap) + "</figcaption>"), h.includes('class="imgbox" role="button" aria-label="전체 흐름 그림 크게 보기"')]];
});
check("흐름 칸: 경로가 빈 글 · null · flow 자체가 null 이면 자리값 그림", () => [[true, true, true], [render({ img: "", alt: "a", cap: "c" }), render({ img: null, alt: "a" }), render(null)].map((f) => f.innerHTML.includes(PH))]);
check("흐름 칸: 경로가 있으면 그 경로의 img 를 그리고 자리값은 없다", () => {
  const h = render({ img: "img/flow.png", alt: "흐름 그림", cap: "한 줄" }).innerHTML;
  return [[true, false], [h.includes('<img src="img/flow.png" alt="흐름 그림">'), h.includes("data-ph")]];
});
check("흐름 칸: 옛 꼴(글 · 줄 배열)은 글로 그리지 않고 자리값 그림을 보인다", () => {
  const out = ["[단계 1] ------> [단계 2]\n 넘어가는 조건", ["[단계 1] ------> [단계 2]"]].map((v) => { const h = render(v).innerHTML; return [h.includes(PH), h.includes("[단계 1]")]; });
  return [[[true, false], [true, false]], out];
});
check("흐름 칸: cap 이 없으면 그림 아래 글 칸을 그리지 않는다", () => [false, render({ img: "img/f.png", alt: "a" }).innerHTML.includes("figcaption")]);
check("흐름 칸: 그림 누름(3px)과 «그림 크게 보기» 단추가 같은 인자로 openImg 를 부르고 4px 끌기는 열지 않는다", () => {
  const f = render({ img: "img/flow.png", alt: "a", cap: "c" }), img = f.q[".imgbox img"];
  press({ box: img.parentElement, img }, 3);
  dispatch([f.q[".bigimg"]], "click", {});
  press({ box: img.parentElement, img }, 4);
  return [[[["img/flow.png", "그림 자리 · 전체 흐름", "전체 흐름"], ["img/flow.png", "그림 자리 · 전체 흐름", "전체 흐름"]]], [rec.img]];
});
check("흐름 칸: 경로가 비면 덮개도 자리값(null)으로 연다", () => {
  const f = render({ img: "", alt: "a", cap: "c" }), img = f.q[".imgbox img"];
  dispatch([img.parentElement, img], "keydown", { key: "Enter", target: img.parentElement });
  return [[[null, "그림 자리 · 전체 흐름", "전체 흐름"]], rec.img];
});

const fails = results.filter((r) => !r).length;
console.log("RESULT: " + (fails ? "FAIL " + fails : "PASS " + results.length) + "/" + results.length);
process.exit(fails ? 1 : 0);
