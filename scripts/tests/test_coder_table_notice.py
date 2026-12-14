"""coder-table-notice.sh 시험: coder 가 반환 도구(SubagentHandback)를 부를 때 message 에 «돌려주기 전 확인 세 가지» 표가 없으면 한 번 거부하고 기록한다.

설계: intent/2026-12-14-coder-return-table-stop-notice.md 개정 1 성공 기준 1 ~ 7 · plan 2판 4 · 5절.
격리: 시험마다 새 임시 HOME + scripts 심볼릭 링크. 실제 _usage · _audit 는 건드리지 않는다.
실행: uv run --no-project --with pytest python -m pytest scripts/tests/test_coder_table_notice.py -q
"""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
HOOK = SCRIPTS / "coder-table-notice.sh"
TITLE = "돌려주기 전 확인 세 가지"
OMIT = object()


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    claude = h / ".claude"
    for d in ("_audit", "_usage", "agents", "_evolve"):
        (claude / d).mkdir(parents=True)
    (claude / "scripts").symlink_to(SCRIPTS)
    for r in ("coder", "qa"):
        (claude / "agents" / f"{r}.md").write_text(f"# {r}\n", encoding="utf-8")
    return h


NO_TABLE = "구현했습니다.\nRESULT: DONE"
WITH_TABLE = f"구현했습니다.\n\n### {TITLE}\n| 항목 | 시험 | 결과 |\n|---|---|---|\n| 1 | t | PASS |\nRESULT: DONE"


def pre_input(msg=NO_TABLE, role="coder", aid="a1b2c3", sid="sess1234abcd", tool="SubagentHandback"):
    d = {"session_id": sid, "hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": {"message": msg},
         "agent_id": aid, "agent_type": role}
    for k, v in (("tool_name", tool), ("agent_id", aid), ("agent_type", role)):
        if v is OMIT:
            del d[k]
    if msg is OMIT:
        del d["tool_input"]["message"]
    return json.dumps(d, ensure_ascii=False)


def run(cmd, home, stdin, env_extra=None):
    env = dict(os.environ, HOME=str(home), **(env_extra or {}))
    return subprocess.run(cmd, check=False, capture_output=True, text=True, env=env, cwd=str(SCRIPTS.parent), input=stdin, timeout=30)


def run_hook(home, stdin, env_extra=None):
    r = run(["bash", str(HOOK)], home, stdin, env_extra)
    assert r.returncode == 0, r.stderr
    return r.stdout


def denied(out):
    d = json.loads(out)
    h = d["hookSpecificOutput"]
    return list(d) == ["hookSpecificOutput"] and h["hookEventName"] == "PreToolUse" and h["permissionDecision"] == "deny"


def log_file(home):
    return home / ".claude/_usage/coder-table-notice.tsv"


def log_lines(home):
    f = log_file(home)
    return f.read_text(encoding="utf-8").splitlines() if f.exists() else []


def events(home):
    return [(ln.split("\t")[2], ln.split("\t")[3]) for ln in log_lines(home)]


def seed_log(home, content):
    log_file(home).write_text(content, encoding="utf-8")


# REF: intent 개정 1 성공 기준 1(안내)
@pytest.mark.parametrize("msg", [NO_TABLE, "요약\nRESULT: FAIL 2", "RESULT: BLOCKED 앞\n끝\nRESULT: DONE",
                                 "RESULT: NEEDS_CONTEXT 앞\nRESULT: DONE", "RESULT 줄 없음"])
def test_deny_once(home, msg):
    out = run_hook(home, pre_input(msg))
    assert denied(out)
    reason = json.loads(out)["hookSpecificOutput"]["permissionDecisionReason"]
    for part in (TITLE, "agents/coder.md", "다시 내십시오", "까닭을 표에 적습니다", "해당 없음", "한 번"):
        assert part in reason
    rows = [ln.split("\t") for ln in log_lines(home)]
    assert len(rows) == 1 and len(rows[0]) == 4 and rows[0][1:] == ["sess1234", "a1b2c3", "notified"]
    assert rows[0][0][:4].isdigit() and "T" in rows[0][0]


def test_reason_is_fixed(home):
    a = run_hook(home, pre_input("가\nRESULT: DONE", aid="id1"))
    b = run_hook(home, pre_input('"}}; injected «x» $(id)\nRESULT: DONE', aid="id2", sid="other-session"))
    assert a == b and "injected" not in b and "id2" not in b


# REF: intent 개정 1 성공 기준 2(보고마다 한 번) · plan 2판 4절 2번(LAST 로 가름)
@pytest.mark.parametrize("retry,event", [(WITH_TABLE, "resolved"), (NO_TABLE, "still-missing"),
                                         ("보고\nRESULT: BLOCKED 사유", "resolved"), ("보고\nRESULT: NEEDS_CONTEXT", "resolved")])
def test_retry_after_deny_passes_and_records(home, retry, event):
    assert denied(run_hook(home, pre_input()))
    assert run_hook(home, pre_input(retry)) == ""
    assert events(home) == [("a1b2c3", "notified"), ("a1b2c3", event)]


@pytest.mark.parametrize("retry", [WITH_TABLE, NO_TABLE])
def test_new_report_after_closed_notice_denied_again(home, retry):
    assert denied(run_hook(home, pre_input()))
    run_hook(home, pre_input(retry))
    assert denied(run_hook(home, pre_input("새 보고\nRESULT: DONE")))
    assert events(home)[-1] == ("a1b2c3", "notified") and len(events(home)) == 3


def test_six_calls_alternate(home):
    outs = [run_hook(home, pre_input()) for _ in range(6)]
    assert [o != "" and denied(o) for o in outs] == [True, False] * 3
    assert events(home) == [("a1b2c3", "notified"), ("a1b2c3", "still-missing")] * 3


def test_new_report_with_table_records_nothing(home):
    seed_log(home, "t\ts\ta1b2c3\tresolved\n")
    assert run_hook(home, pre_input(WITH_TABLE)) == ""
    assert run_hook(home, pre_input("보고\nRESULT: BLOCKED")) == ""
    assert log_lines(home) == ["t\ts\ta1b2c3\tresolved"]


@pytest.mark.parametrize("seed,deny", [("t\ts\ta1b2c3\tstill-missing\nt\ts\tother\tnotified\n", True),
                                       ("t\ts\ta1b2c3\tnotified\nt\ts\tother\tresolved\n", False),
                                       ("t\ts\ta1b2c3\tnotified\nt\ts\ta1b2c3x\tstill-missing\n", False)])
def test_other_id_last_line_does_not_affect(home, seed, deny):
    seed_log(home, seed)
    out = run_hook(home, pre_input())
    assert (out != "") is deny
    assert events(home)[-1] == ("a1b2c3", "notified" if deny else "still-missing")


def test_unreadable_log_no_deny(home):
    seed_log(home, "t\ts\tother\tnotified\n")
    log_file(home).chmod(0o200)
    try:
        if os.access(log_file(home), os.R_OK):
            pytest.skip("root 등 읽기 권한 우회 환경")
        assert run_hook(home, pre_input()) == ""
    finally:
        log_file(home).chmod(0o600)
    assert log_lines(home) == ["t\ts\tother\tnotified"]


def test_no_awk_with_log_no_deny(home, tmp_path):
    seed_log(home, "t\ts\tother\tnotified\n")
    fake = tmp_path / "bin"
    fake.mkdir()
    for n in ("bash", "cat", "tail", "grep", "sed", "cut", "tr", "date", "mkdir", "dirname", "readlink", "od", "jq"):
        p = shutil.which(n)
        if p:
            (fake / n).symlink_to(p)
    assert run_hook(home, pre_input(), {"PATH": str(fake)}) == ""
    assert log_lines(home) == ["t\ts\tother\tnotified"]


def test_retry_write_failure_silent(home):
    seed_log(home, "t\ts\ta1b2c3\tnotified\n")
    log_file(home).chmod(0o400)
    try:
        if os.access(log_file(home), os.W_OK):
            pytest.skip("root 등 쓰기 권한 우회 환경")
        assert run_hook(home, pre_input()) == ""
    finally:
        log_file(home).chmod(0o600)
    assert log_lines(home) == ["t\ts\ta1b2c3\tnotified"]


def test_reason_names_title_and_retry_rule(home):
    reason = json.loads(run_hook(home, pre_input()))["hookSpecificOutput"]["permissionDecisionReason"]
    assert reason.count(TITLE) >= 2 and "제목" in reason and "그대로" in reason
    assert "다시 내는 보고는 거부되지 않습니다" in reason


# WHY: 2026-12-14 공개 미러 게이트에 걸린 세션 이름 낱말을 일반 표현으로 바꿔 해시를 갱신
START_PARA_SHA = "c768f71529aeb01b0f760169d973757d7bf6534da7e25577a0d49caa74a8c4e3"
SENTENCE = (" 2026-12-14 3단계 채택: 표 위에 제목 «돌려주기 전 확인 세 가지» 를 그대로 적는다(보고 반환 앞 훅 "
            "`scripts/coder-table-notice.sh` 가 이 글자로 판정하고, 없으면 그 반환을 한 번 거부한다).")


def test_coder_md_sentence_appended():
    lines = (SCRIPTS.parent / "agents/coder.md").read_text(encoding="utf-8").splitlines()
    paras = [ln for ln in lines if ln.startswith("**돌려주기 전 확인 세 가지 (MANDATORY")]
    assert len(paras) == 1 and paras[0].endswith(SENTENCE)
    assert hashlib.sha256(paras[0][: -len(SENTENCE)].encode("utf-8")).hexdigest() == START_PARA_SHA


def test_other_id_denied_again(home):
    assert denied(run_hook(home, pre_input(aid="first")))
    assert denied(run_hook(home, pre_input(aid="second")))
    assert events(home) == [("first", "notified"), ("second", "notified")]


def test_still_missing_entry_is_not_prior(home):
    seed_log(home, "t\ts\ta1b2c3\tstill-missing\n")
    assert denied(run_hook(home, pre_input()))


@pytest.mark.parametrize("logged,aid,match", [
    ("a.c", "abc", False), ("a*", "aaa", False), ("[ab]", "a", False), ("abc", "a.c", False),
    ("a\\b", "a\\\\b", False), ("a\\\\b", "a\\b", False), ("0123", "123", False), ("1e3", "1000", False),
    ("a.c", "a.c", True), ("a\\b", "a\\b", True), ("[ab]*", "[ab]*", True)])
def test_prior_id_exact_match(home, logged, aid, match):
    seed_log(home, f"t\ts\t{logged}\tnotified\n")
    out = run_hook(home, pre_input(aid=aid))
    if match:
        assert out == "" and events(home)[-1] == (aid, "still-missing")
    else:
        assert denied(out) and events(home)[-1] == (aid, "notified")


@pytest.mark.parametrize("aid", ["", OMIT, None])
def test_no_id_no_deny_no_record(home, aid):
    seed_log(home, "t\ts\t\tnotified\n")
    assert run_hook(home, pre_input(aid=aid)) == ""
    assert log_lines(home) == ["t\ts\t\tnotified"]


# REF: intent 개정 1 성공 기준 3(안내하지 않는 경우)
@pytest.mark.parametrize("role", [OMIT, "", None])
def test_no_agent_type_is_main_call(home, role):
    assert run_hook(home, pre_input(role=role)) == ""
    assert log_lines(home) == []


@pytest.mark.parametrize("role,target", [("coder", True), ("coder-1-2", True), ("unit3-coder", True), ("coder2", True),
                                         ("Coder", False), ("codex", False), ("qa-coder", False), ("qa", False),
                                         ("security", False), ("general-purpose", False)])
def test_role_normalized(home, role, target):
    out = run_hook(home, pre_input(role=role))
    assert (out != "") is target and (len(log_lines(home)) == 1) is target


@pytest.mark.parametrize("role,target", [("coder", True), ("coder-1", False)])
def test_role_without_agents_dir(home, role, target):
    shutil.rmtree(home / ".claude/agents")
    assert (run_hook(home, pre_input(role=role)) != "") is target


@pytest.mark.parametrize("role,target", [("coder", True), ("coder-1-2", False)])
def test_role_alias_unreadable_exact_only(home, tmp_path, role, target):
    alone = tmp_path / "alone"
    alone.mkdir()
    shutil.copy(HOOK, alone / HOOK.name)
    r = run(["bash", str(alone / HOOK.name)], home, pre_input(role=role))
    assert r.returncode == 0 and r.stderr == "" and (r.stdout != "") is target


def test_table_present_skip(home):
    assert run_hook(home, pre_input(WITH_TABLE)) == ""
    assert log_lines(home) == []


@pytest.mark.parametrize("last", ["RESULT: BLOCKED 사유", "RESULT: NEEDS_CONTEXT 정보", "  RESULT = BLOCKED", "RESULT: DONE\nRESULT: NEEDS_CONTEXT"])
def test_blocked_or_needs_context_skip(home, last):
    assert run_hook(home, pre_input("보고\n" + last)) == ""
    assert log_lines(home) == []


@pytest.mark.parametrize("tool", ["Agent", "Bash", "SendMessage", "subagenthandback", "", OMIT])
def test_other_tool_skip(home, tool):
    assert run_hook(home, pre_input(tool=tool)) == ""
    assert log_lines(home) == []


@pytest.mark.parametrize("msg", [OMIT, "", None, 3, ["RESULT: DONE"], {"m": "RESULT: DONE"}])
def test_message_missing_or_not_string(home, msg):
    assert run_hook(home, pre_input(msg)) == ""
    assert log_lines(home) == []


@pytest.mark.parametrize("stdin", ["", "not json", "[]", "null", '{"tool_name": "SubagentHandback", "tool_input": "x", "agent_type": "coder", "agent_id": "a"}'])
def test_bad_input_silent(home, stdin):
    assert run_hook(home, stdin) == ""
    assert log_lines(home) == []


def test_no_jq_silent(home, tmp_path):
    fake = tmp_path / "bin"
    fake.mkdir()
    for n in ("bash", "cat", "tail", "grep", "sed", "cut", "tr", "date", "mkdir", "dirname", "readlink", "awk", "od"):
        p = shutil.which(n)
        if p:
            (fake / n).symlink_to(p)
    assert run_hook(home, pre_input(), {"PATH": str(fake)}) == "" and log_lines(home) == []


def test_log_symlink_not_followed(home, tmp_path):
    target = tmp_path / "target.txt"
    target.write_text("keep\n", encoding="utf-8")
    log_file(home).symlink_to(target)
    assert run_hook(home, pre_input()) == ""
    assert target.read_text(encoding="utf-8") == "keep\n"


def test_log_dir_symlink_not_followed(home, tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    shutil.rmtree(home / ".claude/_usage")
    (home / ".claude/_usage").symlink_to(real)
    assert run_hook(home, pre_input()) == ""
    assert list(real.iterdir()) == []


def test_log_not_regular_file_no_deny(home):
    log_file(home).mkdir()
    assert run_hook(home, pre_input()) == ""


def test_log_dir_unwritable_no_deny(home):
    d = home / ".claude/_usage"
    d.chmod(0o500)
    try:
        if os.access(d, os.W_OK):
            pytest.skip("root 등 쓰기 권한 우회 환경")
        assert run_hook(home, pre_input()) == ""
    finally:
        d.chmod(0o700)
    assert log_lines(home) == []


# REF: intent 개정 1 성공 기준 4(기록 칸 · 정리 · 모드 · 끝줄 보호)
def test_log_fields_sanitized_and_no_text(home):
    run_hook(home, pre_input("비밀글 SECRET\nRESULT: DONE", aid="id\twith\ttabs\nnl" + "z" * 100, sid="s\tsession-long"))
    lines = log_lines(home)
    assert len(lines) == 1
    cols = lines[0].split("\t")
    assert len(cols) == 4 and cols[1] == "ssession" and len(cols[2]) == 64
    raw = log_file(home).read_text(encoding="utf-8")
    assert "SECRET" not in raw and str(home) not in raw and "/" not in raw
    assert log_file(home).stat().st_mode & 0o777 == 0o600


def test_appends_existing_log(home):
    seed_log(home, "old\tline\tx\tnotified\n")
    run_hook(home, pre_input())
    assert log_lines(home)[0] == "old\tline\tx\tnotified" and len(log_lines(home)) == 2


def test_log_without_trailing_newline(home):
    seed_log(home, "t\ts\tzzz999\tnotified")
    run_hook(home, pre_input())
    rows = [ln.split("\t") for ln in log_lines(home)]
    assert rows[0] == ["t", "s", "zzz999", "notified"]
    assert len(rows) == 2 and len(rows[1]) == 4 and rows[1][2:] == ["a1b2c3", "notified"]


# REF: plan 2판 1절 산출물 2(배선) · intent 개정 1 성공 기준 6 · 7(종료 이벤트 무관 · 차단 대장과 분리)
def settings():
    return json.loads((SCRIPTS.parent / "settings.json").read_text(encoding="utf-8"))


def notice_command():
    groups = [g for g in settings()["hooks"]["PreToolUse"] if g.get("matcher") == "SubagentHandback"]
    assert len(groups) == 1 and len(groups[0]["hooks"]) == 1
    h = groups[0]["hooks"][0]
    assert h["type"] == "command" and h["timeout"] == 15
    return h["command"]


def test_settings_wiring():
    cmd = notice_command()
    assert "--log-only coder-table-notice --" in cmd and cmd.endswith("bash $HOME/.claude/scripts/coder-table-notice.sh")
    stop = json.dumps(settings()["hooks"]["SubagentStop"])
    assert "coder-table-notice" not in stop
    sib = next(h["command"] for g in settings()["hooks"]["SubagentStop"] for h in g["hooks"] if "t41-subagent-stop.sh" in h["command"])
    assert cmd == sib.replace("t41-subagent-stop", "coder-table-notice")


def test_wrapped_command_passes_deny_and_skips_deny_ledger(home):
    r = run(["bash", "-c", notice_command()], home, pre_input())
    assert r.returncode == 0, r.stderr
    assert denied(r.stdout) and r.stdout == run_hook(home, pre_input(aid="direct"))
    assert not (home / ".claude/_audit/hook-deny.tsv").exists()
