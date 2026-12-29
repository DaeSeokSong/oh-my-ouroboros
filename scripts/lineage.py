"""하네스 계보: 끝난 날마다 사용 기록과 git 이력을 엮어 «어느 판 · 어느 설정에서 누가 얼마나 일했고 몇 번 실패했나» 를 남긴다.

사용법
  python3 -I scripts/lineage.py build            어제까지 가운데 파일이 없는 날을 만든다(하루 한 번 harness-usage-check.sh 가 뒤에서 부른다)
  python3 -I scripts/lineage.py report --by KEY  표를 낸다(읽기만). KEY = 날짜|판|설정|서버|종류 = date|version|settings|server|type
종료 코드: 0 끝(다른 실행이 도는 중 포함) · 1 하나도 만들 수 없음(원천 기록 없음 · git 이력 없음 · 서버 이름이 안전하지 않음) · 2 인자 오류.
  한 날의 실패는 stderr 한 줄이고 종료 코드는 0 이다. 그 날 파일이 없으므로 다음 실행이 다시 만든다.
읽는 것(뿌리 = $HOME/.claude 의 실제 경로): _usage/{agent-runs,session-events,tool-use}/YYYY-MM-DD.tsv(링크가 아닌 일반 파일만) ·
  _evolve/t41-ledger.jsonl · git 이력과 그 속의 settings.json · settings.json 의 enabledPlugins · plugins/installed_plugins.json 의 판 ·
  settings.local.json(해시만) · CPU · RAM · GPU · 디스크.
쓰는 것: _audit/lineage/<서버>/YYYY-MM-DD.jsonl(한 번 만들면 다시 쓰지 않음) · 같은 폴더의 server.jsonl(덧붙임) · _usage/lineage.lock.
시험용 환경 변수: LINEAGE_OUT = _audit/lineage 대신 쓰고 읽을 폴더. 원천을 읽는 자리와 검사는 그대로다.
날짜 파일의 줄(kind)
  day      그 날 한 줄. server_hash = 만드는 때의 server.jsonl 마지막 줄의 hash · settings_local = 만드는 때의 settings.local.json 해시 ·
           mcp = 그 날 쓰인 MCP 서버 이름 · bad = 원천별 못 읽은 줄 수
  session  SessionStart 한 번에 한 줄. event = start:<source>
  agent    agent-runs 의 stop 줄마다 한 줄. nth = 그 에이전트의 몇 번째 끝남 · 토큰 넷은 앞 끝남과의 차이(원천은 누적값) · null = 모름
  fail     만든 에이전트를 그 날의 agent 줄에서 찾지 못한 실패 신호 한 건(세션 · 역할). time = 신호가 난 시각 ·
           commit · settings = 그 에이전트가 앞날에 끝났으면 마지막 끝난 시각의 것, 아니면 신호 시각의 것
  commit = 그 시각에(fail 줄은 위 규칙) `git log --before` 가 내는 커밋 앞 12자 · settings = 그 커밋의 settings.json 의 sha256 앞 12자 · fails = t41-ledger 의 id 목록
server.jsonl 의 줄: date = 읽은 날 · 켜진 플러그인의 이름과 판 · CPU · RAM · GPU · 디스크 · hash = 그 값들의 해시. 마지막 줄과 hash 가 같으면 적지 않는다.
한계: 다른 서버에서 받은 커밋은 받은 시각이 아니라 커밋 시각으로 센다. 거슬러 만든 날의 server_hash 는 그 날이 아니라 만든 날의 서버를 가리킨다.
  어느 날의 agent-runs 파일이 그때 열리지 않으면 그 날에 걸친 에이전트의 토큰이 뒤 날의 차이에 들어가고, 그 날을 뒤에 만들면 겹쳐 세어진다.
"""
import argparse
import bisect
import collections
import datetime
import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import sys

START = "2026-11-24"
DAY = re.compile(r"\d{4}-\d\d-\d\d")
HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,62}")
NAME = r"[A-Za-z0-9_.:-]"
TIME = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:?\d\d"
NUM = r"\d{1,15}|-"
STATUS = "DONE|DONE_WITH_CONCERNS|NEEDS_CONTEXT|BLOCKED|PASS|FAIL|other|none"
# REF: rules-lazy/harness-logs.md 1절의 칸
STOP = [re.compile(p) for p in (TIME, NAME + "{1,8}", NAME + "{1,8}", "stop", NAME + "{1,64}", NAME + "{1,64}", NAME + "{1,128}",
                                NAME + "{1,16}", NUM, NUM, NUM, NUM, NUM, STATUS)]
LAUNCH = [re.compile(p) for p in (TIME, NAME + "{1,8}", NAME + "{1,8}", "launch", *[NAME + "{1,64}"] * 4, "[01]")]
SESSION = [re.compile(p) for p in (TIME, NAME + "{1,8}", "(?:start|end|precompact|postcompact):" + NAME + "{1,40}", NAME + "{1,128}")]
TOOL = [re.compile(p) for p in (TIME, NAME + "{1,8}", NAME + "{1,8}", NAME + "{1,128}", "[01]", NUM)]
MCP = re.compile(r"mcp__([A-Za-z0-9_-]{1,64}?)__.*")
FAIL = {"id": re.compile("[0-9a-f]{8}"), "ts": re.compile(TIME), "session": re.compile(r"[0-9a-f-]{36}|"),
        "actor": re.compile(r"(?:agent-)?[A-Za-z0-9_-]{1,64}|"), "role": re.compile(r"[A-Za-z0-9_:-]{1,64}")}
TOKENS = ("in", "out", "cache_read", "cache_write")
BY = {"날짜": "date", "판": "version", "설정": "settings", "서버": "server", "종류": "type"}


def run(cmd, data=None):
    try:
        r = subprocess.run(cmd, input=data, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return b""
    return r.stdout if r.returncode == 0 else b""


def sha12(data):
    return hashlib.sha256(data).hexdigest()[:12]


def when(text):
    return int(datetime.datetime.strptime(text, "%Y-%m-%dT%H:%M:%S%z").timestamp())


def lines(path):
    with open(path, encoding="utf-8", errors="replace", newline="\n") as f:
        yield from (ln.rstrip("\n") for ln in f)


def fits(cols, shape):
    return len(cols) == len(shape) and all(p.fullmatch(c) for p, c in zip(shape, cols))


def source_days(root, folder):
    d = os.path.join(root, "_usage", folder)
    out = {}
    for name in sorted(os.listdir(d)) if os.path.isdir(d) else ():
        p = os.path.join(d, name)
        if DAY.fullmatch(name[:-4]) and name.endswith(".tsv") and stat.S_ISREG(os.lstat(p).st_mode):
            out[name[:-4]] = p
    return out


def read_tsv(path, *shapes):
    rows, bad = [], 0
    for ln in lines(path) if path else ():
        cols = ln.split("\t")
        hit = next((i for i, s in enumerate(shapes) if fits(cols, s)), None)
        try:
            at = when(cols[0]) if hit is not None else None
        except ValueError:
            at = None
        if at is None:
            bad += 1
        elif hit == 0:
            rows.append((at, cols))
    return rows, bad


def read_signals(root):
    by_day, bad, day = collections.defaultdict(list), collections.Counter(), START
    path = os.path.join(root, "_evolve", "t41-ledger.jsonl")
    for ln in lines(path) if os.path.isfile(path) else ():
        try:
            d = json.loads(ln)
            row = {k: p.fullmatch(d[k])[0] for k, p in FAIL.items()}
            row["at"] = when(row["ts"])
        except (ValueError, KeyError, TypeError, RecursionError):
            # WHY: 못 읽은 줄은 날짜를 모른다. 덧붙임 전용 대장(scripts/t41-ledger.sh)이라 바로 앞 줄의 날로 센다.
            bad[day] += 1
            continue
        day = row["ts"][:10]
        by_day[day].append(row)
    return by_day, bad


class History:
    def __init__(self, root):
        self.root, self.settings, steps = root, {}, []
        for ln in run(["git", "-C", root, "log", "--format=%H %ct"]).decode().splitlines():
            sha, ct = ln.split()
            # WHY: `git log --before=T -1` 은 log 순서에서 커밋 시각이 T 이하인 첫 커밋을 낸다. 그런 첫 커밋은 앞의 모든 커밋보다
            #   시각이 이르므로 최솟값이 바뀌는 자리만 남기면 같은 답이 된다(시험: scripts/tests/test_lineage.py).
            if not steps or int(ct) < steps[-1][0]:
                steps.append((int(ct), sha))
        steps.reverse()
        self.times, self.shas = [t for t, _ in steps], [s for _, s in steps]

    def at(self, t):
        i = bisect.bisect_right(self.times, t)
        return self.shas[i - 1] if i else ""

    def stamp(self, rows):
        shas = [self.at(r.pop("at")) for r in rows]
        new = sorted({s for s in shas if s} - set(self.settings))
        out = run(["git", "-C", self.root, "cat-file", "--batch"], "".join(f"{s}:settings.json\n" for s in new).encode()) if new else b""
        for s in new:
            head, _, out = out.partition(b"\n")
            size = re.fullmatch(rb"[0-9a-f]+ blob (\d+)", head)
            if not size and not head.endswith(b" missing"):
                raise ValueError("git cat-file")
            self.settings[s] = sha12(out[:int(size[1])]) if size else ""
            out = out[int(size[1]) + 1:] if size else out
        for r, s in zip(rows, shas):
            r.update(commit=s[:12], settings=self.settings.get(s, ""))


def load_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def model_name(text):
    return re.sub(r"[^A-Za-z0-9 ()@._+-]", "", str(text)).strip()[:64]


def tally(pairs, unit):
    return [{"model": m, unit: size, "n": n} for (m, size), n in sorted(collections.Counter(pairs).items())]


def server_facts(root):
    installed = load_json(os.path.join(root, "plugins", "installed_plugins.json")).get("plugins", {})
    plugins = {}
    for name, on in load_json(os.path.join(root, "settings.json")).get("enabledPlugins", {}).items():
        if on is True and re.fullmatch(r"[A-Za-z0-9_.@-]{1,100}", name):
            got = sorted(installed.get(name, []), key=lambda e: e.get("scope") != "user")
            v = str(got[0].get("version")) if got else ""
            plugins[name] = v if re.fullmatch(r"[A-Za-z0-9_.+-]{1,40}", v) else ""
    cpu, ram = "", 0
    if os.path.isfile("/proc/cpuinfo"):
        cpu = next((model_name(ln.split(":", 1)[1]) for ln in lines("/proc/cpuinfo") if ln.startswith("model name")), "")
        ram = next((round(int(ln.split()[1]) / 1048576) for ln in lines("/proc/meminfo") if ln.startswith("MemTotal:")), 0)
    smi = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]).decode("utf-8", "replace")
    gpus = re.findall(r"^(.+), (\d+)$", smi, re.MULTILINE)
    disks = re.findall(r"^disk +(\d+) *(.*)$", run(["lsblk", "-dbn", "-o", "TYPE,SIZE,MODEL"]).decode("utf-8", "replace"), re.MULTILINE)
    return {"plugins": plugins, "cpu": {"model": cpu, "threads": os.cpu_count()}, "ram_gib": ram,
            "gpu": tally([(model_name(m), int(s)) for m, s in gpus], "mib"),
            "disk": tally([(model_name(m), round(int(s) / 1e9)) for s, m in disks], "gb")}


def dump(row):
    return json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n"


def note_server(folder, host, facts):
    path, old = os.path.join(folder, "server.jsonl"), ""
    if os.path.exists(path):
        with open(path, encoding="utf-8", errors="replace") as f:
            old = f.read()
    try:
        last = json.loads(old.rstrip("\n").rpartition("\n")[2])["hash"]
    except (ValueError, KeyError, TypeError):
        last = ""
    if facts is None:
        return last
    digest = sha12(json.dumps(facts, sort_keys=True).encode())
    if last != digest:
        row = {"kind": "server", "date": str(datetime.date.today()), "server": host, "hash": digest, **facts}
        with open(path, "a", encoding="utf-8") as f:
            f.write(("\n" if old and not old.endswith("\n") else "") + dump(row))
    return digest


def agent_rows(stops, base):
    out = []
    for at, c in stops:
        nth, before = base.get(c[4], (0, [0] * 4))
        total = [int(x) for x in c[8:12]] if "-" not in c[8:12] else None
        # WHY: usage_log_agent.py 는 대화 기록을 못 찾으면 토큰을 0 으로, 200MB 를 넘으면 - 로 적는다. 앞 누적값을 그대로 두어야 다음 차이가 맞다.
        spent = [None] * 4 if total is None else [a - b for a, b in zip(total, before)] if any(total) else [0] * 4
        base[c[4]] = (nth + 1, total if total and any(total) else before)
        out.append({"kind": "agent", "time": c[0], "session": c[1], "agent": c[4], "type": c[5], "model": c[6], "effort": c[7],
                    "nth": nth + 1, **dict(zip(TOKENS, spent)), "status": c[13], "at": at})
    return out


def place_signals(signals, agents, earlier):
    left = []
    for s in signals:
        actor = s["actor"].removeprefix("agent-")
        # WHY: 스스로 낸 신호는 같은 SubagentStop 의 두 훅이 나란히 돌아 stop 줄보다 먼저 적힌다(2026-12-29 실측 75건 가운데 1건이 2초 앞섬).
        row = next((r for r in reversed(agents) if actor and r["agent"] == actor and r["at"] <= s["at"] + 5), None)
        if row:
            row.setdefault("fails", []).append(s["id"])
        else:
            left.append({"kind": "fail", "time": s["ts"], "session": s["session"][:8] or "-", "role": s["role"],
                         "agent": actor or "-", "fails": [s["id"]], "at": earlier.get(actor, s["at"])})
    return left


def build(root, out):
    host = run(["hostname", "-s"]).decode("utf-8", "replace").strip()
    if not HOST.fullmatch(host):
        print("lineage: 서버 이름이 안전한 글자가 아니라 만들지 않음", file=sys.stderr)
        return 1
    today = datetime.date.today()
    src = {f: source_days(root, f) for f in ("agent-runs", "session-events", "tool-use")}
    known = [d for days in src.values() for d in days if START <= d < str(today)]
    if not known:
        return 1
    with open(os.path.join(root, "_usage", "lineage.lock"), "a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return 0
        folder = os.path.join(out, host)
        day, missing = datetime.date.fromisoformat(min(known)), []
        while day < today:
            if not os.path.lexists(os.path.join(folder, f"{day}.jsonl")):
                missing.append(str(day))
            day += datetime.timedelta(days=1)
        if not missing:
            return 0
        history = History(root)
        if not history.shas:
            print("lineage: git 이력을 읽지 못해 만들지 않음", file=sys.stderr)
            return 1
        os.makedirs(folder, exist_ok=True)
        try:
            facts = server_facts(root)
        except (OSError, ValueError, LookupError, TypeError, AttributeError) as e:
            print(f"lineage: 서버 정보를 읽지 못함({type(e).__name__}), 서버 줄 없이 날짜 파일만 만듦", file=sys.stderr)
            facts = None
        server_hash, (signals, bad_signals) = note_server(folder, host, facts), read_signals(root)
        local = os.path.join(root, "settings.local.json")
        base, ended = {}, {}
        for d in sorted({*missing, *(x for x in src["agent-runs"] if x <= missing[-1])}):
            try:
                stops, bad_stops = read_tsv(src["agent-runs"].get(d), STOP, LAUNCH)
                agents, earlier = agent_rows(stops, base), dict(ended)
                ended.update((r["agent"], r["at"]) for r in agents)
                if d not in missing:
                    continue
                starts, bad_sessions = read_tsv(src["session-events"].get(d), SESSION)
                tools, bad_tools = read_tsv(src["tool-use"].get(d), TOOL)
                rows = [{"kind": "session", "time": c[0], "session": c[1], "event": c[2], "model": c[3], "at": at}
                        for at, c in starts if c[2].startswith("start:")]
                rows += agents + place_signals(signals.get(d, []), agents, earlier)
                history.stamp(rows)
                mcp = sorted({m[1] for _, c in tools if (m := MCP.fullmatch(c[3]))})
                local_hash = ""
                if os.path.isfile(local):
                    with open(local, "rb") as f:
                        local_hash = sha12(f.read())
                head = {"kind": "day", "date": d, "server": host, "server_hash": server_hash, "settings_local": local_hash, "mcp": mcp,
                        "bad": {"agent-runs": bad_stops, "session-events": bad_sessions, "tool-use": bad_tools, "t41-ledger": bad_signals[d]}}
                tmp = os.path.join(folder, ".build.tmp")
                with open(tmp, "w", encoding="utf-8") as f:
                    f.writelines(dump(r) for r in (head, *rows))
                os.replace(tmp, os.path.join(folder, f"{d}.jsonl"))
            except (OSError, ValueError, KeyError, TypeError) as e:
                print(f"lineage: {d} 실패({type(e).__name__}), 다음 실행이 다시 만듦", file=sys.stderr)
    return 0


def report(out, by):
    groups, bad, source_bad = {}, 0, 0
    for host in sorted(os.listdir(out)) if os.path.isdir(out) else ():
        for name in sorted(os.listdir(os.path.join(out, host))) if HOST.fullmatch(host) and os.path.isdir(os.path.join(out, host)) else ():
            if not (DAY.fullmatch(name[:-6]) and name.endswith(".jsonl")):
                continue
            for ln in lines(os.path.join(out, host, name)):
                try:
                    r = json.loads(ln)
                    kind = r["kind"]
                    if kind == "day":
                        source_bad += sum(r["bad"].values())
                        continue
                    who = {"session": "main", "agent": r.get("type"), "fail": r.get("role")}[kind]
                    key = {"date": name[:-6], "version": r["commit"], "settings": r["settings"], "server": host, "type": who}[by]
                    spent = [int(r[t] or 0) if kind == "agent" else 0 for t in TOKENS]
                    agent, blank = kind == "agent", r.get("model") == "-"
                    row = [kind == "session", agent and not blank and r["nth"] == 1, agent, agent and blank, *spent, len(r.get("fails", []))]
                except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
                    bad += 1
                    continue
                key = re.sub(r"[^A-Za-z0-9_.:-]", "", str(key))[:64] or "-"
                first, sums = groups.get(key, (name[:-6], [0] * 9))
                groups[key] = (min(first, name[:-6]), [a + b for a, b in zip(sums, row)])
    print(f"| {next(k for k, v in BY.items() if v == by)} | 첫 날 | 세션 시작 | 소집 | 끝남 | 기록 없는 끝남 | 입력 | 출력 | 캐시 읽기 | 캐시 쓰기 | 실패 신호 |")
    print("|---|---|" + "---:|" * 9)
    order = sorted(groups.items(), key=lambda g: (g[1][0], g[0]) if by in ("version", "settings") else (g[0],))
    for key, (first, sums) in order:
        print(f"| {key} | {first} | " + " | ".join(f"{n:,}" for n in sums) + " |")
    print("| 합계 | | " + " | ".join(f"{sum(s[i] for _, s in groups.values()):,}" for i in range(9)) + " |")
    print(f"\n소집 = 대화 기록이 있는 에이전트가 처음 끝난 줄. 기록 없는 끝남 = 대화 기록을 찾지 못해 모델 · 토큰을 모르는 줄(소집에서 뺌). "
          f"못 읽은 줄: 원천 {source_bad} · 계보 {bad}")
    return 0


def main():
    p = argparse.ArgumentParser(description="하네스 계보 기록과 조회 표")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("build")
    sub.add_parser("report").add_argument("--by", choices=[*BY, *BY.values()], required=True)
    a = p.parse_args()
    root = os.path.realpath(os.path.join(os.path.expanduser("~"), ".claude"))
    out = os.environ.get("LINEAGE_OUT") or os.path.join(root, "_audit", "lineage")
    return build(root, out) if a.cmd == "build" else report(out, BY.get(a.by, a.by))


if __name__ == "__main__":
    sys.exit(main())
