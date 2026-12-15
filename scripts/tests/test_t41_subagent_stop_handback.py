"""t41-subagent-stop.sh 의 판정 글 선택 시험: SubagentHandback 반환 도구 글을 읽되 종전 꼴(반환 도구 없음)은 바꾸지 않는다(2026-12-02).

격리: test_t41_chain.py 와 같은 방식(시험마다 새 임시 HOME + scripts 심볼릭 링크).
실행: uv run --no-project --with pytest python -m pytest scripts/tests/test_t41_subagent_stop_handback.py -q
"""

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
HOOK = SCRIPTS / "t41-subagent-stop.sh"


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    claude = h / ".claude"
    for d in ("_audit", "_usage", "agents", "_evolve"):
        (claude / d).mkdir(parents=True)
    (claude / "scripts").symlink_to(SCRIPTS)
    for r in ("coder", "qa"):
        (claude / "agents" / f"{r}.md").write_text(f"# {r}\n", encoding="utf-8")
    (claude / "_audit" / "history.md").write_text("# history\n", encoding="utf-8")
    return h


def text(t):
    return {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": t}]}}


def handback(msg, name="SubagentHandback"):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": "toolu_1", "name": name, "input": {"message": msg}}]}}


USER_RESULT = {"type": "user", "message": {"role": "user", "content": [
    {"type": "tool_result", "tool_use_id": "toolu_1", "content": "ok"}]}}
USER_GO = {"type": "user", "message": {"role": "user", "content": "go"}}


def run_hook(home, tmp_path, entries, raw_lines=None):
    tp = tmp_path / "agent-x.jsonl"
    lines = [json.dumps(e, ensure_ascii=False) for e in entries] + (raw_lines or [])
    tp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    env = dict(os.environ, HOME=str(home))
    r = subprocess.run(["bash", str(HOOK)], check=False, capture_output=True, text=True, env=env,
                       cwd=str(SCRIPTS.parent),
                       input=json.dumps({"hook_event_name": "SubagentStop", "agent_type": "qa",
                                         "agent_transcript_path": str(tp)}))
    assert r.returncode == 0, r.stderr
    hist = (home / ".claude/_audit/history.md").read_text(encoding="utf-8").splitlines()
    return [ln for ln in hist if "T41:" in ln]


T, H = text, handback

CASES = [
    ("a_old_done_then_fail_text", [T("RESULT: DONE"), T("FAIL 사유")], True),
    ("b_old_fail_then_plain_closing", [T("RESULT: FAIL 1"), T("마무리 말")], False),
    ("c_old_last_result_fail", [T("중간"), T("요약\nRESULT: FAIL 2")], True),
    ("d_old_result_done_with_leading_fail", [T("FAIL 문제 있었음\nRESULT: DONE")], False),
    ("e_old_zero_fail_excluded", [T("FAIL 0건")], False),
    ("e2_old_text_fail_recorded", [T("요약\nRESULT: FAIL 검증 실패\n끝")], True),
    ("f_h_only_fail", [H("요약\nRESULT: FAIL 2")], True),
    ("g_h_pass", [H("요약\nRESULT: PASS")], False),
    ("h_earlier_text_fail_h_done", [T("RESULT: FAIL 1"), H("RESULT: DONE")], False),
    ("i_h_blocked_then_plain_text", [H("보고\nRESULT: BLOCKED 사유"), USER_RESULT, T("보고했습니다.")], True),
    ("j_h_fail_then_text_pass", [H("보고\nRESULT: FAIL 1"), USER_RESULT, T("정정\nRESULT: PASS")], False),
    ("k_h_pass_then_text_fail", [H("보고\nRESULT: PASS"), USER_RESULT, T("정정\nRESULT: FAIL 3")], True),
    ("l1_two_h_fail_then_pass", [H("RESULT: FAIL 1"), USER_RESULT, H("RESULT: PASS")], False),
    ("l2_two_h_pass_then_fail", [H("RESULT: PASS"), USER_RESULT, H("RESULT: FAIL 4")], True),
    ("m_earlier_text_fail_h_without_signal", [T("RESULT: FAIL 1"), H("요약만 있는 보고")], False),
    ("n_h_without_result_line_but_strong_signal", [H("보고\nBLOCKED 사유")], True),
    ("n2_h_zero_fail_excluded", [H("보고\nFAIL 0건")], False),
    ("o_h_fail_then_whitespace_text", [H("RESULT: FAIL 5"), T("  \n ")], True),
    ("p_message_not_string", [H({"a": "RESULT: FAIL 1"}), H(["RESULT: FAIL 1"]), H(None)], False),
    ("q_other_tool_name", [H("RESULT: FAIL 1", name="Other")], False),
    ("r_whitespace_h_falls_back_to_text", [T("RESULT: FAIL 6"), H("   \n  ")], True),
    ("s_no_candidates", [USER_RESULT], False),
]


@pytest.mark.parametrize("name,entries,expect", CASES, ids=[c[0] for c in CASES])
def test_selection(home, tmp_path, name, entries, expect):
    t41 = run_hook(home, tmp_path, [USER_GO, *entries])
    assert (len(t41) == 1) is expect, t41


def test_broken_lines_mixed(home, tmp_path):
    t41 = run_hook(home, tmp_path, [USER_GO], raw_lines=["{broken", json.dumps(H("RESULT: FAIL 7")), "garbage"])
    assert len(t41) == 1 and "RESULT: FAIL 7" in t41[0]


def test_huge_handback_finishes_in_time(home, tmp_path):
    big = "x\n" * 3_000_000 + "RESULT: FAIL 9"
    t0 = time.monotonic()
    t41 = run_hook(home, tmp_path, [USER_GO, H(big), USER_RESULT])
    assert time.monotonic() - t0 < 10
    assert len(t41) == 1 and "RESULT: FAIL 9" in t41[0]


# WHY: CT-039(2026-12-15) the final report line can reach the transcript after the hook starts (observed lag < 0.5 s).
def run_hook_late(home, tmp_path, entries, late, payload=None, path=None):
    tp = tmp_path / "agent-x.jsonl"
    tp.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in entries), encoding="utf-8")
    env = dict(os.environ, HOME=str(home), **({"PATH": path} if path else {}))
    payload = payload or {"hook_event_name": "SubagentStop", "agent_type": "qa", "agent_transcript_path": str(tp)}
    t0 = time.monotonic()
    p = subprocess.Popen(["bash", str(HOOK)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         text=True, env=env, cwd=str(SCRIPTS.parent))
    p.stdin.write(json.dumps(payload))
    p.stdin.close()
    if late is not None:
        time.sleep(0.5)
        with tp.open("a", encoding="utf-8") as f:
            f.write(json.dumps(late, ensure_ascii=False) + "\n")
    rc = p.wait(timeout=30)
    dt = time.monotonic() - t0
    hist = (home / ".claude/_audit/history.md").read_text(encoding="utf-8").splitlines()
    return rc, dt, [ln for ln in hist if "T41:" in ln]


def test_late_fail_report_is_recorded(home, tmp_path):
    rc, dt, t41 = run_hook_late(home, tmp_path, [USER_GO, T("중간 경과")], H("요약\nRESULT: FAIL 늦게 쓰인 보고"))
    assert rc == 0
    assert len(t41) == 1 and "RESULT: FAIL 늦게 쓰인 보고" in t41[0], t41
    assert dt >= 2, dt


def test_resumed_agent_old_fail_not_rerecorded(home, tmp_path):
    rc, _, t41 = run_hook_late(home, tmp_path, [USER_GO, H("RESULT: FAIL 앞 회차"), USER_RESULT, USER_GO],
                               H("RESULT: PASS"))
    assert rc == 0 and t41 == [], t41


def test_missing_transcript_does_not_wait(home, tmp_path):
    rc, dt, t41 = run_hook_late(home, tmp_path, [], None, payload={
        "hook_event_name": "SubagentStop", "agent_type": "qa", "agent_transcript_path": str(tmp_path / "none.jsonl")})
    assert rc == 0 and t41 == [] and dt < 1, dt


def test_empty_input_does_not_wait(home):
    t0 = time.monotonic()
    r = subprocess.run(["bash", str(HOOK)], input="", capture_output=True, text=True,
                       env=dict(os.environ, HOME=str(home)), cwd=str(SCRIPTS.parent), check=False)
    assert r.returncode == 0 and time.monotonic() - t0 < 1


def test_no_jq_does_not_wait(home, tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    for c in ("cat", "sleep"):
        (b / c).symlink_to(f"/bin/{c}")
    tp = tmp_path / "agent-x.jsonl"
    tp.write_text(json.dumps(H("RESULT: FAIL 1")) + "\n", encoding="utf-8")
    t0 = time.monotonic()
    r = subprocess.run(["/bin/bash", str(HOOK)], capture_output=True, text=True, check=False,
                       env=dict(os.environ, HOME=str(home), PATH=str(b)), cwd=str(SCRIPTS.parent),
                       input=json.dumps({"agent_type": "qa", "agent_transcript_path": str(tp)}))
    assert r.returncode == 0 and time.monotonic() - t0 < 1


def test_failing_sleep_still_reads_and_records(home, tmp_path):
    b = tmp_path / "bin"
    b.mkdir()
    (b / "sleep").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
    (b / "sleep").chmod(0o755)
    rc, _, t41 = run_hook_late(home, tmp_path, [USER_GO, H("RESULT: FAIL 잠 실패")], None,
                               path=f"{b}:{os.environ['PATH']}")
    assert rc == 0 and len(t41) == 1 and "RESULT: FAIL 잠 실패" in t41[0], t41
