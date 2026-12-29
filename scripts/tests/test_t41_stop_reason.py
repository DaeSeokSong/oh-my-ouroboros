"""멈춘 까닭(stop=) 기록 시험: t41-basis-check.sh · t41-append.sh · t41-ledger.sh · 두 훅 · agent-prompt-gate.py 보고 칸.

설계: docs/superpowers/plans/2026-12-15-t41-stop-reason.md 3절 · 5절(기준 8 ~ 14) · intent/2026-12-15-t41-attribute-by-review-target.md 개정 1 · 개정 3 · 개정 4.
격리: 시험마다 새 임시 HOME 에 .claude/{_audit,_usage,agents,_evolve,projects} 를 짓고 scripts/ 는 이 파일의 부모 폴더로 심볼릭 링크한다
  (test_t41_chain.py 와 같은 방식). 실제 ~/.claude/_audit · _evolve · _usage 는 읽지도 쓰지도 않는다. 스크립트에 시험용 변수 · 플래그는 없다.
변이 시험: scripts/ 를 임시 폴더로 복사해 규칙 한 줄을 바꾼 뒤 사본의 이 파일에서 해당 시험만 돌려 실패하는지 본다.
실행: uv run --no-project --with pytest python -m pytest scripts/tests/test_t41_stop_reason.py -q
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
HARNESS = SCRIPTS.parent
CHECK = SCRIPTS / "t41-basis-check.sh"
P = "docs/superpowers/plans/2026-12-15-t41-stop-reason.md"
AID = "abc123"
LONG = f"RESULT: BLOCKED stop=basis-conflict basis={P} 기존 시험 test_cause_column 의 기대값과 맞지 않아 고치기 전에 멈춤"


def prompt_with(body, heading="## 기준 문서"):
    return (f"[SKILL_DEPTH: 0]\n## 목표(objective)\nx\n## 도구 · 자료(tools/sources)\n- {P} 를 읽는다\n"
            f"{heading}\n{body}\n## 경계(task_boundary)\n쓰기 금지\n")


PROMPT_OK = prompt_with(f"- {P}\n- intent/2026-12-15-t41-attribute-by-review-target.md")


def write_record(path, prompt, final=None, first=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    head = first if first is not None else {"type": "user", "message": {"role": "user", "content": prompt}}
    lines = [head if isinstance(head, str) else json.dumps(head, ensure_ascii=False)]
    if final is not None:
        lines.append(json.dumps({"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": final}]}},
                                ensure_ascii=False))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def basis_check(line, tp, env=None):
    r = subprocess.run(["bash", str(CHECK), str(tp)], input=line, capture_output=True, text=True, timeout=10, check=False,
                       env=env or dict(os.environ))
    assert r.returncode == 0 and r.stderr == "", r
    return r.stdout


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    claude = h / ".claude"
    for d in ("_audit", "_usage", "agents", "_evolve", "projects"):
        (claude / d).mkdir(parents=True)
    (claude / "scripts").symlink_to(SCRIPTS)
    for r in ("coder", "qa", "gitops"):
        (claude / "agents" / f"{r}.md").write_text(f"# {r}\n", encoding="utf-8")
    (claude / "_audit" / "history.md").write_text("# history\n", encoding="utf-8")
    return h


def env_of(home):
    env = dict(os.environ, HOME=str(home))
    for k in ("T41_REPORTER_TP", "T41_SESSION_ID", "T41_PATH_KIND"):
        env.pop(k, None)
    return env


def history(home):
    return (home / ".claude/_audit/history.md").read_text(encoding="utf-8")


def t41_lines(home):
    return [ln for ln in history(home).splitlines() if "T41:" in ln]


def ledger_text(home):
    p = home / ".claude/_evolve/t41-ledger.jsonl"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def ledger_rows(home):
    return [json.loads(x) for x in ledger_text(home).splitlines() if x]


def cand_text(home):
    p = home / ".claude/_evolve/candidates.tsv"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def append(home, *args):
    return subprocess.run(["bash", str(SCRIPTS / "t41-append.sh"), *args], capture_output=True, text=True, env=env_of(home),
                          cwd=str(HARNESS), timeout=30, check=False)


def record_path(home):
    return home / f".claude/projects/p/S/subagents/agent-{AID}.jsonl"


def run_hook(home, kind, final, prompt=PROMPT_OK, role="coder", record=True):
    rec = record_path(home)
    if record:
        write_record(rec, prompt, final)
    if kind == "async":
        cmd = ["bash", str(SCRIPTS / "t41-subagent-stop.sh")]
        payload = {"hook_event_name": "SubagentStop", "agent_type": role, "session_id": "S", "agent_transcript_path": str(rec)}
    else:
        cmd = ["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"]
        payload = {"tool_name": "Agent", "session_id": "S", "transcript_path": str(home / ".claude/projects/p/S.jsonl"),
                   "tool_input": {"subagent_type": role, "description": "d"},
                   "tool_response": f"보고 본문\n{final}\nagentId: {AID} (use SendMessage to continue)"}
    r = subprocess.run(cmd, input=json.dumps(payload, ensure_ascii=False), capture_output=True, text=True, env=env_of(home),
                       cwd=str(HARNESS), timeout=30, check=False)
    assert r.returncode == 0, r.stderr
    return r


# REF: plan 3절 2 (t41-basis-check.sh)

def test_check_accepts_path_in_basis_section(tmp_path):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    assert basis_check(LONG + "\n", rec) == LONG.replace(f" basis={P}", "") + "\n"


@pytest.mark.parametrize("line, want", [
    (f"RESULT: BLOCKED stop=basis-conflict basis={P}. 끝", "RESULT: BLOCKED stop=basis-conflict 끝"),
    (f"RESULT: BLOCKED stop=basis-conflict basis={P}..", "RESULT: BLOCKED stop=basis-conflict"),
    (f"RESULT: BLOCKED stop=basis-conflict basis={P}, 이유", "RESULT: BLOCKED stop=basis-conflict 이유"),
    (f"RESULT: NEEDS_CONTEXT stop=basis-conflict basis={P}", "RESULT: NEEDS_CONTEXT stop=basis-conflict"),
    (f"RESULT: BLOCKED basis={P} stop=basis-conflict", "RESULT: BLOCKED stop=basis-conflict"),
    (f"RESULT: BLOCKED stop=basis-conflict basis={P} basis=other/y.md", "RESULT: BLOCKED stop=basis-conflict"),
])
def test_check_accept_variants(tmp_path, line, want):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    assert basis_check(line, rec) == want + "\n"


@pytest.mark.parametrize("heading", ["### 기준 문서", "# 기준 문서(basis_docs)", "## 기준 문서 (근거)"])
def test_check_heading_forms(tmp_path, heading):
    rec = write_record(tmp_path / "a.jsonl", prompt_with(f"- {P}", heading))
    assert basis_check(f"RESULT: BLOCKED stop=basis-conflict basis={P}", rec) == "RESULT: BLOCKED stop=basis-conflict\n"


def test_check_dotdot_path_is_compared_as_text_only(tmp_path):
    rec = write_record(tmp_path / "a.jsonl", prompt_with("- ../../nowhere/x.md"))
    assert basis_check("RESULT: BLOCKED stop=basis-conflict basis=../../nowhere/x.md", rec) == "RESULT: BLOCKED stop=basis-conflict\n"


REFUSED = "RESULT: BLOCKED 기존 시험과 다름\n"


# REF: plan 3절 2 경계 (2026-12-15 main 결정): the path must stand as one word; line head · line end · non-path letters are boundaries
@pytest.mark.parametrize("body", ["- `docs/x.md`", "- (docs/x.md)", "- docs/x.md", "docs/x.md", "- docs/x.md: 3절", "- 'docs/x.md'", '- "docs/x.md"',
                                  "- docs/x.md.bak\n- docs/x.md", "- docs/x.md 와 docs/y.md", "- 계획docs/x.md은"])
def test_check_boundary_accepts(tmp_path, body):
    rec = write_record(tmp_path / "a.jsonl", prompt_with(body))
    assert basis_check("RESULT: BLOCKED stop=basis-conflict basis=docs/x.md 다름", rec) == "RESULT: BLOCKED stop=basis-conflict 다름\n"


@pytest.mark.parametrize("body, basis", [
    ("- docs/x.md", "d"), ("- docs/x.md", "x.md"), ("- docs/x.md", "docs/x"), ("- docs/x.md", "ocs/x.md"),
    ("- docs/x.md.bak", "docs/x.md"), ("- ~/docs/x.md", "docs/x.md"), ("- my_docs/x.md", "docs/x.md"), ("- docs/x.md-old", "docs/x.md"),
    ("- docs/x/md", "docs.x.md"), ("- docs/x.md. 끝", "docs/x.md"),
])
def test_check_boundary_refuses(tmp_path, body, basis):
    rec = write_record(tmp_path / "a.jsonl", prompt_with(body))
    assert basis_check(f"RESULT: BLOCKED stop=basis-conflict basis={basis} 다름", rec) == "RESULT: BLOCKED 다름\n"


def refuse_cases(tmp):
    other = prompt_with("- docs/other.md")
    return {
        "path_not_in_section": write_record(tmp / "1.jsonl", other),
        "section_is_none": write_record(tmp / "2.jsonl", prompt_with("없음")),
        "no_section": write_record(tmp / "3.jsonl", PROMPT_OK.replace("## 기준 문서", "## 참고")),
        "path_only_on_heading": write_record(tmp / "4.jsonl", prompt_with("없음", f"## 기준 문서 {P}")),
        "only_second_section": write_record(tmp / "5.jsonl", other + f"\n## 기준 문서\n- {P}\n"),
        "bold_not_heading": write_record(tmp / "6.jsonl", PROMPT_OK.replace("## 기준 문서", "**기준 문서**")),
        "record_missing": tmp / "missing.jsonl",
        "record_is_dir": tmp,
        "record_arg_empty": "",
        "first_line_assistant": write_record(tmp / "7.jsonl", "", first={"type": "assistant", "message": {"content": PROMPT_OK}}),
        "content_is_list": write_record(tmp / "8.jsonl", "", first={"type": "user", "message": {"content": [{"type": "text", "text": PROMPT_OK}]}}),
        "first_line_broken": write_record(tmp / "9.jsonl", "", first='{"type": "user", "message": '),
    }


@pytest.mark.parametrize("case", ["path_not_in_section", "section_is_none", "no_section", "path_only_on_heading", "only_second_section",
                                  "bold_not_heading", "record_missing", "record_is_dir", "record_arg_empty", "first_line_assistant",
                                  "content_is_list", "first_line_broken"])
def test_check_refuses(tmp_path, case):
    rec = refuse_cases(tmp_path)[case]
    assert basis_check(f"RESULT: BLOCKED stop=basis-conflict basis={P} 기존 시험과 다름", rec) == REFUSED


@pytest.mark.parametrize("line", ["RESULT: BLOCKED stop=basis-conflict 기존 시험과 다름", "RESULT: BLOCKED stop=basis-conflict basis= 기존 시험과 다름",
                                  "RESULT: BLOCKED stop=basis-conflict basis=. 기존 시험과 다름"])
def test_check_refuses_without_basis_value(tmp_path, line):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    assert basis_check(line, rec) == REFUSED


# REF: plan 3절 2 경로다운 값 (2026-12-15 security 차단 지적): letters or digits plus / or . are needed before any comparison
@pytest.mark.parametrize("body, basis", [("- 없음", "-"), ("- docs/x.md", "-"), ("---", "---"), ("- docs 와 none", "docs"),
                                         ("- docs 와 none", "none"), ("- ./", "./"), ("- /", "/")])
def test_check_refuses_non_path_values(tmp_path, body, basis):
    rec = write_record(tmp_path / "a.jsonl", prompt_with(body))
    assert basis_check(f"RESULT: BLOCKED stop=basis-conflict basis={basis} 다름", rec) == "RESULT: BLOCKED 다름\n"


def test_check_accepts_dot_only_path(tmp_path):
    rec = write_record(tmp_path / "a.jsonl", prompt_with("- CLAUDE.md"))
    assert basis_check("RESULT: BLOCKED stop=basis-conflict basis=CLAUDE.md 다름", rec) == "RESULT: BLOCKED stop=basis-conflict 다름\n"


# REF: plan 3절 2 (2026-12-15 security 비차단 지적): only the first 2000 characters are looked at
def test_check_long_line_is_cut_at_2000(tmp_path):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    pad = "가" * 1899
    line = f"RESULT: BLOCKED stop=basis-conflict basis={P} {pad} basis={P} " + "나" * 5000 + f" basis={P}"
    assert len(line[:2000].split(pad)[0]) == 95 and line[:2000].endswith(" basis")
    assert basis_check(line, rec, env=dict(os.environ, LC_ALL="C.UTF-8")) == f"RESULT: BLOCKED stop=basis-conflict {pad} basis\n"


# REF: plan 3절 2 (2026-12-15 reviewer 비차단 지적): the whole basis= token up to the next space goes
@pytest.mark.parametrize("line, want", [
    ("RESULT: BLOCKED stop=basis-conflict basis=`docs/x.md` 다름", "RESULT: BLOCKED 다름"),
    ("RESULT: BLOCKED stop=basis-conflict basis=\"docs/x.md\" 다름", "RESULT: BLOCKED 다름"),
    ("RESULT: FAIL basis=(docs/x.md) 끝", "RESULT: FAIL 끝"),
])
def test_check_drops_whole_basis_token(tmp_path, line, want):
    rec = write_record(tmp_path / "a.jsonl", prompt_with("- docs/x.md"))
    out = basis_check(line, rec)
    assert out == want + "\n" and "docs/x.md" not in out


def test_check_refuses_without_jq(tmp_path):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("head", "awk"):
        os.symlink(shutil.which(tool), bin_dir / tool)
    env = dict(os.environ, PATH=str(bin_dir))
    r = subprocess.run([shutil.which("bash"), str(CHECK), str(rec)], input=f"RESULT: BLOCKED stop=basis-conflict basis={P} 기존 시험과 다름",
                       capture_output=True, text=True, timeout=10, check=False, env=env)
    assert (r.returncode, r.stdout) == (0, REFUSED)


def test_check_fifo_record_does_not_hang(tmp_path):
    fifo = tmp_path / "f.jsonl"
    os.mkfifo(fifo)
    assert basis_check(f"RESULT: BLOCKED stop=basis-conflict basis={P} 기존 시험과 다름", fifo) == REFUSED


@pytest.mark.parametrize("line", [
    "RESULT: BLOCKED 확인 필요",
    "RESULT: BLOCKED stop=hook-blocked 훅이 mv 를 막음",
    "RESULT: FAIL 2건 cause=spec-gap target=coder",
    "RESULT: BLOCKED stop=basis-conflictX 다른 낱말",
    "RESULT: BLOCKED xbasis=docs/x.md 토큰 아님",
    "RESULT: DONE",
    "  RESULT:  BLOCKED\tstop=hook-blocked  두 칸 공백",
])
def test_check_leaves_other_lines_unchanged(tmp_path, line):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    assert basis_check(line, rec) == line + "\n"


@pytest.mark.parametrize("line, want", [
    (f"RESULT: FAIL basis={P} 끝", "RESULT: FAIL 끝"),
    ("RESULT: BLOCKED stop=hook-blocked basis=a basis=b", "RESULT: BLOCKED stop=hook-blocked"),
    ("RESULT: BLOCKED stop=hook-blocked stop=basis-conflict basis=docs/zzz.md", "RESULT: BLOCKED stop=hook-blocked stop=basis-conflict"),
])
def test_check_always_drops_basis_tokens(tmp_path, line, want):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    assert basis_check(line, rec) == want + "\n"


def test_check_empty_input_and_repeat(tmp_path):
    rec = write_record(tmp_path / "a.jsonl", PROMPT_OK)
    assert basis_check("", rec) == ""
    once = basis_check(LONG, rec)
    # WHY: a line already checked has no basis= left, so a second pass does not accept it again (plan 3절 2: basis= 없음 → 인정 안 함)
    assert basis_check(once, rec) == LONG.replace(f" stop=basis-conflict basis={P}", "") + "\n"


# REF: plan 3절 3 (t41-ledger.sh add 11번째 인자)

def test_ledger_stop_argument(home):
    base = ["add", "S", "r", "", "", "coder", "범위 준수", "auto", "", ""]
    run = [subprocess.run(["bash", str(SCRIPTS / "t41-ledger.sh"), *a], capture_output=True, text=True, env=env_of(home), check=False)
           for a in ([*base, "", "hook-blocked"], [*base, "env-process", "basis-conflict"], [*base, "", ""], [*base, "", "other"],
                     [*base, "", "hook-blocked", "x"])]
    assert [r.returncode for r in run] == [0, 0, 0, 1, 1]
    rows = ledger_rows(home)
    assert [(r.get("cause"), r.get("stop")) for r in rows] == [(None, "hook-blocked"), ("env-process", "basis-conflict"), (None, None)]
    assert list(rows[0])[-1] == "stop" and list(rows[1])[-2:] == ["cause", "stop"]


# REF: plan 3절 3 (t41-append.sh)

def test_append_basis_conflict_goes_to_ledger_only(home):
    before = history(home)
    r = append(home, "--from", "coder", "--signal", "d | from=coder | RESULT: BLOCKED stop=basis-conflict 기존 시험과 다름")
    assert (r.returncode, r.stdout) == (0, "")
    (row,) = ledger_rows(home)
    assert (row["role"], row["dim"], row["stop"], row["actor"]) == ("main", "범위 준수", "basis-conflict", "")
    assert history(home) == before and cand_text(home) == ""


@pytest.mark.parametrize("verdict", ["BLOCKED", "NEEDS_CONTEXT"])
def test_append_hook_blocked_goes_to_ledger_only(home, verdict):
    before = history(home)
    r = append(home, "--from", "coder", "--signal", f"d | from=coder | RESULT: {verdict} stop=hook-blocked 훅이 mv 를 막음")
    assert (r.returncode, r.stdout) == (0, "")
    (row,) = ledger_rows(home)
    assert (row["role"], row["dim"], row["stop"]) == ("coder", "범위 준수", "hook-blocked")
    assert history(home) == before and cand_text(home) == ""


@pytest.mark.parametrize("signal, want_role", [
    ("d | from=coder | RESULT: BLOCKED stop=hook-blocked target=qa", "coder"),
    ("d | from=coder | RESULT: BLOCKED stop=basis-conflict target=coder", "main"),
])
def test_append_stop_ignores_target(home, signal, want_role):
    append(home, "--from", "coder", "--signal", signal)
    (row,) = ledger_rows(home)
    assert row["role"] == want_role and t41_lines(home) == []


def test_append_stop_with_cause_and_repeat(home):
    sig = "d | from=coder | RESULT: BLOCKED stop=hook-blocked cause=env-process"
    append(home, "--from", "coder", "--signal", sig)
    r2 = append(home, "--from", "coder", "--signal", sig)
    (row,) = ledger_rows(home)
    assert (row["cause"], row["stop"]) == ("env-process", "hook-blocked") and "건너뜀" in r2.stderr
    assert t41_lines(home) == [] and cand_text(home) == ""


# REF: plan 3절 3 (2026-12-15 reviewer 지적): stop= counts only when the verdict word itself is BLOCKED or NEEDS_CONTEXT
# WHY: the expected axis is what the starting commit 512f2f125c records for the same line (the branch picks BLOCKED anywhere in RES)
@pytest.mark.parametrize("res, want", [("RESULT: FAIL target=coder stop=hook-blocked BLOCKED 처리 누락", "coder/범위 준수"),
                                       ("판정: FAIL stop=hook-blocked NEEDS_CONTEXT 줄", "qa/범위 준수"),
                                       ("FAIL stop=hook-blocked BLOCKED", "qa/범위 준수")])
def test_append_stop_needs_blocked_verdict_word(home, res, want):
    r = append(home, "--from", "qa", "--signal", f"d | from=qa | {res}")
    assert r.returncode == 0, r.stderr
    (line,) = t41_lines(home)
    assert f" T41: {want} — " in line and want in cand_text(home)
    assert all("stop" not in row for row in ledger_rows(home))


# REF: plan 3절 3 (2026-12-15 security 비차단 지적): a ledger that refuses the write (mode 400, not 600) records the case as before
@pytest.mark.parametrize("res, want", [("RESULT: BLOCKED stop=hook-blocked 막힘", "coder/범위 준수"),
                                       ("RESULT: BLOCKED stop=basis-conflict 다름", "coder/범위 준수")])
def test_append_stop_falls_back_when_ledger_refuses(home, res, want):
    led = home / ".claude/_evolve/t41-ledger.jsonl"
    led.write_text("", encoding="utf-8")
    os.chmod(led, 0o400)
    r = append(home, "--from", "coder", "--signal", f"d | from=coder | {res}")
    assert r.returncode == 0, r.stderr
    (line,) = t41_lines(home)
    assert f" T41: {want} — " in line and "[t41id:" not in line
    assert want in cand_text(home) and led.read_text(encoding="utf-8") == ""


@pytest.mark.parametrize("args, want", [
    (("--from", "coder", "--signal", f"d | from=coder | RESULT: BLOCKED stop=basis-conflict basis={P}"), "coder/범위 준수"),
    (("--from", "coder", "--signal", "d | from=coder | RESULT: BLOCKED stop=other 확인"), "coder/범위 준수"),
    (("--from", "coder", "--signal", "d | from=coder | RESULT: BLOCKED stop= 확인"), "coder/범위 준수"),
    (("--from", "coder", "--signal", "d | from=coder | RESULT: BLOCKED xstop=hook-blocked 확인"), "coder/범위 준수"),
    (("--from", "coder", "--signal", "d | from=coder | RESULT: BLOCKED stop=other stop=hook-blocked"), "coder/범위 준수"),
    (("--from", "coder", "--signal", "stop=hook-blocked 설명 | from=coder | RESULT: BLOCKED 확인"), "coder/범위 준수"),
    (("--from", "qa", "--signal", "d | from=qa | RESULT: FAIL stop=hook-blocked 2건"), "unattributed/구현 정확성"),
    (("--from", "coder", "--signal", "d | from=coder | RESULT: FAIL stop=basis-conflict"), "coder/결과 실패"),
    (("coder", "범위 준수", "RESULT: BLOCKED stop=hook-blocked 수기"), "coder/범위 준수"),
])
def test_append_records_as_before(home, args, want):
    r = append(home, *args)
    assert r.returncode == 0, r.stderr
    (line,) = t41_lines(home)
    assert f"T41: {want} — " in line
    assert want in cand_text(home)
    assert all("stop" not in row for row in ledger_rows(home))


# REF: plan 5절 기준 8 ~ 11 · 14 (두 훅 끝까지, run_hook 의 kind: async = t41-subagent-stop.sh, sync = agent-spawn-log.sh post)

@pytest.mark.parametrize("kind", ["async", "sync"])
def test_crit8_accepted_basis_conflict(home, kind):
    before = history(home)
    run_hook(home, kind, LONG)
    (row,) = ledger_rows(home)
    assert (row["role"], row["dim"], row["stop"]) == ("main", "범위 준수", "basis-conflict")
    assert history(home) == before and cand_text(home) == ""
    assert P not in ledger_text(home) and P not in history(home)


def test_crit8_both_hooks_one_ledger_row(home):
    run_hook(home, "sync", LONG)
    run_hook(home, "async", LONG)
    assert len(ledger_rows(home)) == 1 and t41_lines(home) == [] and cand_text(home) == ""


@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize("case", ["path_not_in_section", "section_is_none", "no_section", "record_missing"])
def test_crit9_refused_basis_conflict_counts_as_before(home, kind, case):
    prompts = {"path_not_in_section": prompt_with("- docs/other.md"), "section_is_none": prompt_with("없음"),
               "no_section": PROMPT_OK.replace("## 기준 문서", "## 참고"), "record_missing": PROMPT_OK}
    if case == "record_missing" and kind == "async":
        # WHY: the async hook needs a readable record to find the report at all, so «no record» is a missing agent_transcript_path
        # whose fallback is the parent transcript (never passed on as the reporter, scripts/t41-subagent-stop.sh)
        parent = write_record(home / ".claude/projects/p/S.jsonl", PROMPT_OK, LONG)
        payload = {"hook_event_name": "SubagentStop", "agent_type": "coder", "session_id": "S", "transcript_path": str(parent)}
        r = subprocess.run(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], input=json.dumps(payload), capture_output=True, text=True,
                           env=env_of(home), cwd=str(HARNESS), timeout=30, check=False)
        assert r.returncode == 0, r.stderr
    else:
        run_hook(home, kind, LONG, prompt=prompts[case], record=case != "record_missing")
    (line,) = t41_lines(home)
    assert "T41: coder/범위 준수 — " in line and "stop=basis-conflict" not in line
    assert "coder/범위 준수" in cand_text(home)
    assert P not in history(home) and P not in ledger_text(home)
    assert all("stop" not in row for row in ledger_rows(home))


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_crit10_hook_blocked(home, kind):
    before = history(home)
    run_hook(home, kind, "RESULT: BLOCKED stop=hook-blocked 훅이 mv 를 막음, 필요한 명령은 보고에 적음")
    (row,) = ledger_rows(home)
    assert (row["role"], row["dim"], row["stop"]) == ("coder", "범위 준수", "hook-blocked")
    assert history(home) == before and cand_text(home) == ""


@pytest.mark.parametrize("kind", ["async", "sync"])
def test_crit11_fail_with_stop_is_ignored(home, kind):
    run_hook(home, kind, "RESULT: FAIL stop=hook-blocked 2건", role="qa")
    (line,) = t41_lines(home)
    assert "T41: unattributed/구현 정확성 — " in line and "unattributed/구현 정확성" in cand_text(home)
    assert all("stop" not in row for row in ledger_rows(home))


# REF: intent/2026-12-15-t41-attribute-by-review-target.md 개정 3 (decision-wait 는 hook-blocked 와 같은 길 · 같은 결과)

DW = "stop=decision-wait"


def test_decision_wait_ledger_argument(home):
    base = ["add", "S", "r", "", "", "coder", "범위 준수", "auto", "", "", ""]

    def add(stop):
        return subprocess.run(["bash", str(SCRIPTS / "t41-ledger.sh"), *base, stop], capture_output=True, text=True, env=env_of(home), check=False)

    ok = add("decision-wait")
    assert ok.returncode == 0, ok.stderr
    for bad in ("decision", "decision-wait2", "Decision-Wait", " decision-wait", "decision-wait\n"):
        r = add(bad)
        assert (r.returncode, r.stdout) == (1, "") and all(w in r.stderr for w in ("basis-conflict", "hook-blocked", "decision-wait")), (bad, r)
    (row,) = ledger_rows(home)
    assert row["stop"] == "decision-wait" and list(row)[-1] == "stop"


@pytest.mark.parametrize("role", ["coder", "qa"])
@pytest.mark.parametrize("head", ["RESULT: ", "STATUS: ", "판정: ", ""])
@pytest.mark.parametrize("verdict", ["BLOCKED", "NEEDS_CONTEXT"])
def test_decision_wait_append_goes_to_ledger_only(home, verdict, head, role):
    before = history(home)
    r = append(home, "--from", role, "--signal", f"d | from={role} | {head}{verdict} {DW} target=main 후보를 고를 차례")
    assert (r.returncode, r.stdout) == (0, "")
    (row,) = ledger_rows(home)
    assert (row["role"], row["dim"], row["stop"]) == (role, "범위 준수", "decision-wait")
    assert history(home) == before and cand_text(home) == ""


@pytest.mark.parametrize("role, res, want", [
    ("coder", "RESULT: BLOCKED stop=decision 확인", "coder/범위 준수"),
    ("coder", "RESULT: BLOCKED stop=decision-wait2 확인", "coder/범위 준수"),
    ("coder", "RESULT: BLOCKED stop=Decision-Wait 확인", "coder/범위 준수"),
    ("coder", "RESULT: BLOCKED stop=decision_wait 확인", "coder/범위 준수"),
    ("coder", "RESULT: BLOCKED stop= decision-wait 확인", "coder/범위 준수"),
    ("coder", f"RESULT: BLOCKED x{DW} 확인", "coder/범위 준수"),
    ("coder", f"RESULT: BLOCKED ({DW}) 확인", "coder/범위 준수"),
    ("coder", f"RESULT: BLOCKED stop=other {DW}", "coder/범위 준수"),
    ("coder", f"RESULT: BLOCKED stop= {DW}", "coder/범위 준수"),
    ("coder", "RESULT: BLOCKED stop=decision-wai", "coder/범위 준수"),
    ("coder", f"RESULT: FAIL {DW}", "coder/결과 실패"),
    ("qa", f"RESULT: FAIL {DW} 2건", "unattributed/구현 정확성"),
    ("qa", f"RESULT: FAIL target=coder {DW} BLOCKED 처리 누락", "coder/범위 준수"),
])
def test_decision_wait_other_forms_count_as_before(home, role, res, want):
    r = append(home, "--from", role, "--signal", f"d | from={role} | {res}")
    assert r.returncode == 0, r.stderr
    (line,) = t41_lines(home)
    assert f" T41: {want} — " in line and want in cand_text(home)
    assert len(ledger_rows(home)) == 1 and all("stop" not in row for row in ledger_rows(home))


def test_decision_wait_manual_record_counts_as_before(home):
    append(home, "coder", "범위 준수", f"RESULT: BLOCKED {DW} 수기")
    (line,) = t41_lines(home)
    assert " T41: coder/범위 준수 — " in line and "coder/범위 준수" in cand_text(home)
    assert all("stop" not in row for row in ledger_rows(home))


def test_decision_wait_falls_back_when_ledger_refuses(home):
    led = home / ".claude/_evolve/t41-ledger.jsonl"
    led.write_text("", encoding="utf-8")
    os.chmod(led, 0o400)
    r = append(home, "--from", "coder", "--signal", f"d | from=coder | RESULT: BLOCKED {DW} 고를 것")
    assert r.returncode == 0, r.stderr
    (line,) = t41_lines(home)
    assert " T41: coder/범위 준수 — " in line and "[t41id:" not in line
    assert "coder/범위 준수" in cand_text(home) and led.read_text(encoding="utf-8") == ""


def test_decision_wait_repeat_then_plain_blocked(home):
    for res in (f"BLOCKED {DW} 고를 것", f"BLOCKED {DW} 고를 것", "BLOCKED 권한 부족", "BLOCKED stop=hook-blocked 막힘"):
        append(home, "--from", "coder", "--signal", f"d | from=coder | RESULT: {res}")
    assert [row.get("stop") for row in ledger_rows(home)] == ["decision-wait", None, "hook-blocked"]
    (line,) = t41_lines(home)
    assert "권한 부족" in line and "×1" in cand_text(home)


@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize("final", [f"결정 대기: 후보 가 · 나\nRESULT: BLOCKED {DW}", f"RESULT: BLOCKED {DW}\n결정 대기: 후보 가 · 나",
                                   f"결정 대기: 후보 가 · 나\nRESULT: NEEDS_CONTEXT {DW}"])
def test_decision_wait_through_hooks(home, kind, final):
    before = history(home)
    run_hook(home, kind, final)
    (row,) = ledger_rows(home)
    assert (row["role"], row["dim"], row["stop"], row["path"]) == ("coder", "범위 준수", "decision-wait", kind)
    assert history(home) == before and cand_text(home) == "" and "후보" not in ledger_text(home)


def test_decision_wait_both_hooks_one_ledger_row(home):
    for kind in ("sync", "async"):
        run_hook(home, kind, f"RESULT: BLOCKED {DW}")
    assert len(ledger_rows(home)) == 1 and t41_lines(home) == [] and cand_text(home) == ""


# WHY: 16 + 48 letters stand before stop=, so the 80-letter cut of both hooks (san 80 · mask_cut 80) leaves «stop=decision-wa»
@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize("final, role, want", [
    ("RESULT: BLOCKED stop=decision 확인", "coder", "coder/범위 준수"),
    (f"RESULT: FAIL {DW} 2건", "qa", "unattributed/구현 정확성"),
    ("RESULT: BLOCKED " + "aa " * 16 + DW, "coder", "coder/범위 준수"),
])
def test_decision_wait_other_forms_through_hooks(home, kind, final, role, want):
    run_hook(home, kind, final, role=role)
    (line,) = t41_lines(home)
    assert f" T41: {want} — " in line and want in cand_text(home)
    assert all("stop" not in row for row in ledger_rows(home))


def test_decision_wait_docs_carry_the_notation():
    coder = (HARNESS / "agents/coder.md").read_text(encoding="utf-8")
    assert "`RESULT: BLOCKED stop=decision-wait`" in coder and "«결정 대기: <고를 것>»" in coder
    assert "`decision-wait`" in (HARNESS / "rules-lazy/agent-eval.md").read_text(encoding="utf-8")


# REF: intent/2026-12-15-t41-attribute-by-review-target.md 개정 4 (gitops 가 맡긴 쪽 입력 때문에 멈춘 것은 main 으로 센다)

def assert_counted_as_main(home, cause):
    (line,) = t41_lines(home)
    assert " T41: main/범위 준수 — " in line and "gitops/범위 준수" not in history(home)
    assert "main/범위 준수" in cand_text(home) and "×1" in cand_text(home) and "gitops/범위 준수" not in cand_text(home)
    (row,) = ledger_rows(home)
    assert (row["role"], row["dim"], row["cause"]) == ("main", "범위 준수", cause) and "stop" not in row


@pytest.mark.parametrize("cause", ["fact-error", "spec-gap"])
@pytest.mark.parametrize("verdict", ["BLOCKED", "NEEDS_CONTEXT"])
def test_gitops_input_stop_append_counts_for_main(home, verdict, cause):
    r = append(home, "--from", "gitops", "--signal", f"d | from=gitops | RESULT: {verdict} target=main cause={cause} 제목이 한도를 넘음")
    assert r.returncode == 0, r.stderr
    assert_counted_as_main(home, cause)


@pytest.mark.parametrize("kind", ["async", "sync"])
@pytest.mark.parametrize("cause", ["fact-error", "spec-gap"])
@pytest.mark.parametrize("verdict", ["BLOCKED", "NEEDS_CONTEXT"])
def test_gitops_input_stop_through_hooks(home, verdict, cause, kind):
    run_hook(home, kind, f"RESULT: {verdict} target=main cause={cause} 커밋 둘 가운데 하나만 만듦", role="gitops")
    assert_counted_as_main(home, cause)


def test_gitops_input_stop_both_hooks_count_once(home):
    for kind in ("sync", "async"):
        # WHY: ASCII only. The skip notice of t41-append.sh prints a key cut at 60 bytes, so a longer Korean tail would reach stderr half cut
        run_hook(home, kind, "RESULT: BLOCKED target=main cause=fact-error numstat differs", role="gitops")
    assert_counted_as_main(home, "fact-error")


def test_gitops_docs_carry_the_notation():
    gitops = (HARNESS / "agents/gitops.md").read_text(encoding="utf-8")
    notations = ("RESULT: BLOCKED target=main cause=fact-error", "RESULT: BLOCKED target=main cause=spec-gap",
                 "RESULT: NEEDS_CONTEXT target=main cause=spec-gap", "RESULT: BLOCKED stop=hook-blocked", "RESULT: BLOCKED stop=decision-wait")
    assert all(f"`{n}`" in gitops for n in notations) and "«결정 대기: <고를 것>»" in gitops
    rows = {ln.split("|")[1].strip(): ln for ln in gitops.splitlines() if ln.startswith("| ")}
    assert "cause=fact-error" in rows["1"] and "cause=spec-gap" not in rows["1"]
    assert "cause=spec-gap" in rows["2"] and "cause=fact-error" not in rows["2"]
    skill = (HARNESS / "skills/commit/SKILL.md").read_text(encoding="utf-8")
    assert "`git diff --numstat`" in skill and "`awk '{print NR, length($0)}' " in skill


# REF: plan 5절 기준 12 (검사 훅, type_markers 는 시험 사본 설정에만 넣는다)

BASIS = ["기준 문서(basis_docs)", "기준 문서", "basis_docs"]
SPEC = ["명세 점검(spec_check)", "spec_check"]
FULL = ("[SKILL_DEPTH: 0]\n## 목표(objective)\nx\n## 사용자 지시 원문\n«y»\n## 도구 · 자료(tools/sources)\nRead\n"
        "## 출력 형식(output_format)\n표\n## 경계(task_boundary)\n쓰기 금지\n## 명세 점검(spec_check)\n해당 없음\n")


@pytest.fixture
def gate(tmp_path):
    h = tmp_path / "harness"
    (h / "scripts").mkdir(parents=True)
    (h / "config").mkdir()
    shutil.copy(SCRIPTS / "agent-prompt-gate.py", h / "scripts")
    cfg = json.loads((HARNESS / "config/agent-prompt-gate.json").read_text(encoding="utf-8"))
    cfg["type_markers"] = {"coder": {"spec_check": SPEC, "basis_docs": BASIS}}
    cfg["mode"] = "observe"  # WHY: these tests look at the recorded row; the shipped config is enforce since 2026-12-25
    (h / "config/agent-prompt-gate.json").write_text(json.dumps(cfg, ensure_ascii=False), encoding="utf-8")
    ghome = tmp_path / "ghome"
    (ghome / ".claude").mkdir(parents=True)

    def run(sub=None, prompt="", args=()):
        payload = {"tool_name": "Agent", "session_id": "abcdef12", "tool_input": {"subagent_type": sub, "prompt": prompt, "description": "d"}}
        return subprocess.run([sys.executable, str(h / "scripts/agent-prompt-gate.py"), *args], input="" if args else json.dumps(payload),
                              capture_output=True, text=True, timeout=30, check=False, env={**os.environ, "HOME": str(ghome)})

    run.rows = lambda: [ln.split("\t") for ln in (ghome / ".claude/_audit/agent-prompt-gate.tsv").read_text(encoding="utf-8").splitlines()]
    run.cfg = h / "config/agent-prompt-gate.json"
    return run


def test_crit12_gate_records_basis_docs_for_coder_only(gate):
    for sub, prompt in (("coder", FULL), ("coder", FULL + "## 기준 문서\n- docs/x.md\n"), ("coder", FULL + "## 기준 문서(basis_docs)\n없음\n"),
                        ("qa", FULL), ("coder", FULL + "기준 문서는 docs/x.md\n")):
        r = gate(sub, prompt)
        assert (r.returncode, r.stdout) == (0, "")
    assert [row[2:5] for row in gate.rows()] == [["coder", "observe", "basis_docs"], ["coder", "observe", "-"], ["coder", "observe", "-"],
                                                 ["qa", "observe", "-"], ["coder", "observe", "basis_docs"]]


def test_crit12_report_has_basis_docs_column(gate):
    for sub, prompt in (("coder", FULL), ("coder", "목표(objective): x"), ("qa", FULL)):
        gate(sub, prompt)
    # WHY: a qa row that names basis_docs (qa has no such element) must not be counted (scripts/agent-prompt-gate.py report: the TSV is outside the trust boundary)
    tsv = gate.cfg.parent.parent.parent / "ghome/.claude/_audit/agent-prompt-gate.tsv"
    first = tsv.read_text(encoding="utf-8").splitlines()[0].split("\t")[0]
    with tsv.open("a", encoding="utf-8") as f:
        f.write(f"{first}\t-\tqa\tobserve\tspec_check,basis_docs\tno\tmiss\n")
    lines = gate(args=("--report",)).stdout.splitlines()
    head = next(ln for ln in lines if ln.startswith("| 타입 |")).split(" | ")
    sep = next(ln for ln in lines if ln.startswith("|---"))
    assert head[head.index("spec_check 누락") + 1] == "basis_docs 누락" and head[head.index("basis_docs 누락") + 1] == "SKILL_DEPTH 없음"
    assert sep.count("---|") == len(head)
    cells = {ln.split(" | ")[0].strip("| "): ln.split(" | ") for ln in lines if ln.startswith("| ") and not ln.startswith("| 타입")}
    col = head.index("basis_docs 누락")
    assert (cells["coder"][col], cells["qa"][col], cells["합계"][col]) == ("2", "-", "2")
    assert (cells["coder"][col - 1], cells["qa"][col - 1]) == ("1", "-")


def test_crit12_report_with_broken_config_has_no_extra_column(gate):
    gate("coder", FULL)
    gate.cfg.write_text("{", encoding="utf-8")
    r = gate(args=("--report",))
    head = next(ln for ln in r.stdout.splitlines() if ln.startswith("| 타입 |"))
    assert r.returncode == 0 and "spec_check 누락" not in head and head.endswith("| task_boundary 누락 | SKILL_DEPTH 없음 | 표 밖(skip) | 훅 오류 |")


# REF: plan 5절 기준 13 (문서)

def test_crit13_docs_carry_the_notations():
    coder = (HARNESS / "agents/coder.md").read_text(encoding="utf-8")
    assert "RESULT: BLOCKED stop=basis-conflict basis=<경로>" in coder and "RESULT: BLOCKED stop=hook-blocked" in coder
    note = (SCRIPTS / "subagent-start-note.sh").read_text(encoding="utf-8")
    assert "RESULT: BLOCKED stop=hook-blocked" in note
    assert "`## 기준 문서` 절" in (HARNESS / "rules-lazy/agent-routing-mcp.md").read_text(encoding="utf-8")
    ev = (HARNESS / "rules-lazy/agent-eval.md").read_text(encoding="utf-8")
    assert all(w in ev for w in ("`stop=`", "`basis-conflict`", "`hook-blocked`", "scripts/t41-basis-check.sh"))


# REF: plan 5절 규칙을 깨는 변이

MUTATIONS = [
    ("always_accept", "t41-basis-check.sh", "\nOK=0\n", "\nOK=1\n",
     ["test_crit9_refused_basis_conflict_counts_as_before[path_not_in_section-sync]",
      "test_crit9_refused_basis_conflict_counts_as_before[section_is_none-async]"]),
    ("no_boundary", "t41-basis-check.sh", 'RX="(^|[^A-Za-z0-9_./-])${BV//./\\\\.}([^A-Za-z0-9_./-]|\\$)"', 'RX="${BV//./\\\\.}"',
     ["test_check_boundary_refuses[- docs/x.md-x.md]", "test_check_boundary_refuses[- docs/x.md.bak-docs/x.md]"]),
    ("count_monthly_again", "t41-append.sh", '[[ -z "${STOP}" ]] || exit 0\n',
     '[[ -z "${STOP}" ]] || { bash "${CLAUDE_DIR}/scripts/candidates-append.sh" count-monthly T41 "${ROLE}/${DIM}" >/dev/null || true; exit 0; }\n',
     ["test_crit8_accepted_basis_conflict[sync]", "test_crit10_hook_blocked[async]"]),
    ("ignore_target", "t41-append.sh", 'if [[ -n "${TARGET}" && -z "${STOP}" ]]; then', "if false; then",
     ["test_gitops_input_stop_append_counts_for_main[BLOCKED-fact-error]", "test_gitops_input_stop_through_hooks[NEEDS_CONTEXT-spec-gap-sync]",
      "test_gitops_input_stop_through_hooks[BLOCKED-spec-gap-async]", "test_gitops_input_stop_both_hooks_count_once"]),
]


@pytest.mark.parametrize("name, fname, old, new, ids", MUTATIONS, ids=[m[0] for m in MUTATIONS])
def test_mutation_is_caught(tmp_path, name, fname, old, new, ids):
    dst = tmp_path / "scripts"
    shutil.copytree(SCRIPTS, dst, symlinks=True, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    f = dst / fname
    src = f.read_text(encoding="utf-8")
    assert src.count(old) == 1, f"{name}: 원문이 정확히 한 번 있지 않음"
    nodes = [f"{dst}/tests/test_t41_stop_reason.py::{i}" for i in ids]

    def run_copy(tag):
        return subprocess.run([sys.executable, "-m", "pytest", *nodes, "-q", "-p", "no:cacheprovider", f"--basetemp={tmp_path / tag}"],
                              capture_output=True, text=True, timeout=300, check=False, cwd=str(tmp_path))

    ctl = run_copy("ctl")
    assert ctl.returncode == 0, ctl.stdout[-800:]
    f.write_text(src.replace(old, new), encoding="utf-8")
    mut = run_copy("mut")
    failed = [ln for ln in mut.stdout.splitlines() if ln.startswith("FAILED ")]
    assert mut.returncode != 0 and len(failed) == len(ids) and all(any(i in ln for ln in failed) for i in ids), mut.stdout[-800:]
