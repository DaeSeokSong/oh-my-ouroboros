# Mock of the status band above the prompt, drawn from made-up data for the README demo GIF (assets/tapes/demo-band.tape).
# Usage: python3 demo-band-mock.py [--fast]. No argument plays a fixed 13 s timeline; --fast skips every wait. Unknown arguments exit with code 2.
# WHY: the real band shows live numbers and session names of the machine it runs on, so this script redraws the same layout
#   (label order, chips, colors) from invented values instead of recording the real band (decided 2026-12-16).
# REF: layout rules follow the band source in the mod: its model.js (rows and chips), view.js (row box), theme.js (dark palette), height.js (height handle line).
# NEVER: read any usage, session or cache file here. The script touches no file; it only prints to the terminal.
import random
import sys
import time
import unicodedata

COLS = 150
LIMIT = COLS - 4  # WHY: model.js buildBand uses columns - 4 because the band box has one cell of padding on each side
DARK = {
    "bg": "#272A3A", "fg": "#ECEBF5", "label": "#AAA3CC", "dim": "#8D8AA6", "sep": "#4B4F68", "run": "#A9D8FF",
    "ok": "#A8E6C1", "ask": "#F6E3A1", "no": "#FFA8C5", "btn": "#FFC4A3", "chip": "#3a3a3a", "work": "#FFC4A3",
    "srv": "#A9D8FF", "on": "#23202E",
}


def rgb(code):
    return tuple(int(code[i : i + 2], 16) for i in (1, 3, 5))


# REF: tone -> (foreground, background, bold) is the table of tones() in the band's theme.js (dark palette); plain, rule and note sit outside the band box
TONES = {
    "base": ("fg", "bg", False), "label": ("label", "bg", False), "dim": ("dim", "bg", False), "sep": ("sep", "bg", False),
    "run": ("run", "bg", False), "runBold": ("run", "bg", True), "ok": ("ok", "bg", False), "warn": ("ask", "bg", False),
    "hot": ("no", "bg", False), "self": ("fg", "bg", True), "btn": ("btn", "chip", True), "workBadge": ("on", "work", True),
    "srvBadge": ("on", "srv", True),
    "plain": ("fg", None, False), "rule": ("sep", None, False), "note": ("dim", None, False),
}
# WHY: the keyboard focus look is drawn by the engine, not by the band source (no focus style in the band's view.js or theme.js, checked 2026-12-16), so a brighter underlined chip stands in
FOCUS = ((255, 255, 255), (123, 111, 176), True)


def style(tone, focused=False):
    if focused:
        fg, bg, bold = FOCUS
        return fg, bg, bold, True
    f, b, bold = TONES[tone]
    return rgb(DARK[f]), (rgb(DARK[b]) if b else None), bold, False


def esc(st):
    fg, bg, bold, underline = st
    parts = ["0"] + (["1"] if bold else []) + (["4"] if underline else []) + ["38;2;{};{};{}".format(*fg)]
    parts.append("48;2;{};{};{}".format(*bg) if bg else "49")
    return "\x1b[" + ";".join(parts) + "m"


def S(text, tone="base"):
    return (text, tone, None)


def cells(text):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text)


def seg_width(segs):
    return sum(cells(s[0]) for s in segs)


def clip(segs, limit):
    if seg_width(segs) <= limit:
        return segs
    out, used = [], 0
    for text, tone, key in segs:
        keep = ""
        for ch in text:
            if used + cells(ch) > limit - 1:
                return out + ([(keep + "…", tone, key)] if used + cells(keep) < limit else [])
            keep += ch
            used += cells(ch)
        out.append((text, tone, key))
    return out


def join(groups, sep):
    out = []
    for i, g in enumerate(groups):
        if i:
            out.append(sep())
        out.extend(g)
    return out


def SEP():
    return S(" │ ", "sep")


def TWO():
    return S("  ")


def pad(text, w):
    return text + " " * (w - cells(text))


def CHIP(text, key):
    return (f" {text} ", "btn", key)


def GAP(n):
    return (" " * n, "base", None)


def onoff(label, on, key):
    return [CHIP(f"{label} {'on' if on else 'off'}", key), GAP(2 if on else 1)]


def draw(segs, focus, fill_to=None, bg_tone="base"):
    out = ""
    for text, tone, key in segs:
        out += esc(style(tone, focused=key is not None and key == focus)) + text
    if fill_to is not None and seg_width(segs) < fill_to:
        out += esc(style(bg_tone)) + " " * (fill_to - seg_width(segs))
    return out + "\x1b[0m"


def band_line(left, buttons, focus):
    room = LIMIT - seg_width(buttons)
    left = clip(left, max(0, room - 1))
    fill = LIMIT - seg_width(left) - seg_width(buttons)
    return draw([S(" "), *left, S(" " * fill), *buttons, S(" ")], focus, COLS)


GB = 1024
GPU_TOTAL = 24 * GB
GPU_BASE = [(82, 18 * GB), (61, 12 * GB), (90, 22 * GB), (0, 0)]
_rng = random.Random(2026)
JITTER = [[_rng.randint(-6, 6) for _ in GPU_BASE] for _ in range(24)]
MEM = (96, 128)
DISKS = [("SSD", "nvme0n1", "/data", 1400, 2000), ("HDD", "sdb", "/archive", 1100, 8000)]
RUNS = [(0, "demo-train-a", 12, 50), (1, "demo-train-b", 7, 30), (2, "demo-train-c", 21, 40)]
TODO = (3, 1, 2)
SESSIONS = [
    ("demo-api", "work", "작업 중", "API 시험 실행 중"),
    ("demo-web", "work", "작업 중", "웹 화면 빌드 확인 중"),
    ("demo-docs", "ask", "입력 대기", "문서 초안 승인 대기"),
    ("demo-worker", "idle", "쉼", ""),
]
KIND = {"work": ("●", "run"), "ask": ("◐", "warn"), "idle": ("○", "dim")}


def gpus(tick):
    return [{"i": i, "util": max(0, min(99, u + JITTER[tick][i])) if u else 0, "used": used, "total": GPU_TOTAL}
            for i, (u, used) in enumerate(GPU_BASE)]


def idle_gpu(g):
    return g["util"] < 5 and g["used"] < 2048


def gpu_tone(g):
    r = g["used"] / g["total"]
    return "hot" if r >= 0.9 else "warn" if r >= 0.75 else "base"


def free_tone(avail, total):
    r = avail / total
    return "hot" if r < 0.1 else "warn" if r < 0.2 else "base"


def gpu_item(g):
    mem = f"{g['used'] // GB}/{g['total'] // GB}G"
    return [S(str(g["i"])), S(" "), S(f"{g['util']}%"), S(" "), S(mem, gpu_tone(g))]


def server_cells(tick):
    gl = gpus(tick)
    idle = [g for g in gl if idle_gpu(g)]
    groups = [[S("·".join(str(g["i"]) for g in idle) + " 대기", "dim")]] if idle else []
    groups += [gpu_item(g) for g in gl if not idle_gpu(g)]
    gpu = [S("GPU", "label"), S(" "), *join(groups, TWO)]
    free = [S("여유", "label"), S(" "), S("메모리", "label"), S(" "), S(f"{MEM[0]}/{MEM[1]}G", free_tone(*MEM)), S(" · ", "dim"),
            S("디스크", "label"), S(" "), S(f"{DISKS[0][3]}/{DISKS[0][4]}G", free_tone(DISKS[0][3], DISKS[0][4]))]
    return gpu, free


def collapsed(tick, st):
    train = [S("학습", "label"), S(" "), *join([[S(f"GPU{g}"), S(" 1"), S(" ◉", "ok")] for g, *_ in RUNS], TWO)]
    todo = [S("할 일", "label"), S(" "), S("완료", "dim"), S(str(TODO[0]), "ok"), S(" "), S("진행", "dim"), S(str(TODO[1]), "run"),
            S(" "), S("남음", "dim"), S(str(TODO[2]), "warn")]
    counts = [(k, sum(1 for s in SESSIONS[1:] if s[1] == k)) for k in ("work", "idle", "ask")]
    sess = [S("세션", "label"), S(" "), *join([[S(KIND[k][0] + str(n), KIND[k][1])] for k, n in counts if n], lambda: S(" "))]
    work = [S(" 작업 ", "workBadge"), S(" "), *join([train, todo, sess], SEP)]
    gpu, free = server_cells(tick)
    srv = [S(" 서버 ", "srvBadge"), S(" "), *join([gpu, free], SEP)]
    buttons = [*onoff("📝", False, "band-feed"), *onoff("📰", True, "band-news-toggle"), *onoff("📱 모바일", st["mobile"], "band-mobile"),
               *onoff("🔒 마스킹", st["mask"], "band-mask"), CHIP("상세 ▸", "band-toggle")]
    return [band_line(work, buttons, st["focus"]), band_line(srv, [], st["focus"])]


def detail(tick, st):
    half = (LIMIT - 3) // 2
    left_w, right_w = half, 2 * half - half
    left = [[S(" 작업 ", "workBadge")]]
    for n, (g, name, done, total) in enumerate(RUNS):
        left.append([S("학습", "label") if n == 0 else S("    "), S(" "), S(f"GPU{g}"), S(" "), S(name, "run"), TWO(), S(f"{done}/{total}"),
                     TWO(), S("와쳐", "ok"), TWO(), S("last", "ok")])
    left += [[], [S("할 일", "label"), S(" "), S("완료 ", "dim"), S(str(TODO[0]), "ok"), S(" · ", "dim"), S("진행 ", "dim"), S(str(TODO[1]), "run"),
                  S(" · ", "dim"), S("남음 ", "dim"), S(str(TODO[2]), "warn"), TWO(), ("[펼치기]", "btn", None)], []]
    # WHY: the real band always draws a Jira line (label, dim hint, [펼치기] button) between the todo group and the session table, see jiraRows in the band model code, lines 411-416 (qa found the missing line on 2026-12-16).
    left += [[S("Jira", "label"), S(" "), S("내 이슈", "dim"), TWO(), ("[펼치기]", "btn", None)], []]
    nw =max(cells(n) + (1 if i == 0 else 0) for i, (n, *_) in enumerate(SESSIONS))
    lw = max(cells(s[2]) for s in SESSIONS)
    left.append([S(pad("세션", 13), "label"), S("   "), S(pad("이름", nw), "label"), TWO(), S(pad("상태", lw), "label"), TWO(), S("활동", "label")])
    for i, (name, kind, label, note) in enumerate(SESSIONS):
        mark, tone = KIND[kind]
        btns = [S(" " * 13)] if i == 0 else [("[숨김]", "btn", None), S(" "), ("[제거]", "btn", None) if kind == "idle" else S(" " * 6)]
        row = [*btns, S(" "), S(mark, tone), S(" "), S(pad(name + ("*" if i == 0 else ""), nw), "self" if i == 0 else "dim" if kind == "idle" else "base"),
               TWO(), S(pad(label, lw), tone)]
        left.append(row + ([TWO(), S(note)] if note else []))
    items = [([S(str(g["i"]), "dim"), S(" "), S(f"{g['util']}%", "dim"), S(" "), S(f"{g['used'] // GB}/{g['total'] // GB}G", "dim")]
              if idle_gpu(g) else gpu_item(g)) for g in gpus(tick)]
    right = [[S(" 서버 ", "srvBadge")]]
    for k in range(0, len(items), 3):
        right.append([S("GPU", "label") if k == 0 else S("   "), S(" "), *join(items[k : k + 3], TWO)])
    right += [[], [S("여유", "label"), S(" "), S("메모리", "label"), S(" "), S(f"{MEM[0]}/{MEM[1]}G", free_tone(*MEM))], []]
    for i, (kind, dev, mount, avail, total) in enumerate(DISKS):
        right.append([S("디스크 ", "label") if i == 0 else S(" " * 7), S(kind, "label"), S(" "), S(dev), S(" "), S(mount), S(" "),
                      S(f"{avail}/{total}G", free_tone(avail, total))])
    rows = []
    for i in range(max(len(left), len(right))):
        lcell = clip(left[i], left_w) if i < len(left) else []
        rcell = clip(right[i], right_w) if i < len(right) else []
        rows.append([*lcell, S(" " * (left_w - seg_width(lcell))), SEP(), *rcell])
    buttons = [*onoff("📝", False, "band-feed"), *onoff("📱 모바일", st["mobile"], "band-mobile"), *onoff("🔒 마스킹", st["mask"], "band-mask"),
               CHIP("크게 ⇱", "band-big"), GAP(1), CHIP("접기 ▾", "band-toggle")]
    lines = [band_line(rows[0], buttons, st["focus"])] + [band_line(r, [], st["focus"]) for r in rows[1:]]
    handle = [S("━━ ", "sep"), S("높이 자동 · 상한 16줄 · 끌기·↑↓ 높이 · Home 자동 · 휠 넘기기", "dim")]
    return [draw(handle, None, COLS), *lines]


def frame(tick, st):
    caption = draw([S("demo band · made-up data, not a live status", "note")], None)
    body = detail(tick, st) if st["expanded"] else collapsed(tick, st)
    rule = draw([S("─" * COLS, "rule")], None)
    prompt = draw([S("> ", "plain")], None)
    lines = [caption, *body, rule, prompt, rule]
    return "\x1b[H" + "".join(line + "\x1b[K\n" for line in lines[:-1]) + lines[-1] + "\x1b[K\x1b[J"


def timeline():
    st = {"expanded": False, "mobile": False, "mask": True, "focus": None}
    steps = []

    def at(dur, **change):
        st.update(change)
        steps.append((dict(st), dur))

    for _ in range(3):
        at(1.0)
    at(0.7, focus="band-mobile")
    at(0.65, mobile=True)
    at(0.65)
    at(0.7, focus="band-mask")
    at(0.65, mask=False)
    at(0.65)
    at(0.7, focus="band-toggle")
    at(1.3, expanded=True)
    for _ in range(3):
        at(1.0)
    at(1.0, expanded=False)
    return steps


def main(argv):
    if argv not in ([], ["--fast"]):
        print("usage: demo-band-mock.py [--fast]", file=sys.stderr)
        return 2
    wait = (lambda _s: None) if argv else time.sleep
    out = sys.stdout
    try:
        out.write("\x1b[?25l\x1b[2J")
        for tick, (st, dur) in enumerate(timeline()):
            out.write(frame(tick, st))
            out.flush()
            wait(dur)
    finally:
        out.write("\x1b[0m\n\x1b[?25h")
        out.flush()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
