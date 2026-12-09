#!/usr/bin/env node
/*
 * 학습 계획서 견본(training-plan-skeleton.html)의 끌어 옮기기 · 그리는 범위 · 그림 아래 글 칸 시험.
 *
 * 시험하는 것(의뢰서 intent/2026-12-03-plan-skeleton-pan-viewbox-caption.md 성공 기준 1 · 2 · 3 · 5 · 6):
 *   1) bindZoom 의 끌어 옮기기: 4px 문턱(3.9px 는 클릭 그대로, 4px 부터 끌기) · 끈 뒤 transform 변경과 바로 다음 클릭 삼키기(한 번만)
 *      · 끌기 시작 때 포인터 붙잡기 · 이어 끌 때 이전 위치에서 계속 · 확대 비율을 바꾸면(막대 · 단추) 위치 초기화
 *      · 주 포인터가 아니거나 마우스 왼쪽 단추가 아니면 무시 · 다른 포인터 번호의 움직임 무시 · 터치는 허용
 *      · click 삼키기 처리기가 capture 단계(true)로 붙는지 · 단추 없이 지나가기만 하면 끌리지 않음(마우스만, 터치 · 펜은 종전대로)
 *      · 모듈 수준 표시 panMoved(끌기 뒤 켜짐 · 상자 click 이 삼키며 끔 · 새 pointerdown 이 끔) · 끌기가 끝나면 placeSoon 호출(4px 미만은 아님)
 *      · 메모의 document capture 처리기(견본 initMemo 의 click · pointerdown 줄을 잘라 올려 실제 코드로 돌림)가 표시가 켜져 있으면 openAt 을 부르지 않음
 *   2) draw 의 viewBox 다시 잡기: 기본 범위 안의 블록만 있으면 «0 0 960 240», 아래 · 오른쪽으로 나가면 12px 여백까지 늘림,
 *      표지가 붙은 블록이 위로 나가면 표지 9px 와 여백 12px 까지 늘림
 *   3) capHtml: capSum · capEx 가 없으면 빈 글, 있으면 이름표 «요약» · «예시» 와 함께 이스케이프된 글만 들어감
 *   4) showInfo 가 그림 상자 바로 뒤에 capHtml(info) 를 잇는지(코드 글 확인)
 *
 * 실행: node skills/figure/templates/tests/test_pan_viewbox.js [견본 HTML 경로]
 *   인자가 없으면 이 파일 기준 ../training-plan-skeleton.html 을 읽는다.
 *   종료 코드: 0 전부 통과, 1 하나라도 실패, 2 견본을 읽지 못함 또는 스크립트를 올리지 못함.
 *   마지막 줄: RESULT: PASS <통과>/<전체> 또는 RESULT: FAIL <실패>/<전체>
 *
 * 원칙: 견본의 실제 코드를 올려 시험한다(test_memo_logic.js 와 같은 방식).
 *   WHY: 시험 파일에 논리를 다시 구현해 두면 견본이 망가져도 시험은 계속 통과한다(2026-11-30 의뢰서 intent/2026-11-30-plan-skeleton-memo-answers.md 성공 기준 7).
 *   그래서 <script> 본문에서 필요한 최상위 선언(함수 · const)을 이름으로 잘라 vm 에 그대로 올린다.
 *
 * 가짜로 주는 것: 확대 막대 · 단추 · 상자 · 그림 요소 · svg 요소(이 파일 아래의 Box · 손수 만든 객체)뿐이다.
 *   브라우저 실화면(커서 · 터치 스크롤 차단 · 배치)은 시험하지 않는다.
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

const NAMES = ["esc", "KIND", "clip", "draw", "bindZoom", "capHtml", "showInfo"];
const picked = NAMES.concat("panMoved").map((n) => grab(js, n)).filter(Boolean).sort((a, b) => a.at - b.at);
const srcOf = (n) => (grab(js, n) || { text: "" }).text;
const expose = NAMES.map((n) => "try { __t[" + JSON.stringify(n) + "] = " + n + "; } catch (e) {}").join("\n");
const program = picked.map((p) => p.text).join("\n") + "\nvar __t = this.__t = {};\n" + expose +
  "\n__t.getPan = () => panMoved;\n__t.setPan = (v) => { panMoved = v; };\n";
const spy = { place: 0 };
const sandbox = { placeSoon: () => { spy.place++; } };
vm.createContext(sandbox);
try {
  new vm.Script(program, { filename: path.basename(target) + "#script" }).runInContext(sandbox);
} catch (e) {
  console.error("견본 스크립트를 올리지 못했습니다: " + e.message);
  process.exit(2);
}
const A = sandbox.__t;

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
const F = (n) => {
  if (typeof A[n] !== "function") throw new Error("견본에 함수 " + n + " 가 없습니다");
  return A[n];
};

class Box {
  constructor() { this.classes = new Set(); this.handlers = {}; this.caps = {}; this.captured = []; this.children = []; }
  get classList() { return { add: (x) => this.classes.add(x), remove: (x) => this.classes.delete(x) }; }
  addEventListener(t, f, cap) { (this.handlers[t] = this.handlers[t] || []).push(f); (this.caps[t] = this.caps[t] || []).push(cap === true); }
  setPointerCapture(id) { this.captured.push(id); }
}
const fire = (el, type, props) => {
  const ev = Object.assign({ pointerId: 1, isPrimary: true, pointerType: "mouse", button: 0, buttons: 1, clientX: 0, clientY: 0, pd: false, sp: false,
    preventDefault() { this.pd = true; }, stopPropagation() { this.sp = true; } }, props);
  (el.handlers[type] || []).forEach((f) => f(ev));
  return ev;
};
const mkZoom = () => {
  A.setPan(false);
  const box = new Box(), img = { style: {}, parentElement: box };
  const r = new Box(), o = { textContent: "" };
  r.value = "100";
  const btns = [{ dataset: { d: "-20" } }, { dataset: { d: "20" } }].map((b) => Object.assign(new Box(), b));
  const z = { querySelector: (s) => (s === "input" ? r : o), querySelectorAll: () => btns };
  F("bindZoom")(z, img);
  return { box, img, r, o, btns };
};
const down = (b, x, y, p) => fire(b.box, "pointerdown", Object.assign({ clientX: x, clientY: y }, p));
const moveTo = (b, x, y, p) => fire(b.box, "pointermove", Object.assign({ clientX: x, clientY: y }, p));
const up = (b, p) => fire(b.box, "pointerup", p);
const click = (b) => fire(b.box, "click", {});

check("끌기: 처음 상태는 width 100% · transform 없음 · panbox 표지", () => {
  const b = mkZoom();
  return [["100%", "", true], [b.img.style.width, b.img.style.transform, b.box.classes.has("panbox")]];
});
check("끌기: 3.9px 움직임은 끌기가 아니고(transform 그대로) 바로 뒤 클릭은 삼켜지지 않는다", () => {
  const b = mkZoom();
  down(b, 10, 10);
  moveTo(b, 13.9, 10);
  up(b);
  const c = click(b);
  return [["", false, false, 0], [b.img.style.transform, b.box.classes.has("panning"), c.sp || c.pd, b.box.captured.length]];
});
check("끌기: 정확히 4px 부터 끌기가 시작되어 포인터를 붙잡고 panning 표지가 붙는다", () => {
  const b = mkZoom();
  down(b, 10, 10);
  moveTo(b, 14, 10);
  return [["translate(4px,0px)", true, [1]], [b.img.style.transform, b.box.classes.has("panning"), b.box.captured]];
});
check("끌기: 4px 이상 끈 뒤 transform 이 바뀌고 panning 이 풀리며 바로 뒤 클릭은 삼켜진다(한 번만)", () => {
  const b = mkZoom();
  down(b, 10, 10);
  moveTo(b, 30, 20);
  const during = b.img.style.transform;
  up(b);
  const c1 = click(b), c2 = click(b);
  return [["translate(20px,10px)", false, true, true, false], [during, b.box.classes.has("panning"), c1.sp, c1.pd, c2.sp || c2.pd]];
});
check("끌기: 끈 뒤 새로 누르면(pointerdown) 삼킴 표시가 풀려 다음 클릭은 통과한다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 50, 0);
  up(b);
  down(b, 5, 5);
  up(b);
  const c = click(b);
  return [false, c.sp || c.pd];
});
check("끌기: 이어 끌면 이전 위치에서 계속한다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 20, 10);
  up(b);
  down(b, 100, 100);
  moveTo(b, 105, 100);
  return ["translate(25px,10px)", b.img.style.transform];
});
check("끌기: 막대로 확대 비율을 바꾸면 옮긴 위치가 초기화된다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 20, 10);
  up(b);
  b.r.value = "150";
  fire(b.r, "input", {});
  return [["", "150%"], [b.img.style.transform, b.img.style.width]];
});
check("끌기: 단추로 확대 비율을 바꿔도 옮긴 위치가 초기화된다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 20, 10);
  up(b);
  fire(b.btns[1], "click", {});
  return [["", "120%"], [b.img.style.transform, b.img.style.width]];
});
check("끌기: 주 포인터가 아니면 무시한다", () => {
  const b = mkZoom();
  down(b, 0, 0, { isPrimary: false });
  moveTo(b, 50, 50);
  return [["", false], [b.img.style.transform, b.box.classes.has("panning")]];
});
check("끌기: 마우스 왼쪽 단추가 아니면(가운데 · 오른쪽) 무시한다", () => {
  const out = [1, 2].map((btn) => {
    const b = mkZoom();
    down(b, 0, 0, { button: btn });
    moveTo(b, 50, 50);
    return b.img.style.transform;
  });
  return [["", ""], out];
});
check("끌기: 터치와 펜은 button 값과 무관하게 끌린다", () => {
  const out = ["touch", "pen"].map((t) => {
    const b = mkZoom();
    down(b, 0, 0, { pointerType: t, button: -1 });
    moveTo(b, 8, 0, { pointerType: t });
    return b.img.style.transform;
  });
  return [["translate(8px,0px)", "translate(8px,0px)"], out];
});
check("끌기: 누른 포인터와 다른 번호의 움직임은 무시한다", () => {
  const b = mkZoom();
  down(b, 0, 0, { pointerId: 1 });
  moveTo(b, 50, 50, { pointerId: 2 });
  return ["", b.img.style.transform];
});
check("끌기: 눌렀다 떼지 않아도 pointercancel 이면 끌기가 끝나 이후 움직임은 무시한다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 10, 0);
  fire(b.box, "pointercancel", {});
  moveTo(b, 40, 0);
  return [["translate(10px,0px)", false], [b.img.style.transform, b.box.classes.has("panning")]];
});

check("끌기: click 삼키기 처리기는 capture 단계(true)로 붙고 pointerdown · pointermove 는 아니다", () => {
  const b = mkZoom();
  return [[[true], [false], [false]], [b.box.caps.click, b.box.caps.pointerdown, b.box.caps.pointermove]];
});
check("단추 없이 지나가기: 4px 미만으로 누르고 상자 밖에서 놓은 뒤(up 없음) buttons 0 으로 지나가도 끌리지 않는다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 2, 0);
  moveTo(b, 60, 0, { buttons: 0 });
  moveTo(b, 90, 0, { buttons: 1 });
  return [["", false, 0], [b.img.style.transform, b.box.classes.has("panning"), b.box.captured.length]];
});
check("단추 없이 지나가기: 끌던 중 buttons 가 0 이 되면 끌기가 끝나고 placeSoon 이 한 번 불린다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 20, 0);
  spy.place = 0;
  moveTo(b, 50, 0, { buttons: 0 });
  moveTo(b, 80, 0, { buttons: 1 });
  return [["translate(20px,0px)", false, 1], [b.img.style.transform, b.box.classes.has("panning"), spy.place]];
});
check("단추 없이 지나가기: 터치 · 펜은 buttons 0 이어도 종전대로 끌린다", () => {
  const out = ["touch", "pen"].map((t) => {
    const b = mkZoom();
    down(b, 0, 0, { pointerType: t, buttons: 0 });
    moveTo(b, 9, 0, { pointerType: t, buttons: 0 });
    return b.img.style.transform;
  });
  return [["translate(9px,0px)", "translate(9px,0px)"], out];
});
check("표시 panMoved: 4px 미만이면 켜지지 않고 끌면 켜진다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 3, 0);
  const small = A.getPan();
  moveTo(b, 10, 0);
  return [[false, true], [small, A.getPan()]];
});
check("표시 panMoved: 끈 뒤 상자 click 이 삼키며 표시를 끄고 다음 click 은 통과한다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 30, 0);
  up(b);
  const on = A.getPan(), c1 = click(b), off = A.getPan(), c2 = click(b);
  return [[true, true, true, false, false], [on, c1.sp, c1.pd, off, c2.sp || c2.pd]];
});
check("표시 panMoved: 끈 뒤 click 이 오지 않아도 새 pointerdown 이 표시를 끈다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 30, 0);
  up(b);
  down(b, 5, 5);
  return [false, A.getPan()];
});
check("표시 panMoved: 상자가 둘이어도 표시는 하나다(한 상자에서 끈 표시를 다른 상자의 새 누르기가 끈다)", () => {
  const b1 = mkZoom(), b2 = mkZoom();
  down(b1, 0, 0);
  moveTo(b1, 30, 0);
  up(b1);
  const on = A.getPan();
  down(b2, 0, 0);
  return [[true, false], [on, A.getPan()]];
});
check("메모 표지: 끌기가 끝나면 placeSoon 이 한 번 불린다(pointerup)", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 30, 0);
  spy.place = 0;
  up(b);
  return [1, spy.place];
});
check("메모 표지: pointercancel 로 끝나도 불린다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 30, 0);
  spy.place = 0;
  fire(b.box, "pointercancel", {});
  return [1, spy.place];
});
check("메모 표지: 4px 미만이면 placeSoon 이 불리지 않는다", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 3, 0);
  spy.place = 0;
  up(b);
  return [0, spy.place];
});

// WHY: 2026-12-03 메모 처리기는 initMemo 안의 이름 없는 처리기라 이름으로 자를 수 없다. 견본 글에서 그 줄들을 잘라 같은 vm 에 올려 돌린다
function listenerText(type) {
  const lines = js.split("\n");
  const i = lines.findIndex((l) => l.startsWith('  document.addEventListener("' + type + '", ') && l.includes("=>"));
  if (i < 0) return null;
  if (/, true\);\s*$/.test(lines[i])) return lines[i];
  let j = i + 1;
  while (j < lines.length && !/^  \}, true\);\s*$/.test(lines[j])) j++;
  return lines.slice(i, j + 1).join("\n");
}
const memo = { reg: {}, opened: 0, loaded: true };
sandbox.window = {};
sandbox.memoMode = true;
sandbox.inMemoUi = () => false;
sandbox.openAt = () => { memo.opened++; };
sandbox.document = { addEventListener: (t, f, cap) => { memo.reg[t] = { f, cap: cap === true }; } };
try {
  ["pointerdown", "click"].forEach((t) => vm.runInContext(listenerText(t), sandbox));
} catch (e) {
  memo.loaded = false;
}
const memoClick = () => {
  const ev = { target: { closest: () => null }, clientX: 1, clientY: 2, pd: false, sp: false, preventDefault() { this.pd = true; }, stopPropagation() { this.sp = true; } };
  memo.opened = 0;
  memo.reg.click.f(ev);
  return ev;
};
check("메모 처리기: 견본 initMemo 의 document 처리기(pointerdown · click)를 잘라 올렸고 둘 다 capture 단계로 붙는다", () => [[true, true, true], [memo.loaded, memo.reg.click && memo.reg.click.cap, memo.reg.pointerdown && memo.reg.pointerdown.cap]]);
check("메모 처리기: 표시가 꺼져 있으면 메모 모드의 click 이 openAt 을 한 번 부른다(대조)", () => {
  A.setPan(false);
  const ev = memoClick();
  return [[1, true, true], [memo.opened, ev.pd, ev.sp]];
});
check("메모 처리기: 표시가 켜져 있으면 openAt 도 preventDefault · stopPropagation 도 하지 않고 비켜 선다", () => {
  A.setPan(true);
  const ev = memoClick();
  return [[0, false, false], [memo.opened, ev.pd, ev.sp]];
});
check("메모 처리기: 끌고 놓은 click 은 메모 처리기가 비켜 서고 그 뒤 상자가 삼킨다(끌기 → 메모 처리기 → 상자 순서)", () => {
  const b = mkZoom();
  down(b, 0, 0);
  moveTo(b, 30, 0);
  up(b);
  const ev = memoClick(), opened = memo.opened, c = click(b);
  return [[0, true, false], [opened, c.sp, A.getPan()]];
});
check("메모 처리기: document pointerdown 처리기가 표시를 끄고 그 뒤 click 은 메모 창을 연다", () => {
  A.setPan(true);
  memo.reg.pointerdown.f({});
  const off = A.getPan();
  memoClick();
  return [[false, 1], [off, memo.opened]];
});

const mkSvg = () => ({ id: "s", innerHTML: "", attrs: {}, setAttribute(k, v) { this.attrs[k] = v; } });
const vbOf = (blocks, st) => {
  const svg = mkSvg();
  F("draw")(svg, { blocks, edges: [], st: st || {} });
  return svg.attrs.viewBox;
};
const blk = (id, x, y, w, h) => ({ id, label: id, x, y, w, h });
const DEFAULT = [blk("a", 10, 60, 150, 56), blk("b", 200, 60, 150, 56), blk("c", 390, 60, 150, 56), blk("d", 580, 60, 150, 56), blk("e", 770, 60, 150, 56)];

check("viewBox: 기본 범위 안의 블록만 있으면 «0 0 960 240»", () => ["0 0 960 240", vbOf(DEFAULT)]);
check("viewBox: 블록이 없어도 «0 0 960 240»", () => ["0 0 960 240", vbOf([])]);
check("viewBox: y 240 을 넘는 블록이 있으면 아래 끝 + 12px 까지 늘어난다(300 + 56 + 12 = 368)", () => ["0 0 960 368", vbOf(DEFAULT.concat([blk("f", 390, 300, 150, 56)]))]);
check("viewBox: 아래 끝이 정확히 228 이면 여백까지 240 이라 그대로", () => ["0 0 960 240", vbOf([blk("f", 10, 172, 150, 56)])]);
check("viewBox: 오른쪽 끝이 960 - 12 를 넘으면 가로로 늘어난다(900 + 150 + 12 = 1062)", () => ["0 0 1062 240", vbOf(DEFAULT.concat([blk("g", 900, 60, 150, 56)]))]);
check("viewBox: 위로 나간 표지 없는 블록은 위쪽 여백 12px 까지 늘어난다(y -5 -> 시작 -17)", () => ["0 -17 960 257", vbOf([blk("h", 10, -5, 150, 56)])]);
check("viewBox: 표지가 붙은 블록이 위로 나가면 표지 9px 와 여백 12px 까지 늘어난다(y -5 -> 시작 -26)", () => ["0 -26 960 266", vbOf([blk("h", 10, -5, 150, 56)], { h: "changed" })]);
check("viewBox: 표지가 붙어도 y 가 9 이상이면 위로 늘지 않는다", () => ["0 0 960 240", vbOf([blk("h", 10, 9, 150, 56)], { h: "changed" })]);
check("viewBox: 왼쪽으로 나간 블록은 시작이 x - 12 가 된다(x -30 -> -42)", () => ["-42 0 1002 240", vbOf([blk("i", -30, 60, 150, 56)])]);
check("viewBox: 블록 글(label)은 그대로 svg 에 그려진다(draw 가 끝까지 돈다)", () => {
  const svg = mkSvg();
  F("draw")(svg, { blocks: DEFAULT, edges: [], st: {} });
  return [true, svg.innerHTML.includes("data-id=\"a\"")];
});

const cap = (o) => F("capHtml")(o);
check("글 칸: info 가 없거나(undefined · null) 두 칸이 모두 없거나 비어 있으면 빈 글", () => [["", "", "", "", ""], [undefined, null, {}, { capSum: "", capEx: "" }, { what: "x" }].map(cap)]);
check("글 칸: capSum 만 있으면 «요약» 이름표와 글만 있고 «예시» 는 없다", () => {
  const h = cap({ capSum: "한 줄 요약" });
  return [[true, true, false, true], [h.includes("<figure"), h.includes('<b class="wl">요약</b> 한 줄 요약'), h.includes("예시"), h.includes("dcap")]];
});
check("글 칸: capEx 만 있으면 «예시» 이름표와 글만 있고 «요약» 은 없다", () => {
  const h = cap({ capEx: "예: 입력 3" });
  return [[true, false], [h.includes('<b class="wl">예시</b> 예: 입력 3'), h.includes("요약")]];
});
check("글 칸: 둘 다 있으면 요약이 예시보다 앞이다", () => {
  const h = cap({ capSum: "S", capEx: "E" });
  return [true, h.indexOf("요약") >= 0 && h.indexOf("요약") < h.indexOf("예시")];
});
check("글 칸: <script> 같은 글은 이스케이프되어 태그로 들어가지 않는다", () => {
  const evil = '<script>alert(1)</script><img src=x onerror="y">';
  const h = cap({ capSum: evil, capEx: evil });
  return [[false, false, false, true], [h.includes("<script"), h.includes("<img"), h.includes('onerror="'), h.includes("&lt;script&gt;alert(1)&lt;/script&gt;")]];
});
check("글 칸: showInfo 가 그림 상자의 닫는 글 바로 뒤에 capHtml(info) 를 잇는다", () => [true, /stamp \+ "<\/div>" \+ capHtml\(info\) \+/.test(srcOf("showInfo"))]);

const fails = results.filter((r) => !r).length;
console.log("RESULT: " + (fails ? "FAIL " + fails : "PASS " + results.length) + "/" + results.length);
process.exit(fails ? 1 : 0);
