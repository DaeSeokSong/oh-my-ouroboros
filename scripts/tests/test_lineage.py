"""Tests for lineage.py and the daily background launch in harness-usage-check.sh.

intent/2026-10-19-subagent-contribution-lineage.md 개정 1. Isolation: temp HOME · temp git repository under pytest tmp_path only.
The row shapes below are copied from _usage/{agent-runs,session-events,tool-use}/2026-12-28.tsv and _evolve/t41-ledger.jsonl.
Run: uv run -q --offline --no-project --with pytest python -m pytest scripts/tests/test_lineage.py -q -p no:cacheprovider
"""
import datetime
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
SCRIPT = SCRIPTS / "lineage.py"
TODAY = datetime.date.today()
D1, D2, D3 = (str(TODAY - datetime.timedelta(days=n)) for n in (3, 2, 1))
A, B = "a087ed0151e0ce0a6", "a6509989636eb7d00"
SECRET = "sk-ant-FAKE/https://evil.example/home/user"


def git(repo, *args, when=None):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
               GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")
    if when:
        env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env, check=True).stdout


def ts(day, clock):
    return f"{day}T{clock}+0900"


def stop(day, clock, agent, *tokens, kind="gitops", model="claude-sonnet-5-6", status="DONE"):
    return [ts(day, clock), "95fa5281", agent[:8], "stop", agent, kind, model, "medium", *map(str, tokens), "382103301", status]


def signal(day, clock, ident, actor="", role="coder", **extra):
    return {"id": ident, "ts": f"{day}T{clock}+09:00", "session": "95fa5281-a900-4766-8e12-2af3dc61b52d", "reporter": f"agent-{B}",
            "actor": actor, "actor_tp": f"/home/user/{SECRET}", "role": role, "dim": "구현 정확성", "path": "auto", "gap_s": "3",
            "n_cand": "1", **extra}


def put(claude, folder, name, rows):
    d = claude / "_usage" / folder
    d.mkdir(parents=True, exist_ok=True)
    (d / name).write_text("".join("\t".join(r) + "\n" for r in rows))


def ledger(claude, rows):
    (claude / "_evolve").mkdir(exist_ok=True)
    (claude / "_evolve/t41-ledger.jsonl").write_text("".join((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n" for r in rows))


@pytest.fixture
def claude(tmp_path):
    c = tmp_path / "home/.claude"
    c.mkdir(parents=True)
    git(c, "init", "-q")
    for clock, body in (("09:00:00", {"env": {"K": SECRET}}), ("12:00:00", {"env": {"K": SECRET}, "enabledPlugins": {"p@m": True, "off@m": False}})):
        (c / "settings.json").write_text(json.dumps(body))
        git(c, "add", "settings.json")
        git(c, "commit", "-q", "-m", clock, when=ts(D1, clock))
    git(c, "commit", "-q", "--allow-empty", "-m", "c3", when=ts(D2, "12:00:00"))
    (c / "plugins").mkdir()
    (c / "plugins/installed_plugins.json").write_text(json.dumps({"version": 2, "plugins": {"p@m": [
        {"scope": "project", "version": "0.9", "projectPath": SECRET}, {"scope": "user", "version": "1.0.1", "installPath": SECRET}]}}))
    put(c, "agent-runs", f"{D1}.tsv", [
        [ts(D1, "10:00:00"), "95fa5281", "main", "launch", A, "gitops", "-", "-", "0"],
        stop(D1, "10:00:01", A, 100, 10, 1000, 5), stop(D1, "13:00:00", A, 150, 30, 1500, 5), stop(D1, "13:00:00", B, 7, 7, 7, 7, kind="qa", status="FAIL")])
    put(c, "agent-runs", f"{D2}.tsv", [stop(D2, "13:00:00", A, 0, 0, 0, 0, model="-", status="none"), stop(D2, "14:00:00", A, 160, 31, 1600, 9)])
    put(c, "session-events", f"{D1}.tsv", [
        [ts(D1, "08:00:00"), "95fa5281", "start:startup", "claude-opus-5-6"], [ts(D1, "09:30:00"), "95fa5281", "precompact:auto", "-"],
        [ts(D1, "09:31:00"), "95fa5281", "start:compact", "claude-opus-5-6"]])
    put(c, "tool-use", f"{D1}.tsv", [
        [ts(D1, "10:00:00"), "95fa5281", "main", t, "1", "170363"] for t in ("Bash", "mcp__mem0__add_memory", "mcp__claude_ai_Atlassian__discover")])
    return c


def lineage(claude, *args, host="srv1", **env):
    fake = claude.parent / "bin"
    fake.mkdir(exist_ok=True)
    for name, body in (("hostname", f"echo '{host}'"), ("nvidia-smi", "printf 'NVIDIA L40S, 46068\\nNVIDIA L40S, 46068\\n'"),
                       ("lsblk", "printf 'loop 4096\\ndisk 960163569664 ACME/dev/sda SSD\\n'")):
        if not (fake / name).exists() or name == "hostname":
            (fake / name).write_text(f"#!/bin/sh\n{body}\n")
            (fake / name).chmod(0o755)
    return subprocess.run(["python3", "-I", str(SCRIPT), *args], capture_output=True, text=True, check=False,
                          env={**os.environ, "HOME": str(claude.parent), "PATH": f"{fake}:{os.environ['PATH']}", **env})


def build(claude, **kw):
    r = lineage(claude, "build", **kw)
    assert (r.returncode, r.stdout, r.stderr) == (0, "", "")
    return claude / "_audit/lineage/srv1"


def rows(path, kind=None):
    return [r for r in map(json.loads, path.read_text().splitlines()) if kind in (None, r["kind"])]


def spent(rs):
    return [[r["in"], r["out"], r["cache_read"], r["cache_write"]] for r in rs]


def test_real_shaped_day_is_read_whole(claude):
    ledger(claude, [signal(D1, "13:30:00", "0000000a", f"agent-{A}", cause="skip"), signal(D1, "13:31:00", "0000000b", role="main", stop="hook-blocked")])
    out = build(claude)
    assert sorted(p.name for p in out.iterdir()) == [f"{D1}.jsonl", f"{D2}.jsonl", f"{D3}.jsonl", "server.jsonl"]
    head = rows(out / f"{D1}.jsonl")[0]
    assert head["kind"] == "day" and set(head["bad"].values()) == {0}
    assert [r["event"] for r in rows(out / f"{D1}.jsonl", "session")] == ["start:startup", "start:compact"]
    assert [(r["agent"], r["nth"], r["status"]) for r in rows(out / f"{D1}.jsonl", "agent")] == [(A, 1, "DONE"), (A, 2, "DONE"), (B, 1, "FAIL")]


def test_tokens_are_differences_across_days_and_sum_to_the_last_total(claude):
    out = build(claude)
    mine = [r for d in (D1, D2) for r in rows(out / f"{d}.jsonl", "agent") if r["agent"] == A]
    assert spent(mine) == [[100, 10, 1000, 5], [50, 20, 500, 0], [0, 0, 0, 0], [10, 1, 100, 4]] and [r["nth"] for r in mine] == [1, 2, 3, 4]
    assert [sum(c) for c in zip(*spent(mine))] == [160, 31, 1600, 9]


def test_unknown_tokens_are_null_and_do_not_move_the_base(claude):
    put(claude, "agent-runs", f"{D2}.tsv", [stop(D2, "13:00:00", A, "-", "-", "-", "-"), stop(D2, "14:00:00", A, 160, 31, 1600, 9)])
    assert spent(rows(build(claude) / f"{D2}.jsonl", "agent")) == [[None] * 4, [10, 1, 100, 4]]


def test_commit_and_settings_are_the_ones_git_log_before_gives(claude):
    out = build(claude)
    seen = set()
    for d in (D1, D2):
        for r in rows(out / f"{d}.jsonl")[1:]:
            want = git(claude, "log", "-1", f"--before={r['time']}", "--format=%H").strip()
            body = git(claude, "show", f"{want}:settings.json").encode() if want else b""
            assert r["commit"] == want[:12] and r["settings"] == (hashlib.sha256(body).hexdigest()[:12] if want else "")
            seen.add(r["commit"])
    assert len(seen) == 4 and "" in seen


@pytest.mark.parametrize("dates", [("10", "14", "12", "16"), ("16", "10", "14", "10"), ("12", "12", "12", "12")])
def test_commit_lookup_matches_git_when_commit_dates_go_backwards(claude, dates):
    for n, hour in enumerate(dates):
        git(claude, "commit", "-q", "--allow-empty", "-m", f"x{n}", when=ts(D2, f"{hour}:00:00"))
    put(claude, "session-events", f"{D2}.tsv", [[ts(D2, f"{h}:{m}:00"), "95fa5281", "start:startup", "-"] for h in range(10, 18) for m in ("00", "30")])
    got = rows(build(claude) / f"{D2}.jsonl", "session")
    assert len(got) == 16
    for r in got:
        assert r["commit"] == git(claude, "log", "-1", f"--before={r['time']}", "--format=%H")[:12]


def test_a_commit_at_the_same_second_counts(claude):
    put(claude, "session-events", f"{D1}.tsv", [[ts(D1, c), "95fa5281", "start:startup", "-"] for c in ("08:59:59", "09:00:00")])
    assert [bool(r["commit"]) for r in rows(build(claude) / f"{D1}.jsonl", "session")] == [False, True]


def test_signals_go_to_the_makers_last_row_and_the_rest_to_session_role_rows(claude):
    ledger(claude, [
        signal(D1, "12:00:00", "00000001", f"agent-{A}"), signal(D1, "14:00:00", "00000002", f"agent-{A}"), signal(D1, "14:00:01", "00000003", f"agent-{A}"),
        signal(D1, "12:59:58", "00000004", f"agent-{B}", role="qa"), signal(D1, "09:00:00", "00000005", f"agent-{A}"),
        signal(D1, "14:00:00", "00000006", role="main"), signal(D1, "14:00:00", "00000007", role="main", session=""), signal(D3, "14:00:00", "00000008", f"agent-{A}")])
    out = build(claude)
    assert [r.get("fails") for r in rows(out / f"{D1}.jsonl", "agent")] == [["00000001"], ["00000002", "00000003"], ["00000004"]]
    assert [(r["fails"], r["session"], r["role"], r["agent"]) for r in rows(out / f"{D1}.jsonl", "fail")] == [
        (["00000005"], "95fa5281", "coder", A), (["00000006"], "95fa5281", "main", "-"), (["00000007"], "-", "main", "-")]
    assert [r["fails"] for r in rows(out / f"{D3}.jsonl", "fail")] == [["00000008"]]


def late_fail(claude, *stops, clock="14:00:00", again=False):
    for clock_, body in (("09:00:00", "{}"), ("13:30:00", '{"x":1}')):
        (claude / "settings.json").write_text(body)
        git(claude, "commit", "-q", "-m", f"late {clock_}", "settings.json", when=ts(D3, clock_))
    put(claude, "agent-runs", f"{D3}.tsv", stops)
    if again:
        out = build(claude)
        (out / f"{D3}.jsonl").unlink()
        shots = {p: p.read_bytes() for p in out.glob("2*")}
    ledger(claude, [signal(D3, clock, "00000001", f"agent-{A}")])
    out = build(claude)
    assert not again or shots == {p: p.read_bytes() for p in shots}
    (row,) = rows(out / f"{D3}.jsonl", "fail")
    assert (row["time"], row["agent"], row["fails"]) == (f"{D3}T{clock}+09:00", A, ["00000001"])
    return row["commit"], row["settings"]


def version(claude, at):
    want = git(claude, "log", "-1", f"--before={at}", "--format=%H").strip()
    return want[:12], hashlib.sha256(git(claude, "show", f"{want}:settings.json").encode()).hexdigest()[:12]


@pytest.mark.parametrize("again", [False, True])
def test_signal_for_an_earlier_day_carries_the_version_of_the_makers_last_stop(claude, again):
    got = late_fail(claude, again=again)
    assert got == version(claude, ts(D2, "14:00:00")) and got[0] != version(claude, ts(D3, "14:00:00"))[0]


def test_signal_before_the_makers_next_stop_that_day_carries_the_earlier_day(claude):
    got = late_fail(claude, stop(D3, "14:00:06", A, 170, 32, 1700, 9))
    assert got == version(claude, ts(D2, "14:00:00")) and got[0] != version(claude, ts(D3, "14:00:06"))[0]


def test_signal_skips_over_a_day_without_agent_runs(claude):
    (claude / f"_usage/agent-runs/{D2}.tsv").unlink()
    got = late_fail(claude)
    assert got == version(claude, ts(D1, "13:00:00")) and got[0] != version(claude, ts(D2, "14:00:00"))[0]


def test_signal_of_a_maker_that_never_ended_before_carries_its_own_time(claude):
    for d in (D1, D2):
        (claude / f"_usage/agent-runs/{d}.tsv").unlink()
    assert late_fail(claude, stop(D3, "15:00:00", A, 1, 1, 1, 1)) == version(claude, ts(D3, "14:00:00"))


@pytest.mark.parametrize("name,body", [("plugins/installed_plugins.json", {"plugins": ["x"]}), ("plugins/installed_plugins.json", {"plugins": {"p@m": {"a": 1}}}),
                                       ("settings.json", {"enabledPlugins": ["p@m"]})])
def test_unexpected_server_facts_lose_only_the_server_line(claude, name, body):
    good = (claude / name).read_text()
    (claude / name).write_text(json.dumps(body))
    r = lineage(claude, "build")
    out = claude / "_audit/lineage/srv1"
    assert r.returncode == 0 and r.stderr == "lineage: 서버 정보를 읽지 못함(AttributeError), 서버 줄 없이 날짜 파일만 만듦\n"
    assert sorted(p.name for p in out.iterdir()) == [f"{d}.jsonl" for d in (D1, D2, D3)] and rows(out / f"{D1}.jsonl")[0]["server_hash"] == ""
    (claude / name).write_text(good)
    (out / f"{D3}.jsonl").unlink()
    build(claude)
    server = (out / "server.jsonl").read_text()
    (claude / name).write_text(json.dumps(body))
    (out / f"{D3}.jsonl").unlink()
    assert lineage(claude, "build").returncode == 0
    assert (out / "server.jsonl").read_text() == server and rows(out / f"{D3}.jsonl")[0]["server_hash"] == json.loads(server)["hash"]


BAD_LINES = {
    "agent-runs": [["x"], [""], stop(D3, "10:00:00", A, 1, 1, 1, 1)[:-1], [*stop(D3, "10:00:00", A, 1, 1, 1, 1), "x"], stop(D3, "10:00:00", A, 1, 1, 1, "x"),
                   ["yesterday", *stop(D3, "10:00:00", A, 1, 1, 1, 1)[1:]], stop(D3, "25:00:00", A, 1, 1, 1, 1), stop(D3, "10:00:00", A, 1, 1, 1, 1, kind=SECRET),
                   stop(D3, "10:00:00", A, 1, 1, 1, 1, status=SECRET), stop(D3, "10:00:00", A, 1, 1, 1, 1, model=SECRET), [ts(D3, "10:00:00"), "s", "main", "other", A]],
    "session-events": [["x"], [ts(D3, "10:00:00"), "95fa5281", "start:" + SECRET, "-"], [ts(D3, "10:00:00"), "95fa5281", "boot:x", "-"]],
    "tool-use": [["x"], [ts(D3, "10:00:00"), "95fa5281", "main", "mcp__" + SECRET + "__x", "1", "1"]],
}


def test_bad_lines_are_counted_and_never_copied(claude):
    for folder, bad in BAD_LINES.items():
        put(claude, folder, f"{D3}.tsv", bad)
    ledger(claude, [signal(D3, "10:00:00", "0000000a"), "{broken", "[]", "null", {**signal(D3, "10:00:00", "0000000b"), "role": SECRET},
                    {**signal(D3, "10:00:00", "0000000c"), "actor": SECRET}, {**signal(D3, "10:00:00", SECRET)}, {"id": "0000000d"}])
    out = build(claude)
    head, *rest = rows(out / f"{D3}.jsonl")
    assert head["bad"] == {"agent-runs": 11, "session-events": 3, "tool-use": 2, "t41-ledger": 7}
    assert [r["kind"] for r in rest] == ["fail"]
    assert rows(out / f"{D1}.jsonl")[0]["bad"]["t41-ledger"] == 0


N = r"[A-Za-z0-9_.:-]"
SHAPES = {
    "kind": "day|session|agent|fail|server", "time": r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\+09:?00", "session": N + "{1,8}", "agent": N + "{1,64}", "type": N + "{1,64}",
    "model": N + "{1,128}", "effort": N + "{1,16}", "event": "start:" + N + "{1,40}", "role": "[A-Za-z0-9_:-]{1,64}", "commit": "[0-9a-f]{12}|", "settings": "[0-9a-f]{12}|",
    "settings_local": "[0-9a-f]{12}|", "server_hash": "[0-9a-f]{12}", "hash": "[0-9a-f]{12}", "date": r"\d{4}-\d\d-\d\d", "server": "srv1",
    "status": "DONE|DONE_WITH_CONCERNS|NEEDS_CONTEXT|BLOCKED|PASS|FAIL|other|none",
}
COLUMNS = {
    "day": {"kind", "date", "server", "server_hash", "settings_local", "mcp", "bad"}, "session": {"kind", "time", "session", "event", "model", "commit", "settings"},
    "agent": {"kind", "time", "session", "agent", "type", "model", "effort", "nth", "in", "out", "cache_read", "cache_write", "status", "commit", "settings", "fails"},
    "fail": {"kind", "time", "session", "role", "agent", "fails", "commit", "settings"},
    "server": {"kind", "date", "server", "hash", "plugins", "cpu", "ram_gib", "gpu", "disk"},
}


def test_every_output_column_is_listed_and_fits_its_shape(claude):
    (claude / "settings.local.json").write_text(json.dumps({"env": {"T": SECRET}}))
    ledger(claude, [signal(D1, "14:00:00", "00000001", f"agent-{A}"), signal(D1, "14:00:00", "00000002", role="main")])
    for folder, bad in BAD_LINES.items():
        put(claude, folder, f"{D3}.tsv", bad)
    text = ""
    for f in build(claude).iterdir():
        text += f.read_text()
        for r in rows(f):
            assert set(r) <= COLUMNS[r["kind"]] and COLUMNS[r["kind"]] - set(r) <= {"fails"}
            for k, v in r.items():
                if k in SHAPES:
                    assert isinstance(v, str) and re.fullmatch(SHAPES[k], v), (k, v)
                elif k == "fails":
                    assert v and all(re.fullmatch("[0-9a-f]{8}", x) for x in v)
                elif k == "bad":
                    assert set(v) == {"agent-runs", "session-events", "tool-use", "t41-ledger"} and all(type(x) is int for x in v.values())
                elif k == "plugins":
                    assert v == {"p@m": "1.0.1"}
                elif k == "cpu":
                    assert set(v) == {"model", "threads"} and re.fullmatch(r"[A-Za-z0-9 ()@._+-]{0,64}", v["model"]) and type(v["threads"]) is int
                elif k == "gpu":
                    assert v == [{"model": "NVIDIA L40S", "mib": 46068, "n": 2}]
                elif k == "disk":
                    assert v == [{"model": "ACMEdevsda SSD", "gb": 960, "n": 1}]
                elif k == "mcp":
                    assert v in ([], ["claude_ai_Atlassian", "mem0"])
                else:
                    assert k in ("nth", "in", "out", "cache_read", "cache_write", "ram_gib") and type(v) is int, (k, v)
    assert not re.search(r"[/\\]|http|sk-ant|evil|구현", text)


def test_built_files_are_never_rewritten_and_today_is_not_built(claude):
    put(claude, "agent-runs", f"{TODAY}.tsv", [stop(TODAY, "00:00:01", A, 999, 999, 999, 999)])
    out = build(claude)
    assert not (out / f"{TODAY}.jsonl").exists()
    before = {p.name: (p.stat().st_mtime_ns, p.stat().st_ino) for p in out.iterdir()}
    put(claude, "agent-runs", f"{D1}.tsv", [])
    build(claude)
    assert before == {p.name: (p.stat().st_mtime_ns, p.stat().st_ino) for p in out.iterdir()}


def test_days_before_the_start_day_are_not_built(claude):
    put(claude, "session-events", "2026-11-22.tsv", [[ts("2026-11-22", "10:00:00"), "95fa5281", "start:startup", "-"]])
    assert min(p.name for p in build(claude).iterdir()) == f"{D1}.jsonl"


def test_server_line_only_when_the_content_changed(claude):
    out = build(claude)
    first = rows(out / "server.jsonl")
    assert [r["date"] for r in first] == [str(TODAY)]
    heads = [rows(out / f"{d}.jsonl")[0] for d in (D1, D2, D3)]
    assert [h["mcp"] for h in heads] == [["claude_ai_Atlassian", "mem0"], [], []] and {h["server_hash"] for h in heads} == {first[0]["hash"]}

    def again():
        (out / f"{D3}.jsonl").unlink()
        build(claude)
        assert rows(out / f"{D3}.jsonl")[0]["server_hash"] == json.loads((out / "server.jsonl").read_text().splitlines()[-1])["hash"]
        return (out / "server.jsonl").read_text().splitlines()

    put(claude, "tool-use", f"{D3}.tsv", [[ts(D3, "10:00:00"), "95fa5281", "main", "mcp__tavily__search", "1", "1"]])
    assert len(again()) == 1 and rows(out / f"{D3}.jsonl")[0]["mcp"] == ["tavily"]
    (claude / "settings.json").write_text("{}")
    assert [json.loads(x)["plugins"] for x in again()] == [{"p@m": "1.0.1"}, {}]
    with open(out / "server.jsonl", "a") as f:
        f.write('{"half')
    tail = again()
    assert len(tail) == 4 and tail[2] == '{"half' and json.loads(tail[3])["hash"] == json.loads(tail[1])["hash"]


def test_failed_day_leaves_no_file_does_not_stop_others_and_is_built_next_time(claude):
    f = claude / f"_usage/session-events/{D1}.tsv"
    f.chmod(0)
    r = lineage(claude, "build")
    out = claude / "_audit/lineage/srv1"
    assert r.returncode == 0 and r.stderr == f"lineage: {D1} 실패(PermissionError), 다음 실행이 다시 만듦\n"
    assert sorted(p.name for p in out.glob("2*")) == [f"{D2}.jsonl", f"{D3}.jsonl"]
    f.chmod(0o600)
    build(claude)
    mine = [r for d in (D1, D2) for r in rows(out / f"{d}.jsonl", "agent") if r["agent"] == A]
    assert [sum(c) for c in zip(*spent(mine))] == [160, 31, 1600, 9]


def test_death_while_writing_leaves_no_day_file(claude):
    out = claude / "_audit/lineage/srv1"
    out.mkdir(parents=True)
    (out / ".build.tmp").mkdir()
    r = lineage(claude, "build")
    assert r.returncode == 0 and r.stderr.count("실패(IsADirectoryError)") == 3 and list(out.glob("2*")) == []
    (out / ".build.tmp").rmdir()
    (out / ".build.tmp").write_text("half")
    assert len(list(build(claude).glob("2*"))) == 3 and not (out / ".build.tmp").exists()


def test_a_second_run_at_the_same_time_does_nothing(claude):
    with open(claude / "_usage/lineage.lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert lineage(claude, "build").returncode == 0
        assert not (claude / "_audit").exists()
    build(claude)


@pytest.mark.parametrize("host", ["", "../x", "a/b", "a b", "a.b", "-x", "호스트"])
def test_unsafe_server_name_writes_nothing(claude, host):
    r = lineage(claude, "build", host=host)
    assert r.returncode == 1 and "서버 이름" in r.stderr and not (claude / "_audit").exists() and not (claude / "_usage/lineage.lock").exists()


def test_links_and_folders_among_the_sources_are_skipped(claude, tmp_path):
    victim = tmp_path / "victim.tsv"
    victim.write_text("\t".join(stop(D3, "10:00:00", A, 1, 1, 1, 1)) + "\n")
    (claude / f"_usage/agent-runs/{D3}.tsv").symlink_to(victim)
    (claude / f"_usage/session-events/{D2}.tsv").mkdir()
    put(claude, "agent-runs", f"{D3}-copy.tsv", [stop(D3, "10:00:00", A, 1, 1, 1, 1)])
    out = build(claude)
    assert len(rows(out / f"{D3}.jsonl")) == 1 and rows(out / f"{D2}.jsonl", "session") == []


def test_no_gpu_tool_leaves_the_column_empty(claude):
    fake = claude.parent / "bin"
    fake.mkdir()
    (fake / "nvidia-smi").write_text("#!/bin/sh\necho 'NVIDIA-SMI has failed, 9'\nexit 9\n")
    (fake / "nvidia-smi").chmod(0o755)
    assert rows(build(claude) / "server.jsonl")[0]["gpu"] == []


def test_no_sources_or_no_git_history_builds_nothing(claude, tmp_path):
    (tmp_path / "h/.claude").mkdir(parents=True)
    assert lineage(tmp_path / "h/.claude", "build").returncode == 1 and list((tmp_path / "h/.claude").iterdir()) == []
    shutil.rmtree(claude / ".git")
    assert lineage(claude, "build").returncode == 1 and not (claude / "_audit").exists()


def table(claude, by, **env):
    r = lineage(claude, "report", "--by", by, **env)
    assert r.returncode == 0 and r.stderr == ""
    body = [[c.strip() for c in ln.strip("|").split("|")] for ln in r.stdout.splitlines() if ln.startswith("|")]
    return {row[0]: row[1:] for row in body[2:]}, r.stdout


def test_report_groups_and_reads_every_server(claude, tmp_path):
    ledger(claude, [signal(D1, "14:00:00", "00000001", f"agent-{A}"), signal(D1, "14:00:00", "00000002", role="main")])
    out = build(claude)
    shutil.copytree(out, out.parent / "srv2")
    with open(out.parent / f"srv2/{D3}.jsonl", "a") as f:
        f.write('{broken\n[]\n{"kind":"x"}\n{"kind":"agent","commit":"c","settings":"s","nth":1,"model":"m"}\n')
    shots = {p: p.read_bytes() for p in out.parent.rglob("*") if p.is_file()}
    by_server, text = table(claude, "서버")
    assert "| 첫 날 | 세션 시작 | 소집 | 끝남 | 기록 없는 끝남 | 입력 | 출력 | 캐시 읽기 | 캐시 쓰기 | 실패 신호 |" in text
    assert by_server["srv1"] == by_server["srv2"] == [D1, "2", "2", "5", "1", "167", "38", "1,607", "16", "2"]
    assert by_server["합계"][1:] == ["4", "4", "10", "2", "334", "76", "3,214", "32", "4"] and "원천 0 · 계보 4" in text
    by_type, _ = table(claude, "type")
    assert set(by_type) == {"gitops", "qa", "main", "합계"} and by_type["main"][1] == "4" and by_type["main"][-1] == "2" and by_type["gitops"][-1] == "2"
    assert set(table(claude, "날짜")[0]) == {D1, D2, "합계"}
    assert len(table(claude, "판")[0]) == 5 and len(table(claude, "설정")[0]) == 4
    assert shots == {p: p.read_bytes() for p in out.parent.rglob("*") if p.is_file()}


def test_report_without_files_and_with_a_wrong_key(claude):
    rows_, _ = table(claude, "판")
    assert list(rows_) == ["합계"] and lineage(claude, "report", "--by", "x").returncode == 2


def test_out_folder_variable_moves_only_the_output(claude, tmp_path):
    assert lineage(claude, "build", LINEAGE_OUT=str(tmp_path / "o")).returncode == 0
    assert (tmp_path / f"o/srv1/{D1}.jsonl").exists() and not (claude / "_audit").exists()
    assert "srv1" in table(claude, "서버", LINEAGE_OUT=str(tmp_path / "o"))[0]


@pytest.fixture
def harness(claude):
    (claude / "scripts").mkdir()
    for n in ("harness-usage-check.sh", "lineage.py", "audit-history-autocommit.sh"):
        shutil.copy(SCRIPTS / n, claude / "scripts" / n)
    (claude / ".gitignore").write_text("_usage/\n_evolve/\n")
    git(claude, "add", ".gitignore", "scripts")
    git(claude, "commit", "-q", "-m", "scripts")
    return claude


def session_start(claude, timeout=90):
    lineage(claude, "report", "--by", "date")
    env = {**os.environ, "HOME": str(claude.parent), "PATH": f"{claude.parent / 'bin'}:{os.environ['PATH']}", "GIT_CONFIG_GLOBAL": "/dev/null",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
    env.pop("AUDIT_REPO", None)
    began = time.monotonic()
    r = subprocess.run(["bash", str(claude / "scripts/harness-usage-check.sh")], capture_output=True, text=True, env=env, cwd=str(claude.parent),
                       timeout=timeout, check=False)
    assert r.returncode == 0
    return time.monotonic() - began


def wait_for(claude, subjects):
    want = ["chore: Record harness lineage"] * subjects
    for _ in range(100):
        got = [s for s in git(claude, "log", "--format=%s").splitlines() if s == want[0]] if subjects else []
        if got == want and not (claude / "_usage/audit-autocommit.lock").exists():
            return
        time.sleep(0.1)
    raise AssertionError((claude / "_usage/maintenance.log").read_text())


def test_session_start_builds_and_commits_once_in_the_background(harness):
    session_start(harness)
    wait_for(harness, 1)
    assert sorted(git(harness, "show", "--name-only", "--format=", "HEAD").split()) == [
        f"_audit/lineage/srv1/{n}.jsonl" for n in (D1, D2, D3, "server")]
    assert git(harness, "status", "--short", "--", "_audit") == ""
    (harness / "scripts/lineage.py").write_text("raise SystemExit('ran again')\n")
    session_start(harness)
    time.sleep(1)
    assert "ran again" not in (harness / "_usage/maintenance.log").read_text()
    wait_for(harness, 1)


def test_session_start_does_not_wait_for_a_slow_build(harness):
    (harness / "scripts/lineage.py").write_text("import pathlib, sys, time\ntime.sleep(20)\n")
    assert session_start(harness, timeout=19) < 19


def test_uncommitted_files_are_committed_by_the_next_session(harness):
    build(harness)
    session_start(harness)
    wait_for(harness, 1)


def test_session_start_without_recorded_sessions_launches_nothing(harness):
    shutil.rmtree(harness / "_usage/session-events")
    (harness / "scripts/lineage.py").write_text("raise SystemExit('ran')\n")
    session_start(harness)
    time.sleep(1)
    log = harness / "_usage/maintenance.log"
    assert not log.exists() or "ran" not in log.read_text()
