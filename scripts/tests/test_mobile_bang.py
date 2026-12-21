"""Tests for the mobile «!» approval branch (intent/2026-12-21-mobile-bang-approval.md).

Covers: prompt-log.sh's session_id · lossy fields (incl. the byte-cut branch), each pass condition 1-13 of the `# MOBILE-BANG`
branch in bash-write-check.sh broken one at a time, the spec's pass and deny examples, the state × event table (reuse, parallel
calls, next prompt, mode off then on, rotation, another hook denying after use, record write failure, other sessions writing,
turns started by a schedule · notification · plugin · compact summary), the APPROVED ledger names, and git-guardrails' deny
(lifted) vs deny_strict (kept). Each test writes a fake main transcript under tmp and passes it as transcript_path.
Isolation: every run uses a temp HOME; the real ~/.claude logs are never read or written. No test-only switch exists in the hooks.
MOBILE_BANG_SCRIPTS points the tests at another scripts folder (a start-commit copy, to show the tests fail without the rule).
Run: uv run --no-project --with pytest python -m pytest scripts/tests/test_mobile_bang.py -q -p no:cacheprovider
"""
import hashlib
import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

SCRIPTS = Path(os.environ.get("MOBILE_BANG_SCRIPTS") or Path(__file__).resolve().parent.parent)
BWC = SCRIPTS / "bash-write-check.sh"
GG = SCRIPTS / "git-guardrails.sh"
PLOG = SCRIPTS / "prompt-log.sh"
SID = "9d9904f7-aaaa-bbbb-cccc-000000000001"
OTHER = "11111111-2222-3333-4444-555555555555"
MARK = "# MOBILE-BANG\n"
MB = "[쓰기 차단] # MOBILE-BANG "
# REF: spawn-tree.sh line_ok mobilebang (the record format the spec fixes).
REC_RX = re.compile(r"^[^\t]+\t[0-9a-f]{64}\t[A-Za-z0-9_-]{1,8}\t[^\t]+\t[A-Za-z0-9._:+-]{1,128}$")
STRICT = "승인 표시(# APPROVED)로도 통과하지 않습니다"


class Env:
    def __init__(self, tmp):
        self.tmp = tmp
        self.home = tmp / "home"
        (self.home / ".claude").mkdir(parents=True)
        drop = ("BWC_INNER", "APPROVED_PROMPT_LOG", "CLAUDE_PROMPT_LOG_SKIP", "CODE_EARN_BACKGROUND_CHILD")
        self.env = {k: v for k, v in os.environ.items() if k not in drop}
        self.env["HOME"] = str(self.home)
        self.log = self.home / ".claude/_evolve/prompts.jsonl"
        self.audit = self.home / ".claude/_audit"
        self.rec = self.audit / "mobile-bang.log"
        self.tx = tmp / "projects/p" / f"{SID}.jsonl"
        self.tx.parent.mkdir(parents=True)
        self.tx.write_text("")
        self.tx_path = str(self.tx)

        self.n = 0

    def tx_line(self, obj):
        with self.tx.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(obj, ensure_ascii=False) + "\n")

    def entry(self, **kw):
        self.n += 1
        return {"uuid": f"0b1c2d3e-0000-4000-8000-{self.n:012d}", "timestamp": f"2026-12-21T01:00:{self.n % 60:02d}.000Z", **kw}

    def human(self, text):
        # REF: real human entry shape (spec H1; scripts/tests/test_plan_confirm_gate.py:31 fixture): origin.kind human + turnOrigin human.
        self.tx_line(self.entry(type="user", message={"role": "user", "content": text}, origin={"kind": "human"}, turnOrigin="human"))

    def tool_round(self):
        self.tx_line({"type": "assistant", "message": {"role": "assistant", "content": [
            {"type": "tool_use", "id": "toolu_1", "name": "Bash", "input": {"command": "ls"}}]}})
        self.tx_line({"type": "user", "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": "toolu_1", "content": "ok"}]}})

    def mobile(self, text="on\n", sid=SID):
        p = self.home / ".claude/_usage/decision-popup/mobile" / sid
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)

    def prompt(self, text, sid=SID, env=None):
        d = {"hook_event_name": "UserPromptSubmit", "prompt": text}
        if sid is not None:
            d["session_id"] = sid
        r = subprocess.run(["bash", str(PLOG)], input=json.dumps(d, ensure_ascii=False), capture_output=True, text=True,
                           env=env or self.env, cwd=self.tmp, timeout=60, check=False)
        assert r.returncode == 0, r.stderr
        if sid == SID:
            self.human(text)

    def rows(self):
        return [json.loads(ln) for ln in self.log.read_text(encoding="utf-8").splitlines()]

    def raw_line(self, obj):
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with self.log.open("a", encoding="utf-8") as fh:
            fh.write((obj if isinstance(obj, str) else json.dumps(obj, ensure_ascii=False, separators=(",", ":"))) + "\n")

    def payload(self, cmd, sid=SID, agent=None):
        d = {"hook_event_name": "PreToolUse", "tool_name": "Bash", "cwd": str(self.tmp), "tool_input": {"command": cmd},
             "transcript_path": self.tx_path}
        if sid is not None:
            d["session_id"] = sid
        if agent is not None:
            d["agent_id"] = agent
            d["agent_type"] = "coder"
        return json.dumps(d, ensure_ascii=False)

    def bwc(self, cmd, sid=SID, agent=None, env=None):
        r = subprocess.run(["bash", str(BWC)], input=self.payload(cmd, sid, agent), capture_output=True, text=True,
                           env=env or self.env, cwd=self.tmp, timeout=60, check=False)
        assert r.returncode == 0, r.stderr
        if not r.stdout.strip():
            return None
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"]

    def gg(self, cmd, agent=None):
        r = subprocess.run(["bash", str(GG)], input=self.payload(cmd, SID, agent), capture_output=True, text=True,
                           env=self.env, cwd=self.tmp, timeout=60, check=False)
        assert r.returncode == 0, r.stderr
        return json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"] if r.stdout.strip() else None

    def used(self):
        return self.rec.read_text(encoding="utf-8").splitlines() if self.rec.exists() else []


@pytest.fixture
def e(tmp_path):
    env = Env(tmp_path)
    env.mobile()
    return env


def ready(e, text):
    e.prompt(text)
    return e


def deny(reason, *needles):
    assert reason is not None and reason.startswith(MB), reason
    for n in needles:
        assert n in reason, (n, reason)


def test_prompt_log_new_line_has_five_keys_in_order(e):
    e.prompt("! ls -la")
    raw = e.log.read_text(encoding="utf-8")
    assert raw == raw.splitlines()[0] + "\n"
    row = json.loads(raw)
    assert list(row) == ["ts", "cwd", "session_id", "lossy", "prompt"]
    assert row["session_id"] == SID and row["lossy"] is False and row["prompt"] == "! ls -la"
    assert oct(e.log.stat().st_mode & 0o777) == "0o600"


@pytest.mark.parametrize("sid", ["../x", "a/b", "a b", "x" * 65, "", "ab\n", None, 123])
def test_prompt_log_bad_session_id_is_empty(e, sid):
    d = {"prompt": "hello there"}
    if sid is not None:
        d["session_id"] = sid
    r = subprocess.run(["bash", str(PLOG)], input=json.dumps(d), capture_output=True, text=True, env=e.env, cwd=e.tmp,
                       timeout=60, check=False)
    assert r.returncode == 0
    assert e.rows()[0]["session_id"] == ""


def test_prompt_log_huge_prompt_still_logged(e):
    e.prompt("가" * 100000)
    row = e.rows()[0]
    assert row["lossy"] is True and row["prompt"] == "가" * 2000


@pytest.mark.parametrize("python,lossy", [(False, True), (True, False)])
def test_prompt_log_byte_cut_branch_is_lossy(e, python, lossy):
    b = e.tmp / "bin"
    b.mkdir()
    for t in ("bash", "cat", "jq", "tr", "cut", "date", "wc", "tail", "mv", "rm", "chmod", "mkdir", *(("python3",) if python else ())):
        p = shutil.which(t)
        if p:
            (b / t).symlink_to(p)
    text = "가" * 700
    e.prompt(text, sid=OTHER, env={**e.env, "PATH": str(b)})
    row = e.rows()[0]
    assert row["lossy"] is lossy and len(text.encode()) > 2000 >= len(text)


def test_prompt_log_rotation_unchanged(e):
    e.log.parent.mkdir(parents=True)
    e.log.write_text("".join(f'{{"ts":"t{i}","cwd":"/w","prompt":"p{i}"}}\n' for i in range(5000)))
    e.prompt("! ls -la")
    lines = e.log.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 3000 and lines[0] == '{"ts":"t2001","cwd":"/w","prompt":"p2001"}'
    assert json.loads(lines[-1])["session_id"] == SID


@pytest.mark.parametrize("sid", ["a", "x" * 64, "A-z_0"])
def test_prompt_log_session_id_edges_kept(e, sid):
    e.prompt("hello", sid=sid)
    assert e.rows()[0]["session_id"] == sid


@pytest.mark.parametrize("text,lossy", [
    ("! ls", False),
    ("a\nb", True),
    ("a\tb", True),
    ("a" * 2000, False),
    ("a" * 2001, True),
    ("가" * 2000, False),
    ("가" * 2001, True),
    ("a\rb", False),
])
def test_prompt_log_lossy(e, text, lossy):
    e.prompt(text)
    assert e.rows()[0]["lossy"] is lossy


@pytest.mark.parametrize("text,body", [
    ("! ls -la", "ls -la"),
    ("! rm -rf build", "rm -rf build"),
    ("! echo hi > out.txt", "echo hi > out.txt"),
    ('! python3 -c "print(1)"', 'python3 -c "print(1)"'),
    ("! cat x.sh | bash", "cat x.sh | bash"),
    ("! git reset --hard", "git reset --hard"),
    ("!ls", "ls"),
    ("!! ls", "! ls"),
    ("!   ls -la   ", "ls -la"),
    ("! ls -la", "   ls -la  "),
    ("! ls -la", "ls -la\n\n"),
])
def test_pass_records_one_use(e, text, body):
    ready(e, text)
    assert e.bwc(MARK + body) is None
    rec = e.used()
    assert len(rec) == 1 and REC_RX.match(rec[0]), rec
    f = rec[0].split("\t")
    assert f[1] == hashlib.sha256(body.strip(" \n").encode()).hexdigest()
    assert f[2] == SID[:8] and f[3] == e.rows()[-1]["ts"]


def test_pass_writes_only_the_two_record_files(e):
    ready(e, "! rm -rf build")
    before = {p for p in e.tmp.rglob("*")}
    assert e.bwc(MARK + "rm -rf build") is None
    assert {p for p in e.tmp.rglob("*")} - before == {e.audit, e.rec, e.audit / "mobile-bang.lock"}


def test_git_reset_hard_passes_both_hooks(e):
    ready(e, "! git reset --hard")
    assert e.bwc(MARK + "git reset --hard") is None
    assert e.gg(MARK + "git reset --hard") is None


@pytest.mark.parametrize("first", ["# MOBILE-BANG x", " # MOBILE-BANG", "# MOBILE-BANG ", "#MOBILE-BANG", "# MOBILE-BANG\r"])
def test_marker_near_miss_denied(e, first):
    ready(e, "! ls -la")
    deny(e.bwc(first + "\nls -la"), "표지 꼴")
    assert e.used() == []


@pytest.mark.parametrize("agent", ["agentABCDEF12", "x"])
def test_c1_subagent_denied(e, agent):
    ready(e, "! ls -la")
    deny(e.bwc(MARK + "ls -la", agent=agent), "서브에이전트")
    assert e.used() == []


@pytest.mark.parametrize("sid", ["../x", "a/../../b", "a b", "x" * 65, "", None, 123])
def test_c2_bad_session_id_denied(e, sid):
    ready(e, "! ls -la")
    deny(e.bwc(MARK + "ls -la", sid=sid), "세션 id")


@pytest.mark.parametrize("state", ["off\n", "x\non\n", "ON\n", "", None])
def test_c3_mobile_not_on_denied(e, state):
    ready(e, "! ls -la")
    f = e.home / ".claude/_usage/decision-popup/mobile" / SID
    if state is None:
        f.unlink()
    else:
        f.write_text(state)
    deny(e.bwc(MARK + "ls -la"), "모바일 모드")


def test_c3_mobile_on_with_spaces_passes(e):
    ready(e, "! rm -rf build")
    e.mobile("  on  \n")
    assert e.bwc(MARK + "rm -rf build") is None
    assert len(e.used()) == 1


@pytest.mark.parametrize("which", ["file", "dir"])
def test_c3_linked_mobile_file_denied(e, which):
    ready(e, "! rm -rf build")
    f = e.home / ".claude/_usage/decision-popup/mobile" / SID
    other = e.tmp / "other-on"
    other.mkdir()
    (other / SID).write_text("on\n")
    if which == "file":
        f.unlink()
        f.symlink_to(other / SID)
    else:
        f.unlink()
        f.parent.rmdir()
        f.parent.symlink_to(other)
    deny(e.bwc(MARK + "rm -rf build"), "모바일 파일의 경로")
    assert e.used() == []


def test_c4_linked_prompt_log_denied(e):
    forged = e.tmp / "forged.jsonl"
    forged.write_text(json.dumps({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"}) + "\n")
    e.human("! rm -rf build")
    e.log.parent.mkdir(parents=True)
    e.log.symlink_to(forged)
    deny(e.bwc(MARK + "rm -rf build"), "프롬프트 로그의 경로")
    assert e.used() == []


def test_c3_relative_home_denied(e):
    ready(e, "! ls -la")
    deny(e.bwc(MARK + "ls -la", env={**e.env, "HOME": "home"}), "모바일 파일의 경로")


def test_c4_no_log_denied(e):
    deny(e.bwc(MARK + "ls -la"), "로그에 이 세션")


def test_c4_only_other_session_denied(e):
    e.prompt("! ls -la", sid=OTHER)
    deny(e.bwc(MARK + "ls -la"), "로그에 이 세션")


def test_c4_old_three_key_line_denied(e):
    e.raw_line({"ts": "2026-12-21T00:00:00Z", "cwd": "/w", "prompt": "! ls -la"})
    deny(e.bwc(MARK + "ls -la"), "로그에 이 세션")


def test_c4_line_outside_last_400_denied(e):
    ready(e, "! ls -la")
    for i in range(400):
        e.raw_line({"ts": f"t{i}", "cwd": "/w", "session_id": OTHER, "lossy": False, "prompt": "x"})
    deny(e.bwc(MARK + "ls -la"), "로그에 이 세션")


def test_c4_line_at_edge_of_400_passes(e):
    ready(e, "! rm -rf build")
    for i in range(399):
        e.raw_line({"ts": f"t{i}", "cwd": "/w", "session_id": OTHER, "lossy": False, "prompt": "x"})
    assert e.bwc(MARK + "rm -rf build") is None
    assert len(e.used()) == 1


@pytest.mark.parametrize("text", ["! ls -la\nrm x", "! ls\t-la", "! echo " + "a" * 2000])
def test_c5_lossy_prompt_denied(e, text):
    ready(e, text)
    body = text[1:].strip(" ")
    deny(e.bwc(MARK + body), "원문 그대로")


@pytest.mark.parametrize("line,needle", [
    ({"ts": "t1", "cwd": "/w", "session_id": SID, "prompt": "! ls -la"}, "원문 그대로"),
    ({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": "false", "prompt": "! ls -la"}, "원문 그대로"),
    ({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! ls -la\u0000"}, "제어 문자"),
    ({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! ls -la\u001b"}, "제어 문자"),
])
def test_c5_missing_or_odd_lossy_denied(e, line, needle):
    e.raw_line(line)
    e.human("! ls -la")
    deny(e.bwc(MARK + "ls -la"), needle)


@pytest.mark.parametrize("text", ["ls -la", "  ! ls -la", "！ ls -la"])
def test_c6_not_bang_denied(e, text):
    ready(e, text)
    deny(e.bwc(MARK + "ls -la"), "가장 최근 글")


def test_c6_multiline_non_bang_gets_c6_message(e):
    ready(e, "ls -la\nrm x")
    deny(e.bwc(MARK + "ls -la"), "가장 최근 글")


def test_c6_newer_plain_prompt_denied(e):
    e.prompt("! ls -la")
    e.prompt("고마워")
    deny(e.bwc(MARK + "ls -la"), "가장 최근 글")


@pytest.mark.parametrize("text", ["!", "!   "])
def test_c7_empty_bang_denied(e, text):
    ready(e, text)
    deny(e.bwc(MARK + "x"), "비어")
    deny(e.bwc("# MOBILE-BANG"), "비어")


@pytest.mark.parametrize("text,body", [
    ("! ls -la", "ls -la; rm x"),
    ("! ls -la", "ls -l"),
    ("! ls -la", "LS -la"),
    ("! ls -la", "ls  -la"),
    ('! echo "a"', "echo a"),
    ("! ls -la", "ls -la\nrm x"),
    ("! ls -la", "\nls -la"),
    ("! ls -la", "ls -la\t"),
    ("!! ls", "ls"),
])
def test_c8_body_differs_denied(e, text, body):
    ready(e, text)
    deny(e.bwc(MARK + body), "글과 다름")
    assert e.used() == []


def test_c8_marker_only_denied(e):
    ready(e, "! ls -la")
    deny(e.bwc("# MOBILE-BANG"), "글과 다름")


@pytest.mark.parametrize("cmd", [
    "cat ~/.claude/_audit/hook-deny.tsv",
    "rm mobile-bang.log",
    "rm mobile-bang.lock",
    "rm approved-commands.log",
    "tail ~/.claude/_evolve/prompts.jsonl",
    "cat agent-spawn.log",
])
def test_c9_ledger_path_denied(e, cmd):
    ready(e, "! " + cmd)
    deny(e.bwc(MARK + cmd), "감사 원장")
    assert e.used() == []


def test_c10_second_use_denied(e):
    ready(e, "! ls -la")
    assert e.bwc(MARK + "ls -la") is None
    deny(e.bwc(MARK + "ls -la"), "이미 쓴")
    assert len(e.used()) == 1


def test_c10_parallel_calls_one_passes(e):
    ready(e, "! ls -la")
    with ThreadPoolExecutor(6) as ex:
        res = list(ex.map(lambda _: e.bwc(MARK + "ls -la"), range(6)))
    assert sum(r is None for r in res) == 1, res
    for r in res:
        if r is not None:
            deny(r, "이미 쓴")
    assert len(e.used()) == 1


def test_c10_readonly_audit_denied_then_recovers(e):
    ready(e, "! ls -la")
    e.audit.mkdir(parents=True)
    e.audit.chmod(0o555)
    try:
        deny(e.bwc(MARK + "ls -la"), "사용 기록")
        assert not e.rec.exists()
    finally:
        e.audit.chmod(0o755)
    assert e.bwc(MARK + "ls -la") is None
    assert len(e.used()) == 1


def test_c10_readonly_record_denied(e):
    ready(e, "! ls -la")
    e.audit.mkdir(parents=True)
    e.rec.write_text("")
    e.rec.chmod(0o444)
    try:
        deny(e.bwc(MARK + "ls -la"), "사용 기록")
    finally:
        e.rec.chmod(0o644)
    assert e.used() == []


@pytest.mark.parametrize("which", ["log", "lock", "dir"])
def test_c10_symlinked_record_denied(e, which):
    ready(e, "! ls -la")
    target = e.tmp / "elsewhere"
    if which == "dir":
        target.mkdir()
        e.audit.parent.mkdir(parents=True, exist_ok=True)
        e.audit.symlink_to(target)
    else:
        e.audit.mkdir(parents=True)
        target.write_text("")
        (e.audit / f"mobile-bang.{which}").symlink_to(target)
    deny(e.bwc(MARK + "ls -la"), "사용 기록")
    assert (target.read_text() if which != "dir" else "".join(p.name for p in target.iterdir())) == ""


def test_c10_no_flock_denied(e):
    ready(e, "! ls -la")
    b = e.tmp / "bin"
    b.mkdir()
    for t in ("bash", "cat", "jq", "head", "grep", "sed", "awk", "tr", "tail", "cut", "sha256sum", "date", "mkdir", "wc",
              "env", "realpath", "dirname", "basename", "git", "python3", "sort", "timeout", "readlink", "stat"):
        p = shutil.which(t)
        if p:
            (b / t).symlink_to(p)
    deny(e.bwc(MARK + "ls -la", env={**e.env, "PATH": str(b)}), "사용 기록")
    assert e.used() == []


@pytest.mark.parametrize("ts", ["", "a\tb", 5])
def test_c10_unusable_ts_denied(e, ts):
    e.raw_line({"ts": ts, "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! ls -la"})
    e.human("! ls -la")
    deny(e.bwc(MARK + "ls -la"), "사용 기록")


@pytest.mark.parametrize("which", ["log", "lock"])
def test_c10_hardlinked_record_denied(e, which):
    ready(e, "! ls -la")
    e.audit.mkdir(parents=True)
    f = e.audit / f"mobile-bang.{which}"
    f.write_text("")
    os.link(f, e.tmp / "second-name")
    deny(e.bwc(MARK + "ls -la"), "사용 기록")
    assert (e.tmp / "second-name").read_text() == ""


def test_c10_record_files_are_private(e):
    ready(e, "! ls -la")
    assert e.bwc(MARK + "ls -la") is None
    assert {oct(p.stat().st_mode & 0o777) for p in (e.rec, e.audit / "mobile-bang.lock")} == {"0o600"}


def test_next_bang_prompt_replaces_old(e):
    e.prompt("! ls -la")
    e.prompt("! pwd")
    deny(e.bwc(MARK + "ls -la"), "글과 다름")
    assert e.bwc(MARK + "pwd") is None


def test_mode_off_then_on(e):
    ready(e, "! ls -la")
    e.mobile("off\n")
    deny(e.bwc(MARK + "ls -la"), "모바일 모드")
    e.mobile("on\n")
    assert e.bwc(MARK + "ls -la") is None


def test_rotation_drops_line_denied(e):
    ready(e, "! ls -la")
    e.log.write_text("")
    deny(e.bwc(MARK + "ls -la"), "로그에 이 세션")


def test_log_missing_after_rotation_denied(e):
    ready(e, "! ls -la")
    e.log.unlink()
    deny(e.bwc(MARK + "ls -la"), "로그에 이 세션")


def test_other_hook_denies_after_use_stays_used(e):
    ready(e, "! git push origin main")
    assert e.bwc(MARK + "git push origin main") is None
    assert STRICT in e.gg(MARK + "git push origin main")
    deny(e.bwc(MARK + "git push origin main"), "이미 쓴")


def test_other_sessions_writing_meanwhile(e):
    e.prompt("! rm -rf build")
    e.prompt("다른 세션 글", sid=OTHER)
    e.raw_line('{"ts":"t","session_id":"' + SID + '","lossy":false,"prompt":"! rm')
    assert e.bwc(MARK + "rm -rf build") is None
    assert len(e.used()) == 1


def test_same_prompt_twice_in_new_turn_is_new_use(e):
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! ls -la"})
    e.human("! ls -la")
    assert e.bwc(MARK + "ls -la") is None
    e.raw_line({"ts": "t2", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! ls -la"})
    e.human("! ls -la")
    assert e.bwc(MARK + "ls -la") is None
    assert len(e.used()) == 2


# REF: spec G1 · H1 / spec_check 2 (2026-12-21): the turn must have been started by text the human typed, equal to the log line.
# Shapes follow scripts/tests/test_plan_confirm_gate.py:31-72 fixtures (real transcripts carry turnOrigin on every user entry).
# Most cases carry the same «! rm -rf build» text, so only the origin fields can make them fail.
BANG = {"role": "user", "content": "! rm -rf build"}
ORIGIN_CASES = {
    "scheduled_wakeup": {"type": "user", "isMeta": True, "turnOrigin": "scheduled", "scheduledTaskId": "5cd614f9",
                         "wakeupSource": "schedule_wakeup", "promptSource": "system", "message": BANG},
    "scheduled_cron": {"type": "user", "turnOrigin": "scheduled", "scheduledTaskId": "c1", "message": BANG},
    "task_notification": {"type": "user", "origin": {"kind": "task-notification"}, "turnOrigin": "task_notification", "message": BANG},
    "peer": {"type": "user", "isMeta": True, "origin": {"kind": "peer", "name": "[exp] 2.0.0", "body": "x"}, "turnOrigin": "peer",
             "message": BANG},
    "system_plugin": {"type": "user", "origin": {"kind": "plugin", "name": "harness-mod"}, "promptSource": "system",
                      "turnOrigin": "system", "message": BANG},
    "plugin_popup": {"type": "user", "origin": {"kind": "plugin", "name": "decision-popup"}, "promptSource": "system",
                     "turnOrigin": "system", "message": {"role": "user", "content": "[결정 팝업 확인]\n- Q1 x: 1) 예"}},
    "human_origin_turn_scheduled": {"type": "user", "origin": {"kind": "human"}, "turnOrigin": "scheduled", "message": BANG},
    "human_origin_turn_system": {"type": "user", "origin": {"kind": "human"}, "turnOrigin": "system", "message": BANG},
    "human_origin_turn_unknown": {"type": "user", "origin": {"kind": "human"}, "turnOrigin": "voice", "message": BANG},
    "human_origin_turn_number": {"type": "user", "origin": {"kind": "human"}, "turnOrigin": 1, "message": BANG},
    "compact_summary": {"type": "user", "isCompactSummary": True, "turnOrigin": "human", "message": BANG},
    "old_notification": {"type": "user", "message": {"role": "user", "content": "<task-notification>done</task-notification>"}},
    "interrupt": {"type": "user", "turnOrigin": "human", "origin": {"kind": "human"},
                  "message": {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]}},
    "queued_other_human": {"type": "attachment", "attachment": {"type": "queued_command", "commandMode": "prompt",
                                                                "origin": {"kind": "human"}, "prompt": "다른 글"}},
}


@pytest.mark.parametrize("case", sorted(ORIGIN_CASES))
def test_c11_turn_not_started_by_human_denied(e, case):
    ready(e, "! rm -rf build")
    e.tool_round()
    e.tx_line(e.entry(**ORIGIN_CASES[case]))
    deny(e.bwc(MARK + "rm -rf build"), "현재 턴을 시작한")
    assert e.used() == []


def test_c11_real_human_shape_passes(e):
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"})
    e.tx_line(e.entry(type="user", origin={"kind": "human"}, turnOrigin="human", message=BANG))
    e.tool_round()
    assert e.bwc(MARK + "rm -rf build") is None
    assert e.used()[0].split("\t")[4] == f"0b1c2d3e-0000-4000-8000-{1:012d}"


def test_c11_old_form_human_passes(e):
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"})
    e.tx_line(e.entry(type="user", message=BANG))
    assert e.bwc(MARK + "rm -rf build") is None


@pytest.mark.parametrize("keys,ok", [(("uuid",), True), (("timestamp",), True), ((), False)])
def test_c11_turn_key_needs_uuid_or_timestamp(e, keys, ok):
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"})
    d = {k: v for k, v in e.entry(type="user", origin={"kind": "human"}, turnOrigin="human", message=BANG).items()
         if k in keys or k not in ("uuid", "timestamp")}
    e.tx_line(d)
    r = e.bwc(MARK + "rm -rf build")
    if ok:
        assert r is None and e.used()[0].split("\t")[4] == d[keys[0]]
    else:
        deny(r, "현재 턴을 시작한")


def test_h3_same_turn_relogged_with_new_ts_denied(e):
    ready(e, "! ls -la")
    assert e.bwc(MARK + "ls -la") is None
    e.raw_line({"ts": "2099-01-01T00:00:00Z", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! ls -la"})
    deny(e.bwc(MARK + "ls -la"), "이미 쓴")
    assert len(e.used()) == 1


def test_h3_old_four_column_record_is_other_key(e):
    ready(e, "! ls -la")
    e.audit.mkdir(parents=True)
    sha = hashlib.sha256(b"ls -la").hexdigest()
    e.rec.write_text(f"2026-12-21T00:00:00+09:00\t{sha}\t{SID[:8]}\t{e.rows()[-1]['ts']}\n")
    assert e.bwc(MARK + "ls -la") is None
    assert len(e.used()) == 2


@pytest.mark.parametrize("where", ["after_human", "partial_last_line", "not_object_after_human"])
def test_h6_broken_line_after_turn_start_denied(e, where):
    ready(e, "! rm -rf build")
    with e.tx.open("a", encoding="utf-8") as fh:
        fh.write({"after_human": '{"type":"assistant",\n', "partial_last_line": '{"type":"assistant","mess',
                  "not_object_after_human": "[1,2]\n"}[where])
    deny(e.bwc(MARK + "rm -rf build"), "현재 턴을 시작한")


def test_h6_broken_line_before_turn_start_is_ignored(e):
    with e.tx.open("a", encoding="utf-8") as fh:
        fh.write('{"broken\n')
    ready(e, "! rm -rf build")
    assert e.bwc(MARK + "rm -rf build") is None


def load_helper():
    spec = importlib.util.spec_from_file_location("mobile_bang_origin_t", SCRIPTS / "mobile_bang_origin.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def fill(e, n_bytes, before=False):
    line = json.dumps({"type": "assistant", "message": {"role": "assistant", "content": []}}) + "\n"
    data = line * (n_bytes // len(line) + 1)
    if before:
        e.tx.write_text(data + e.tx.read_text())
    else:
        with e.tx.open("a") as fh:
            fh.write(data)


def test_h2_turn_start_beyond_reading_cap_denied(e, monkeypatch):
    mod = load_helper()
    monkeypatch.setattr(mod, "LIMIT", 1 << 20)
    monkeypatch.setattr(mod, "BLOCK", 1 << 16)
    e.human("! rm -rf build")
    inp = json.loads(e.payload("x"))
    assert mod.origin_key("! rm -rf build", inp) is not None
    fill(e, 2 << 20)
    with pytest.raises(OverflowError):
        mod.origin_key("! rm -rf build", inp)


@pytest.mark.parametrize("block", [1, 7, 4096])
def test_h2_block_boundaries_keep_lines(e, monkeypatch, block):
    mod = load_helper()
    monkeypatch.setattr(mod, "BLOCK", block)
    e.tool_round()
    e.human("! rm -rf 가나 build")
    e.tool_round()
    assert mod.origin_key("! rm -rf 가나 build", json.loads(e.payload("x"))) == f"0b1c2d3e-0000-4000-8000-{1:012d}"


def test_h2_big_transcript_fast(e):
    # WHY: 90MB of short lines before the human turn: a forward read takes about 2.3 s here, the backward read only the last block (2026-12-21 measured).
    fill(e, 90 << 20)
    ready(e, "! rm -rf build")
    e.tool_round()
    t = time.monotonic()
    r = subprocess.run(["python3", "-I", str(SCRIPTS / "mobile_bang_origin.py"), "! rm -rf build"], input=e.payload("x"),
                       capture_output=True, text=True, timeout=60, check=False)
    took = time.monotonic() - t
    assert r.returncode == 0 and r.stdout.strip(), r
    assert took < 1.2, took
    assert e.bwc(MARK + "rm -rf build") is None


def test_h2_grok_record_uses_entries_and_has_no_key(e):
    mod = load_helper()
    e.tx.write_text(json.dumps({"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
        "sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": "! rm -rf build"},
        "_meta": {"modelId": "grok-x", "promptIndex": 0}}}}) + "\n")
    gate = mod.load("external_model_gate", "external-model-gate.py")
    pcg = mod.load("plan_confirm_gate", "plan-confirm-gate.py")
    compat = gate.load_grok_compat()
    assert compat.is_grok_record(e.tx)
    start = mod.last_start_grok(e.tx, compat, pcg, gate)
    assert pcg.human_text(start, gate) == "! rm -rf build"
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"})
    deny(e.bwc(MARK + "rm -rf build"), "현재 턴을 시작한")


def test_h6_imported_sys_exit_zero_still_closes(e, tmp_path):
    fake = tmp_path / "fake"
    fake.mkdir()
    shutil.copy(SCRIPTS / "mobile_bang_origin.py", fake / "mobile_bang_origin.py")
    (fake / "external-model-gate.py").write_text(
        "import sys\ndef load_grok_compat():\n    return None\ndef main_transcript(*a):\n    sys.exit(0)\n")
    (fake / "plan-confirm-gate.py").write_text("")
    r = subprocess.run(["python3", "-I", str(fake / "mobile_bang_origin.py"), "! ls"], input=e.payload("x"),
                       capture_output=True, text=True, timeout=60, check=False)
    assert (r.returncode, r.stdout) == (1, ""), r


def test_c11_no_human_text_denied(e):
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"})
    e.tool_round()
    deny(e.bwc(MARK + "rm -rf build"), "현재 턴을 시작한")


@pytest.mark.parametrize("path", ["", "missing"])
def test_c11_no_transcript_denied(e, path):
    ready(e, "! rm -rf build")
    e.tx.unlink()
    e.tx_path = "" if path == "" else str(e.tmp / "nowhere" / "x.jsonl")
    deny(e.bwc(MARK + "rm -rf build"), "현재 턴을 시작한")


def test_c11_human_text_differs_from_log_denied(e):
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"})
    e.human("! rm -rf buil")
    deny(e.bwc(MARK + "rm -rf build"), "현재 턴을 시작한")


def test_c11_python_missing_denied(e):
    ready(e, "! rm -rf build")
    b = e.tmp / "bin"
    b.mkdir()
    for t in ("bash", "cat", "jq", "head", "grep", "sed", "awk", "tr", "tail", "cut", "sha256sum", "date", "mkdir", "wc",
              "env", "realpath", "dirname", "basename", "git", "sort", "timeout", "readlink", "stat", "flock"):
        p = shutil.which(t)
        if p:
            (b / t).symlink_to(p)
    deny(e.bwc(MARK + "rm -rf build", env={**e.env, "PATH": str(b)}), "현재 턴을 시작한")


@pytest.mark.parametrize("after", ["tool_round", "skill_meta", "nothing"])
def test_c11_same_turn_passes(e, after):
    ready(e, "! rm -rf build")
    if after == "tool_round":
        e.tool_round()
        e.tool_round()
    elif after == "skill_meta":
        e.tx_line({"type": "user", "isMeta": True, "message": {"role": "user", "content": "Base directory for this skill: x"}})
    assert e.bwc(MARK + "rm -rf build") is None
    assert len(e.used()) == 1


def test_c11_found_by_session_id_above_given_path(e):
    ready(e, "! rm -rf build")
    sub = e.tx.parent / SID / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-a.jsonl").write_text("")
    e.tx_path = str(sub / "agent-a.jsonl")
    assert e.bwc(MARK + "rm -rf build") is None


def test_c11_marker_less_command_never_opens_transcript(e):
    ready(e, "! rm -rf build")
    fifo = e.tmp / "fifo.jsonl"
    os.mkfifo(fifo)
    e.tx_path = str(fifo)
    assert e.bwc("ls -la") is None
    e.mobile("off\n")
    deny(e.bwc(MARK + "rm -rf build"), "모바일 모드")


FAKE_TOOLS = ("bash", "cat", "jq", "head", "grep", "sed", "awk", "tr", "tail", "cut", "sha256sum", "date", "mkdir", "wc", "env",
              "realpath", "dirname", "basename", "git", "sort", "timeout", "readlink", "stat", "flock", "touch", "sleep")


def fake_python(e, body):
    # WHY: the hook finds the helper's interpreter through PATH only, so a stand-in `python3` placed first on PATH replaces the
    #   helper without any test switch in the hook (spec «no test-only bypass variable», 2026-12-21 round 3).
    b = e.tmp / "fakebin"
    b.mkdir()
    for t in FAKE_TOOLS:
        p = shutil.which(t)
        if p:
            (b / t).symlink_to(p)
    py = b / "python3"
    py.write_text("#!/bin/bash\n" + body)
    py.chmod(0o755)
    return {**e.env, "PATH": str(b)}


def test_c11_helper_over_ten_seconds_denied(e):
    ready(e, "! rm -rf build")
    env = fake_python(e, f"{shutil.which('sleep')} 11\necho slowkey-1\n")
    t = time.monotonic()
    deny(e.bwc(MARK + "rm -rf build", env=env), "현재 턴을 시작한")
    assert time.monotonic() - t < 25
    assert e.used() == []


@pytest.mark.parametrize("out", ["bad key", "a\tb", "x" * 129, "a/b", ""])
def test_c11_hook_checks_helper_key_shape(e, out):
    ready(e, "! rm -rf build")
    env = fake_python(e, f"printf '%s\\n' {shlex.quote(out)}\n")
    deny(e.bwc(MARK + "rm -rf build", env=env), "현재 턴을 시작한")
    assert e.used() == []


def test_c11_marker_less_command_never_calls_helper(e):
    # WHY: a file the stand-in helper creates is checked instead of a time bound, so load on the server cannot flip the result
    #   (2026-12-21 round 3 qa item 3; the 90MB timing test above already needed a 1.2 s margin).
    ready(e, "! rm -rf build")
    called = e.tmp / "helper-called"
    env = fake_python(e, f"{shutil.which('touch')} {shlex.quote(str(called))}\n")
    assert e.bwc("ls -la", env=env) is None
    assert e.bwc("rm -rf build", env=env) is not None
    e.mobile("off\n")
    deny(e.bwc(MARK + "rm -rf build", env=env), "모바일 모드")
    assert not called.exists()
    e.mobile("on\n")
    deny(e.bwc(MARK + "rm -rf build", env=env), "현재 턴을 시작한")
    assert called.exists()


UUID_OK = ("Az09._:+-" * 15)[:128]


@pytest.mark.parametrize("uuid,ts,ok", [
    ("a\tb", True, False), ("a b", True, False), ("x" * 129, True, False), ("a\nb", True, False), ("abc\n", True, False),
    ("", False, False), ("", True, True), (UUID_OK, True, True), ("x" * 128, True, True),
])
def test_c11_turn_uuid_shape(e, uuid, ts, ok):
    e.raw_line({"ts": "t1", "cwd": "/w", "session_id": SID, "lossy": False, "prompt": "! rm -rf build"})
    d = {"type": "user", "origin": {"kind": "human"}, "turnOrigin": "human", "message": BANG, "uuid": uuid}
    if ts:
        d["timestamp"] = "2026-12-21T01:00:00.000Z"
    e.tx_line(d)
    r = e.bwc(MARK + "rm -rf build")
    if ok:
        assert r is None and e.used()[0].split("\t")[4] == (uuid or d["timestamp"])
    else:
        deny(r, "현재 턴을 시작한")
        assert e.used() == []


@pytest.mark.parametrize("typed", ["! ls -la  ", "  ! ls -la", "! ls -la\n"])
def test_c11_strip_both_sides_passes(e, typed):
    # REF: mobile_bang_origin.py head contract — human_text strips the transcript side, the log keeps typed spaces.
    e.prompt(typed)
    assert e.rows()[-1]["prompt"] == typed.rstrip("\n")
    if typed.startswith(" "):
        deny(e.bwc(MARK + "ls -la"), "가장 최근 글")
        return
    assert e.bwc(MARK + "ls -la") is None


def test_c12_nul_in_command_denied(e):
    ready(e, "! ls -la")
    deny(e.bwc(MARK + "ls -la\u0000"), "NUL")
    deny(e.bwc(MARK + "ls\u0000 -la"), "NUL")
    assert e.used() == []


# REF: spec G3 · H4 (2026-12-21) — both ends of every refused range, then the code points just outside each range.
FORMAT_CHARS = [0x00AD, 0x034F, 0x061C, 0x115F, 0x1160, 0x180B, 0x180F, 0x200B, 0x200F, 0x2028, 0x2029, 0x202A, 0x202E,
                0x2060, 0x2064, 0x2066, 0x2069, 0x206A, 0x206F, 0x3164, 0xFE00, 0xFE0F, 0xFEFF, 0xFFA0, 0xE0000, 0xE007F]
NEIGHBOURS = [0x00AC, 0x00AE, 0x034E, 0x0350, 0x061B, 0x061D, 0x115E, 0x1161, 0x180A, 0x1810, 0x200A, 0x2010, 0x2027,
              0x202F, 0x205F, 0x2065, 0x2070, 0x3163, 0x3165, 0xFDFF, 0xFE10, 0xFEFE, 0xFF9F, 0xFFA1, 0xE0080]


@pytest.mark.parametrize("cp", FORMAT_CHARS)
def test_c13_format_char_denied(e, cp):
    body = f"echo a{chr(cp)}b"
    ready(e, "! " + body)
    deny(e.bwc(MARK + body), "서식 문자")
    assert e.used() == []


@pytest.mark.parametrize("cp", NEIGHBOURS)
def test_c13_neighbour_char_passes(e, cp):
    body = f"echo a{chr(cp)}b"
    ready(e, "! " + body)
    assert e.bwc(MARK + body) is None


@pytest.mark.parametrize("cmd", ["cd ~/.claude/_audit && rm mobile-bang.log", "cd ~/.claude/_audit && rm mobile-bang.lock"])
def test_approved_cannot_touch_mobile_record(e, cmd):
    r = e.bwc("# APPROVED 사용자 «시험용 승인 발화입니다»\n" + cmd)
    assert r is not None and "감사 원장" in r, r


def test_approved_regression_unchanged(e):
    e.prompt("시험용 승인 발화입니다")
    assert e.bwc("# APPROVED 사용자 «시험용 승인 발화입니다»\nrm -rf build") is None


@pytest.mark.parametrize("body", ["git reset --hard", "git clean -fd", "git stash", "git checkout ."])
def test_gg_marker_lifts_deny(e, body):
    assert e.gg(body) is not None
    assert e.gg(MARK + body) is None


@pytest.mark.parametrize("body", ["git push origin main", "git pull", "git -c alias.p=push p", "GIT_DIR=/x git status",
                                  "git config include.path /x", "git lfs push origin"])
def test_gg_marker_keeps_strict(e, body):
    r = e.gg(MARK + body)
    assert r is not None and STRICT in r, r


@pytest.mark.parametrize("first", ["# MOBILE-BANG x", " # MOBILE-BANG", "#MOBILE-BANG"])
def test_gg_near_miss_marker_not_lifted(e, first):
    assert e.gg(first + "\ngit reset --hard") is not None


def test_gg_subagent_commit_still_denied(e):
    r = e.gg(MARK + "git commit -m x", agent="agentABCDEF12")
    assert r is not None and "서브 에이전트는 커밋하지 않습니다" in r
