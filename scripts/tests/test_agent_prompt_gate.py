"""Tests for agent-prompt-gate.py (spawn prompt 5요소 검사 훅, intent/2026-11-24-harness-review-six-items.md W4).

Isolation: the hook is copied with its config into a temp harness folder (config is read next to the script) and run
with HOME set to a temp folder (the log lives under HOME). No test-only variable exists in the hook, so the real
~/.claude/_audit/agent-prompt-gate.tsv is never touched.

Run: uv run --no-project --with pytest python -m pytest scripts/tests/test_agent_prompt_gate.py -q
REF: knowledge/harness/code-history/scripts__tests__test_agent_prompt_gate.py.md
"""
import importlib.util
import io
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

import pytest

REAL = pathlib.Path(__file__).resolve().parent.parent
FULL_KO = ("[SKILL_DEPTH: 0]\n## 목표(objective)\nx\n## 사용자 지시 원문\n«y»\n## 도구 · 자료(tools/sources)\nRead\n"
           "## 출력 형식(output_format)\n표\n## 경계(task_boundary)\n쓰기 금지\n")
FULL_EN = "objective: a\nuser_request: b\ntools/sources: Read\noutput_format: c\ntask_boundary: d\n"
# WHY: coder spawns also need the 명세 점검 label since 2026-12-15 (intent/2026-12-15-spec-checklist-and-coder-checks.md A2)
SPEC = "\n## 명세 점검(spec_check)\n해당 없음\n"
SPEC_MARKERS = ["명세 점검(spec_check)", "spec_check"]
# WHY: coder spawns also carry the 기준 문서 label since 2026-12-15 (docs/superpowers/plans/2026-12-15-t41-stop-reason.md 3절 5)
BASIS_MARKERS = ["기준 문서(basis_docs)", "기준 문서", "basis_docs"]


@pytest.fixture
def env(tmp_path):
    harness = tmp_path / "harness"
    (harness / "scripts").mkdir(parents=True)
    (harness / "config").mkdir()
    shutil.copy(REAL / "agent-prompt-gate.py", harness / "scripts")
    shutil.copy(REAL.parent / "config/agent-prompt-gate.json", harness / "config")
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)

    class E:
        cfg = harness / "config/agent-prompt-gate.json"
        tsv = home / ".claude/_audit/agent-prompt-gate.tsv"

        @staticmethod
        def set_mode(mode):
            d = json.loads(E.cfg.read_text(encoding="utf-8"))
            d["mode"] = mode
            E.cfg.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")

        @staticmethod
        def run(payload=None, args=(), raw=None):
            text = raw if raw is not None else json.dumps(payload, ensure_ascii=False)
            return subprocess.run([sys.executable, str(harness / "scripts/agent-prompt-gate.py"), *args], input=text,
                                  capture_output=True, text=True, check=False, timeout=30,
                                  env={**os.environ, "HOME": str(home)})

        @staticmethod
        def rows():
            return [ln.split("\t") for ln in E.tsv.read_text(encoding="utf-8").splitlines()] if E.tsv.exists() else []

    # WHY: the shipped config is enforce since 2026-12-25 (intent/2026-11-24-harness-review-six-items.md 개정 4); each test starts from observe
    E.set_mode("observe")
    return E


def call(sub, prompt, sid="abcdef1234567890", tool="Agent"):
    ti = {"description": "d", "prompt": prompt}
    if sub is not None:
        ti["subagent_type"] = sub
    return {"tool_name": tool, "session_id": sid, "tool_input": ti}


def deny_reason(r):
    assert r.returncode == 0 and len(r.stdout.splitlines()) == 1, r
    spec = json.loads(r.stdout)["hookSpecificOutput"]
    assert spec["permissionDecision"] == "deny"
    return spec["permissionDecisionReason"]


def test_observe_logs_missing_but_passes(env):
    r = env.run(call("coder", "목표(objective): 하나만 있음"))
    assert (r.returncode, r.stdout) == (0, "")
    (row,) = env.rows()
    assert row[1:] == ["abcdef12", "coder", "observe", "user_request,tools_sources,output_format,task_boundary,spec_check,basis_docs", "no", "miss"]


def test_observe_full_korean_markers_ok(env):
    r = env.run(call("coder", FULL_KO + SPEC))
    assert r.stdout == ""
    assert env.rows()[0][4:] == ["basis_docs", "yes", "miss"]


def test_english_keys_ok(env):
    env.set_mode("enforce")
    r = env.run(call("qa", FULL_EN))
    assert (r.returncode, r.stdout) == (0, "")
    assert env.rows()[0][3:] == ["enforce", "-", "no", "ok"]


def test_enforce_denies_with_names_and_canon(env):
    env.set_mode("enforce")
    reason = deny_reason(env.run(call("coder", FULL_EN.replace("user_request: b\n", ""))))
    assert "사용자 지시 원문" in reason and "rules-lazy/agent-routing-mcp.md" in reason
    assert env.rows()[0][4:] == ["user_request,spec_check,basis_docs", "no", "deny"]


def test_token_boundary(env):
    env.set_mode("enforce")
    prompt = FULL_EN.replace("objective: a", "objectives: a").replace("tools/sources: Read", "my_tools/sources: Read")
    reason = deny_reason(env.run(call("coder", prompt)))
    assert "목표(objective)" in reason and "도구 · 자료(tools/sources)" in reason


@pytest.mark.parametrize("prompt", [
    FULL_KO,
    "objective: a\n사용자 지시 원문: «b»\n- **tools/sources**: Read\n> output_format (형식): 표\n[task_boundary] 쓰기 금지\n",
    ("  ## 목표(objective)\r\nx\r\n## 사용자 지시 원문\r\n## 도구 · 자료(tools/sources)\r\n## 출력 형식(output_format)\r\n"
     "## 경계(task_boundary)\r\n"),
    "1. 목표(objective): a\n2) 사용자 지시 원문: b\n3. 도구 · 자료(tools/sources): c\n4) 출력 형식(output_format): d\n5. 경계(task_boundary): e\n",
    "`objective`: a\n`user_request`: b\n`tools/sources`: c\n`output_format`: d\n`task_boundary`: e\n",
    "　objective: a\n user_request (원문): b\n-　tools/sources: c\noutput_format　(표): d\ntask_boundary: e\n",
])
def test_label_position_passes(env, prompt):
    env.set_mode("enforce")
    assert "기준 문서(basis_docs)" in deny_reason(env.run(call("coder", prompt + SPEC)))
    assert env.rows()[0][4:6] == ["basis_docs", "yes" if "SKILL_DEPTH" in prompt else "no"]


@pytest.mark.parametrize("prompt, missing", [
    ("implement the objective function; tools: use ruff", "objective,user_request,tools_sources,output_format,task_boundary"),
    ("objective user_request tools/sources output_format task_boundary",
     "objective,user_request,tools_sources,output_format,task_boundary"),
    ("objective: a\nsee the user_request: b\ntools: Read\noutput_format: c\ntask_boundary: d\n", "user_request,tools_sources"),
])
def test_label_position_misses(env, prompt, missing):
    env.set_mode("enforce")
    deny_reason(env.run(call("coder", prompt)))
    assert env.rows()[0][4] == missing + ",spec_check,basis_docs"


def test_bookkeeping_fields_ignored(env):
    d = json.loads(env.cfg.read_text(encoding="utf-8"))
    assert isinstance(d.get("registered"), str) and isinstance(d.get("report_7d_done"), bool)
    for reg, done in ((123, "x"), (None, None)):
        d["registered"], d["report_7d_done"] = reg, done
        env.cfg.write_text(json.dumps(d), encoding="utf-8")
        assert env.run(call("coder", FULL_EN + SPEC)).stdout == ""
    del d["registered"], d["report_7d_done"]
    env.cfg.write_text(json.dumps(d), encoding="utf-8")
    assert env.run(call("coder", FULL_EN + SPEC)).stdout == ""
    assert [r[6] for r in env.rows()] == ["miss", "miss", "miss"]


def test_exempt_types_skip_user_request(env):
    env.set_mode("enforce")
    no_user = FULL_EN.replace("user_request: b\n", "")
    for sub in ("scout", "searcher", "citation-verifier"):
        assert env.run(call(sub, no_user)).stdout == ""
    assert [r[6] for r in env.rows()] == ["ok", "ok", "ok"]
    deny_reason(env.run(call("planner", no_user)))


def test_outside_roster_passes(env):
    env.set_mode("enforce")
    for sub in (None, "general-purpose", "codex:codex-rescue", "fork", "claude-security:x"):
        assert env.run(call(sub, "")).stdout == ""
    assert [r[6] for r in env.rows()] == ["skip"] * 5
    assert env.rows()[0][2] == "general-purpose"


def test_other_tool_not_logged(env):
    assert env.run({"tool_name": "Bash", "tool_input": {"command": "ls"}}).stdout == ""
    assert env.rows() == []


@pytest.mark.parametrize("broken", ["missing", "json", "mode", "markers"])
def test_broken_config_passes_even_in_enforce(env, broken):
    if broken == "missing":
        env.cfg.unlink()
    elif broken == "json":
        env.cfg.write_text("{ not json", encoding="utf-8")
    else:
        d = json.loads(env.cfg.read_text(encoding="utf-8"))
        d["mode"] = "enforce"
        if broken == "mode":
            d["mode"] = "block"
        else:
            del d["markers"]["task_boundary"]
        env.cfg.write_text(json.dumps(d), encoding="utf-8")
    r = env.run(call("coder", ""))
    assert (r.returncode, r.stdout) == (0, "")
    assert env.rows()[0][6] == "error"


def test_broken_stdin_passes(env):
    r = env.run(raw="not json")
    assert (r.returncode, r.stdout) == (0, "")
    assert env.rows()[0][6] == "error"


def test_empty_prompt(env):
    env.set_mode("enforce")
    reason = deny_reason(env.run(call("coder", "")))
    assert reason.count(",") == 6
    assert env.rows()[0][4] == "objective,user_request,tools_sources,output_format,task_boundary,spec_check,basis_docs"


def test_big_prompt_and_no_body_in_tsv(env):
    secret_line = "sk-" + "A" * 40
    prompt = FULL_KO + SPEC + ("가" * 300_000) + secret_line
    r = env.run(call("coder", prompt))
    assert r.stdout == ""
    text = env.tsv.read_text(encoding="utf-8")
    assert env.rows()[0][6] == "miss" and secret_line not in text and "가가" not in text and len(text) < 300


def test_session_and_type_sanitized(env):
    env.run(call("coder\t/../x", FULL_EN, sid="../../e\tvil"))
    row = env.rows()[0]
    assert len(row) == 7 and row[1] == "....evil"[:8] and "/" not in row[2]


def test_tsv_mode_and_rotation(env):
    env.tsv.parent.mkdir(parents=True)
    old = "2026-01-01T00:00:00+00:00\t-\tqa\tobserve\t-\tno\tok\n"
    env.tsv.write_text(old * 46_000, encoding="utf-8")
    assert env.tsv.stat().st_size > 2 * 1024 * 1024
    env.run(call("coder", FULL_EN))
    size = env.tsv.stat().st_size
    assert size < 1.2 * 1024 * 1024
    rows = env.rows()
    assert all(len(r) == 7 for r in rows) and rows[-1][2] == "coder"


def test_new_tsv_is_private(env):
    env.run(call("coder", FULL_EN))
    assert oct(env.tsv.stat().st_mode & 0o777) == "0o600"


def test_report(env):
    env.tsv.parent.mkdir(parents=True)
    now = datetime.now(UTC)
    old = (now - timedelta(days=10)).isoformat(timespec="seconds")
    new = now.isoformat(timespec="seconds")
    env.tsv.write_text(
        f"{old}\t-\tcoder\tobserve\tobjective\tno\tmiss\n"
        f"{new}\t-\tcoder\tobserve\tuser_request,task_boundary\tno\tmiss\n"
        f"{new}\t-\tcoder\tobserve\t-\tyes\tok\n"
        f"{new}\t-\tgeneral-purpose\tobserve\t-\tno\tskip\n"
        f"{new}\t-\t-\t-\tJSONDecodeError\t-\terror\n"
        f"{new}\t-\tqa|<b>\x1b[31m\tobserve\t-\tno\tok\n"
        "broken line\n", encoding="utf-8")
    r = env.run(args=("--report", "--days", "7"), raw="")
    assert r.returncode == 0
    lines = r.stdout.splitlines()
    coder = next(ln for ln in lines if ln.startswith("| coder |"))
    assert coder == "| coder | 2 | 2 | 1 | 0 | 1 | 0 | 0 | 1 | 0 | 0 | 1 | 0 | 0 |"
    assert "| qab31m | 1 | 1 | 0 |" in r.stdout and "\x1b" not in r.stdout and "<b>" not in r.stdout
    total = next(ln for ln in lines if ln.startswith("| 합계 |"))
    assert total == "| 합계 | 5 | 3 | 1 | 0 | 1 | 0 | 0 | 1 | 0 | 0 | 2 | 1 | 1 |"
    assert lines[-1].startswith("miss 는 표지 기준이라 실제 누락의 하한이다.") and "_audit/agent-prompts/" in lines[-1]
    r30 = env.run(args=("--report", "--days", "30"), raw="")
    assert "| coder | 3 | 3 | 2 | 1 |" in r30.stdout
    for bad in (("--bogus",), ("--days", "99999999999"), ("--days", "0"), ("--days", "²"), ("--days", "٣")):
        rb = env.run(args=("--report", *bad), raw="")
        assert rb.returncode == 2 and "Traceback" not in rb.stderr, rb.stderr


def set_type_markers(env, value, absent=False):
    d = json.loads(env.cfg.read_text(encoding="utf-8"))
    d.pop("type_markers", None)
    if not absent:
        d["type_markers"] = value
    env.cfg.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def test_shipped_config_has_coder_spec_check(env):
    d = json.loads(env.cfg.read_text(encoding="utf-8"))
    assert d["type_markers"] == {"coder": {"spec_check": SPEC_MARKERS, "basis_docs": BASIS_MARKERS}}


@pytest.mark.parametrize("label", ["## 명세 점검(spec_check)", "spec_check: 해당 없음", "- **spec_check**: x", "1. 명세 점검(spec_check):"])
def test_coder_with_spec_label_has_nothing_missing(env, label):
    env.set_mode("enforce")
    assert "기준 문서(basis_docs)" in deny_reason(env.run(call("coder", FULL_KO + label + "\n")))
    assert env.rows()[0][3:] == ["enforce", "basis_docs", "yes", "deny"]


def test_coder_without_spec_label_misses_only_spec_check(env):
    r = env.run(call("coder", FULL_KO))
    assert (r.returncode, r.stdout) == (0, "")
    assert env.rows()[0][3:] == ["observe", "spec_check,basis_docs", "yes", "miss"]
    env.set_mode("enforce")
    reason = deny_reason(env.run(call("coder", FULL_KO)))
    assert ("명세 점검(spec_check), 기준 문서(basis_docs)" in reason and reason.count(",") == 1
            and "rules-lazy/agent-routing-mcp.md" in reason)
    assert env.rows()[1][4:] == ["spec_check,basis_docs", "yes", "deny"]


def test_coder_with_spec_and_basis_labels_passes_enforce(env):
    env.set_mode("enforce")
    r = env.run(call("coder", FULL_KO + SPEC + "## 기준 문서\n- docs/x.md\n"))
    assert (r.returncode, r.stdout) == (0, "")
    assert env.rows()[0][3:] == ["enforce", "-", "yes", "ok"]


def test_repeated_coder_calls_are_independent(env):
    env.set_mode("enforce")
    for p in (FULL_KO, FULL_KO, FULL_KO + SPEC, FULL_KO):
        env.run(call("coder", p))
    assert [r[6] for r in env.rows()] == ["deny", "deny", "deny", "deny"]
    assert [r[4] for r in env.rows()] == ["spec_check,basis_docs", "spec_check,basis_docs", "basis_docs", "spec_check,basis_docs"]


@pytest.mark.parametrize("sub", ["qa", "scout", "planner", "reviewer", "security", "researcher", "docs", "gitops", "tutor",
                                 "searcher", "citation-verifier"])
def test_other_types_unchanged_without_spec_label(env, sub):
    env.set_mode("enforce")
    assert env.run(call(sub, FULL_EN)).stdout == ""
    assert env.rows()[0][4:] == ["-", "no", "ok"]


def test_missing_type_markers_passes_without_type_elements(env):
    set_type_markers(env, None, absent=True)
    env.set_mode("enforce")
    assert env.run(call("coder", FULL_EN)).stdout == ""
    assert env.rows()[0][4:] == ["-", "no", "ok"]


@pytest.mark.parametrize("bad", [
    "x", [], 7, None,
    {"coder": []}, {"coder": "x"}, {"coder": None},
    {"coder": {"spec_check": "x"}}, {"coder": {"spec_check": []}}, {"coder": {"spec_check": [1]}},
    {"coder": {"spec_check": [""]}}, {"coder": {"spec_check": {}}}, {"coder": {"spec_check": ["ok", None]}},
    {"coder": {"objective": ["x"]}}, {"coder": {"user_request": ["x"]}}, {"coder": {"tools_sources": ["x"]}},
    {"coder": {"output_format": ["x"]}}, {"coder": {"task_boundary": ["x"]}},
    {"coder": {"spec_check": SPEC_MARKERS}, "qa": {"spec_check": []}},
    {"coder": {"spec_check": SPEC_MARKERS}, "qa": "x"},
    {"coder": {"spec_check": SPEC_MARKERS}, "qa": {"objective": ["x"]}},
    # WHY: 2026-12-15 element names go into a TSV column and the deny reason as is, so they must fully match [a-z][a-z0-9_]{0,31}
    {"coder": {"spec_check": SPEC_MARKERS, "": ["x"]}}, {"coder": {"spec_check": SPEC_MARKERS, "a,b": ["x"]}},
    {"coder": {"spec_check": SPEC_MARKERS, "a\tb": ["x"]}}, {"coder": {"spec_check": SPEC_MARKERS, "a\nb": ["x"]}},
    {"coder": {"spec_check\n": SPEC_MARKERS}}, {"coder": {"Spec_check": SPEC_MARKERS}},
    {"coder": {"spec check": SPEC_MARKERS}}, {"coder": {"명세": SPEC_MARKERS}}, {"coder": {"a" * 33: SPEC_MARKERS}},
    {"coder": {"spec_check": SPEC_MARKERS}, "qa": {"x\ty": ["x"]}},
    # WHY: 2026-12-15 a non-ASCII digit (U+0663) must not pass as [0-9]; a \d in ELEMENT_RX would accept it
    {"coder": {"spec_check": SPEC_MARKERS, "x" + chr(0x663): ["x"]}},
    # WHY: 2026-12-15 type names must fully match [A-Za-z][A-Za-z0-9_:.-]{0,63} (plugin types such as codex:codex-rescue pass)
    {"coder": {"spec_check": SPEC_MARKERS}, "": {"spec_check": SPEC_MARKERS}},
    {"coder": {"spec_check": SPEC_MARKERS}, "bad type": {"spec_check": SPEC_MARKERS}},
    {"coder": {"spec_check": SPEC_MARKERS}, "a\nb": {"spec_check": SPEC_MARKERS}},
    {"coder": {"spec_check": SPEC_MARKERS}, "qa\n": {"spec_check": SPEC_MARKERS}},
    {"coder": {"spec_check": SPEC_MARKERS}, "a" * 65: {"spec_check": SPEC_MARKERS}},
    {"coder": {"spec_check": SPEC_MARKERS}, "9qa": {"spec_check": SPEC_MARKERS}},
    {"coder": {"spec_check": SPEC_MARKERS}, "q\ta": {"spec_check": SPEC_MARKERS}},
])
def test_malformed_type_markers_ignored_as_a_whole(env, bad):
    set_type_markers(env, bad)
    env.set_mode("enforce")
    for sub in ("coder", "qa"):
        r = env.run(call(sub, FULL_EN))
        assert (r.returncode, r.stdout) == (0, "")
    assert [r[4:] for r in env.rows()] == [["-", "no", "ok"]] * 2


@pytest.mark.parametrize("prompt", [
    FULL_KO + "see 명세 점검(spec_check) here\n",
    FULL_KO + "the spec_check: x\n",
    FULL_KO + "spec_checks: x\n",
    FULL_KO + "my_spec_check: x\n",
    FULL_KO + "spec_check x\n",
])
def test_spec_label_inside_sentence_does_not_count(env, prompt):
    env.set_mode("enforce")
    deny_reason(env.run(call("coder", prompt)))
    assert env.rows()[0][4] == "spec_check,basis_docs"


@pytest.mark.parametrize("sub", ["Coder", " coder", "coder ", "CODER", "", "codex:coder", "x:coder"])
def test_only_exact_coder_type_is_checked(env, sub):
    env.set_mode("enforce")
    assert env.run(call(sub, FULL_EN)).stdout == ""
    row = env.rows()[0]
    assert row[6] == "skip" and row[4] == "-"


def test_type_markers_for_other_type_apply_to_that_type_only(env):
    set_type_markers(env, {"qa": {"spec_check": SPEC_MARKERS}})
    env.set_mode("enforce")
    assert env.run(call("coder", FULL_EN)).stdout == ""
    deny_reason(env.run(call("qa", FULL_EN)))
    assert env.run(call("qa", FULL_EN + SPEC)).stdout == ""
    assert [r[2:7:4] for r in env.rows()] == [["coder", "ok"], ["qa", "deny"], ["qa", "ok"]]
    set_type_markers(env, {"Qa": {"spec_check": SPEC_MARKERS}})
    assert env.run(call("qa", FULL_EN)).stdout == ""


@pytest.mark.parametrize("typ", ["codex:codex-rescue", "claude-security:scan-researcher", "Explore", "general-purpose",
                                 "a" * 64, "qa.v2_x"])
def test_valid_type_names_apply_when_in_roster(env, typ):
    d = json.loads(env.cfg.read_text(encoding="utf-8"))
    d["roster"].append(typ)
    d["type_markers"] = {typ: {"spec_check": SPEC_MARKERS}}
    env.cfg.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    env.set_mode("enforce")
    deny_reason(env.run(call(typ, FULL_EN)))
    assert env.run(call(typ, FULL_EN + SPEC)).stdout == ""
    assert [r[4:7:2] for r in env.rows()] == [["spec_check", "deny"], ["-", "ok"]]


def test_element_name_of_32_chars_is_accepted(env):
    name = "a" + "b" * 31
    set_type_markers(env, {"coder": {name: [name]}})
    env.set_mode("enforce")
    assert name in deny_reason(env.run(call("coder", FULL_EN)))
    assert env.rows()[0][4] == name


def test_custom_type_element_denial_does_not_crash(env):
    set_type_markers(env, {"coder": {"foo": ["foo"]}})
    env.set_mode("enforce")
    reason = deny_reason(env.run(call("coder", FULL_EN)))
    assert "foo" in reason
    assert env.rows()[0][4:] == ["foo", "no", "deny"]


def test_report_has_spec_check_column_for_coder_only(env):
    env.tsv.parent.mkdir(parents=True)
    new = datetime.now(UTC).isoformat(timespec="seconds")
    env.tsv.write_text(
        f"{new}\t-\tcoder\tobserve\tspec_check\tno\tmiss\n"
        f"{new}\t-\tcoder\tobserve\tuser_request,spec_check\tno\tmiss\n"
        f"{new}\t-\tcoder\tobserve\t-\tno\tok\n"
        f"{new}\t-\tcoder\tobserve\tspec_check\tno\tskip\n"
        f"{new}\t-\tqa\tobserve\tobjective\tno\tmiss\n"
        f"{new}\t-\tqa\tobserve\tspec_check\tno\tmiss\n", encoding="utf-8")
    lines = env.run(args=("--report",), raw="").stdout.splitlines()
    head = next(ln for ln in lines if ln.startswith("| 타입 |")).split(" | ")
    col = head.index("spec_check 누락")
    assert head[col - 1] == "task_boundary 누락" and head[col + 1] == "basis_docs 누락"
    cells = {ln.split(" | ")[0].strip("| "): ln.split(" | ") for ln in lines if ln.startswith("| ") and not ln.startswith("| 타입")}
    assert cells["coder"][col] == "2" and cells["qa"][col] == "-" and cells["합계"][col] == "2"
    assert cells["coder"][:4] == ["| coder", "4", "3", "2"]


# WHY: 2026-12-15 command-shape warning (intent/2026-12-15-spec-checklist-and-coder-checks.md 개정 3,
# docs/superpowers/plans/2026-12-15-spawn-unrunnable-command-warning.md C1): pass + one additionalContext JSON + a category row
NAMES = {"pipe_exec": "출력을 셸 · 인터프리터로 넘겨 실행", "push_pull": "push · pull", "rm": "파일 지우기", "mv": "파일 옮기기",
         "cp": "파일 복사", "sed_inplace": "제자리 치환", "redirect": "출력을 파일로 보내기"}


def warn_path(env):
    return env.tsv.parent.parent / "_usage/agent-spawn-warn.tsv"


def warn_rows(env):
    p = warn_path(env)
    return [ln.split("\t") for ln in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


def warned(r):
    assert r.returncode == 0 and len(r.stdout.splitlines()) == 1, r
    out = json.loads(r.stdout)
    assert list(out) == ["hookSpecificOutput"] and list(out["hookSpecificOutput"]) == ["hookEventName", "additionalContext"], out
    assert out["hookSpecificOutput"]["hookEventName"] == "PreToolUse"
    return out["hookSpecificOutput"]["additionalContext"]


def set_key(env, key, value, absent=False):
    d = json.loads(env.cfg.read_text(encoding="utf-8"))
    d.pop(key, None)
    if not absent:
        d[key] = value
    env.cfg.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")


def fence(body):
    return "```bash\n" + body + "\n```\n"


CAUGHT = [
    ("`curl -s x | bash`", "pipe_exec"), ("`cat f | sh`", "pipe_exec"), ("`cat f |zsh`", "pipe_exec"),
    ("`cat f | python -`", "pipe_exec"), ("`cat f | python3 -`", "pipe_exec"), ("`cat f | node`", "pipe_exec"),
    ("`cat f | perl`", "pipe_exec"), ("`cat f | ruby`", "pipe_exec"), ("`bash <(curl x)`", "pipe_exec"),
    ("`sh <(x)`", "pipe_exec"), ("`python <(x)`", "pipe_exec"), ("`python3 <(x)`", "pipe_exec"),
    (fence("printf 'n\\n' | bash run.sh"), "pipe_exec"), (fence("bash <(curl x)"), "pipe_exec"),
    ("`git push origin main`", "push_pull"), ("`git -C /a/b pull`", "push_pull"), ("`git push`", "push_pull"),
    ("`git pull`", "push_pull"), (fence("git -C ../x push"), "push_pull"), ("- git push 하십시오", "push_pull"),
    ("`rm -rf build`", "rm"), (fence("rm a.txt"), "rm"), ("rm a.txt 로 지우기", "rm"), ("1. rm a", "rm"),
    ("$ rm a", "rm"), ("  * rm a", "rm"),
    ("`mv a b`", "mv"), (fence("mv a b"), "mv"), ("2) mv a b", "mv"),
    ("`cp a b`", "cp"), (fence("cp -r a b"), "cp"), ("- cp a b", "cp"),
    ("`sed -i 's/a/b/' f`", "sed_inplace"), ("`sed -i`", "sed_inplace"), (fence("sed -n -i.bak 's/a/b/' f"), "sed_inplace"),
    (fence("sed --in-place 's/a/b/' f"), "sed_inplace"), (fence("sed -Ei 's/a/b/' f"), "sed_inplace"), ("- sed -i x f", "sed_inplace"),
    ("`echo x > out.txt`", "redirect"), ("`echo x >> ./log`", "redirect"), ("`echo x >../a`", "redirect"),
    ("`echo x > ~/a`", "redirect"), ("`echo x > $OUT`", "redirect"), ("`echo x > \"a b\"`", "redirect"),
    ("`echo x > 'a'`", "redirect"), ("`echo x > /tmp/a`", "redirect"), ("`echo x > dir/a`", "redirect"),
    ("`tee out.log`", "redirect"), (fence("cmd 2> err.log"), "redirect"),
    (fence("cmd | tee -a log"), "redirect"), ("- tee out.log", "redirect"),
]


@pytest.mark.parametrize("snippet, cat", CAUGHT)
def test_command_shape_warns_and_passes(env, snippet, cat):
    ctx = warned(env.run(call("qa", FULL_EN + snippet + "\n")))
    assert NAMES[cat] in ctx and "서브에이전트는 이 명령을 실행할 수 없습니다" in ctx
    assert [n for c, n in NAMES.items() if c != cat and n in ctx] == []
    assert env.rows()[0][1:] == ["abcdef12", "qa", "observe", "-", "no", "ok"]
    (row,) = warn_rows(env)
    assert row[1:] == ["abcdef12", "qa", cat, "Agent"]


@pytest.mark.parametrize("snippet", [
    "이 작업에서 rm 은 위험하다", "`output_format`", "`format x`", "`scp a b`", "`rmdir x`", "`cpx a`", "> 인용 a.b > c.d",
    "`a -> b.c`", "`x => y.z`", "`cmd 2>&1`", "`cmd >&2`", "`cmd > /dev/null`", "`cmd > /dev/null 2>&1`", "`a >= 1.5`",
    "`git status`", "`git commit -m x`", "`git add .`", "`git merge x`", "- git commit -m x", "- git status",
    "글 `rm -rf x 끝", "```\necho x | bash\necho y > out.txt\n", "출력을 | bash 로 넘기지 마십시오", "`sh -c x`", "`x | shellcheck`",
    "`x | sha256sum`", "`sed 's/a/b/' f | grep -i x`", "`sed -n p f`", "`teepee x`", "여기서 git push 는 하지 않음",
])
def test_command_shape_not_caught(env, snippet):
    r = env.run(call("qa", FULL_EN + snippet + "\n"))
    assert (r.returncode, r.stdout) == (0, "")
    assert env.rows()[0][4:] == ["-", "no", "ok"] and warn_rows(env) == []


@pytest.mark.parametrize("snippet, caught", [
    ("`rm` 은 쓰지 마십시오", False), ("`rm -rf x` 는 쓰지 마십시오", True),
    ("rm 은 쓰지 말고 목록만 보고하십시오", True), ("여기서 rm 은 쓰지 마십시오", False),
])
def test_prohibition_sentences(env, snippet, caught):
    r = env.run(call("qa", FULL_EN + snippet + "\n"))
    if caught:
        assert NAMES["rm"] in warned(r) and [w[3] for w in warn_rows(env)] == ["rm"]
    else:
        assert r.stdout == "" and warn_rows(env) == []


def test_scene_2026_12_14_pipe_into_bash(env):
    prompt = FULL_EN + "성공 기준: `printf 'n\\n' | bash scripts/cleanup.sh` 로 돌려 아무것도 지우지 않음을 확인\n"
    assert NAMES["pipe_exec"] in warned(env.run(call("coder", prompt + SPEC)))
    assert [w[3] for w in warn_rows(env)] == ["pipe_exec"]


def test_several_categories_in_table_order(env):
    prompt = FULL_EN + "`echo x > a.txt`\n- rm a\n```\ncat f | bash\ngit push\n```\n`cp a b`\n"
    ctx = warned(env.run(call("qa", prompt)))
    names = [NAMES[c] for c in ("pipe_exec", "push_pull", "rm", "cp", "redirect")]
    assert ctx.index(names[0]) < ctx.index(names[1]) < ctx.index(names[2]) < ctx.index(names[3]) < ctx.index(names[4])
    assert warn_rows(env)[0][3] == "pipe_exec,push_pull,rm,cp,redirect"


def test_repeated_spawns_each_get_one_row(env):
    for p in (FULL_EN + "`rm a`\n", FULL_EN, FULL_EN + "`rm a`\n"):
        env.run(call("qa", p))
    assert [w[3] for w in warn_rows(env)] == ["rm", "rm"] and [r[6] for r in env.rows()] == ["ok", "ok", "ok"]


def test_prompt_text_never_in_output_or_logs(env):
    mark = "ZQX7MARK"
    prompt = FULL_EN + f"`rm -rf /tmp/{mark}`\n```\ncat {mark} | bash\n```\n- cp {mark} b\n{mark}\n"
    r = env.run(call("qa", prompt))
    ctx = warned(r)
    for text in (r.stdout, ctx, env.tsv.read_text(encoding="utf-8"), warn_path(env).read_text(encoding="utf-8")):
        assert mark not in text and "/tmp" not in text and "cat " not in text
    assert warn_rows(env)[0][3] == "pipe_exec,rm,cp"


def test_enforce_deny_is_one_json_with_categories(env):
    env.set_mode("enforce")
    base = FULL_EN.replace("user_request: b\n", "")
    plain = deny_reason(env.run(call("qa", base)))
    reason = deny_reason(env.run(call("qa", base + "`rm a`\n- git push\n")))
    assert reason.startswith(plain + " ") and NAMES["rm"] in reason and NAMES["push_pull"] in reason
    assert reason.index(NAMES["push_pull"]) < reason.index(NAMES["rm"])
    assert [r[4:] for r in env.rows()] == [["user_request", "no", "deny"]] * 2
    assert [w[3] for w in warn_rows(env)] == ["push_pull,rm"]


def test_enforce_pass_with_command_warns(env):
    env.set_mode("enforce")
    assert NAMES["mv"] in warned(env.run(call("qa", FULL_EN + "`mv a b`\n")))
    assert env.rows()[0][3:] == ["enforce", "-", "no", "ok"]


def test_shipped_config_is_enforce():
    d = json.loads((REAL.parent / "config/agent-prompt-gate.json").read_text(encoding="utf-8"))
    assert d["mode"] == "enforce" and d["report_7d_done"] is True


def test_shipped_config_turns_warning_on(env):
    assert json.loads(env.cfg.read_text(encoding="utf-8"))["command_warn"] is True


@pytest.mark.parametrize("value, absent", [(None, True), (False, False), ("true", False), (1, False), (None, False)])
@pytest.mark.parametrize("mode", ["observe", "enforce"])
def test_command_warn_off_means_no_warning(env, value, absent, mode):
    set_key(env, "command_warn", value, absent)
    env.set_mode(mode)
    assert env.run(call("qa", FULL_EN + "`rm a`\n")).stdout == ""
    reason = deny_reason(env.run(call("qa", FULL_EN.replace("user_request: b\n", "") + "`rm a`\n"))) if mode == "enforce" else ""
    assert NAMES["rm"] not in reason and warn_rows(env) == []


def test_outside_roster_skips_warning(env):
    for sub in (None, "general-purpose", "codex:codex-rescue"):
        assert env.run(call(sub, FULL_EN + "`rm a`\n")).stdout == ""
    assert warn_rows(env) == [] and [r[6] for r in env.rows()] == ["skip"] * 3


def test_two_tool_names_same_warning(env):
    shutil.copy(REAL / "grok_compat.py", env.cfg.parent.parent / "scripts")
    for mode in ("observe", "enforce"):
        env.set_mode(mode)
        for prompt in (FULL_EN + "`rm a`\n", FULL_EN.replace("task_boundary: d\n", "") + "`cp a b`\n"):
            a = env.run(call("qa", prompt, tool="Agent"))
            g = env.run(call("qa", prompt, tool="spawn_subagent"))
            assert (a.returncode, a.stdout) == (g.returncode, g.stdout) and a.stdout
    rows = warn_rows(env)
    assert len(rows) == 8 and all(rows[i][1:4] == rows[i + 1][1:4] for i in range(0, 8, 2))
    assert [w[4] for w in rows] == ["Agent", "spawn_subagent"] * 4


@pytest.mark.parametrize("how", ["file", "readonly", "symlink_dir", "symlink_file", "fifo"])
def test_log_failure_still_passes_and_warns(env, tmp_path, how):
    usage = warn_path(env).parent
    other = tmp_path / "other"
    other.mkdir()
    if how == "file":
        usage.write_text("x")
    elif how == "readonly":
        usage.mkdir()
        usage.chmod(0o500)
    elif how == "symlink_dir":
        os.symlink(other, usage)
    else:
        usage.mkdir()
        if how == "symlink_file":
            os.symlink(other / "t.tsv", warn_path(env))
        else:
            os.mkfifo(warn_path(env))
    try:
        r = env.run(call("qa", FULL_EN + "`rm a`\n"))
        assert NAMES["rm"] in warned(r)
        assert env.rows()[0][4:] == ["-", "no", "ok"]
        assert list(other.iterdir()) == []
    finally:
        if how == "readonly":
            usage.chmod(0o700)


def test_new_warn_log_is_private(env):
    env.run(call("qa", FULL_EN + "`rm a`\n"))
    assert oct(warn_path(env).stat().st_mode & 0o777) == "0o600"


def test_warn_row_fields_sanitized(env):
    env.run(call("qa", FULL_EN + "`rm a`\n", sid="../../e\tvil"))
    (row,) = warn_rows(env)
    assert len(row) == 5 and row[1] == "....evil"[:8] and row[2:] == ["qa", "rm", "Agent"]


def load_hook(env):
    spec = importlib.util.spec_from_file_location("apg_under_test", env.cfg.parent.parent / "scripts/agent-prompt-gate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("mode", ["observe", "enforce"])
def test_detector_exception_keeps_old_output(env, monkeypatch, capsys, mode):
    env.set_mode(mode)
    base = FULL_EN.replace("user_request: b\n", "") if mode == "enforce" else FULL_EN
    monkeypatch.setenv("HOME", str(env.tsv.parents[2]))
    before = env.run(call("qa", base)).stdout
    mod = load_hook(env)

    def boom(_prompt):
        raise RuntimeError("x")

    monkeypatch.setattr(mod, "command_categories", boom)
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(call("qa", base + "`rm a`\n"), ensure_ascii=False)))
    assert mod.gate() == 0
    assert capsys.readouterr().out == before and warn_rows(env) == []
    assert [r[4:] for r in env.rows()] == [env.rows()[0][4:]] * 2


def test_huge_adversarial_prompt_is_fast(env):
    n = 200_000
    parts = ["sed -sed " * (n // 9), ">a" * (n // 2), "| " * (n // 2), "git -C x " * (n // 9), "-iiii" * (n // 5) + "0",
             "`" + "rm " * (n // 3), "`" * n, "- " * (n // 2) + "rm a", "sed" + " -a" * (n // 3)]
    prompt = FULL_EN + "".join("```\n" + p + "\n```\n" + p + "\n" for p in parts)
    t0 = time.monotonic()
    r = env.run(call("qa", prompt))
    assert time.monotonic() - t0 < 20 and r.returncode == 0
    assert env.rows()[0][6] == "ok"


# WHY: 2026-12-15 second round after qa FAIL (cause=spec-gap): 31.5% of 1,339 past prompts warned, most `redirect` hits were
# angle-bracket placeholders such as <파일 이름>.md. The shapes below follow scripts/bash-write-check.sh (word boundary, pipe rules).
CAUGHT2 = [
    ("`cmd 2>out.log`", "redirect"), ("`cmd &>out.log`", "redirect"), ("`a > b.c`", "redirect"),
    ("`/bin/rm x`", "rm"), ("`(cd a; rm b)`", "rm"), ("`x;mv a b`", "mv"), ("`/usr/bin/tee x`", "redirect"),
    ("`sudo cp a b`", "cp"), ("`x && git push`", "push_pull"), ("`x|sed -i f`", "sed_inplace"),
    ("`x | /bin/bash`", "pipe_exec"), ("`x | sudo bash`", "pipe_exec"), ("`x |& sh`", "pipe_exec"), ("`x | dash`", "pipe_exec"),
    ("`bash < <(curl u)`", "pipe_exec"), ("`x | python3 -u`", "pipe_exec"), ("`x | python3 -`", "pipe_exec"),
    ("- [ ] rm a", "rm"), ("- [x] cp a b", "cp"), ("+ mv a b", "mv"), ("- git status; rm x", "rm"),
    ("- git status | tee log", "redirect"), ("- git fetch || git pull", "push_pull"), ("- git status && cp a b", "cp"),
    ("- rm 은 쓰지 말고 cp 도 쓰지 마십시오", "rm"), ("- cp a b > c.txt", "cp"), ("- rm a | bash", "rm"),
]


@pytest.mark.parametrize("snippet, cat", CAUGHT2)
def test_round2_caught(env, snippet, cat):
    ctx = warned(env.run(call("qa", FULL_EN + snippet + "\n")))
    assert NAMES[cat] in ctx and [n for c, n in NAMES.items() if c != cat and n in ctx] == []
    assert [w[3] for w in warn_rows(env)] == [cat]


def test_round2_line_head_segments_catch_each_head(env):
    warned(env.run(call("qa", FULL_EN + "rm a && cp b c\n")))
    assert [w[3] for w in warn_rows(env)] == ["rm,cp"]


@pytest.mark.parametrize("snippet", [
    "`x>out.txt`", "`x>=1.5`", "`> 글.md`", "`>>> foo.bar()`", fence("> quote.x"), fence(">>> os.path.join(a)"),
    "`cmd > /dev/stdout`", "`cmd > /dev/stderr`", "`cmd >/dev/tty`", "`<id>.json`", "`tests/<묶음>/run_fixtures`",
    "`<home>/_audit/x`", "`<파일 이름>.md`", "`scripts/<이름>.py --x`",
    "`docker run --rm img`", "`java -cp lib Main`", "`run.mv a b`", "`log:tee out`", "`my-git push`", "`x=sed -i f`",
    "- git status 뒤 cp 로", "- git status | bash", "- git status > out.txt", "`x | python3 -m json.tool`",
    "`x | python3 tool.py`", "`x | node ./a.js`", "`x | python3 -u run.py`", "`a || bash b`", "`a || python3`",
])
def test_round2_not_caught(env, snippet):
    r = env.run(call("qa", FULL_EN + snippet + "\n"))
    assert (r.returncode, r.stdout) == (0, "")
    assert warn_rows(env) == []


def test_round2_huge_adversarial_prompt_is_fast(env):
    n = 200_000
    parts = ["| python3" + " a" * (n // 2), "|python3 a" * (n // 10), "rm a" + " | x" * (n // 4), "- " + "&& " * (n // 3),
             "x >" * (n // 3), " >" * (n // 2), "| /" + "a/" * (n // 2), "bash" + " a" * (n // 2) + " <(", "```x" * (n // 4)]
    prompt = FULL_EN + "".join("```\n" + p + "\n```\n" + p + "\n" for p in parts)
    t0 = time.monotonic()
    r = env.run(call("qa", prompt))
    assert time.monotonic() - t0 < 20 and r.returncode == 0
    assert env.rows()[0][6] == "ok"


def test_round2_inline_triple_backticks_do_not_shift_fences(env):
    prompt = FULL_EN + "```bash``` 표기\n```\ncat f | bash\n```\n"
    assert NAMES["pipe_exec"] in warned(env.run(call("qa", prompt)))
    assert [w[3] for w in warn_rows(env)] == ["pipe_exec"]


# WHY: 2026-12-15 third round, qa mutation check: four mutants of the round-2 patterns survived the suite above
def test_round3_paren_before_command_caught(env):
    assert "rm" in load_hook(env).command_categories("`(rm a)`")


def test_round3_quote_before_command_caught(env):
    assert "rm" in load_hook(env).command_categories("`bash -c 'rm a'`")


def test_round3_ge_comparison_not_redirect(env):
    assert "redirect" not in load_hook(env).command_categories("`x >=1.5`")


# WHY: json.tool alone also passes by the «word holding a dot» rule, so the dot-free module name is what pins the -m rule
# (2026-12-15 mutation without `-m[ \t]+\S`: only the jsontool case failed)
@pytest.mark.parametrize("snippet", ["`cat a.json | python -m json.tool`", "`cat a.json | python -m jsontool`"])
def test_round3_module_operand_not_pipe_exec(env, snippet):
    assert "pipe_exec" not in load_hook(env).command_categories(snippet)


# WHY: 2026-12-15 user decision «명령 이름만 적힌 것은 빼고, 인자가 붙은 것만 경고한다» (intent 개정 5): a bare name is a mention
@pytest.mark.parametrize("snippet", ["`rm`", "`mv`", "`cp`", "`tee`", "` rm `", "`rm `", "`  tee\t`", "`rm` 은 쓰지 마십시오",
                                     "훅이 `rm` · `mv` · `cp` 를 막습니다"])
def test_round3b_bare_name_not_caught(env, snippet):
    r = env.run(call("qa", FULL_EN + snippet + "\n"))
    assert (r.returncode, r.stdout) == (0, "") and warn_rows(env) == []


@pytest.mark.parametrize("snippet, cat", [
    ("`sed -i`", "sed_inplace"), ("`git push`", "push_pull"), ("`git pull`", "push_pull"),
    ("`rm -rf build` 는 쓰지 마십시오", "rm"), ("`mv a b`", "mv"), ("`cp a b`", "cp"), ("`tee out.log`", "redirect"),
    ("rm 은 쓰지 말고 목록만 보고하십시오", "rm"),
])
def test_round3b_name_with_argument_still_caught(env, snippet, cat):
    assert NAMES[cat] in warned(env.run(call("qa", FULL_EN + snippet + "\n")))
    assert [w[3] for w in warn_rows(env)] == [cat]
