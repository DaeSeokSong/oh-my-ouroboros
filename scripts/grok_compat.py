"""grok_compat.py — Grok 이 이어받은 세션의 도구 이름과 대화 기록을 Claude 꼴로 옮기는 공용 모듈

  의뢰서: intent/2026-12-06-grok-session-gate-compat.md
  쓰는 곳: plan-confirm-gate.py · external-model-gate.py · agent-type-gate.py · agent-prompt-gate.py (이름 표는 이 파일에만 둔다)
  계약
  · claude_name(name) -> 표에 있는 Grok 이름이면 Claude 이름, 아니면 받은 값 그대로.
  · claude_entries(path, limit_bytes=None) -> (항목 목록, 잘림 여부) 또는 None.
    path 가 Grok 기록(updates.jsonl)이면 Claude 대화 기록과 같은 뜻의 항목(dict) 목록을 기록 순서대로 돌려준다.
    Grok 기록이 아니면 None 이라 부르는 쪽은 종전 경로로 Claude 기록을 읽는다. limit_bytes 를 주면 끝에서 그만큼만 읽는다.
  · is_grok_record(path) -> 형식 판별(아래). input_truncated(훅 입력) -> 잘린 입력인가.
  · must_confirm(이름, 훅 입력) -> 확정 없이 통과시킬 수 없는 Grok 호출인가(잘린 입력 · resume_from 이 있는 spawn_subagent).
  · write_input(이름, 훅 입력, tool_input) -> Grok 쓰기 호출의 상대 경로를 workspaceRoot 기준으로 푼 입력, 기준을 믿을 수 없으면 None.
  · 표준 라이브러리만 쓴다. 훅은 시스템 python3 3.10 으로 돈다.

■ 형식 판별
  첫 번째로 읽히는 JSON 줄에 최상위 method(문자열)와 params.update.sessionUpdate(문자열)가 있으면 Grok 기록이다. 도구 이름은 보지 않는다.

■ Grok 기록 줄 → Claude 항목 (실측: 2026-12-06, 이 서버 ~/.grok/sessions 아래 세션 기록 전부를 읽기만 함)
  · user_message_chunk 중 content._meta.bash_command 가 있는 것(사용자가 «!» 로 직접 돌린 셸) → 옮기지 않는다. 그 턴의 tool_call 과
    turn_completed 도 옮기지 않는다. Claude 의 «<bash-input>» 항목이 사람 글 · 턴 시작으로 세지지 않는 것과 같다.
  · 그 밖의 user_message_chunk 는 허용 목록으로 가른다(is_human_chunk). 사람 글 → type=user · origin.kind=human 항목.
    사람 글이 아닌 것(감시 종료 알림 · 다른 에이전트가 보낸 메시지 · 모르는 _meta 가 붙은 조각 등) → origin.kind=task-notification 항목.
    Claude 의 작업 알림과 같이 새 턴의 시작이지만 사람 글이 아니다.
    같은 promptIndex(정수)의 이어진 조각은 한 글로 잇고, 그중 하나라도 사람 글이 아니면 이은 글 전체를 사람 글이 아닌 것으로 본다.
  · agent_message_chunk → type=assistant 텍스트 항목. 다른 항목 없이 이어진 조각은 한 글로 잇는다. agent_thought_chunk 는 옮기지 않는다.
  · tool_call → type=assistant 의 tool_use 블록(id=toolCallId, name=claude_name(title), input=rawInput).
    WHY: 실측(2026-12-06, tool_call 629건)에서 title 과 _meta["x.ai/tool"].name 은 603건이 같았다. 다른 26건은 모두 «!» 셸 턴의
    «Execute `…`» 이라 옮기지 않는다. 둘이 어긋나면 선택 창 답의 묶음 검사가 실패해 확정이 되지 않는 쪽으로 틀린다.
  · tool_call_update(status=completed, rawOutput.type=AskUserQuestion)의 답 → type=user 의 tool_result + toolUseResult.
    answers[] 의 question · options · picked · typed 를 Claude 의 questions · answers · response 로 옮긴다(_ask_result).
    답이 없고 메시지가 «User declined to answer» 로 시작하는 거절 → Esc 중단 항목(Claude 에서 선택 창을 Esc 로 닫은 것과 같다).
  · turn_completed: 옮긴 목록의 마지막 항목이 assistant 일 때만 그 항목의 message.stop_reason 에 stop_reason 을 적는다(마지막이 user 항목이면
    적지 않는다. 끝난 턴의 마지막 main 글만 최종 보고 줄을 보는 Claude 규칙과 같다). «cancelled»(Ctrl-C 등 사용자 취소,
    실측 _meta.cancelTrigger=ctrl_c)는 Esc 중단 항목을 더한다.
  · 그 밖(hook_execution · hook_annotation · 다른 tool_call_update · 기억 정리 알림 등)은 옮기지 않는다. Claude 의 도구 결과처럼 판정에 쓰이지 않는다.
REF: intent/2026-12-06-grok-session-gate-compat.md
"""
from __future__ import annotations

import json
import os

# REF: Grok 도구 정의(~/.grok/sessions/<세션>/tool_definitions.json, 2026-12-04 판)와 Claude Code 도구 이름의 대응. 확인된 것만 싣는다.
# NEVER: 대응이 확인되지 않은 Grok 도구(image_gen · use_tool · send_feedback · enter_plan_mode 등)를 표에 지어 넣지 않는다.
GROK_TO_CLAUDE = {
    "write": "Write",
    "search_replace": "Edit",
    "run_terminal_command": "Bash",
    "spawn_subagent": "Agent",
    "monitor": "Monitor",
    "ask_user_question": "AskUserQuestion",
    "get_command_or_subagent_output": "TaskOutput",
    "kill_command_or_subagent": "TaskStop",
    "todo_write": "TodoWrite",
    "read_file": "Read",
    "grep": "Grep",
    "list_dir": "Glob",
    "web_fetch": "WebFetch",
    "search_tool": "ToolSearch",
    "scheduler_create": "CronCreate",
    "scheduler_delete": "CronDelete",
    "workflow": "Workflow",
}
DECLINED = "User declined to answer"
INTERRUPT_TEXT = "[Request interrupted by user]"
INTERRUPT_TOOL_TEXT = "[Request interrupted by user for tool use]"
AGENT_MESSAGE_HEAD = "[Message authored by another agent"
# WHY: 실측(2026-12-06, Grok 기록 27개)에서 첫 줄이 곧 형식 판별 줄이었다. 50 은 plan-confirm-gate.py session_started() 의 머리 50줄과 같은 상한이다.
HEAD_LINES = 50
# WHY: 사람 글 허용 조건의 근거. 실측(2026-12-06, Grok 1.0.100, 이 서버 Grok 기록 27개)에서 user_message_chunk 118건 중 «!» 셸 26건을 뺀
# 92건에서 사람이 친 80건은 모두 update._meta 키가 정확히 {modelId, promptIndex}(promptIndex 정수)이고 content._meta 가 없었다.
# 나머지 12건은 Grok 이 넣은 글(syntheticPrompt · hideFromScrollback 이 더 붙음)이었다. 셸 26건은 promptIndex 가 없었다. 실행 파일에는 다른 에이전트가
# 보내는 메시지 표지(sentByAgentId · sentByAgentName · displayAsCron · displayAsSkill)도 있어, 모르는 키가 하나라도 붙으면 사람 글로 보지 않는다.
HUMAN_META_KEYS = frozenset(("modelId", "promptIndex"))


def claude_name(name):
    return GROK_TO_CLAUDE.get(name, name) if isinstance(name, str) else name


def _update(d):
    p = d.get("params") if isinstance(d, dict) and isinstance(d.get("method"), str) else None
    u = p.get("update") if isinstance(p, dict) else None
    return u if isinstance(u, dict) and isinstance(u.get("sessionUpdate"), str) else None


def is_grok_record(path) -> bool:
    with open(path, "rb") as fh:
        for _ in range(HEAD_LINES):
            raw = fh.readline()
            if not raw:
                break
            try:
                d = json.loads(raw)
            except ValueError:
                continue
            return _update(d) is not None
    return False


def _dict(v):
    return v if isinstance(v, dict) else {}


def _interrupt(mid: str, text: str) -> dict:
    return {"type": "user", "interruptedMessageId": mid, "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def _ask_result(answers) -> dict:
    # WHY: plan-confirm-gate.py 의 ask_verdict() 와 external-model-gate.py 의 last_user_message() 가 Claude 선택 창 답과 같은 판정을 하게 옮긴다.
    # 고른 라벨 하나 → answers[질문]=라벨. 여럿 고름 → «, » 로 이은 글을 단일 선택 질문의 답으로 넘겨 라벨이 아닌 답(직접 입력과 같은 소멸)이 된다.
    # Grok 1.0.100 실행 파일의 질문 구조에는 multiSelect 가 있으나 실측 기록(2026-12-07, ask_user_question 호출 8건 · 질문 10개)의 rawInput 에는 그 칸이 없었고
    # 여러 개 고른 답 사례도 없어 그 모양을 확인하지 못했다. 모르는 모양은 확정으로 인정하지 않는다.
    # 직접 입력(typed)은 고른 것이 없으면 answers 에, 언제나 response 에도 넣는다(Claude 는 response · notes 가 있으면 직접 입력이 섞인 답으로 본다).
    # 답 목록의 모양 자체를 모르면 answers=None(Claude 쪽 answers 가 dict 가 아닐 때와 같이 부여도 소멸도 아니다).
    unknown = {"questions": [], "answers": None}
    if not isinstance(answers, list):
        return unknown
    questions, picks, typed_all, seen = [], {}, [], set()
    for a in answers:
        a = _dict(a)
        q, opts, picked, typed = a.get("question"), a.get("options") or [], a.get("picked") or [], a.get("typed")
        if (not isinstance(q, str) or q in seen or not isinstance(opts, list) or not isinstance(picked, list)
                or not all(isinstance(p, str) for p in picked) or not (typed is None or isinstance(typed, str))):
            return unknown
        seen.add(q)
        labels = [o if isinstance(o, str) else o.get("label") for o in opts if isinstance(o, str) or isinstance(_dict(o).get("label"), str)]
        questions.append({"question": q, "options": [{"label": lb} for lb in labels], "multiSelect": False})
        typed = (typed or "").strip()
        if picked:
            picks[q] = ", ".join(picked)
        elif typed:
            picks[q] = typed
        if typed:
            typed_all.append(typed)
    return {"questions": questions, "answers": picks, "response": "\n".join(typed_all)}


def is_human_chunk(u: dict) -> bool:
    content, meta = _dict(u.get("content")), _dict(u.get("_meta"))
    pi = meta.get("promptIndex")
    # WHY: 다른 에이전트 메시지 표지는 앞에 공백 · BOM 이 붙거나 본문 뒤쪽에 있어도 사람 글로 보지 않는다(2026-12-07 재검수). 쪼개진 조각은 _entries() 가 이은 글로 다시 본다.
    return (set(meta) == HUMAN_META_KEYS and isinstance(pi, int) and not isinstance(pi, bool) and not content.get("_meta")
            and content.get("type") == "text" and isinstance(content.get("text"), str)
            and AGENT_MESSAGE_HEAD not in content["text"])


def input_truncated(inp) -> bool:
    # REF: Grok 문서 docs/user-guide/10-hooks.md «Input»(1.0.100 판 446 · 464행): 128KiB 를 넘는 도구 입력은 긴 문자열 끝을 잘라 넘기고
    # toolInputTruncated 를 단다(camelCase 만). 문자열을 검사하는 훅은 이 칸이 false 가 아니면 거부해야 한다. 칸이 없으면 Claude 입력이다.
    return isinstance(inp, dict) and "toolInputTruncated" in inp and inp["toolInputTruncated"] is not False


def must_confirm(name, inp) -> bool:
    # WHY: 확정 없이 통과시킬 수 없는 Grok 호출. 잘린 입력(input_truncated)과 이전 하위 에이전트를 이어 받는 spawn_subagent(resume_from,
    # Grok 도구 정의 2026-12-04 판)다. 이어 받은 하위 에이전트는 새 소집의 종류만으로 읽기 전용인지 알 수 없다. Claude 이름에는 해당하지 않는다.
    ti = inp.get("tool_input") if isinstance(inp, dict) else None
    resumes = name == "spawn_subagent" and isinstance(ti, dict) and ti.get("resume_from") not in (None, "")
    return input_truncated(inp) or resumes


def write_input(name, inp, ti):
    # WHY: Grok 의 write · search_replace 경로는 «작업 공간 기준 상대 경로 또는 절대 경로»(Grok 도구 정의 2026-12-04 판)라, 상대 경로는
    # 훅 입력의 workspaceRoot 기준으로 푼 입력을 돌려준다. workspaceRoot 가 있는데 절대 경로 문자열이 아니면 None(기준을 믿을 수 없음).
    # workspaceRoot 가 없거나 Claude 이름이면 받은 입력 그대로다(종전처럼 cwd 기준).
    p = ti.get("file_path") if GROK_TO_CLAUDE.get(name) in ("Write", "Edit") else None
    if not isinstance(p, str) or not p or os.path.isabs(os.path.expanduser(p)) or "workspaceRoot" not in inp:
        return ti
    ws = inp["workspaceRoot"]
    return {**ti, "file_path": os.path.join(ws, p)} if isinstance(ws, str) and os.path.isabs(ws) else None


def _entries(lines) -> list:
    out: list = []
    # WHY: 조각을 모았다가 끝에 한 번 잇는다. «+=» 로 이으면 조각 수의 제곱 시간이 들고(2026-12-07 재검수 실측: 4자 조각 25만 개 24.7초),
    # Grok 은 시간 제한을 넘긴 훅의 호출을 통과시킨다(Grok 문서 docs/user-guide/10-hooks.md 247행).
    parts: dict = {}
    text_entry = None
    user_entry, user_key = None, None
    bash_turn = False
    for raw in lines:
        try:
            u = _update(json.loads(raw))
        except ValueError:
            continue
        if u is None:
            continue
        kind = u["sessionUpdate"]
        content = _dict(u.get("content"))
        if kind == "user_message_chunk":
            text_entry = None
            if "bash_command" in _dict(content.get("_meta")):
                bash_turn, user_entry = True, None
                continue
            bash_turn = False
            human = is_human_chunk(u)
            text = content.get("text") if content.get("type") == "text" and isinstance(content.get("text"), str) else ""
            key = _dict(u.get("_meta")).get("promptIndex")
            key = key if isinstance(key, int) and not isinstance(key, bool) else None
            if user_entry is not None and out and out[-1] is user_entry and key is not None and key == user_key:
                parts[id(user_entry)].append(text)
                if not human:
                    user_entry["origin"] = {"kind": "task-notification"}
                continue
            # NEVER: 사람 글 항목에 turnOrigin 을 넣지 않는다. Claude 기록에 없는 값이고, 읽는 곳(plan-confirm-gate.py is_turn_start · human_text)은 origin 만으로 같은 판정을 한다.
            user_entry, user_key = {"type": "user", "origin": {"kind": "human" if human else "task-notification"},
                                    "message": {"role": "user", "content": ""}}, key
            parts[id(user_entry)] = [text]
            out.append(user_entry)
        elif kind == "agent_message_chunk" and not bash_turn:
            text = content.get("text") if isinstance(content.get("text"), str) else ""
            if text_entry is not None and out and out[-1] is text_entry:
                parts[id(text_entry)].append(text)
                continue
            text_entry = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": ""}]}}
            parts[id(text_entry)] = [text]
            out.append(text_entry)
        elif kind == "tool_call" and not bash_turn:
            tid = u.get("toolCallId")
            if isinstance(tid, str) and tid:
                out.append({"type": "assistant", "message": {"role": "assistant", "content": [
                    {"type": "tool_use", "id": tid, "name": claude_name(u.get("title")), "input": _dict(u.get("rawInput"))}]}})
        elif kind == "tool_call_update" and u.get("status") == "completed" and _dict(u.get("rawOutput")).get("type") == "AskUserQuestion":
            tid = u.get("toolCallId")
            ua = _dict(_dict(u.get("rawOutput")).get("UserAnswered"))
            if not (isinstance(tid, str) and tid and ua):
                continue
            if "answers" in ua:
                out.append({"type": "user", "toolUseResult": _ask_result(ua["answers"]),
                            "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": ""}]}})
            elif str(ua.get("message") or "").startswith(DECLINED):
                out.append(_interrupt(tid, INTERRUPT_TOOL_TEXT))
        elif kind == "turn_completed":
            text_entry = None
            if bash_turn:
                bash_turn = False
                continue
            sr = u.get("stop_reason")
            if isinstance(sr, str) and out and out[-1]["type"] == "assistant":
                out[-1]["message"]["stop_reason"] = sr
            if sr == "cancelled":
                out.append(_interrupt(str(u.get("prompt_id") or "cancelled"), INTERRUPT_TEXT))
    for e in out:
        p = parts.get(id(e))
        if p is None:
            continue
        joined = "".join(p)
        if e["type"] == "assistant":
            e["message"]["content"][0]["text"] = joined
            continue
        e["message"]["content"] = joined
        if AGENT_MESSAGE_HEAD in joined:
            e["origin"] = {"kind": "task-notification"}
    return out


def claude_entries(path, limit_bytes=None):
    if not is_grok_record(path):
        return None
    with open(path, "rb") as fh:
        size = fh.seek(0, os.SEEK_END)
        start = max(0, size - limit_bytes) if limit_bytes else 0
        fh.seek(start)
        if start:
            fh.readline()
        data = fh.read()
    return _entries(data.split(b"\n")), start > 0
