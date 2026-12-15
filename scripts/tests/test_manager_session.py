"""scripts/manager_session.py 와 수집기의 매니저 칸 시험(docs/superpowers/plans/2026-12-15-manager-direct-family-fix.md 묶음 가).

실제 ~/.claude 는 읽지도 쓰지도 않는다. 스크립트는 임시 HOME 으로 띄우고, 세션 파일의 pid 는 이 시험 프로세스의 pid 다(살아 있음).
실행: uv run --no-project --with pytest python -m pytest scripts/tests/test_manager_session.py -q -p no:cacheprovider
"""
import json
import os
import pathlib
import pty
import re
import subprocess
import sys

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = SCRIPTS / "manager_session.py"
SETUP = SCRIPTS / "setup-harness.sh"
A = "0c0c0c0c-0c0c-4c0c-8c0c-0c0c0c0c0c0c"
B = "22222222-2222-4222-8222-222222222222"
GONE = "44444444-4444-4444-8444-444444444444"

sys.path.insert(0, str(SCRIPTS))
import band_server_collect as srv
import manager_session as ms


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / ".claude" / "sessions").mkdir(parents=True)
    (h / ".claude" / "_usage").mkdir()
    return h


def add_session(home, n, sid, name, status="idle"):
    (home / ".claude" / "sessions" / f"{n}.json").write_text(json.dumps({"sessionId": sid, "pid": os.getpid(), "name": name, "status": status}))


def state(home):
    return home / ".claude" / "_usage" / "manager-session.json"


def run(home, *args, stdin=None, isolated=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("BAND_")}
    env["HOME"] = str(home)
    argv = [sys.executable, *(["-I"] if isolated else []), str(SCRIPT), *args]
    r = subprocess.run(argv, input=stdin, env=env, capture_output=True, text=True, timeout=30, check=False)
    return r.returncode, r.stdout + r.stderr


def test_show_without_designation_is_exit_3(home):
    rc, out = run(home, "show")
    assert rc == 3 and "지정 없음" in out
    assert not state(home).exists()


def test_set_live_full_id_writes_state_and_show_reports_alive(home):
    add_session(home, 1, A, "[Harness] Manager")
    rc, out = run(home, "set", A, isolated=True)
    assert rc == 0, out
    obj = json.loads(state(home).read_text())
    assert obj["sid"] == A and obj["name"] == "[Harness] Manager" and isinstance(obj["set_at"], int)
    assert sorted(p.name for p in state(home).parent.iterdir()) == ["manager-session.json"]
    rc, out = run(home, "show")
    assert rc == 0 and "살아 있음" in out and A in out


@pytest.mark.parametrize("bad", [GONE, A[:8], A[:-1], "", A + "\n", " " + A, A.upper(), "../x"])
def test_set_rejects_and_leaves_file_unchanged(home, bad):
    add_session(home, 1, A, "나")
    add_session(home, 2, B, "남")
    assert run(home, "set", "--", bad)[0] == 1
    assert not state(home).exists()
    assert run(home, "set", B)[0] == 0
    before = state(home).read_bytes()
    assert run(home, "set", "--", bad)[0] == 1
    assert state(home).read_bytes() == before


@pytest.mark.skipif(not pathlib.Path("/usr/bin/python3").exists(), reason="no /usr/bin/python3")
def test_runs_with_the_band_interpreter(home):
    add_session(home, 1, A, "나")
    env = {k: v for k, v in os.environ.items() if not k.startswith("BAND_")}
    env["HOME"] = str(home)
    for args, want in ((["show"], 3), (["set", A], 0), (["show"], 0)):
        r = subprocess.run(["/usr/bin/python3", "-I", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=30, check=False)
        assert r.returncode == want, r.stdout + r.stderr


def test_set_then_session_gone_show_is_exit_4(home):
    add_session(home, 1, A, "나")
    assert run(home, "set", A)[0] == 0
    (home / ".claude" / "sessions" / "1.json").unlink()
    rc, out = run(home, "show")
    assert rc == 4 and "다시 지정" in out


def test_renamed_session_with_same_id_is_still_the_manager(home):
    add_session(home, 1, A, "옛 이름")
    assert run(home, "set", A)[0] == 0
    add_session(home, 1, A, "새 이름")
    rc, out = run(home, "show")
    assert rc == 0 and "새 이름" in out
    assert srv.read_manager(state(home))["sid"] == A


def test_dead_pid_and_spare_sessions_are_not_live(home):
    (home / ".claude" / "sessions" / "1.json").write_text(json.dumps({"sessionId": A, "pid": 2 ** 30, "name": "x", "status": "idle"}))
    (home / ".claude" / "sessions" / "2.json").write_text(json.dumps({"sessionId": B, "pid": os.getpid(), "name": "y", "status": "idle", "spare": True}))
    assert run(home, "set", A)[0] == 1
    assert run(home, "set", B)[0] == 1
    assert not state(home).exists()


BROKEN = ["", "garbage", "[]", "null", json.dumps({"sid": "abc"}), json.dumps({"sid": 5}), json.dumps({"name": "x"}),
          json.dumps({"sid": A + "\n"}), json.dumps({"sid": A.upper()}), json.dumps({"sid": A, "pad": "x" * 5000})]


@pytest.mark.parametrize("body", BROKEN)
def test_broken_state_is_no_designation(home, body):
    add_session(home, 1, A, "나")
    state(home).write_text(body)
    assert srv.read_manager(state(home)) is None
    assert run(home, "show")[0] == 3


def test_symlink_and_directory_state_are_no_designation(home, tmp_path):
    real = tmp_path / "real.json"
    real.write_text(json.dumps({"sid": A}))
    state(home).symlink_to(real)
    assert srv.read_manager(state(home)) is None
    state(home).unlink()
    state(home).mkdir()
    assert srv.read_manager(state(home)) is None


def test_fifo_state_does_not_block(home):
    os.mkfifo(state(home))
    assert srv.read_manager(state(home)) is None


def test_state_fields_are_cleaned(home):
    state(home).write_text(json.dumps({"sid": A, "name": "a\x1b[31m" + chr(0x202E) + "b", "set_at": True}))
    assert srv.read_manager(state(home)) == {"sid": A, "name": "a[31mb", "set_at": None}


def test_clear_removes_and_is_idempotent(home):
    add_session(home, 1, A, "나")
    assert run(home, "set", A)[0] == 0
    assert run(home, "clear")[0] == 0
    assert not state(home).exists()
    assert run(home, "clear")[0] == 0
    assert run(home, "show")[0] == 3


def test_manager_name_matches_band_constant():
    band = (SCRIPTS.parent / "mods" / "harness-mod" / "hooks" / "band" / "review.js").read_text(encoding="utf-8")
    m = re.search(r"^export const MANAGER = '([^']+)'$", band, re.MULTILINE)
    assert m and m.group(1) == ms.MANAGER == "[Harness] Manager"


@pytest.mark.parametrize("cmd", ["set", "pick"])
def test_designating_a_non_manager_name_warns_but_designates(home, cmd):
    add_session(home, 1, A, "[exp] 2.0.0")
    rc, out = run(home, *(["set", A] if cmd == "set" else ["pick"]), stdin="1\n" if cmd == "pick" else None)
    assert rc == 0 and "경고: 이 세션의 이름이 [Harness] Manager 가 아닙니다" in out
    assert json.loads(state(home).read_text())["sid"] == A


@pytest.mark.parametrize("cmd", ["set", "pick"])
def test_designating_the_manager_name_does_not_warn(home, cmd):
    add_session(home, 1, A, "[Harness] Manager")
    rc, out = run(home, *(["set", A] if cmd == "set" else ["pick"]), stdin="1\n" if cmd == "pick" else None)
    assert rc == 0 and "경고" not in out


@pytest.mark.parametrize("set_at", [10 ** 30, 10 ** 11, -5, 0, "x", 1.5, True, None, [1]])
@pytest.mark.parametrize("alive, want", [(True, 0), (False, 4)])
def test_show_with_odd_set_at_does_not_crash(home, set_at, alive, want):
    if alive:
        add_session(home, 1, A, "나")
    state(home).write_text(json.dumps({"sid": A, "name": "나", "set_at": set_at}))
    rc, out = run(home, "show")
    assert rc == want and "알 수 없음" in out and "Traceback" not in out


def test_show_with_normal_set_at_prints_a_date(home):
    add_session(home, 1, A, "나")
    state(home).write_text(json.dumps({"sid": A, "name": "나", "set_at": 1765770000}))
    rc, out = run(home, "show")
    assert rc == 0 and re.search(r"지정 시각 20\d\d-\d\d-\d\d \d\d:\d\d", out)


@pytest.mark.parametrize("filled", [False, True])
def test_clear_that_cannot_remove_reports_and_fails(home, filled):
    state(home).mkdir()
    if filled:
        (state(home) / "x").write_text("x")
    rc, out = run(home, "clear")
    assert rc == 1 and "지우지 못했습니다" in out and "Traceback" not in out
    assert state(home).is_dir()


@pytest.mark.parametrize("args", [(), ("set",), ("nope",), ("show", "extra")])
def test_bad_arguments_exit_2(home, args):
    assert run(home, *args)[0] == 2
    assert not state(home).exists()


def test_pick_by_number(home):
    add_session(home, 1, A, "나")
    add_session(home, 2, B, "남")
    rc, out = run(home, "pick", stdin="2\n")
    assert rc == 0, out
    assert re.search(rf"1\) {A}", out) and re.search(rf"2\) {B}", out)
    assert json.loads(state(home).read_text())["sid"] == B


@pytest.mark.parametrize("line", ["", " ", "x", "0", "3", "-1", "1.0", "1 2", "²", "１", None])
def test_pick_rejects_bad_input_without_designating(home, line):
    add_session(home, 1, A, "나")
    add_session(home, 2, B, "남")
    rc, out = run(home, "pick", stdin=None if line is None else line + "\n")
    assert rc == 1 and "지정하지 않았습니다" in out
    assert not state(home).exists()


def test_pick_without_live_sessions_does_not_designate(home):
    rc, _ = run(home, "pick", stdin="1\n")
    assert rc == 1 and not state(home).exists()


def test_set_interrupted_before_rename_leaves_no_partial_file(home, monkeypatch):
    path = state(home)
    path.write_text(json.dumps({"sid": B, "name": "남", "set_at": 1}))
    before = path.read_bytes()

    def boom(*_a, **_k):
        raise KeyboardInterrupt

    monkeypatch.setattr(ms.srv.os, "replace", boom)
    with pytest.raises(KeyboardInterrupt):
        ms.designate(path, {"sid": A, "name": "나"})
    assert path.read_bytes() == before
    assert sorted(p.name for p in path.parent.iterdir()) == ["manager-session.json"]


OLD_KEYS = ["ts", "gpus", "gpus_ts", "train", "train_ts", "mem", "disk", "disks", "sessions"]
OLD_STUCK_KEYS = ["ts", "gpus", "gpus_ts", "train", "train_ts", "mem", "disk", "disks", "sessions", "stuck"]


def _quiet_collect(monkeypatch, home, stuck):
    monkeypatch.setattr(srv, "inflight_stuck", lambda: stuck)
    monkeypatch.setattr(srv, "read_mem", lambda: None)
    monkeypatch.setattr(srv, "nvidia_smi_stuck", lambda: True)
    monkeypatch.setattr(srv, "previous_gpus", lambda now: None)
    monkeypatch.setattr(srv, "previous_train", lambda now: None)
    monkeypatch.setattr(srv, "run", lambda argv, timeout=3: None)
    monkeypatch.setattr(srv, "SESS_DIR", home / ".claude" / "sessions")
    monkeypatch.setattr(srv, "JOBS_DIR", home / ".claude" / "jobs")
    monkeypatch.setattr(srv, "MANAGER_FILE", state(home))


@pytest.mark.parametrize("stuck", [False, True])
def test_collect_keeps_old_keys_in_order_and_appends_manager(monkeypatch, home, stuck):
    add_session(home, 1, A, "나")
    _quiet_collect(monkeypatch, home, stuck)
    out = srv.collect()
    assert list(out) == (OLD_STUCK_KEYS if stuck else OLD_KEYS) + ["manager"]
    assert out["manager"] is None and [s["sid"] for s in out["sessions"]] == [A]
    state(home).write_text(json.dumps({"sid": A, "name": "나", "set_at": 1}))
    assert srv.collect()["manager"] == A


@pytest.mark.parametrize("body", BROKEN)
def test_collect_with_unreadable_manager_still_lists_sessions(monkeypatch, home, body):
    add_session(home, 1, A, "나")
    _quiet_collect(monkeypatch, home, False)
    state(home).write_text(body)
    out = srv.collect()
    assert out["manager"] is None and [s["sid"] for s in out["sessions"]] == [A]


def test_collect_with_designated_but_gone_session_carries_the_id(monkeypatch, home):
    _quiet_collect(monkeypatch, home, False)
    state(home).write_text(json.dumps({"sid": GONE, "name": "옛", "set_at": 1}))
    out = srv.collect()
    assert out["manager"] == GONE and out["sessions"] == []


def _section5(tmp_path):
    text = SETUP.read_text(encoding="utf-8")
    helpers = "\n".join(line for line in text.splitlines() if re.match(r"(ok|skip|warn|info)\(\) ", line))
    start = text.index('echo "── 섹션 5')
    end = text.index('\necho ""\n', start)
    p = tmp_path / "section5.sh"
    p.write_text("set -euo pipefail\n" + helpers + "\n" + text[start:end] + "\n")
    return p


def _setup_home(home):
    (home / ".claude" / "scripts").symlink_to(SCRIPTS)
    env = {k: v for k, v in os.environ.items() if not k.startswith("BAND_")}
    env["HOME"] = str(home)
    return env


def test_setup_section5_not_a_terminal_only_prints_hint(home, tmp_path):
    add_session(home, 1, A, "나")
    env = _setup_home(home)
    r = subprocess.run(["bash", str(_section5(tmp_path))], stdin=subprocess.DEVNULL, env=env, capture_output=True, text=True, timeout=60, check=False)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "manager_session.py pick" in r.stdout and "번호" not in r.stdout + r.stderr
    assert not state(home).exists()


@pytest.mark.parametrize("pre, want", [(json.dumps({"sid": A, "name": "나", "set_at": 1}), "이미 있음"), (json.dumps({"sid": GONE, "name": "옛", "set_at": 1}), "다시 지정")])
def test_setup_section5_with_designation_does_not_ask(home, tmp_path, pre, want):
    add_session(home, 1, A, "나")
    state(home).write_text(pre)
    env = _setup_home(home)
    master, slave = pty.openpty()
    try:
        r = subprocess.run(["bash", str(_section5(tmp_path))], stdin=slave, env=env, capture_output=True, text=True, timeout=60, check=False)
    finally:
        os.close(slave)
        os.close(master)
    assert r.returncode == 0 and want in r.stdout + r.stderr and "번호" not in r.stdout
    assert state(home).read_text() == pre


def test_setup_section5_terminal_calls_pick(home, tmp_path):
    add_session(home, 1, A, "나")
    env = _setup_home(home)
    master, slave = pty.openpty()
    try:
        os.write(master, b"1\n")
        r = subprocess.run(["bash", str(_section5(tmp_path))], stdin=slave, env=env, capture_output=True, text=True, timeout=60, check=False)
    finally:
        os.close(slave)
        os.close(master)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "번호" in r.stdout and json.loads(state(home).read_text())["sid"] == A


def test_setup_section5_terminal_cancel_does_not_fail(home, tmp_path):
    add_session(home, 1, A, "나")
    env = _setup_home(home)
    master, slave = pty.openpty()
    try:
        os.write(master, b"\n")
        r = subprocess.run(["bash", str(_section5(tmp_path))], stdin=slave, env=env, capture_output=True, text=True, timeout=60, check=False)
    finally:
        os.close(slave)
        os.close(master)
    assert r.returncode == 0 and "지정하지 않음" in r.stderr
    assert not state(home).exists()
