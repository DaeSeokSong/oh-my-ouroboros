"""PreToolUse hook: check that an Agent spawn prompt carries the five required elements (spawn prompt 5요소).

Rule source: rules-lazy/agent-routing-mcp.md § Spawn prompt 5요소 강제 (intent/2026-11-24-harness-review-six-items.md W4).
Registration (user does it): settings.json PreToolUse, matcher `Agent|Task`,
command `python3 $HOME/.claude/scripts/agent-prompt-gate.py`.

What it checks: for a subagent_type in the config `roster` (the agent table of rules/agent-routing.md), each element
of `markers` counts as present when one of its fixed strings sits in a LABEL POSITION (case-insensitive): at the start
of a line after nothing but spaces (tab, ideographic space and NBSP included), the decoration characters `# - * > [` and
backtick, and list numbers such as `1.` or `2)` followed by a space; then optionally one closing backtick, followed by the
end of the line, `:`, `)`, `]`, `**` or a space plus `(`. Fixed
strings, not regexes, so the config cannot widen the check by accident.
Types listed in `exempt_user_request` (read-only scouts) do not need the user_request element.
Types outside the roster (general-purpose, plugin types such as `codex:...`, `fork`) pass and are logged as `skip`.
The `[SKILL_DEPTH: N]` marker is logged only, never a reason to deny.
Config `type_markers` ({type: {element: [fixed strings]}}) adds per-type elements after the five, matched against the
raw subagent_type letter for letter (today `coder` -> `spec_check`, the 명세 점검 label of 소집 전 명세 점검, and `coder` ->
`basis_docs`, the 기준 문서 label, docs/superpowers/plans/2026-12-15-t41-stop-reason.md 3절 5). The hook checks the label's
presence only, never the items or paths under it. A missing or malformed `type_markers` (not an object, a
type value not an object, an element list that is not a non-empty list of non-empty strings, an element named like one
of the five base elements, or a type or element name that does not fully match `[A-Za-z][A-Za-z0-9_:.-]{0,63}` /
`[a-z][a-z0-9_]{0,31}`) is ignored as a whole and never blocks a spawn.
REF: intent/2026-12-15-spec-checklist-and-coder-checks.md (A2)

Modes (config `mode`): observe = always pass with no output (except the command-shape warning below), only a TSV row.
enforce = deny when an element is missing, the reason names the missing elements and the rule source. Switching to enforce is a user decision after the day-7
false-positive table (`--report --days 7`), never automatic (user decision R4).

Failure policy (availability first): a broken hook (config missing, broken JSON, wrong shape, any exception) passes in
BOTH modes and logs a row with verdict `error`.
REF: knowledge/harness/code-todo.md CT-001

Config fields `registered` (YYYY-MM-DD, filled by main at registration) and `report_7d_done` (bool) are bookkeeping
for the future day-7 / day-30 session-start alarm; this hook ignores them (missing or any type is fine).

Log: ~/.claude/_audit/agent-prompt-gate.tsv (HOME based so tests can redirect it; no test-only variables on purpose,
since a variable that moves the log is itself a way to hide it). Columns: time · session(8) · type · mode · missing
elements (comma list or -) · SKILL_DEPTH (yes|no) · verdict (ok|miss|deny|skip|error). The prompt body is never written
here (prompt bodies go to _audit/agent-prompts/ through agent-spawn-log.sh, masked). When the file exceeds 2 MB the
older half is dropped under an exclusive lock. Config is read next to this script (../config/agent-prompt-gate.json).

Command-shape warning (config `command_warn` must be exactly true): for a roster type, command_categories() looks for
commands a subagent cannot run (CMD_RX: pipe_exec · push_pull · rm · mv · cp · sed_inplace · redirect, plus GT_RX for
`>`; a code span holding only the name rm, mv, cp or tee is a mention and is not caught, 2026-12-15 user decision, intent
개정 5, while `sed -i`, `git push` and `git pull` match CMD_RX by themselves) in three command places: inside single-backtick code, inside closed ```
fences (a marker line has no backtick after its first three), and on a line whose head (only spaces, `-` `*` `+`, `[ ]`
`[x]`, list numbers, `$`) starts with rm, mv, cp, sed, tee or git. On such a line only command-segment heads are looked at:
the line head and the spot right after `;` `&&` `||` `|`. `>` redirects and pipe_exec count only inside code. A command word
counts only after the start, a space, `; & | (`, a quote, a backtick or `/` (the boundary of scripts/bash-write-check.sh).
A `>` counts only after a space, a digit or `&` and when it is not the first non-space character of its code text.
Prohibitions are not told apart. A hit never blocks: a passing spawn gets one
additionalContext JSON naming the categories, an enforce deny gets one sentence appended to its reason (stdout stays one
JSON object, which scripts/hook-deny-wrap.sh needs to see a deny). Only category names reach the output (CMD_NAMES labels)
and the log ~/.claude/_usage/agent-spawn-warn.tsv (CMD_NAMES keys; time · session(8) · type · categories · tool name, no
rotation), never prompt text. A detector exception or a missing or non-true `command_warn` leaves the output as it was
before; a log failure drops only the row, the warning is still printed.
REF: intent/2026-12-15-spec-checklist-and-coder-checks.md 개정 3 · docs/superpowers/plans/2026-12-15-spawn-unrunnable-command-warning.md C1

Report: `python3 agent-prompt-gate.py --report [--days 7]` prints a GFM table of calls and missing counts per type
(one `<element> 누락` column per `type_markers` element, today `spec_check 누락` and `basis_docs 누락`; it counts rows of the types that have the
element and shows `-` for every other type; a config that fails to load gives no such column).

Grok 세션(intent/2026-12-06-grok-session-gate-compat.md): 도구 이름을 grok_compat.claude_name()(같은 폴더 grok_compat.py,
이름 표는 그 파일에만 있다)으로 바꿔 본다. 그래서 Grok 의 spawn_subagent 도 Agent 와 같이 검사 · 기록된다. 모드와 기록 형식은 그대로다.
grok_compat.py 를 못 불러오면 Claude 이름은 종전과 같고 표에 기대는 Grok 이름은 종전처럼 건너뛴다(위 실패 방침과 같다).
REF: knowledge/harness/code-history/scripts__agent-prompt-gate.py.md
"""
import fcntl
import importlib.util
import json
import os
import re
import stat
import sys
from datetime import datetime, timedelta, timezone

# WHY: hooks run system python3 3.10 (datetime.UTC is 3.11+)
UTC = timezone.utc  # noqa: UP017
HARNESS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(HARNESS, "config", "agent-prompt-gate.json")
TSV_REL = ".claude/_audit/agent-prompt-gate.tsv"
TSV_MAX = 2 * 1024 * 1024
CANON = "rules-lazy/agent-routing-mcp.md § Spawn prompt 5요소 강제"
ELEMENTS = ("objective", "user_request", "tools_sources", "output_format", "task_boundary")
LABELS = {"spec_check": "명세 점검(spec_check)", "basis_docs": "기준 문서(basis_docs)", "objective": "목표(objective)", "user_request": "사용자 지시 원문", "tools_sources": "도구 · 자료(tools/sources)",
          "output_format": "출력 형식(output_format)", "task_boundary": "경계(task_boundary)"}
DEPTH_RX = re.compile(r"\[SKILL_DEPTH:\s*\d+\]")
ELEMENT_RX = re.compile(r"[a-z][a-z0-9_]{0,31}")
TYPE_RX = re.compile(r"[A-Za-z][A-Za-z0-9_:.-]{0,63}")
SAFE_RX = re.compile(r"[^A-Za-z0-9_.:-]")
MAX_DAYS = 3650
COUNTS = ("calls", "checked", "missed", *ELEMENTS, "nodepth", "skip", "error")
WARN_REL = ".claude/_usage/agent-spawn-warn.tsv"
# WHY: category names, shapes and order are the table of plan docs/superpowers/plans/2026-12-15-spawn-unrunnable-command-warning.md
# C1-3 and stay in code, not config (plan 8: a malformed pattern config would need its own failure handling).
CMD_NAMES = {"pipe_exec": "출력을 셸 · 인터프리터로 넘겨 실행", "push_pull": "push · pull", "rm": "파일 지우기", "mv": "파일 옮기기",
             "cp": "파일 복사", "sed_inplace": "제자리 치환", "redirect": "출력을 파일로 보내기"}
# WHY: 2026-12-15 qa FAIL (cause=spec-gap): the round-1 boundary «not A-Za-z0-9_» warned on 31.5% of 1,339 past prompts
# (`--rm`, `-cp`, `<파일 이름>.md`). NB is now the command boundary of scripts/bash-write-check.sh:756,766 ($B plus ^ and /).
NB, NE = r"(?<![^\s;&|(\"'`/])", r"(?![A-Za-z0-9_])"
# WHY: pipe rules follow scripts/bash-write-check.sh:346-384 as far as one regex can: a shell after a pipe always counts, an
# interpreter only without a file or module operand (a later word holding . or /, or -m <module>); `||` is not a pipe.
PIPE = r"(?<!\|)\|(?!\|)&?[ \t]*(?:sudo[ \t]+)?(?:[^\s|]*/)?"
# NEVER: no overlapping quantifiers here; prompts can be 200k characters. The sed token cap {0,8} is an arbitrary bound that
# keeps that scan linear (a longer option run before -i is simply not caught).
CMD_RX = (  # WHY: third field = counts only inside code (plan C1-4; a line-head `>` is a markdown quote)
    ("pipe_exec", re.compile(PIPE + r"(?:bash|sh|zsh|dash)" + NE + "|" + PIPE + r"(?:python3?|node|perl|ruby)" + NE
                             + r"(?![^;&|\n]*?[ \t](?:-m[ \t]+\S|[^\s;&|]*[./]))|" + NB + r"(?:bash|sh|python3?)[ \t]*(?:<[ \t]*)?<\("), True),
    ("push_pull", re.compile(NB + r"git(?:[ \t]+-C[ \t]+[^ \t]+)?[ \t]+(?:push|pull)" + NE), False),
    ("rm", re.compile(NB + r"rm[ \t]+\S"), False),
    ("mv", re.compile(NB + r"mv[ \t]+\S"), False),
    ("cp", re.compile(NB + r"cp[ \t]+\S"), False),
    ("sed_inplace", re.compile(NB + r"sed(?:[ \t]+[^ \t|;&]+){0,8}?[ \t]+(?:-[A-Za-z]*i|--in-place)"), False),
    ("redirect", re.compile(NB + r"tee[ \t]+\S"), False),
)
# WHY: `>` only after a space, a digit or & (so <id>.json and x>out are not caught), never as the first non-space character of
# its code text (a `> 글.` quote or a `>>> x.y()` prompt, checked in command_categories), and not to -> => >= 2>&1 >&2 or
# /dev/null /dev/stdout /dev/stderr /dev/tty (2026-12-15 second round of the plan C1-3 and C1-6)
GT_RX = re.compile(r"(?<![^\s0-9&])>>?(?!=)[ \t]*(?!/dev/(?:null|stdout|stderr|tty))(?:[~$\"'/]|[^\s<>|;&()]*[./])")
INLINE_RX = re.compile(r"`([^`]+)`")
# WHY: the line-head words are the command words of the CMD_RX word categories (rm mv cp sed tee git, plan C1-3); list markers
# are - * + $, numbers and the [ ] [x] checkboxes. Only segment heads count: the line head and right after ; && || | (SEG_RX),
# so `- git status 뒤 cp 로` is not caught (2026-12-15 qa FAIL, second round).
HEAD_RX = re.compile(r"[ \t]*(?:(?:[-*+$]|[0-9]+[.)]|\[[ xX]\])[ \t]+)*(?=(?:rm|mv|cp|sed|tee|git)" + NE + ")")
SEG_RX = re.compile(r"(?:;|&&|\|\|?)[ \t]*")


def tsv_path() -> str:
    return os.path.join(os.path.expanduser("~"), TSV_REL)


def load_config() -> dict:
    with open(CONFIG, encoding="utf-8") as f:
        cfg = json.load(f)

    def strs(v):
        return isinstance(v, list) and all(isinstance(x, str) and x for x in v)

    if not isinstance(cfg, dict) or cfg.get("mode") not in ("observe", "enforce"):
        raise ValueError("mode must be observe or enforce")
    markers = cfg.get("markers")
    if not isinstance(markers, dict) or any(not strs(markers.get(e)) or not markers[e] for e in ELEMENTS):
        raise ValueError("markers must list fixed strings for every element")
    if not strs(cfg.get("roster")) or not cfg["roster"] or not strs(cfg.get("exempt_user_request")):
        raise ValueError("roster and exempt_user_request must be string lists")
    tm = cfg.get("type_markers")
    # WHY: a malformed type_markers drops the whole key instead of raising, so a config slip never blocks spawns
    # (intent/2026-12-15-spec-checklist-and-coder-checks.md A2: object of objects of non-empty string lists, no base element
    # names, type and element names fully matching TYPE_RX / ELEMENT_RX since an element name goes into a TSV column unescaped).
    ok = isinstance(tm, dict) and all(
        TYPE_RX.fullmatch(t) and isinstance(v, dict)
        and all(k not in ELEMENTS and ELEMENT_RX.fullmatch(k) and strs(m) and m for k, m in v.items())
        for t, v in tm.items())
    cfg["type_markers"] = tm if ok else {}
    return cfg


def has_marker(prompt: str, marker: str) -> bool:
    sp = "[ \t　 ]"
    rx = (r"^(?:[ \t　 #*>\[`-]|\d+[.)]" + sp + ")*" + re.escape(marker)
          + r"`?(?=\r?$|[:)\]]|\*\*|" + sp + r"\()")
    return re.search(rx, prompt, re.IGNORECASE | re.MULTILINE) is not None


def missing_elements(prompt: str, sub: str, cfg: dict) -> list:
    need = [e for e in ELEMENTS if not (e == "user_request" and sub in cfg["exempt_user_request"])]
    miss = [e for e in need if not any(has_marker(prompt, m) for m in cfg["markers"][e])]
    extra = cfg["type_markers"].get(sub, {})
    return miss + [e for e, ms in extra.items() if not any(has_marker(prompt, m) for m in ms)]


def log_row(sid: str, sub: str, mode: str, missing: str, depth: str, verdict: str) -> None:
    row = "\t".join((datetime.now(UTC).astimezone().isoformat(timespec="seconds"),
                     sid, sub, mode, missing, depth, verdict)) + "\n"
    try:
        path = tsv_path()
        os.makedirs(os.path.dirname(path), exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "r+b") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            if os.fstat(f.fileno()).st_size > TSV_MAX:
                f.seek(0)
                data = f.read()
                tail = data[len(data) // 2:]
                tail = tail[tail.find(b"\n") + 1:] if b"\n" in tail else b""
                f.truncate(0)
                f.write(tail)
            f.write(row.encode("utf-8"))
    except Exception:  # noqa: BLE001, S110
        pass


def command_categories(prompt: str) -> list:
    lines = prompt.split("\n")
    # WHY: a marker line has no backtick after its first three, so an inline ```x``` line does not shift the fence pairs
    # (2026-12-15 qa FAIL, second round, test_round2_inline_triple_backticks_do_not_shift_fences)
    marks = [i for i, ln in enumerate(lines) if ln.lstrip(" \t").startswith("```") and "`" not in ln.lstrip(" \t")[3:]]
    # WHY: an unclosed fence (odd last mark) is body, not code to the end (plan 4절 명세 점검 3, the side that catches less)
    fences = set(marks[: len(marks) // 2 * 2])
    code = {j for a, b in zip(marks[0::2], marks[1::2]) for j in range(a + 1, b)}
    found = set()
    for i, ln in enumerate(lines):
        if i in fences:
            continue
        texts = [ln] if i in code else [m.group(1) for m in INLINE_RX.finditer(ln)]
        found.update(c for c, rx, _ in CMD_RX for t in texts if rx.search(t))
        for t in texts:
            lead = len(t) - len(t.lstrip())
            if any(m.start() > lead for m in GT_RX.finditer(t)):
                found.add("redirect")
        head = None if i in code else HEAD_RX.match(ln)
        if head:
            for p in [head.end(), *(m.end() for m in SEG_RX.finditer(ln, head.end()))]:
                found.update(c for c, rx, code_only in CMD_RX if not code_only and rx.match(ln, p))
    return [c for c in CMD_NAMES if c in found]


def warn_row(sid: str, sub: str, cats: list, tool: str) -> None:
    try:
        row = "\t".join((datetime.now(UTC).astimezone().isoformat(timespec="seconds"), sid, sub, ",".join(cats),
                         SAFE_RX.sub("", tool)[:64] or "-")) + "\n"
        path = os.path.join(os.path.expanduser("~"), WARN_REL)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        # NEVER: follow a linked folder or file or wait on a FIFO (same refusal as scripts/coder-table-notice.sh)
        if os.path.islink(os.path.dirname(path)):
            return
        fd = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
        try:
            if stat.S_ISREG(os.fstat(fd).st_mode):
                os.write(fd, row.encode("utf-8"))
        finally:
            os.close(fd)
    except Exception:  # noqa: BLE001, S110
        pass


def deny(reason: str) -> None:
    out = {"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                  "permissionDecisionReason": reason}}
    print(json.dumps(out, ensure_ascii=False))


def load_grok_compat():
    sys.dont_write_bytecode = True  # WHY: 하네스 scripts/ 에 __pycache__ 를 남기지 않는다(plan-confirm-gate.py 와 같은 까닭)
    try:
        spec = importlib.util.spec_from_file_location("grok_compat", os.path.join(os.path.dirname(os.path.abspath(__file__)), "grok_compat.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001
        return None


def gate() -> int:
    sid, sub, mode = "-", "-", "-"
    try:
        data = json.load(sys.stdin)
        compat = load_grok_compat()
        tool = data.get("tool_name") if isinstance(data, dict) else None
        if not isinstance(data, dict) or (compat.claude_name(tool) if compat else tool) not in ("Agent", "Task"):
            return 0
        sid = SAFE_RX.sub("", str(data.get("session_id") or ""))[:8] or "-"
        ti = data.get("tool_input") or {}
        raw_sub = ti.get("subagent_type") or "general-purpose"
        prompt = ti.get("prompt") or ""
        if not isinstance(raw_sub, str) or not isinstance(prompt, str):
            raise TypeError("unexpected field type")
        sub = SAFE_RX.sub("", raw_sub)[:64] or "-"
        cfg = load_config()
        mode = cfg["mode"]
        depth = "yes" if DEPTH_RX.search(prompt) else "no"
        if raw_sub not in cfg["roster"]:
            log_row(sid, sub, mode, "-", depth, "skip")
            return 0
        miss = missing_elements(prompt, raw_sub, cfg)
        verdict = "ok" if not miss else ("deny" if mode == "enforce" else "miss")
        log_row(sid, sub, mode, ",".join(miss) or "-", depth, verdict)
    except Exception as exc:  # noqa: BLE001
        log_row(sid, sub, mode, type(exc).__name__, "-", "error")
        return 0
    cats = []
    # WHY: its own try so a detector fault leaves the verdict, the 7-column row and the output as before (plan 4절 명세 점검 2)
    try:
        cats = command_categories(prompt) if cfg.get("command_warn") is True else []
    except Exception:  # noqa: BLE001
        cats = []
    if cats:
        warn_row(sid, sub, cats, tool)
    found = ", ".join(CMD_NAMES[c] for c in cats)
    if verdict == "deny":
        names = ", ".join(LABELS.get(e, e) for e in miss)
        extra = f" 맡기는 글에 서브에이전트가 실행할 수 없는 명령 꼴도 있습니다: {found}." if cats else ""
        deny(f"spawn prompt 필수 요소가 빠졌습니다: {names}. 표지 문자열과 면제 규칙은 정본 {CANON} 을 보십시오.{extra}")
    elif cats:
        msg = (f"[소집 지시문 명령 꼴 경고, 막지 않음] 맡기는 글의 명령 자리에 서브에이전트가 실행할 수 없는 명령 꼴이 있습니다: {found}. "
               "서브에이전트는 이 명령을 실행할 수 없습니다. 지시를 고치거나 필요한 틀을 먼저 만들어 주십시오.")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": msg}}, ensure_ascii=False))
    return 0


def report(days: int) -> int:
    since = datetime.now(UTC) - timedelta(days=days)
    stats = {}
    try:
        with open(tsv_path(), encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        lines = []
    # WHY: one «<element> 누락» column per type_markers element, counted only on rows of a type that has it (other rows show -);
    # a broken config gives no extra columns (plan docs/superpowers/plans/2026-12-15-t41-stop-reason.md 3절 5)
    try:
        tm = load_config()["type_markers"]
    except Exception:  # noqa: BLE001
        tm = {}
    owners = {}
    for t, v in tm.items():
        for e in v:
            owners.setdefault(e, set()).add(t)
    xkeys = [f"x:{e}" for e in owners]
    for ln in lines:
        c = ln.split("\t")
        if len(c) != 7:
            continue
        try:
            ts = datetime.fromisoformat(c[0])
        except ValueError:
            continue
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=UTC)
        if ts < since:
            continue
        # NEVER: drop this re-filter; the TSV is outside the trust boundary (forged or control text).
        typ = SAFE_RX.sub("", c[2])[:64] or "-"
        s = stats.setdefault(typ, {k: 0 for k in (*COUNTS, *xkeys)})
        s["calls"] += 1
        if c[6] in ("error", "skip"):
            s[c[6]] += 1
            continue
        s["checked"] += 1
        s["missed"] += c[4] != "-"
        s["nodepth"] += c[5] == "no"
        for e in c[4].split(","):
            if e in ELEMENTS:
                s[e] += 1
            elif typ in owners.get(e, ()):
                s[f"x:{e}"] += 1
    print(f"최근 {days}일 agent-prompt-gate 기록 ({tsv_path()})")
    print()
    print("| 타입 | 호출 수 | 검사 대상(skip · error 제외) | 누락 호출(enforce 였다면 거부) | "
          + " | ".join(f"{e} 누락" for e in (*ELEMENTS, *owners)) + " | SKILL_DEPTH 없음 | 표 밖(skip) | 훅 오류 |")
    print("|" + "---|" * (len(ELEMENTS) + len(owners) + 7))
    total = {k: 0 for k in (*COUNTS, *xkeys)}
    for t in sorted(stats):
        s = stats[t]
        for k in total:
            total[k] += s[k]
    for name, s in [*((t, stats[t]) for t in sorted(stats)), ("합계", total)]:
        extra = "".join(f" | {s['x:' + e] if name == '합계' or name in ts else '-'}" for e, ts in owners.items())
        print(f"| {name} | {s['calls']} | {s['checked']} | {s['missed']} | " + " | ".join(str(s[e]) for e in ELEMENTS)
              + f"{extra} | {s['nodepth']} | {s['skip']} | {s['error']} |")
    print()
    print("miss 는 표지 기준이라 실제 누락의 하한이다. 지시문 본문은 `_audit/agent-prompts/<날짜>/<시각>-<세션 8자>-<타입>` 에서"
          " 시각 · 세션 · 타입으로 찾는다.")
    return 0


def main() -> int:
    args = sys.argv[1:]
    if args and args[0] == "--report":
        days = 7
        if len(args) == 3 and args[1] == "--days" and args[2].isascii() and args[2].isdigit() and 1 <= int(args[2]) <= MAX_DAYS:
            days = int(args[2])
        elif len(args) != 1:
            print(f"사용법: agent-prompt-gate.py --report [--days N]  (N 은 1 ~ {MAX_DAYS})", file=sys.stderr)
            return 2
        return report(days)
    return gate()


if __name__ == "__main__":
    sys.exit(main())
