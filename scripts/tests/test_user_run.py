"""scripts/user-run.sh 시험.

스크립트를 임시 폴더(<tmp>/h/scripts/)에 복사해 돌리므로 실제 기록 폴더를 건드리지 않는다.
터미널이 필요한 시험은 pty 로 자식을 띄운다.
"""

import contextlib
import ctypes
import json
import os
import pty
import re
import select
import shutil
import signal
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

SOURCE = Path(__file__).resolve().parents[1] / "user-run.sh"
ISO = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d"
DEADLINE = 8.0
# WHY: PR_SET_CHILD_SUBREAPER (36) keeps orphaned grandchildren under pytest, so cleanup never reads unrelated processes (man 2 prctl).
ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)


@pytest.fixture
def box(tmp_path):
    scripts = tmp_path / "h" / "scripts"
    scripts.mkdir(parents=True)
    shutil.copy(SOURCE, scripts / "user-run.sh")
    work = tmp_path / "work"
    work.mkdir()
    yield Box(tmp_path, scripts / "user-run.sh", work)
    kill_descendants()


def descendants(pid):
    found = []
    for listing in Path(f"/proc/{pid}/task").glob("*/children"):
        with contextlib.suppress(OSError):
            for child in map(int, listing.read_text().split()):
                found += [child, *descendants(child)]
    return found


def live_descendants():
    found = []
    for pid in descendants(os.getpid()):
        with contextlib.suppress(OSError):
            state = Path(f"/proc/{pid}/stat").read_text().rsplit(") ", 1)[1][0]
            if state != "Z":
                found.append(pid)
    return found


def kill_descendants():
    """WHY: killing only the outer bash leaves script and the command running,
    and leftover test processes killed a training run on this server (2026-12-15).
    """
    end = time.monotonic() + 2
    while (pids := live_descendants()) and time.monotonic() < end:
        for pid in pids:
            with contextlib.suppress(ProcessLookupError):
                os.kill(pid, signal.SIGKILL)
        time.sleep(0.02)


class Box:
    def __init__(self, tmp, script, work):
        self.tmp = tmp
        self.script = script
        self.work = work
        self.runs = tmp / "h" / ".scratch" / "user-runs"
        self.env = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("GIT_CONFIG", "XDG_"))
        }
        self.env.update(
            SHELL="/bin/bash",
            HOME=str(tmp),
            PWD=str(work),
            LC_ALL="C.UTF-8",
            GIT_CONFIG_NOSYSTEM="1",
        )

    def spawn(self, args, umask=None):
        pid, fd = pty.fork()
        if pid == 0:
            try:
                os.chdir(self.work)
                if umask is not None:
                    os.umask(umask)
                os.execvpe("bash", ["bash", str(self.script), *args], self.env)
            finally:
                os._exit(99)
        return pid, fd

    def run(self, args, feeds=(), umask=None, deadline=DEADLINE):
        pid, fd = self.spawn(args, umask)
        pending = list(feeds)
        screen, seen = b"", 0
        end = time.monotonic() + deadline
        while True:
            if time.monotonic() > end:
                kill_descendants()
                os.waitpid(pid, 0)
                os.close(fd)
                pytest.fail(f"timeout: {screen!r}")
            chunk = read_chunk(fd)
            if chunk is None:
                break
            screen += chunk
            if pending and pending[0][0] in screen[seen:]:
                seen = len(screen)
                os.write(fd, pending.pop(0)[1])
        _, status = os.waitpid(pid, 0)
        os.close(fd)
        return os.waitstatus_to_exitcode(status), screen.decode(errors="replace")

    def log(self):
        (path,) = self.runs.glob("*.log")
        return path.read_bytes().decode(errors="replace")


def read_chunk(fd):
    if not select.select([fd], [], [], 0.05)[0]:
        return b""
    try:
        return os.read(fd, 4096) or None
    except OSError:
        return None


def last_line(text):
    assert text.endswith("\n")
    return text[:-1].split("\n")[-1]


def assert_end(text, code):
    assert re.fullmatch(rf"끝: {ISO} · 종료 코드 {code}", last_line(text)), text


def test_no_arguments_refuses(box):
    rc, screen = box.run([])
    assert rc == 2
    assert "사용법" in screen
    assert not box.runs.exists()


def test_without_terminal_refuses(box):
    done = subprocess.run(
        ["bash", str(box.script), "touch", "ran"],
        cwd=box.work,
        env=box.env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=DEADLINE,
        check=False,
    )
    assert done.returncode == 2
    assert "일반 터미널에서 실행해 주십시오" in done.stderr
    assert "아무것도 하지 않았습니다" in done.stderr
    assert done.stdout == ""
    assert not (box.work / "ran").exists()
    assert not box.runs.exists()


@pytest.mark.parametrize("broken", ["folder", "file"])
def test_log_not_writable_refuses(box, broken):
    if broken == "folder":
        (box.tmp / "h" / ".scratch").write_text("")
    else:
        box.runs.mkdir(parents=True)
        box.runs.chmod(0o500)
    rc, screen = box.run(["touch", "ran"])
    assert rc == 2
    assert "명령은 실행하지 않았습니다" in screen
    assert not (box.work / "ran").exists()
    assert not list(box.runs.glob("*.log"))


def test_without_script_tool_refuses(box):
    tools = box.tmp / "bin"
    tools.mkdir()
    names = ["bash", "date", "tail", "wc", "sed", "mkdir", "printenv", "dirname"]
    names.append("touch")
    for name in names:
        (tools / name).symlink_to(shutil.which(name))
    box.env["PATH"] = str(tools)
    rc, screen = box.run(["touch", "ran"])
    assert rc == 2
    assert "script 명령이 없어" in screen
    assert "명령은 실행하지 않았습니다" in screen
    assert not (box.work / "ran").exists()
    assert not box.runs.exists()


def test_success_log_and_screen(box):
    rc, screen = box.run(["sh", "-c", "echo to-out; echo to-err >&2"])
    assert rc == 0
    (path,) = box.runs.glob("*.log")
    text = box.log()
    head = text.split("\n")[:3]
    assert head[0].startswith("명령: sh -c ")
    assert head[1] == f"폴더: {box.work}"
    assert re.fullmatch(rf"시작: {ISO}", head[2])
    assert "to-out" in text and "to-err" in text
    assert_end(text, 0)
    assert "to-out\r\nto-err\r\n" in screen
    assert screen.endswith(f"\r\n종료 코드 0 · 기록: {path}\r\n")
    assert "Script started" not in screen and "Script done" not in screen
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(box.runs.stat().st_mode) == 0o700


def test_log_folder_ignores_cdpath_and_relative_call(box):
    decoy = box.tmp / "decoy" / "scripts"
    decoy.mkdir(parents=True)
    box.env["CDPATH"] = str(decoy.parent)
    box.work = box.tmp / "h"
    box.script = Path("scripts/user-run.sh")
    rc, _ = box.run(["true"])
    assert rc == 0
    assert_end(box.log(), 0)


@pytest.mark.parametrize(
    ("args", "code"),
    [
        (["sh", "-c", "exit 5"], 5),
        (["no-such-command-xyz"], 127),
        (["-x"], 127),
        (["A=1", "touch", "ran"], 127),
    ],
)
def test_exit_code(box, args, code):
    rc, screen = box.run(args)
    assert rc == code
    assert f"종료 코드 {code} · 기록: " in screen
    assert_end(box.log(), code)
    assert not (box.work / "ran").exists()


def test_arguments_are_literal(box):
    dump = box.tmp / "dump.py"
    dump.write_text(
        "import json, sys\n"
        "open('argv.json', 'w').write(json.dumps(sys.argv[1:]))\n"
    )
    words = ["a b", "$X", "*", "it's \"q\"", "", "한글", "; touch ran", "&&", "|"]
    words += [">", "ran", "-x", "two\nlines"]
    box.env["X"] = "expanded"
    rc, _ = box.run([sys.executable, str(dump), *words])
    assert rc == 0
    assert json.loads((box.work / "argv.json").read_text()) == words
    assert not (box.work / "ran").exists()
    assert box.log().split("\n")[1] == f"폴더: {box.work}"


def test_keyboard_input_reaches_command(box):
    # WHY: echo goes off before the prompt; with "read -s" the fed value was echoed on run 7 of a repeat (2026-12-29).
    body = (
        "printf 'ask> '; read x; echo \"$x\" > answer; "
        "stty -echo; printf 'pw> '; read -r y; echo \"$y\" > secret"
    )
    rc, _ = box.run(
        ["bash", "-c", body],
        feeds=[(b"ask> ", b"hello\n"), (b"pw> ", b"zq9\n")],
    )
    assert rc == 0
    assert (box.work / "answer").read_text() == "hello\n"
    assert (box.work / "secret").read_text() == "zq9\n"
    after_head = box.log().split("\n", 3)[3]
    assert "ask> hello" in after_head
    assert "zq9" not in after_head


def test_ctrl_c_keeps_output_and_code_of_trapping_command(box):
    body = (
        "trap 'echo caught-int; exit 7' INT; echo ready; "
        "while :; do sleep 0.1; done"
    )
    rc, _ = box.run(["bash", "-c", body], feeds=[(b"ready\r\n", b"\x03")])
    assert rc == 7
    text = box.log()
    assert "caught-int\r\n" in text
    assert_end(text, 7)


def test_ctrl_c_records_signal_code(box):
    rc, _ = box.run(
        ["sh", "-c", "echo ready; exec sleep 5"], feeds=[(b"ready\r\n", b"\x03")]
    )
    assert rc == 130
    assert_end(box.log(), 130)


def test_end_line_starts_on_new_line(box):
    rc, _ = box.run(["printf", "partial"])
    assert rc == 0
    text = box.log()
    assert re.search(r"^partial$", text, re.MULTILINE)
    assert_end(text, 0)


def test_end_line_on_new_line_when_recorder_dies(box):
    rc, _ = box.run(["sh", "-c", "printf partial; sleep 0.5; kill -9 $PPID"])
    assert rc == 137
    text = box.log()
    assert "partial\n끝: " in text
    assert_end(text, 137)


@pytest.mark.parametrize("how", ["hangup", "kill"])
def test_cut_off_run_has_no_end_line(box, how):
    pid, fd = box.spawn(["sh", "-c", "echo ready; exec sleep 3"])
    screen = b""
    end = time.monotonic() + DEADLINE
    while b"ready" not in screen:
        assert time.monotonic() < end, screen
        chunk = read_chunk(fd)
        assert chunk is not None, screen
        screen += chunk
    if how == "kill":
        os.kill(pid, signal.SIGKILL)
        os.waitpid(pid, 0)
        os.close(fd)
    else:
        os.close(fd)
        os.waitpid(pid, 0)
    time.sleep(0.3)
    text = box.log()
    assert "ready" in text.split("\n", 3)[3]
    assert "끝: " not in text


def test_command_sees_a_terminal(box):
    rc, screen = box.run(["sh", "-c", "test -t 0 && test -t 1 && echo both-tty"])
    assert rc == 0
    assert "both-tty" in screen


@pytest.mark.parametrize("shell", ["/opt/my shell/zsh", "", None])
def test_environment_is_unchanged(box, shell):
    if shell is None:
        del box.env["SHELL"]
    else:
        box.env["SHELL"] = shell
    names = ["root", "dir", "name", "log", "quoted", "restore", "rc", "count"]
    box.env.update(dict.fromkeys([*names, "caller_shell", "shell"], "keep"))
    body ='env -0 > "$1"; pwd > "$1.pwd"; umask > "$1.umask"; : > "$1.made"'
    direct = box.tmp / "direct"
    wrapped = box.tmp / "wrapped"
    subprocess.run(
        ["sh", "-c", body, "_", str(direct)],
        cwd=box.work,
        env=box.env,
        umask=0o027,
        check=True,
    )
    rc, _ = box.run(["sh", "-c", body, "_", str(wrapped)], umask=0o027)
    assert rc == 0

    def read_env(path):
        pairs = path.read_bytes().split(b"\0")[:-1]
        env = dict(pair.split(b"=", 1) for pair in pairs)
        env.pop(b"SHLVL", None)
        env.pop(b"_", None)
        return env

    added = {
        b"GIT_CONFIG_COUNT": b"1",
        b"GIT_CONFIG_KEY_0": b"credentialCache.ignoreSIGHUP",
        b"GIT_CONFIG_VALUE_0": b"true",
    }
    assert read_env(wrapped) == read_env(direct) | added
    assert read_env(wrapped).get(b"SHELL") == (
        None if shell is None else shell.encode()
    )
    assert Path(f"{wrapped}.pwd").read_text() == f"{box.work}\n"
    assert Path(f"{wrapped}.umask").read_text() == "0027\n"
    assert stat.S_IMODE(Path(f"{wrapped}.made").stat().st_mode) == 0o640


@pytest.mark.parametrize(
    ("args", "name"),
    [
        (["true"], "true"),
        (["/bin/true"], "true"),
        (["bash", "sub/job.sh"], "job.sh"),
        (["sh", "job.sh"], "job.sh"),
        (["/bin/bash", "job.sh", "x"], "job.sh"),
        (["bash", "-c", "true"], "bash"),
        (["env", "job.sh"], "env"),
        (["./한 글?.sh"], "____.sh"),
        (["n" * 50], "n" * 40),
        ([""], "cmd"),
        (["bash", ""], "cmd"),
    ],
)
def test_log_name(box, args, name):
    box.run(args)
    (path,) = box.runs.glob("*.log")
    assert re.fullmatch(rf"\d{{8}}-\d{{6}}-{re.escape(name)}-\d+\.log", path.name)


def test_log_name_of_bare_shell(box):
    rc, _ = box.run(["bash"], feeds=[(b"$ ", b"exit 0\n")])
    assert rc == 0
    (path,) = box.runs.glob("*.log")
    assert re.fullmatch(r"\d{8}-\d{6}-bash-\d+\.log", path.name)


def test_same_second_runs_do_not_mix(box):
    tools = box.tmp / "bin"
    tools.mkdir()
    (tools / "date").write_text(
        '#!/bin/sh\ncase "$1" in -I*) echo 2026-01-02T03:04:05+09:00 ;; '
        "*) echo 20260102-030405 ;; esac\n"
    )
    (tools / "date").chmod(0o755)
    box.env["PATH"] = f"{tools}:{box.env['PATH']}"
    for word in ("first-run", "second-run"):
        box.run(["echo", word])
    logs = [path.read_text() for path in box.runs.glob("*.log")]
    assert len(logs) == 2
    assert sorted(("first-run" in t, "second-run" in t) for t in logs) == [
        (False, True),
        (True, False),
    ]


def test_git_login_cache_outlives_the_command(box):
    sockdir = box.tmp / "sock"
    sockdir.mkdir(mode=0o700)
    sock = str(sockdir / "c")
    cache = ["git", "credential-cache", f"--socket={sock}"]
    asked = "protocol=https\nhost=host.invalid\n"
    entry = f"{asked}username=u\npassword=fake-pw\n"
    body = 'printf %s "$1" | git credential-cache --socket="$2" store'

    def ask(action):
        return subprocess.run(
            [*cache, action],
            input=asked,
            cwd=box.work,
            env=box.env,
            capture_output=True,
            text=True,
            timeout=DEADLINE,
            check=False,
        ).stdout

    try:
        rc, screen = box.run(["sh", "-c", body, "_", entry, sock])
        assert rc == 0, screen
        time.sleep(0.5)
        assert "password=fake-pw" in ask("get")
    finally:
        ask("exit")
    assert not (box.tmp / ".gitconfig").exists()


@pytest.mark.parametrize(
    ("before", "slot"),
    [
        (None, 0),
        ("", 0),
        ("0", 0),
        ("1", 1),
        ("08", 8),
        ("abc", None),
        ("-1", None),
        ("2x", None),
    ],
)
def test_git_config_entry_is_appended(box, before, slot):
    given = {}
    if before is not None:
        given["GIT_CONFIG_COUNT"] = before
    if before == "1":
        given |= {"GIT_CONFIG_KEY_0": "user.name", "GIT_CONFIG_VALUE_0": "kept"}
    box.env.update(given)
    rc, screen = box.run(["sh", "-c", "env -0 > seen"])
    assert rc == 0, screen
    assert "user-run.sh:" not in screen
    pairs = (box.work / "seen").read_text().split("\0")[:-1]
    seen = dict(pair.split("=", 1) for pair in pairs)
    seen = {k: v for k, v in seen.items() if k.startswith("GIT_CONFIG_")}
    del seen["GIT_CONFIG_NOSYSTEM"]
    if slot is not None:
        given |= {
            "GIT_CONFIG_COUNT": str(slot + 1),
            f"GIT_CONFIG_KEY_{slot}": "credentialCache.ignoreSIGHUP",
            f"GIT_CONFIG_VALUE_{slot}": "true",
        }
    assert seen == given


def test_timeout_leaves_no_process(box):
    body = "sleep 30 & sh -c 'sleep 30 &'; sleep 30"
    with pytest.raises(pytest.fail.Exception, match="timeout"):
        box.run(["sh", "-c", body], deadline=1.0)
    time.sleep(0.5)
    assert live_descendants() == []


def test_url_credentials_with_non_utf8_byte_are_removed(box):
    rc, _ = box.run(["printf", "https://u:tok3n\\377@host.invalid/x\\n"])
    assert rc == 0
    after_head = box.log().split("\n", 3)[3]
    assert "https://host.invalid/x\n" in after_head.replace("\r", "")


def test_url_credentials_are_removed_from_log_only(box):
    url = "https://user:tok3n@host.invalid/repo.git"
    keep = "a@b.invalid //dir/x@y"
    rc, screen = box.run(["echo", url, keep])
    assert rc == 0
    assert url in screen
    text = box.log()
    assert "tok3n" not in text
    assert text.count("https://host.invalid/repo.git") == 2
    assert f"{keep}\r\n" in text
    (path,) = box.runs.glob("*.log")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
