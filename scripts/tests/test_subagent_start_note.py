"""subagent-start-note.sh 시험: SubagentStart 훅이 입력과 무관하게 고정 안내 글 하나를 additionalContext 로 낸다.

설계: intent/2026-12-15-spec-checklist-and-coder-checks.md 개정 3 · docs/superpowers/plans/2026-12-15-spawn-unrunnable-command-warning.md
3절 C2 1~4 · 5절 바) 사).
격리: 시험마다 새 임시 HOME · 작업 폴더. 실제 settings.json 은 읽기만 하고 실제 _usage · _audit 는 건드리지 않는다.
실행: uv run --no-project --with pytest python -m pytest scripts/tests/test_subagent_start_note.py -q
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
HOOK = SCRIPTS / "subagent-start-note.sh"
SETTINGS = SCRIPTS.parent / "settings.json"
BASH = shutil.which("bash")
# REF: plan 3절 C2 2 — the seven lines, character for character, plus the eighth (docs/superpowers/plans/2026-12-15-t41-stop-reason.md 3절 6).
NOTE = (
    "[하네스 안내] 서브에이전트는 아래 명령을 실행할 수 없습니다.\n"
    "- 파일 지우기(rm) · 옮기기(mv) · 복사(cp) · 제자리 치환(sed -i)\n"
    "- 출력을 파일로 보내기(리다이렉션 · tee)\n"
    "- 출력을 셸이나 인터프리터로 넘겨 실행 · git push · pull\n"
    "이런 명령이 훅에 막히면 꼴을 바꿔 다시 시도하지 마십시오.\n"
    "무엇이 막혔는지와 필요한 명령을 보고에 적어 돌려주십시오.\n"
    "파일은 Write · Edit 도구로 만들고 고칩니다.\n"
    "훅에 막혀 일을 멈추면 끝줄을 `RESULT: BLOCKED stop=hook-blocked` 로 적으십시오."
)


def start_input(agent_type="coder"):
    d = {"session_id": "abcd1234-0000", "transcript_path": "/nope/t.jsonl", "cwd": "/nope",
         "hook_event_name": "SubagentStart", "agent_id": "agent-x1"}
    if agent_type is not None:
        d["agent_type"] = agent_type
    return json.dumps(d, ensure_ascii=False)


INPUTS = {
    "normal": start_input(),
    "empty": "",
    "broken_json": '{"hook_event_name": "SubagentStart", "agent_type": ',
    "huge_200k": json.dumps({"hook_event_name": "SubagentStart", "agent_type": "qa", "pad": "가" * 200_000}),
    "type_qa": start_input("qa"),
    "type_security": start_input("security"),
    "type_none": start_input(None),
    "type_odd": start_input('x"; $(rm -rf /) `id` \n'),
}


@pytest.fixture
def env(tmp_path):
    home = tmp_path / "home"
    work = tmp_path / "work"
    home.mkdir()
    work.mkdir()
    return {"home": home, "work": work, "vars": {"HOME": str(home), "PATH": os.environ["PATH"], "LC_ALL": "C.UTF-8"}}


def run(stdin, env, cmd=None, extra=None):
    argv = [BASH, str(HOOK)] if cmd is None else ["sh", "-c", cmd]
    return subprocess.run(argv, input=stdin.encode(), capture_output=True, cwd=env["work"],
                          env={**env["vars"], **(extra or {})}, timeout=10, check=False)


def note_of(r):
    out = r.stdout.decode()
    assert out.endswith("\n") and out.count("\n") == 1, repr(out[:200])
    d = json.loads(out)
    assert list(d) == ["hookSpecificOutput"]
    assert list(d["hookSpecificOutput"]) == ["hookEventName", "additionalContext"]
    assert d["hookSpecificOutput"]["hookEventName"] == "SubagentStart"
    return d["hookSpecificOutput"]["additionalContext"]


def tree(p):
    return sorted(str(x.relative_to(p)) for x in p.rglob("*"))


@pytest.mark.parametrize("name", list(INPUTS))
def test_same_note_for_every_input(env, name):
    r = run(INPUTS[name], env)
    assert r.returncode == 0 and r.stderr == b""
    assert note_of(r) == NOTE


def test_note_is_eight_lines():
    assert NOTE.count("\n") == 7


def test_writes_no_files(env):
    for stdin in INPUTS.values():
        assert run(stdin, env).returncode == 0
    assert tree(env["home"]) == [] and tree(env["work"]) == []


def test_same_output_without_jq(env, tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("cat",):
        os.symlink(shutil.which(tool), bin_dir / tool)
    assert shutil.which("jq", path=str(bin_dir)) is None
    ref = run(INPUTS["normal"], env)
    for stdin in (INPUTS["normal"], INPUTS["broken_json"]):
        r = run(stdin, env, extra={"PATH": str(bin_dir)})
        assert r.returncode == 0 and r.stderr == b"" and r.stdout == ref.stdout


def test_same_output_with_empty_path(env):
    ref = run(INPUTS["normal"], env)
    r = run(INPUTS["normal"], env, extra={"PATH": "/nonexistent"})
    assert r.returncode == 0 and note_of(r) == NOTE and r.stdout == ref.stdout


def test_output_ignores_environment(env, tmp_path):
    ref = run(INPUTS["normal"], env)
    extra = {"USER": "someone", "CLAUDE_SESSION_ID": "zzzz9999", "TZ": "Asia/Seoul", "IFS": ":", "LC_ALL": "C"}
    env2 = {**env, "work": tmp_path}
    assert note_of(ref) == NOTE and run(INPUTS["normal"], env2, extra=extra).stdout == ref.stdout


def test_script_holds_note_as_one_literal():
    src = HOOK.read_text(encoding="utf-8")
    literal = json.dumps({"hookSpecificOutput": {"hookEventName": "SubagentStart", "additionalContext": NOTE}},
                         ensure_ascii=False, separators=(",", ":"))
    assert src.count(literal) == 1
    body = [ln for ln in src.splitlines() if not ln.lstrip().startswith("#")]
    # WHY: a variable whose value is the same in the test env and the live hook env (plan 3절 C2 2) does not show up in an
    # output comparison, so the source itself must have no expansion.
    assert not any("$" in ln for ln in body)


def start_groups(d):
    return d["hooks"].get("SubagentStart", [])


def test_settings_registers_one_group():
    d = json.loads(SETTINGS.read_text(encoding="utf-8"))
    groups = start_groups(d)
    assert len(groups) == 1 and groups[0].get("matcher") == "" and len(groups[0]["hooks"]) == 1
    h = groups[0]["hooks"][0]
    assert h["type"] == "command" and h["timeout"] == 5
    assert "--log-only subagent-start-note --" in h["command"]
    assert h["command"].endswith("bash $HOME/.claude/scripts/subagent-start-note.sh")
    sib = next(x["command"] for g in d["hooks"]["SubagentStop"] for x in g["hooks"]
               if "t41-subagent-stop.sh" in x["command"])
    assert h["command"] == sib.replace("t41-subagent-stop", "subagent-start-note")


@pytest.mark.parametrize("wrapper", [False, True])
def test_registered_command_runs_end_to_end(env, wrapper):
    cmd = start_groups(json.loads(SETTINGS.read_text(encoding="utf-8")))[0]["hooks"][0]["command"]
    sd = env["home"] / ".claude/scripts"
    sd.mkdir(parents=True)
    shutil.copy(HOOK, sd / HOOK.name)
    if wrapper:
        shutil.copy(SCRIPTS / "hook-deny-wrap.sh", sd / "hook-deny-wrap.sh")
    for stdin in (INPUTS["normal"], INPUTS["broken_json"]):
        r = run(stdin, env, cmd=cmd)
        assert r.returncode == 0 and r.stderr == b"" and note_of(r) == NOTE
    if wrapper:
        claude = env["home"] / ".claude"
        assert not (claude / "_audit/hook-deny.tsv").exists()
        # REF: scripts/hook-deny-wrap.sh runlog — fields time · session8 · caller · event · hook · tool · rc · verdict · ms.
        rows = [ln.split("\t") for f in (claude / "_usage/hook-runs").glob("*.tsv")
                for ln in f.read_text(encoding="utf-8").splitlines()]
        mine = [r for r in rows if r[4] == "subagent-start-note"]
        assert len(mine) == 2 and all(r[7] == "pass" for r in mine), rows
