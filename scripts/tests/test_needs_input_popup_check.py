"""needs_input_popup_check.py 시험. 실행: uv run -q --with pytest python -m pytest scripts/tests/test_needs_input_popup_check.py"""
import json
import pathlib
import subprocess
import sys

import pytest

SCRIPT = pathlib.Path(__file__).resolve().parents[1] / "needs_input_popup_check.py"
CONFIRM = "[결정 팝업 확인] 답을 받았습니다"
NI = "요약입니다.\nneeds input: 어느 판을 기준으로 할지 골라 주십시오"


def user(text):
    return {"type": "user", "message": {"role": "user", "content": text}}


def use(uid):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": uid, "name": "mcp__decision-popup__ask", "input": {}}]}}


def ask_use(uid):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": uid, "name": "AskUserQuestion", "input": {}}]}}


def result(uid, text="ok", is_error=False):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": uid, "content": text, "is_error": is_error}]}}


def run(tmp_path, entries, text=NI, **extra):
    tp = tmp_path / "t.jsonl"
    if entries is not None:
        tp.write_text("\n".join(e if isinstance(e, str) else json.dumps(e, ensure_ascii=False) for e in entries) + "\n",
                      encoding="utf-8")
    data = {"hook_event_name": "Stop", "transcript_path": str(tp), "last_assistant_message": text, **extra}
    p = subprocess.run([sys.executable, "-I", str(SCRIPT)], input=json.dumps(data), capture_output=True, text=True,
                       timeout=20, check=False)
    assert p.returncode == 0
    return p.stdout.strip()


def is_block(out):
    return json.loads(out)["decision"] == "block"


def test_no_needs_input_passes(tmp_path):
    assert run(tmp_path, [user("hi")], text="완료했습니다.") == ""


def test_needs_input_without_popup_blocks(tmp_path):
    assert is_block(run(tmp_path, [user("hi")]))


def test_not_decision_marker_passes(tmp_path):
    assert run(tmp_path, [user("hi")], text="needs input: 접근 권한 승인 부탁드립니다 (결정 아님)") == ""


def test_popup_this_turn_passes(tmp_path):
    assert run(tmp_path, [user(CONFIRM), user("다음"), use("a"), result("a")]) == ""


def test_open_popup_from_earlier_turn_without_confirm_passes(tmp_path):
    assert run(tmp_path, [user("작업"), use("a"), result("a")]) == ""


def test_popup_before_last_confirm_blocks(tmp_path):
    assert is_block(run(tmp_path, [use("a"), result("a"), user(CONFIRM), user("다음")]))


def test_failed_popup_not_a_basis(tmp_path):
    assert is_block(run(tmp_path, [user(CONFIRM), use("a"), result("a", "입력 오류: label")]))
    assert is_block(run(tmp_path, [user(CONFIRM), use("a"), result("a", "boom", is_error=True)]))


def test_ask_user_question_success_is_a_basis_in_mobile_mode(tmp_path):
    assert run(tmp_path, [user(CONFIRM), ask_use("a"), result("a")]) == ""


def test_failed_ask_user_question_not_a_basis(tmp_path):
    assert is_block(run(tmp_path, [user(CONFIRM), ask_use("a"), result("a", "boom", is_error=True)]))


def test_tool_use_without_result_yet_passes(tmp_path):
    assert run(tmp_path, [user(CONFIRM), use("a")]) == ""


def test_needs_input_inside_code_fence_ignored(tmp_path):
    assert run(tmp_path, [user("hi")], text="예시\n```\nneeds input: x\n```\n끝") == ""


def test_bold_form_is_target(tmp_path):
    assert is_block(run(tmp_path, [user("hi")], text="**needs input:** 골라 주십시오"))
    assert is_block(run(tmp_path, [user("hi")], text="  Needs Input: 골라 주십시오"))


def test_missing_or_broken_transcript_passes(tmp_path):
    assert run(tmp_path, None) == ""
    assert run(tmp_path, ["{not json", "[1,2]", "\x00garbage"]) == ""
    assert is_block(run(tmp_path, ["{not json", user("hi")]))


def test_stop_hook_active_passes(tmp_path):
    assert run(tmp_path, [user("hi")], stop_hook_active=True) == ""


def test_subagent_stop_passes(tmp_path):
    assert run(tmp_path, [user("hi")], hook_event_name="SubagentStop") == ""


def test_all_targets_need_marker(tmp_path):
    text = "needs input: a (결정 아님)\nneeds input: 고르십시오"
    assert is_block(run(tmp_path, [user("hi")], text=text))


def form_use(uid):
    return {"type": "assistant", "message": {"role": "assistant", "content": [
        {"type": "tool_use", "id": uid, "name": "mcp__decision-popup__form", "input": {}}]}}


def summary(text, flag=True):
    # WHY: 2026-12-28 구현 명세에 적힌 실제 압축 요약 줄의 칸 모양(본문은 가짜 글)
    entry = {"type": "user", "isVisibleInTranscriptOnly": True, "turnOrigin": "system",
             "message": {"role": "user", "content": "이전 대화 요약: 앞서 " + text + " 를 받았습니다"}}
    if flag is not None:
        entry["isCompactSummary"] = flag
    return entry


def answer(text=CONFIRM):
    return {**user(text), "turnOrigin": "system", "origin": {"kind": "plugin", "name": "decision-popup"}}


def test_compact_summary_quoting_confirm_is_not_a_boundary(tmp_path):
    assert run(tmp_path, [user("hi"), use("a"), result("a"), summary(CONFIRM)]) == ""
    assert run(tmp_path, [user("hi"), use("a"), result("a"), summary(CONFIRM), summary(CONFIRM)]) == ""
    assert run(tmp_path, [user("hi"), use("a"), summary(CONFIRM), result("a")]) == ""
    listed = summary(CONFIRM)
    listed["message"]["content"] = [{"type": "text", "text": listed["message"]["content"]}]
    assert run(tmp_path, [user("hi"), use("a"), result("a"), listed]) == ""


def test_real_answer_stays_a_boundary_before_compact_summary(tmp_path):
    assert is_block(run(tmp_path, [user("hi"), use("a"), result("a"), answer(), summary(CONFIRM)]))


@pytest.mark.parametrize("flag", [False, None])
def test_summary_without_true_flag_counts_as_answer(tmp_path, flag):
    assert is_block(run(tmp_path, [user("hi"), use("a"), result("a"), summary(CONFIRM, flag)]))


def test_compact_summary_alone_is_not_a_basis(tmp_path):
    assert is_block(run(tmp_path, [summary(CONFIRM)]))


def test_compact_summary_quoting_form_confirm_is_not_a_boundary(tmp_path):
    assert run(tmp_path, [user("hi"), form_use("f"), result("f"), summary("[양식 팝업 확인]")]) == ""


def test_form_tool_is_a_basis_and_form_confirm_is_a_boundary(tmp_path):
    # REF: 양식 화면 도구(2026-12-08, intent/2026-12-08-decision-popup-tabs-form-screen.md)도 팝업 근거이고 그 답은 확인 머리다
    assert run(tmp_path, [user("hi"), form_use("f"), result("f")]) == ""
    assert run(tmp_path, [user("hi"), form_use("f")]) == ""
    assert is_block(run(tmp_path, [user("hi"), form_use("f"), result("f", "양식 팝업 입력 오류: x")]))
    assert is_block(run(tmp_path, [form_use("f"), result("f"), user("[양식 팝업 확인] 설정\n- 누른 버튼: 확인")]))
