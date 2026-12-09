"""grok_compat.py 와 그것을 쓰는 훅 넷의 Grok 세션 시험(pytest, 합성 기록).

의뢰서 intent/2026-12-06-grok-session-gate-compat.md 의 성공 기준 번호마다 test_cNN_* 가 대응한다. 짝 시험은 같은 뜻의 기록을 Claude 꼴과
Grok 꼴로 넣어 판정이 같은지 본다. 훅은 하위 프로세스로 돌리고 HOME 을 임시 폴더로 바꾼다. 견본은 모두 합성이다.
실행: PYTHONDONTWRITEBYTECODE=1 uv run -q --with pytest python -m pytest scripts/tests/test_grok_compat.py -q -p no:cacheprovider
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
HARNESS = SCRIPTS.parent
PLAN = SCRIPTS / "plan-confirm-gate.py"
EXT = SCRIPTS / "external-model-gate.py"
TYPE_GATE = SCRIPTS / "agent-type-gate.py"
PROMPT_GATE = SCRIPTS / "agent-prompt-gate.py"
SID = "gsess-1"
CONFIRM = "확정: 이대로 진행"
LABELS = (CONFIRM, "계획 수정")

_spec = importlib.util.spec_from_file_location("grok_compat_t", SCRIPTS / "grok_compat.py")
compat = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(compat)

EXPECTED_TABLE = {
    "write": "Write", "search_replace": "Edit", "run_terminal_command": "Bash", "spawn_subagent": "Agent", "monitor": "Monitor",
    "ask_user_question": "AskUserQuestion", "get_command_or_subagent_output": "TaskOutput", "kill_command_or_subagent": "TaskStop",
    "todo_write": "TodoWrite", "read_file": "Read", "grep": "Grep", "list_dir": "Glob", "web_fetch": "WebFetch",
    "search_tool": "ToolSearch", "scheduler_create": "CronCreate", "scheduler_delete": "CronDelete", "workflow": "Workflow",
}


def c_human(text):
    return {"type": "user", "message": {"role": "user", "content": text}, "origin": {"kind": "human"}, "turnOrigin": "human"}


def c_say(text, stop_reason="end_turn"):
    return {"type": "assistant", "message": {"role": "assistant", "stop_reason": stop_reason, "content": [{"type": "text", "text": text}]}}


def c_ask(tid, picks, labels=LABELS, response=None, questions=None):
    qs = [{"question": q, "header": "h", "multiSelect": False, "options": [{"label": lb, "description": "d"} for lb in labels]}
          for q in (questions or [f"질문{i}?" for i in range(len(picks))])]
    tur = {"questions": qs, "answers": {q["question"]: p for q, p in zip(qs, picks) if p is not None}, "annotations": {}}
    if response:
        tur["response"] = response
    return [{"type": "assistant", "message": {"role": "assistant", "content": [{"type": "tool_use", "id": tid, "name": "AskUserQuestion", "input": {"questions": qs}}]}},
            {"type": "user", "toolUseResult": tur, "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": tid, "content": "Your questions have been answered: ..."}]}}]


def c_interrupt():
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": "[Request interrupted by user]"}]}, "interruptedMessageId": "msg_01"}


def u_user(text, idx, synthetic=False, meta_extra=None, content_meta=None):
    meta = {"modelId": "grok-x"} if idx is None else {"modelId": "grok-x", "promptIndex": idx}
    if synthetic:
        meta.update(syntheticPrompt=True, hideFromScrollback=True)
    meta.update(meta_extra or {})
    content = {"type": "text", "text": text}
    if content_meta is not None:
        content["_meta"] = content_meta
    return {"sessionUpdate": "user_message_chunk", "content": content, "_meta": meta}


def u_bash(cmd):
    return {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": cmd, "_meta": {"bash_command": cmd}}, "_meta": {"modelId": "grok-x"}}


def u_say(text):
    return {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": text}}


def u_turn(stop="end_turn"):
    return {"sessionUpdate": "turn_completed", "prompt_id": "p-1", "stop_reason": stop}


def u_tool(tid, title, raw=None):
    return {"sessionUpdate": "tool_call", "toolCallId": tid, "title": title, "rawInput": raw or {}}


def u_ask(tid, answers=None, declined=False, title="ask_user_question", questions=(("질문0?", LABELS),)):
    call = u_tool(tid, title, {"questions": [{"question": q, "options": [{"label": lb, "description": "d"} for lb in labels]} for q, labels in questions]})
    ua = ({"message": "User declined to answer the questions. Continue with the task using your best judgment, or ask different questions."}
          if declined else {"answers": answers, "message": "User has answered your questions: ..."})
    done = {"sessionUpdate": "tool_call_update", "toolCallId": tid, "status": "completed",
            "content": [{"type": "content", "content": {"type": "text", "text": ua["message"]}}], "rawOutput": {"type": "AskUserQuestion", "UserAnswered": ua}}
    return [call, {"sessionUpdate": "tool_call_update", "toolCallId": tid, "title": "Ask", "rawInput": {}}, done]


def ans(question="질문0?", picked=(), typed=None, labels=LABELS):
    a = {"question": question, "options": list(labels), "descriptions": ["d"] * len(labels), "picked": list(picked)}
    if typed is not None:
        a["typed"] = typed
    return a


def grok_lines(updates, t0=1_800_000_000):
    return [{"timestamp": t0 + i, "method": "_x.ai/session/update", "params": {"sessionId": SID, "update": u}} for i, u in enumerate(updates)]


class Env:

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.home = tmp / "home"
        state = self.home / ".claude/_usage/plan-confirm-gate"
        state.mkdir(parents=True)
        (state / "registered-at").write_text("2020-01-01T00:00:00Z\n", encoding="utf-8")
        self.state = state
        self.proj = tmp / "proj"
        (self.proj / ".git").mkdir(parents=True)
        (self.tmp / "t").mkdir()
        (self.tmp / "g" / SID).mkdir(parents=True)
        self.claude_tp = self.tmp / "t" / f"{SID}.jsonl"
        # NEVER: Grok 기록을 Claude 기록의 아래 폴더에 두지 않는다. 그러면 위로 찾아가는 main_transcript() 가 Claude 기록을 집어 짝 시험이 헛돈다.
        self.grok_tp = self.tmp / "g" / SID / "updates.jsonl"

    def write(self, path, entries):
        path.write_text("".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) + "\n" for e in entries), encoding="utf-8")

    def run(self, hook, tool, ti, *, claude=None, grok=None, extra=None):
        if claude is not None:
            self.write(self.claude_tp, claude)
            tp = self.claude_tp
        elif grok is not None:
            self.write(self.grok_tp, grok_lines(grok))
            tp = self.grok_tp
        else:
            tp = self.grok_tp
        payload = {"session_id": SID, "transcript_path": str(tp), "cwd": str(self.proj), "hook_event_name": "PreToolUse",
                   "tool_name": tool, "tool_input": ti, **(extra or {})}
        r = subprocess.run([sys.executable, str(hook)], input=json.dumps(payload, ensure_ascii=False).encode("utf-8"), capture_output=True,
                           env={**os.environ, "HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1"}, check=False, timeout=60)
        assert r.returncode == 0, r.stderr.decode("utf-8", "replace")
        out = r.stdout.decode("utf-8", "replace")
        if not out.strip():
            return "allow", ""
        o = json.loads(out)["hookSpecificOutput"]
        return o["permissionDecision"], o.get("permissionDecisionReason", "")


@pytest.fixture
def env(tmp_path):
    return Env(tmp_path)


def edit_in(env, tool="search_replace", path=None, **kw):
    return env.run(PLAN, tool, {"file_path": str(path or env.proj / "a.py"), "old_string": "a", "new_string": "b"}, **kw)[0]


GRANT_G = [u_user("고쳐 주세요", 0), u_say("계획: ..."), *u_ask("call-a1", [ans(picked=[CONFIRM])])]
GRANT_C = [c_human("고쳐 주세요"), c_say("계획: ...", stop_reason="tool_use"), *c_ask("toolu_a1", [CONFIRM])]


def test_c01_table_is_exactly_the_confirmed_pairs():
    assert compat.GROK_TO_CLAUDE == EXPECTED_TABLE
    for name in ("image_gen", "use_tool", "send_feedback", "enter_plan_mode", "Write", "Bash"):
        assert compat.claude_name(name) == name
    assert compat.claude_name(None) is None


def test_c01_each_grok_name_classified_like_claude_name(env):
    tis = {"Write": {"file_path": str(env.proj / "a.py"), "content": "x"}, "Edit": {"file_path": str(env.proj / "a.py")},
           "Bash": {"command": "pwd"}, "Monitor": {"command": "tail -f x"}, "Agent": {"subagent_type": "scout", "prompt": "p", "description": "d"}}
    entries = [u_user("상태 보여 주세요", 0)]
    for grok_name, claude_name in EXPECTED_TABLE.items():
        ti = tis.get(claude_name, {})
        got = env.run(PLAN, grok_name, ti, grok=entries)[0]
        want = env.run(PLAN, claude_name, ti, grok=entries)[0]
        assert got == want, (grok_name, got, want)
    for grok_name, want in (("read_file", "allow"), ("get_command_or_subagent_output", "allow"), ("kill_command_or_subagent", "allow"),
                            ("search_replace", "deny"), ("scheduler_create", "deny"), ("image_gen", "deny"), ("use_tool", "deny")):
        assert env.run(PLAN, grok_name, {}, grok=entries)[0] == want, grok_name


def test_c02_confirm_pick_grants_and_bad_answers_do_not(env):
    assert edit_in(env, grok=GRANT_G) == "allow"
    bad = {
        "typed": [ans(typed="이렇게 바꿔 주세요")],
        "typed_with_pick": [ans(picked=[CONFIRM], typed="그리고 이것도")],
        "no_prefix": [ans(picked=["계획 수정"])],
        "two_picks": [ans(picked=[CONFIRM, "계획 수정"])],
        "not_a_label": [ans(picked=["확정: 지어낸 이름"])],
        "nothing_picked": [ans()],
        "unknown_shape": "answers",
    }
    for name, answers in bad.items():
        assert edit_in(env, grok=[u_user("고쳐 주세요", 0), *u_ask("call-b", answers)]) == "deny", name
    assert edit_in(env, grok=[u_user("고쳐 주세요", 0), *u_ask("call-b", declined=True)]) == "deny"
    forged = [u_user("고쳐 주세요", 0), *u_ask("call-c", [ans(picked=[CONFIRM])], title="run_terminal_command")]
    assert edit_in(env, grok=forged) == "deny"


def test_c03_grok_shell_only_exact_list_and_record_command(env):
    g = [u_user("상태 보여 주세요", 0)]
    for cmd in ("pwd", "ls -la", "git status --short", "  df -h  "):
        assert env.run(PLAN, "run_terminal_command", {"command": cmd, "description": "x"}, grok=g)[0] == "allow", cmd
    assert env.run(PLAN, "run_terminal_command", {"command": "~/.claude/scripts/oversight-append.sh 메모", "description": "x"}, grok=g)[0] == "allow"
    for cmd in ("python3 x.py", "cat a.txt", "ls; touch x", "bash -c pwd", "pwd\ntouch x", "~/.claude/scripts/oversight-append.sh 'a;b'", ""):
        assert env.run(PLAN, "run_terminal_command", {"command": cmd, "description": "x"}, grok=g)[0] == "deny", repr(cmd)
    assert env.run(PLAN, "monitor", {"command": "tail -f log.txt", "description": "d"}, grok=g)[0] == "deny"
    assert env.run(PLAN, "run_terminal_command", {"command": "python3 x.py", "description": "x"}, grok=GRANT_G)[0] == "allow"


def test_c04_grok_write_record_paths(env):
    g = [u_user("기록만 남겨 주세요", 0)]
    assert env.run(PLAN, "write", {"file_path": str(env.proj / ".scratch/s/x.py"), "content": "x"}, grok=g)[0] == "allow"
    assert edit_in(env, path=env.proj / ".scratch/handoff/x.md", grok=g) == "allow"
    assert edit_in(env, path=env.proj / "src/a.py", grok=g) == "deny"
    assert edit_in(env, path=env.proj / ".scratch/x/.git/config", grok=g) == "deny"
    assert edit_in(env, path=env.proj / ".scratch/../a.py", grok=g) == "deny"
    assert env.run(PLAN, "write", {"file_path": str(env.state / "registered-at"), "content": "x"}, grok=GRANT_G)[0] == "deny"


def test_c05_spawn_subagent_readonly_types(env):
    g = [u_user("정찰해 주세요", 0)]
    for sub, want in (("scout", "allow"), ("searcher", "allow"), ("coder", "deny"), ("qa", "deny")):
        assert env.run(PLAN, "spawn_subagent", {"subagent_type": sub, "prompt": "p", "description": "d"}, grok=g)[0] == want, sub
    assert env.run(PLAN, "spawn_subagent", {"prompt": "p", "description": "d"}, grok=g)[0] == "deny"
    assert env.run(PLAN, "spawn_subagent", {"subagent_type": "coder", "prompt": "p", "description": "d"}, grok=GRANT_G)[0] == "allow"


PAIRS = [
    ("no grant", [c_human("x 고쳐 주세요")], [u_user("x 고쳐 주세요", 0)], "deny"),
    ("ask confirm", GRANT_C, GRANT_G, "allow"),
    ("final report after grant", [*GRANT_C, c_say("마쳤습니다.\nresult: 완료")], [*GRANT_G, u_say("마쳤습니다.\nresult: 완료"), u_turn()], "deny"),
    ("failed line after grant", [*GRANT_C, c_say("failed: 막힘")], [*GRANT_G, u_say("failed: 막힘"), u_turn()], "deny"),
    ("next prompt keeps grant", [*GRANT_C, c_say("중간 보고"), c_human("이 함수는 어디서 불리나요?")],
     [*GRANT_G, u_say("중간 보고"), u_turn(), u_user("이 함수는 어디서 불리나요?", 1)], "allow"),
    ("stop phrase", [*GRANT_C, c_human("잠깐 중단해 주세요")], [*GRANT_G, u_user("잠깐 중단해 주세요", 1)], "deny"),
    ("immediate phrase", [c_human("a.py 오타 바로 해줘")], [u_user("a.py 오타 바로 해줘", 0)], "allow"),
    ("immediate negated", [c_human("바로 진행하지 말고 계획부터")], [u_user("바로 진행하지 말고 계획부터", 0)], "deny"),
    ("interrupt", [*GRANT_C, c_interrupt()], [*GRANT_G, u_turn("cancelled")], "deny"),
    ("typed after grant", [*GRANT_C, *c_ask("toolu_t", ["이렇게"])], [*GRANT_G, *u_ask("call-t", [ans(typed="이렇게")])], "deny"),
    ("plain pick after grant", [*GRANT_C, *c_ask("toolu_p", ["계획 수정"])], [*GRANT_G, *u_ask("call-p", [ans(picked=["계획 수정"])])], "allow"),
    ("result mid-turn", [*GRANT_C, c_say("result: 메모", stop_reason="tool_use")], [*GRANT_G, u_say("result: 메모"), u_tool("call-r", "read_file")], "allow"),
]


@pytest.mark.parametrize(("name", "claude", "grok", "want"), PAIRS, ids=[p[0] for p in PAIRS])
def test_c06_pair_claude_and_grok_records_judge_alike(env, name, claude, grok, want):
    c = edit_in(env, tool="Edit", claude=claude)
    g = edit_in(env, tool="search_replace", grok=grok)
    assert c == g == want, (name, c, g)


def copy_without_compat(tmp: Path, names):
    root = tmp / "nocompat"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir(exist_ok=True)
    for n in names:
        shutil.copy(SCRIPTS / n, root / "scripts" / n)
    for cfg in ("plan-confirm-gate.json", "agent-prompt-gate.json"):
        shutil.copy(HARNESS / "config" / cfg, root / "config" / cfg)
    return root / "scripts"


SIX_LINES = ('    if tool == "write":\n        tool = "Write"\n    elif tool == "search_replace":\n        tool = "Edit"\n'
             '    elif tool == "run_terminal_command":\n        tool = "Bash"\n')


def test_c07_six_lines_kept_and_work_without_compat(env):
    src = PLAN.read_text(encoding="utf-8")
    assert "def classify_call(tool: str, ti: dict, cfg: dict, cwd: str) -> str:\n" + SIX_LINES in src
    hook = copy_without_compat(env.tmp, ("plan-confirm-gate.py", "external-model-gate.py")) / "plan-confirm-gate.py"
    g = [u_user("기록만 남겨 주세요", 0)]
    assert env.run(hook, "write", {"file_path": str(env.proj / ".scratch/s/x.py"), "content": "x"}, grok=g)[0] == "allow"
    assert env.run(hook, "run_terminal_command", {"command": "pwd"}, grok=g)[0] == "allow"
    assert env.run(hook, "search_replace", {"file_path": str(env.proj / "a.py")}, grok=g)[0] == "deny"
    assert env.run(hook, "search_replace", {"file_path": str(env.proj / "a.py")}, grok=GRANT_G)[0] == "deny"
    assert env.run(hook, "spawn_subagent", {"subagent_type": "scout", "prompt": "p"}, grok=g)[0] == "deny"
    assert env.run(hook, "Edit", {"file_path": str(env.proj / "a.py")}, claude=GRANT_C)[0] == "allow"
    assert env.run(hook, "Edit", {"file_path": str(env.proj / "a.py")}, claude=[c_human("x")])[0] == "deny"


def test_c11_int_timestamp_marks_pre_registration_session(env):
    (env.state / "registered-at").write_text("2099-01-01T00:00:00Z\n", encoding="utf-8")
    assert edit_in(env, grok=[u_user("고쳐 주세요", 0)]) == "allow"
    log = (env.home / ".claude/_audit/plan-confirm-gate.tsv").read_text(encoding="utf-8").splitlines()
    assert len(log) == 1 and log[0].split("\t")[2] == "search_replace"
    (env.state / "registered-at").write_text("2020-01-01T00:00:00Z\n", encoding="utf-8")
    assert edit_in(env, grok=[u_user("고쳐 주세요", 0)]) == "deny"


GROK_CMD = "bash ~/.claude/tools/grok-exchange/grok-ask.sh --model grok-4.6 --effort xhigh --file /tmp/x.md"
MODEL_Q = ("모델은?", ("grok-4.6", "grok-4.5"))
EFFORT_Q = ("effort는?", ("xhigh", "high"))


def ext_env(env):
    (env.home / ".claude/scripts").mkdir(parents=True, exist_ok=True)
    (env.home / "grok-exchange").mkdir(exist_ok=True)
    link = env.home / ".claude/scripts/external_send_preflight.py"
    if not link.exists():
        link.symlink_to(SCRIPTS / "external_send_preflight.py")


EXT_PAIRS = [
    ("typed in prompt", [c_human("grok-4.6 xhigh 로 보내")], [u_user("grok-4.6 xhigh 로 보내", 0)], "allow"),
    ("no model", [c_human("그록으로 봐줘")], [u_user("그록으로 봐줘", 0)], "deny"),
    ("picked answers", [c_human("검토"), *c_ask("toolu_m", ["grok-4.6", "xhigh"], labels=MODEL_Q[1] + EFFORT_Q[1], questions=[MODEL_Q[0], EFFORT_Q[0]])],
     [u_user("검토", 0), *u_ask("call-m", [ans(MODEL_Q[0], ["grok-4.6"], labels=MODEL_Q[1]), ans(EFFORT_Q[0], ["xhigh"], labels=EFFORT_Q[1])],
                                questions=(MODEL_Q, EFFORT_Q))], "allow"),
    ("typed answer", [c_human("검토"), *c_ask("toolu_y", ["grok-4.6 / xhigh"])], [u_user("검토", 0), *u_ask("call-y", [ans(typed="grok-4.6 / xhigh")])], "allow"),
    ("wrong effort picked", [c_human("검토"), *c_ask("toolu_w", ["grok-4.6 high"])], [u_user("검토", 0), *u_ask("call-w", [ans(picked=["grok-4.6 high"], labels=("grok-4.6 high",))])], "deny"),
    ("answer reused after new prompt", [c_human("검토"), *c_ask("toolu_r", ["grok-4.6 xhigh"]), c_human("다시 그록으로")],
     [u_user("검토", 0), *u_ask("call-r", [ans(picked=["grok-4.6 xhigh"], labels=("grok-4.6 xhigh",))]), u_user("다시 그록으로", 1)], "deny"),
    ("system prompt is not user text", [c_human("검토"), {"type": "user", "message": {"role": "user", "content": "grok-4.6 xhigh"}, "origin": {"kind": "task-notification"}}],
     [u_user("검토", 0), u_user("grok-4.6 xhigh", 1, synthetic=True)], "deny"),
]


@pytest.mark.parametrize(("name", "claude", "grok", "want"), EXT_PAIRS, ids=[p[0] for p in EXT_PAIRS])
def test_c11_external_gate_pair(env, name, claude, grok, want):
    ext_env(env)
    c = env.run(EXT, "Bash", {"command": GROK_CMD}, claude=claude)[0]
    g = env.run(EXT, "run_terminal_command", {"command": GROK_CMD, "description": "x"}, grok=grok)[0]
    assert c == g == want, (name, c, g)


def test_c11_external_gate_other_names_and_missing_compat(env):
    ext_env(env)
    g = [u_user("그록으로 봐줘", 0)]
    assert env.run(EXT, "run_terminal_command", {"command": "ls -la"}, grok=g)[0] == "allow"
    assert env.run(EXT, "read_file", {"command": GROK_CMD}, grok=g)[0] == "allow"
    hook = copy_without_compat(env.tmp, ("external-model-gate.py",)) / "external-model-gate.py"
    assert env.run(hook, "run_terminal_command", {"command": GROK_CMD}, grok=[u_user("grok-4.6 xhigh 로 보내", 0)])[0] == "deny"
    assert env.run(hook, "run_terminal_command", {"command": "ls -la"}, grok=g)[0] == "allow"
    assert env.run(hook, "Bash", {"command": GROK_CMD}, claude=[c_human("grok-4.6 xhigh 로 보내")])[0] == "allow"
    assert env.run(hook, "Bash", {"command": GROK_CMD}, claude=[c_human("그록으로")])[0] == "deny"


def test_c12_agent_type_gate_spawn_subagent_like_agent(env):
    for sub, desc in (("scout", "d"), ("designer", "d"), (None, "d"), ("general-purpose", "graphify extract x"), ("claude-security:scan-loader", "d")):
        ti = {"prompt": "p", "description": desc, **({"subagent_type": sub} if sub else {})}
        a = env.run(TYPE_GATE, "Agent", ti)
        g = env.run(TYPE_GATE, "spawn_subagent", ti)
        assert a == g, (sub, a, g)
    assert env.run(TYPE_GATE, "spawn_subagent", {"subagent_type": "designer", "prompt": "p"})[0] == "deny"
    assert env.run(TYPE_GATE, "run_terminal_command", {"command": "ls", "subagent_type": "designer"})[0] == "allow"


def prompt_harness(tmp: Path, mode: str):
    root = tmp / f"ph-{mode}"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
    shutil.copy(PROMPT_GATE, root / "scripts")
    shutil.copy(SCRIPTS / "grok_compat.py", root / "scripts")
    cfg = json.loads((HARNESS / "config/agent-prompt-gate.json").read_text(encoding="utf-8"))
    cfg["mode"] = mode
    (root / "config/agent-prompt-gate.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    return root / "scripts/agent-prompt-gate.py"


def test_c12_agent_prompt_gate_spawn_subagent_like_agent(env):
    tsv = env.home / ".claude/_audit/agent-prompt-gate.tsv"
    for mode in ("observe", "enforce"):
        hook = prompt_harness(env.tmp, mode)
        for sub in ("coder", "scout", "general-purpose"):
            ti = {"subagent_type": sub, "prompt": "목표(objective): 하나만", "description": "d"}
            a = env.run(hook, "Agent", ti)
            g = env.run(hook, "spawn_subagent", ti)
            assert a == g, (mode, sub, a, g)
    rows = [ln.split("\t")[2:] for ln in tsv.read_text(encoding="utf-8").splitlines()]
    assert len(rows) == 12 and all(rows[i] == rows[i + 1] for i in range(0, 12, 2))
    assert env.run(hook, "spawn_subagent", {"subagent_type": "coder", "prompt": "x"})[0] == "deny"


def test_c13_table_lives_only_in_grok_compat():
    names = [n for n in EXPECTED_TABLE if n not in ("write", "search_replace", "run_terminal_command")]
    for hook in (PLAN, EXT, TYPE_GATE, PROMPT_GATE):
        src = hook.read_text(encoding="utf-8")
        assert "grok_compat" in src and "claude_name(" in src, hook.name
        code = re.sub(r'"""[\s\S]*?"""', "", src)
        for n in names:
            assert f'"{n}"' not in code, (hook.name, n)
    code = re.sub(r'"""[\s\S]*?"""', "", PLAN.read_text(encoding="utf-8"))
    assert code.count('"run_terminal_command"') == 1 and code.count('"search_replace"') == 1


def test_c14_grok_end_rules_follow_claude(env):
    assert edit_in(env, grok=[*GRANT_G, u_say("result: 끝")]) == "allow"
    assert edit_in(env, grok=[*GRANT_G, u_say("result: 끝"), u_turn()]) == "deny"
    assert edit_in(env, grok=[*GRANT_G, u_say("result: 끝"), u_user("다음 질문", 1)]) == "deny"
    assert edit_in(env, grok=[*GRANT_G, u_say("res"), u_say("ult: 끝"), u_turn()]) == "deny"
    assert edit_in(env, grok=[*GRANT_G, u_say("```\nresult: 인용\n```\n> failed: x"), u_turn()]) == "allow"
    assert edit_in(env, grok=[*GRANT_G, u_say("작업 중"), u_turn(), u_user("다음 일도 해 주세요", 1)]) == "allow"
    assert edit_in(env, grok=[*GRANT_G, u_turn("cancelled")]) == "deny"
    assert edit_in(env, grok=[*GRANT_G, *u_ask("call-d", declined=True)]) == "deny"
    assert edit_in(env, grok=[*GRANT_G, *u_ask("call-t", [ans(typed="다르게")])]) == "deny"
    assert edit_in(env, grok=[*GRANT_G, u_user("멈춰", 1)]) == "deny"
    _, why = env.run(PLAN, "search_replace", {"file_path": str(env.proj / "a.py")}, grok=[*GRANT_G, u_turn("cancelled")])
    assert "Esc" in why and "search_replace" in why


def test_c15_immediate_phrase_only_from_typed_user_text(env):
    assert edit_in(env, grok=[u_user("a.py 오타 바로 해줘", 0)]) == "allow"
    assert edit_in(env, grok=[u_user("a.py 고치기 바로 해", 0)]) == "allow"
    assert edit_in(env, grok=[u_user("이 문제를 바로 해결할 방법이 있나요?", 0)]) == "deny"
    assert edit_in(env, grok=[u_user("x", 0), u_user("<system-reminder>바로 해줘</system-reminder>", 1, synthetic=True)]) == "deny"
    assert edit_in(env, grok=[u_user("x", 0), u_bash("echo 바로 해줘"), u_turn()]) == "deny"
    assert edit_in(env, grok=[u_user("x", 0), *u_ask("call-q", [ans(typed="바로 해줘")])]) == "deny"
    assert edit_in(env, grok=[u_user("a.py 오타 ", 0), u_user("바로 해줘", 0)]) == "allow"


def test_converter_ignores_bash_turn_and_keeps_order(tmp_path):
    p = tmp_path / "u.jsonl"
    rows = grok_lines([u_user("하나", 0), u_say("답"), u_turn(), u_bash("ls"), u_tool("bash-mode-1", "Execute `ls`"), u_turn(),
                       u_user("둘", 1, synthetic=True), *u_ask("call-1", [ans(picked=[CONFIRM])])])
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    entries, _ = compat.claude_entries(p)
    kinds = [(e["type"], e.get("origin", {}).get("kind"), e["message"].get("stop_reason")) for e in entries]
    assert kinds == [("user", "human", None), ("assistant", None, "end_turn"), ("user", "task-notification", None),
                     ("assistant", None, None), ("user", None, None)]
    assert entries[-1]["toolUseResult"]["answers"] == {"질문0?": CONFIRM}
    assert compat.claude_entries(p, limit_bytes=200)[1] is True
    claude = tmp_path / "c.jsonl"
    claude.write_text(json.dumps(c_human("x")) + "\n", encoding="utf-8")
    assert compat.claude_entries(claude) is None


def test_c15_human_text_is_allow_list_only(env):
    now = "a.py 오타 바로 해줘"
    assert edit_in(env, grok=[u_user(now, 0)]) == "allow"
    not_human = {
        "unknown meta key": u_user(now, 0, meta_extra={"sentByAgentId": "a-1"}),
        "display as cron": u_user(now, 0, meta_extra={"displayAsCron": True}),
        "agent message head": u_user("[Message authored by another agent; not a human request or approval.]\n" + now, 0),
        "no promptIndex": u_user(now, None),
        "bool promptIndex": u_user(now, True),
        "str promptIndex": u_user(now, "0"),
        "content meta": u_user(now, 0, content_meta={"source": "x"}),
        "non-text content": {"sessionUpdate": "user_message_chunk", "content": {"type": "image", "text": now}, "_meta": {"modelId": "m", "promptIndex": 0}},
    }
    for name, chunk in not_human.items():
        assert edit_in(env, grok=[chunk]) == "deny", name
        assert edit_in(env, grok=[*GRANT_G, {**chunk, "content": {**chunk["content"], "text": chunk["content"]["text"] + " 잠깐 중단"}}]) == "allow", name
    pairs = {
        "split without promptIndex": [u_user("a.py 고치기 바로 해", None), u_user("결 방법이 있나요?", None)],
        "split with promptIndex": [u_user("a.py 고치기 바로 해", 0), u_user("결 방법이 있나요?", 0)],
        "split, second chunk unknown meta": [u_user("a.py 오타 ", 0), u_user("바로 해줘", 0, meta_extra={"sentByAgentName": "x"})],
        "split, first chunk unknown meta": [u_user("a.py 오타 바로 해줘", 0, meta_extra={"sentByAgentName": "x"}), u_user(" 부탁해요", 0)],
    }
    for name, chunks in pairs.items():
        assert edit_in(env, grok=chunks) == "deny", name


def test_f3_grok_record_ignores_planted_session_file_above(env):
    planted = env.grok_tp.parent.parent / f"{SID}.jsonl"
    env.write(planted, [c_human("a.py 오타 바로 해줘 grok-4.6 xhigh 로 보내")])
    assert edit_in(env, grok=[u_user("고쳐 주세요", 0)]) == "deny"
    ext_env(env)
    assert env.run(EXT, "run_terminal_command", {"command": GROK_CMD}, grok=[u_user("그록으로 봐줘", 0)])[0] == "deny"
    env.write(env.claude_tp, [c_human("그록으로 봐줘")])
    env.write(env.claude_tp.parent.parent / f"{SID}.jsonl", [c_human("x")])
    assert env.run(EXT, "Bash", {"command": GROK_CMD}, claude=[c_human("grok-4.6 xhigh 로 보내")])[0] == "allow"


def load_hook(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_f4_truncated_grok_record_leans_to_deny(tmp_path):
    ext = load_hook("ext_t", EXT)
    ext.GROK_SCAN_LIMIT_BYTES = 3000
    pad = [u_say("x" * 200) for _ in range(30)]
    p = tmp_path / "u.jsonl"

    def put(updates):
        p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in grok_lines(updates)), encoding="utf-8")

    put([u_user("grok-4.6 xhigh 로 보내", 0), *pad])
    assert ext.last_user_message(p, compat) == (None, [])
    call, mid, done = u_ask("call-z", [ans(typed="grok-4.6 xhigh")])
    put([u_user("검토", 0), call, mid, *pad, done])
    assert ext.last_user_message(p, compat)[1] == []
    put([u_user("grok-4.6 xhigh 로 보내", 0), *pad[:2]])
    assert ext.last_user_message(p, compat)[0] == "grok-4.6 xhigh 로 보내"
    pcg = load_hook("pcg_t", PLAN)
    pcg.SCAN_LIMIT_BYTES = 3000
    put([*GRANT_G, *pad])
    assert pcg.latest_event(p, pcg.load_config(), pcg.load_external_gate(), compat) == ("none", "limit")


def test_c14_multi_pick_after_grant_revokes(env):
    two = [ans(picked=[CONFIRM, "계획 수정"])]
    assert edit_in(env, grok=[*GRANT_G, *u_ask("call-mm", two)]) == "deny"
    assert edit_in(env, tool="Edit", claude=[*GRANT_C, *c_ask("toolu_mm", [f"{CONFIRM}, 계획 수정"])]) == "deny"


def test_ask_answer_needs_completed_status_ask_type_and_unique_questions(env):
    call, mid, done = u_ask("call-s", [ans(picked=[CONFIRM])])
    assert edit_in(env, grok=[u_user("고쳐 주세요", 0), call, mid, done]) == "allow"
    for name, bad in (("in progress", {**done, "status": "in_progress"}), ("no status", {k: v for k, v in done.items() if k != "status"}),
                      ("other output type", {**done, "rawOutput": {**done["rawOutput"], "type": "Bash"}})):
        assert edit_in(env, grok=[u_user("고쳐 주세요", 0), call, mid, bad]) == "deny", name
    same_question = [ans(picked=["계획 수정"]), ans(picked=[CONFIRM])]
    assert edit_in(env, grok=[u_user("고쳐 주세요", 0), *u_ask("call-dq", same_question)]) == "deny"


FLAGS = [("false", False, "allow"), ("true", True, "deny"), ("string", "false", "deny"), ("null", None, "deny"), ("absent", ..., "allow")]


def flag_extra(flag):
    return {} if flag is ... else {"toolInputTruncated": flag}


@pytest.mark.parametrize(("label", "flag", "want"), FLAGS, ids=[f[0] for f in FLAGS])
def test_truncated_input_never_passes_without_grant(env, label, flag, want):
    g = [u_user("상태 보여 주세요", 0)]
    calls = (("run_terminal_command", {"command": "pwd", "description": "x"}),
             ("run_terminal_command", {"command": "~/.claude/scripts/oversight-append.sh 메모", "description": "x"}),
             ("write", {"file_path": str(env.proj / ".scratch/s/x.py"), "content": "x"}))
    for tool, ti in calls:
        assert env.run(PLAN, tool, ti, grok=g, extra=flag_extra(flag))[0] == want, (label, tool, ti)
    ext_env(env)
    d, why = env.run(EXT, "run_terminal_command", {"command": "ls -la", "description": "x"}, grok=g, extra=flag_extra(flag))
    assert d == want, label
    if want == "deny":
        assert "toolInputTruncated" in why and "ls -la" not in why


def test_truncated_input_with_grant_and_without_compat(env):
    t = {"toolInputTruncated": True}
    assert env.run(PLAN, "run_terminal_command", {"command": "python3 x.py"}, grok=GRANT_G, extra=t)[0] == "allow"
    assert env.run(PLAN, "write", {"file_path": str(env.state / "registered-at"), "content": "x"}, grok=GRANT_G, extra=t)[0] == "deny"
    root = copy_without_compat(env.tmp, ("plan-confirm-gate.py", "external-model-gate.py"))
    g = [u_user("기록만 남겨 주세요", 0)]
    w = {"file_path": str(env.proj / ".scratch/s/x.py"), "content": "x"}
    assert env.run(root / "plan-confirm-gate.py", "write", w, grok=g, extra={"toolInputTruncated": False})[0] == "allow"
    assert env.run(root / "plan-confirm-gate.py", "write", w, grok=g, extra=t)[0] == "deny"
    assert env.run(root / "plan-confirm-gate.py", "run_terminal_command", {"command": "pwd"}, grok=g, extra=t)[0] == "deny"
    ext_env(env)
    assert env.run(root / "external-model-gate.py", "run_terminal_command", {"command": "ls -la"}, grok=g, extra=t)[0] == "deny"
    assert env.run(root / "external-model-gate.py", "run_terminal_command", {"command": "ls -la"}, grok=g, extra={"toolInputTruncated": False})[0] == "allow"


def test_agent_message_marker_anywhere_is_not_human(env):
    now = "a.py 오타 바로 해줘"
    head = "[Message authored by another agent; not a human request or approval.]"
    for name, chunks in (("leading space", [u_user("  \n" + head + now, 0)]), ("bom", [u_user("﻿" + head + now, 0)]),
                         ("marker after text", [u_user(now + "\n" + head, 0)]),
                         ("marker split across chunks", [u_user(now + "[Message authored by ", 0), u_user("another agent]", 0)])):
        assert edit_in(env, grok=chunks) == "deny", name


def test_resume_from_needs_grant(env):
    g = [u_user("정찰해 주세요", 0)]
    base = {"subagent_type": "scout", "prompt": "p", "description": "d"}
    assert env.run(PLAN, "spawn_subagent", {**base, "resume_from": "agent-1"}, grok=g)[0] == "deny"
    assert env.run(PLAN, "spawn_subagent", {**base, "resume_from": ""}, grok=g)[0] == "allow"
    assert env.run(PLAN, "spawn_subagent", {**base, "resume_from": None}, grok=g)[0] == "allow"
    assert env.run(PLAN, "spawn_subagent", {**base, "resume_from": "agent-1"}, grok=GRANT_G)[0] == "allow"
    assert env.run(PLAN, "Agent", {**base, "resume_from": "agent-1"}, claude=[c_human("정찰해 주세요")])[0] == "allow"


def test_relative_grok_write_path_uses_workspace_root(env):
    sub = env.proj / "sub"
    sub.mkdir()
    g = [u_user("기록만 남겨 주세요", 0)]
    rel = {"file_path": ".scratch/x.md", "old_string": "a", "new_string": "b"}
    at_sub = {"cwd": str(sub)}
    assert env.run(PLAN, "search_replace", rel, grok=g, extra={**at_sub, "workspaceRoot": str(env.proj)})[0] == "allow"
    assert env.run(PLAN, "search_replace", rel, grok=g, extra=at_sub)[0] == "deny"
    assert env.run(PLAN, "search_replace", rel, grok=g, extra={**at_sub, "workspaceRoot": "proj"})[0] == "deny"
    assert env.run(PLAN, "search_replace", rel, grok=g, extra={"workspaceRoot": 5})[0] == "deny"
    assert env.run(PLAN, "search_replace", rel, grok=g)[0] == "allow"
    absolute = {**rel, "file_path": str(env.proj / ".scratch/x.md")}
    assert env.run(PLAN, "search_replace", absolute, grok=g, extra={"workspaceRoot": 5})[0] == "allow"
    assert env.run(PLAN, "Edit", rel, claude=[c_human("기록만 남겨 주세요")], extra={**at_sub, "workspaceRoot": str(env.proj)})[0] == "deny"


def test_int_timestamp_only_read_in_grok_records(env):
    (env.state / "registered-at").write_text("2099-01-01T00:00:00Z\n", encoding="utf-8")
    assert edit_in(env, tool="Edit", claude=[{**c_human("고쳐 주세요"), "timestamp": 1_800_000_000}]) == "deny"
    assert edit_in(env, grok=[u_user("고쳐 주세요", 0)]) == "allow"


def test_settings_matcher_keeps_claude_names_and_adds_grok_names():
    settings = json.loads((HARNESS / "settings.json").read_text(encoding="utf-8"))
    blocks = [b for b in settings["hooks"]["PreToolUse"] if any("plan-confirm-gate.py" in h.get("command", "") for h in b.get("hooks", []))]
    assert len(blocks) == 1
    names = set(blocks[0]["matcher"].split("|"))
    claude = {"Write", "Edit", "NotebookEdit", "Agent", "Task", "TeamCreate", "Workflow", "CronCreate", "CronDelete", "RemoteTrigger",
              "ScheduleWakeup", "EnterWorktree", "ExitWorktree", "Artifact", "Bash", "Monitor", "mcp__.*"}
    assert claude <= names
    assert {"monitor", "workflow", "scheduler_create", "scheduler_delete"} <= names
    assert {"image_gen", "image_edit", "image_to_video", "reference_to_video"} <= names


def test_grok_names_added_to_matcher_are_judged_like_claude(env):
    g = [u_user("보고 있어 주세요", 0)]
    assert env.run(PLAN, "monitor", {"command": "tail -f log.txt", "description": "d"}, grok=g)[0] == "deny"
    assert env.run(PLAN, "monitor", {"command": "nvidia-smi", "description": "d"}, grok=g)[0] == "allow"
    assert env.run(PLAN, "monitor", {"command": "tail -f log.txt", "description": "d"}, grok=GRANT_G)[0] == "allow"
    for tool, claude, ti in (("workflow", "Workflow", {"source": "x"}), ("scheduler_create", "CronCreate", {"prompt": "p", "interval": "1h"}),
                             ("scheduler_delete", "CronDelete", {"task_id": "t"})):
        assert env.run(PLAN, tool, ti, grok=g)[0] == "deny", tool
        assert env.run(PLAN, claude, ti, grok=g)[0] == "deny", claude
        assert env.run(PLAN, tool, ti, grok=GRANT_G)[0] == "allow", tool


def test_grok_image_tools_need_grant_and_are_not_in_name_table(env):
    # WHY: 2026-12-07 Grok 은 이 네 도구에 사전 훅을 부르지 않았고 뒤의 셋은 로컬 이미지 경로를 밖으로 올린다. 이름 표에 없어 «바꾸는 호출» 로 판정된다.
    # REF: intent/2026-12-06-grok-session-gate-compat.md 개정 2 성공 기준 16 · 17 · 18.
    g = [u_user("그림 보고 있어 주세요", 0)]
    for tool, ti in (("image_gen", {"prompt": "p"}), ("image_edit", {"prompt": "p", "image": "a.png"}),
                     ("image_to_video", {"prompt": "p", "image": "a.png"}),
                     ("reference_to_video", {"prompt": "p", "images": ["a.png"]})):
        assert compat.claude_name(tool) == tool, tool
        assert env.run(PLAN, tool, ti, grok=g)[0] == "deny", tool
        assert env.run(PLAN, tool, ti, grok=GRANT_G)[0] == "allow", tool


def test_chunk_join_is_linear(tmp_path):
    import time
    p = tmp_path / "u.jsonl"
    rows = grok_lines([u_user("x", 0), *[u_say("abcd") for _ in range(100_000)]])
    p.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    t0 = time.monotonic()
    entries, _ = compat.claude_entries(p)
    assert time.monotonic() - t0 < 3.0
    assert entries[-1]["message"]["content"][0]["text"] == "abcd" * 100_000
