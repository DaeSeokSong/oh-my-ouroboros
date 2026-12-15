"""T41 사슬 스모크 테스트 — 동기 agentId 오판 수정 + 역할 정규화 회귀.

대상: agent-spawn-log.sh(ASYNC_RX 에서 agentId: 제거) · t41-append.sh(역할 정규화 + target= 귀속) ·
      t41-subagent-stop.sh(팀원 이름이 정규화를 거쳐 판정에 반영됨).

격리: test_loop_wiring.py 와 같은 방식 — 임시 HOME 에 .claude/{_audit,_usage,agents,_evolve} 를 짓고
      scripts/ 는 실제 폴더로 심볼릭 링크한다.

실행: python3 ~/.claude/scripts/tests/test_t41_chain.py → 실패 0 이면 exit 0
REF: knowledge/harness/code-history/scripts__tests__test_t41_chain.py.md
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import date
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
AGENTS_REAL = Path.home() / ".claude" / "agents"

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))


def make_home(tmp, roles=("coder",)):
    home = Path(tmp)
    claude = home / ".claude"
    for d in ("_audit", "_usage", "agents", "_evolve"):
        (claude / d).mkdir(parents=True, exist_ok=True)
    (claude / "scripts").symlink_to(SCRIPTS)
    for r in roles:
        (claude / "agents" / f"{r}.md").write_text(f"# {r}\n", encoding="utf-8")
    (claude / "_audit" / "history.md").write_text("# history\n", encoding="utf-8")
    return home


def run(args, home):
    env = dict(os.environ, HOME=str(home))
    return subprocess.run(args, check=False, capture_output=True, text=True, env=env, cwd=str(SCRIPTS.parent))


def run_hook(args, home, payload):
    env = dict(os.environ, HOME=str(home))
    return subprocess.run(args, check=False, capture_output=True, text=True, env=env,
                          cwd=str(SCRIPTS.parent), input=json.dumps(payload))


def history_t41(home):
    return [ln for ln in (home / ".claude/_audit/history.md").read_text(encoding="utf-8").splitlines()
            if "T41:" in ln]


def strip_id(line):
    return re.sub(r" — \[t41id:[0-9a-f]{8}\] ", " — ", line, count=1)


def write_transcript(path, texts):
    lines = []
    for t in texts:
        lines.append(json.dumps({"type": "user", "message": {"role": "user", "content": "go"}}))
        lines.append(json.dumps({"type": "assistant",
                                 "message": {"role": "assistant",
                                             "content": [{"type": "text", "text": t}]}},
                                ensure_ascii=False))
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def test_fixture1_subagent_stop_qap1():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        tp = Path(tmp) / "agent.jsonl"
        write_transcript(tp, ["중간 경과", "요약\nRESULT: FAIL 검증 실패\n끝"])
        r = run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                     {"hook_event_name": "SubagentStop", "name": "qa-p1", "transcript_path": str(tp)})
        t41 = history_t41(home)
        check("① qa-p1 FAIL(target 없음) → unattributed/구현 정확성 귀속 1행",
              len(t41) == 1 and "T41: unattributed/구현 정확성 — " in t41[0], f"{t41} rc={r.returncode} {r.stderr[:150]}")


def test_fixture2_sync_agentid_blocked():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder",))
        payload = {"tool_name": "Agent", "tool_input": {"subagent_type": "coder", "description": "d"},
                   "tool_response": "RESULT: BLOCKED 확인 필요\nagentId: abc123 (use SendMessage …)"}
        r = run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home, payload)
        t41 = history_t41(home)
        check("② 동기 agentId 메타 있어도 RESULT: BLOCKED 기록",
              len(t41) == 1 and "coder/범위 준수" in t41[0], f"{t41} rc={r.returncode}")


def test_fixture3_async_ack_no_record():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder",))
        payload = {"tool_name": "Agent", "tool_input": {"subagent_type": "coder", "description": "d"},
                   "tool_response": "Async agent launched successfully.\nagentId: abc123\n"
                                    "RESULT: FAIL 이면 사유를 적어라"}
        run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home, payload)
        check("③ 비동기 ack 는 무기록", history_t41(home) == [], str(history_t41(home)))


def test_fixture4_result_pass_no_record():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder",))
        payload = {"tool_name": "Agent", "tool_input": {"subagent_type": "coder", "description": "d"},
                   "tool_response": "RESULT: PASS 모든 케이스 통과"}
        run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home, payload)
        check("④ RESULT: PASS 는 비신호(무기록)", history_t41(home) == [], str(history_t41(home)))


def test_fixture5_agents_contract_line():
    files = sorted(AGENTS_REAL.glob("*.md"))
    missing = [f.name for f in files if "RESULT:" not in f.read_text(encoding="utf-8")]
    check(f"⑤ agents/*.md {len(files)}개 중 RESULT: 계약 문장 보유",
          missing == [], f"미보유: {missing}")


def test_san80_unchanged():
    src = (SCRIPTS / "agent-spawn-log.sh").read_text(encoding="utf-8")
    check("san 80 호출 유지", "san 80" in src, "san 80 호출이 사라짐")


def test_target_override():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "scout"))
        r = run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "scout",
                 "--signal", "RESULT: FAIL 원인 불명 target=coder"], home)
        t41 = history_t41(home)
        check("target=coder 지정 시 coder 로 귀속",
              len(t41) == 1 and t41[0].split("T41: ", 1)[1].startswith("coder/"),
              f"{t41} rc={r.returncode} {r.stderr[:150]}")
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        r = run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa",
                 "--signal", "RESULT: FAIL 계획서 오류 target=main"], home)
        t41 = history_t41(home)
        check("target=main 지정 시 main 으로 귀속",
              len(t41) == 1 and t41[0].split("T41: ", 1)[1].startswith("main/"),
              f"{t41} rc={r.returncode} {r.stderr[:150]}")


def test_citation_verifier_normalize():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("citation-verifier",))
        r = run(["bash", str(SCRIPTS / "t41-append.sh"), "citation-verifier-1", "구현 정확성",
                 "RESULT: FAIL 인용 오류"], home)
        t41 = history_t41(home)
        check("citation-verifier-1 → citation-verifier 정규화",
              len(t41) == 1 and "citation-verifier/구현 정확성" in t41[0],
              f"{t41} rc={r.returncode} {r.stderr[:150]}")


def test_underscore_normalize():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("qa", "citation-verifier"))
        r = run(["bash", str(SCRIPTS / "t41-append.sh"), "qa_v_rep", "범위 준수", "RESULT: BLOCKED 확인 필요"], home)
        t41 = history_t41(home)
        check("qa_v_rep → qa 정규화(general-purpose 로 새지 않음)",
              len(t41) == 1 and "qa/범위 준수" in t41[0] and "general-purpose" not in t41[0],
              f"{t41} rc={r.returncode} {r.stderr[:150]}")
        r = run(["bash", str(SCRIPTS / "t41-append.sh"), "qaxyz", "범위 준수", "RESULT: BLOCKED 확인 필요"], home)
        t41 = history_t41(home)
        check("구분자 없는 접두(qaxyz)는 여전히 정규화 안 됨", len(t41) == 2 and "general-purpose" in t41[1], str(t41))


def test_stop_role_alias():
    for name, want in (("sec-g1", "security/범위 준수"), ("qa-2", "qa/범위 준수"), ("foo", "general-purpose/범위 준수 — [orig=foo]")):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp, roles=("coder", "security", "qa"))
            tp = Path(tmp) / "agent.jsonl"
            write_transcript(tp, ["RESULT: BLOCKED 확인 필요"])
            r = run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                         {"hook_event_name": "SubagentStop", "name": name, "transcript_path": str(tp)})
            t41 = history_t41(home)
            check(f"stop 별칭 {name} → {want.split('/')[0]}", len(t41) == 1 and want in strip_id(t41[0]) and (name != "sec-g1" or "orig=" not in t41[0]),
                  f"{t41} rc={r.returncode} {r.stderr[:150]}")


def test_append_role_alias():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "security"))
        r = run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "sec-g1", "--signal", "RESULT: BLOCKED 확인 필요"], home)
        t41 = history_t41(home)
        check("append --from sec-g1 → security", len(t41) == 1 and "security/범위 준수" in t41[0] and "orig=" not in t41[0],
              f"{t41} rc={r.returncode} {r.stderr[:150]}")


def test_normalize_role_boundaries():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "security", "qa", "citation-verifier", "reviewer"))
        cases = (("citation-1", "citation-verifier"), ("citation", "citation-verifier"), ("sec1", "security"), ("sec-g1", "security"), ("sec_g1", "security"),
                 ("security", "security"), ("qa-p1", "qa"), ("qa2", "qa"), ("coder-1-2", "coder"),
                 ("unit5-security", "security"), ("unit5-qa", "qa"), ("unit12_reviewer", "reviewer"), ("unit3-coder-2", "coder"),
                 ("unitx-qa", ""), ("unit5qa", ""), ("unit", ""),
                 ("secure", ""), ("second", ""), ("coderx", ""), ("foo", ""), ("", ""))
        bad = []
        for raw, want in cases:
            r = run(["bash", "-c", '. "$1"; normalize_role "$2"', "_", str(SCRIPTS / "role-alias.sh"), raw], home)
            if r.stdout != want:
                bad.append((raw, want, r.stdout))
        check("normalize_role 경계: citation-1·sec1·sec-g1·security 는 정규화, secure·second·coderx·foo·빈 값은 표 밖(빈 문자열)", not bad, str(bad))


DESC = "sonnet: 후보 고리 원인 수정과 채택 지침 반영, 그리고 뒤에 붙은 아주 긴 설명 꼬리"
DESC40 = DESC[:40].rstrip()


def cand_summaries(home):
    f = home / ".claude/_evolve/candidates.tsv"
    return [ln.split("\t")[5] for ln in f.read_text(encoding="utf-8").splitlines()[1:] if ln] if f.exists() else []


def test_signal_carries_desc_and_from():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        payload = {"tool_name": "Agent", "tool_input": {"subagent_type": "qa", "description": DESC},
                   "tool_response": "검증 요약\nRESULT: FAIL 1"}
        run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home, payload)
        t41 = history_t41(home)
        want = f"unattributed/구현 정확성 — {DESC40} | from=qa | RESULT: FAIL 1"
        check("동기 경로: history 에 설명 40자 · from=qa · RESULT 줄", len(t41) == 1 and strip_id(t41[0]).endswith(want), str(t41))
        cs = cand_summaries(home)
        check("동기 경로: 후보는 건별 요약이 아니라 축 · 달 집계 한 줄(설명 · RESULT 는 history 에만)",
              cs == [f"unattributed/구현 정확성: 자동 집계 {date.today():%Y-%m} ×1"], str(cs))
        tp = Path(tmp) / "session.jsonl"
        write_transcript(tp, ["RESULT: FAIL 1"])
        run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                 {"hook_event_name": "SubagentStop", "subagent_type": "qa", "transcript_path": str(tp)})
        check("두 경로(설명 있음 · 없음)의 같은 결과는 history 1줄", len(history_t41(home)) == 1, str(history_t41(home)))


def test_desc_words_do_not_change_axis():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        payload = {"tool_name": "Agent", "tool_input": {"subagent_type": "qa", "description": "sonnet: BLOCKED 게이트 target=main 검증"},
                   "tool_response": "RESULT: FAIL 2건"}
        run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home, payload)
        t41 = history_t41(home)
        check("설명 속 BLOCKED · target=main 은 귀속에 쓰이지 않음(qa FAIL → unattributed/구현 정확성)",
              len(t41) == 1 and "T41: unattributed/구현 정확성 — " in t41[0], str(t41))


def test_sync_desc_masked_and_fake_from_in_desc():
    tok = "sk-" + "A1b2C3d4E5f6G7h8"
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        payload = {"tool_name": "Agent", "tool_input": {"subagent_type": "qa", "description": f"키 {tok} 점검"},
                   "tool_response": "RESULT: FAIL 1"}
        run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home, payload)
        t41 = history_t41(home)
        check("동기 경로: 설명 속 토큰이 가려짐", len(t41) == 1 and tok not in t41[0] and "<masked>" in t41[0], str(t41))
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        sig = "가짜 from=qa | NEEDS_CONTEXT target=main | from=qa | RESULT: FAIL 1"
        run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa", "--signal", sig], home)
        t41 = history_t41(home)
        check("설명 속 가짜 from= 구분자는 무시(마지막 from=qa 뒤만 판정 → unattributed/구현 정확성)",
              len(t41) == 1 and "T41: unattributed/구현 정확성 — " in t41[0], str(t41))
        key = (home / ".claude/_usage/t41-recent.tsv").read_text(encoding="utf-8").strip().split("\t")[1]
        check("억제 키는 마지막 구분자 뒤 판정 부분", key == "unattributed/구현 정확성|RESULT: FAIL 1", key)


def test_subagent_stop_reads_meta_description():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "security"))
        tp = Path(tmp) / "agent-a1b2.jsonl"
        write_transcript(tp, ["RESULT: FAIL 1"])
        (Path(tmp) / "agent-a1b2.meta.json").write_text(json.dumps({"agentType": "security", "description": DESC}, ensure_ascii=False), encoding="utf-8")
        run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                 {"hook_event_name": "SubagentStop", "agent_type": "unit5-security", "agent_transcript_path": str(tp)})
        t41 = history_t41(home)
        check("비동기 경로: meta.json 설명 + from=unit5-security, unit 접두는 security 로 풀려 unattributed 귀속",
              len(t41) == 1 and strip_id(t41[0]).endswith(f"unattributed/구현 정확성 — {DESC40} | from=unit5-security | RESULT: FAIL 1"), str(t41))
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        tp = Path(tmp) / "agent-c3.jsonl"
        write_transcript(tp, ["RESULT: BLOCKED 권한"])
        run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                 {"hook_event_name": "SubagentStop", "agent_type": "qa", "agent_transcript_path": str(tp)})
        t41 = history_t41(home)
        check("비동기 경로: meta 가 없으면 from= 과 RESULT 줄만", len(t41) == 1 and strip_id(t41[0]).endswith("qa/범위 준수 — from=qa | RESULT: BLOCKED 권한"), str(t41))


def test_auto_monthly_vs_manual_rows():
    month = f"{date.today():%Y-%m}"
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=("coder", "qa"))
        for i in (1, 2, 3):
            run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa", "--signal", f"from=qa | RESULT: FAIL {i}"], home)
        check("자동 기록 세 번 → 대장 1줄 ×3, history 는 3줄",
              cand_summaries(home) == [f"unattributed/구현 정확성: 자동 집계 {month} ×3"] and len(history_t41(home)) == 3,
              f"{cand_summaries(home)} {history_t41(home)}")
        for i in (1, 2, 3):
            run(["bash", str(SCRIPTS / "t41-append.sh"), "coder", "지시-위반", f"수기 기록 {i}: 범위 밖 파일을 고침"], home)
        cs = cand_summaries(home)
        check("수기 기록 세 번 → 건마다 1줄(집계 줄 불변)",
              cs[0].endswith(" ×3") and cs[1:] == [f"coder/지시-위반: 수기 기록 {i}: 범위 밖 파일을 고침" for i in (1, 2, 3)], str(cs))


FALSE_POSITIVES = (
    "FAIL 이 있으면 그 로그의 실패 이름과 단언 줄을 읽어 적는다",
    "FAIL 이 있으면 로그의 실패 이름을 적는다.",
    "  FAIL 이면 다시 돌린다",
    "FAIL이 있으면 실패 이름을 적는다",
    "BLOCKED 로 돌려주면 main 이 판단한다",
    "NEEDS_CONTEXT 를 반환하면 main 이 보강한다",
    "FAIL 시 로그 경로를 함께 적는다",
)
VERDICTS = ("RESULT: FAIL", "RESULT: FAIL(1)", "RESULT: FAIL target=coder", "RESULT: BLOCKED 훅이 막음", "FAIL",
            "FAIL: 단언 실패", "BLOCKED — 권한 없음", "NEEDS_CONTEXT", "BLOCKED 권한 부족", "FAIL 이유: 단언 실패", "FAIL 인용 오류")


def test_false_positive_lines_not_recorded():
    for hook in ("stop", "post"):
        bad = []
        for line in FALSE_POSITIVES:
            with tempfile.TemporaryDirectory() as tmp:
                home = make_home(tmp, roles=("coder", "qa"))
                text = f"검증 절차 요약\n{line}\n끝"
                if hook == "stop":
                    tp = Path(tmp) / "agent.jsonl"
                    write_transcript(tp, [text])
                    run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                             {"hook_event_name": "SubagentStop", "agent_type": "qa", "agent_transcript_path": str(tp)})
                else:
                    run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home,
                             {"tool_name": "Agent", "tool_input": {"subagent_type": "qa", "description": "d"}, "tool_response": text})
                if history_t41(home) or cand_summaries(home):
                    bad.append((line, history_t41(home), cand_summaries(home)))
        check(f"오탐 {len(FALSE_POSITIVES)}꼴({hook}): history · 대장 모두 무기록", not bad, str(bad))
        miss = []
        for line in VERDICTS:
            with tempfile.TemporaryDirectory() as tmp:
                home = make_home(tmp, roles=("coder", "qa"))
                text = f"검증 절차 요약\n{line}"
                if hook == "stop":
                    tp = Path(tmp) / "agent.jsonl"
                    write_transcript(tp, [text])
                    run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                             {"hook_event_name": "SubagentStop", "agent_type": "qa", "agent_transcript_path": str(tp)})
                else:
                    run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home,
                             {"tool_name": "Agent", "tool_input": {"subagent_type": "qa", "description": "d"}, "tool_response": text})
                if len(history_t41(home)) != 1 or len(cand_summaries(home)) != 1:
                    miss.append((line, history_t41(home), cand_summaries(home)))
        check(f"판정 줄 {len(VERDICTS)}꼴({hook}): history 1줄 · 대장 1줄", not miss, str(miss))


def test_two_hooks_share_regex():
    for var in ("T41_RX", "T41_NARR_RX"):
        rx = [re.search(var + r"='([^']*)'", (SCRIPTS / f).read_text(encoding="utf-8")).group(1)
              for f in ("agent-spawn-log.sh", "t41-subagent-stop.sh")]
        check(f"두 훅의 {var} 글자가 같음", rx[0] == rx[1], str(rx))


# REF: intent 2026-12-15-t41-attribute-by-review-target 기준 1 · 2 · 잘림. 귀속 · 원인 낱말 · 토큰 옮기기 사례 목록.
ROLES_ALL = ("coder", "qa", "reviewer", "security", "scout", "docs", "researcher", "planner")


def ledger_rows(home):
    p = home / ".claude/_evolve/t41-ledger.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x] if p.exists() else []


def axis_of(line):
    return strip_id(line).split("T41: ", 1)[1].split(" — ", 1)[0]


def test_review_attribution_cases():
    cases = (
        ("qa", "RESULT: FAIL", "unattributed/구현 정확성"),
        ("reviewer", "RESULT: FAIL", "unattributed/구현 정확성"),
        ("security", "RESULT: FAIL", "unattributed/구현 정확성"),
        ("qa-p1", "RESULT: FAIL", "unattributed/구현 정확성"),
        ("unit5-security", "RESULT: FAIL 2건", "unattributed/구현 정확성"),
        ("reviewer", "RESULT: REJECT 설계와 다름", "unattributed/구현 정확성"),
        ("reviewer", "판정: REJECT 설계와 다름", "unattributed/구현 정확성"),
        ("qa", "RESULT: FAIL target=docs", "docs/구현 정확성"),
        ("qa", "RESULT: FAIL target=main", "main/구현 정확성"),
        ("qa", "RESULT: FAIL target=researcher", "researcher/구현 정확성"),
        ("qa", "RESULT: FAIL target=planner", "planner/구현 정확성"),
        ("security", "RESULT: FAIL target=coder", "coder/구현 정확성"),
        ("reviewer", "RESULT: FAIL target=general-purpose", "general-purpose/구현 정확성"),
        ("qa", "RESULT: FAIL target=nosuchrole", "unattributed/구현 정확성"),
        ("qa", "RESULT: FAIL target=unattributed", "unattributed/구현 정확성"),
        ("qa", "RESULT: FAIL target=", "unattributed/구현 정확성"),
        ("qa", "RESULT: FAIL target=코더", "unattributed/구현 정확성"),
        ("qa", "RESULT: FAIL target=docs target=main", "docs/구현 정확성"),
        ("qa", "RESULT: FAIL cause=boundary target=docs", "docs/구현 정확성"),
        ("qa", "RESULT: FAIL (차단 6) target=docs cause=boundary", "docs/구현 정확성"),
        ("qa", "RESULT: FAIL(1) target=docs", "docs/구현 정확성"),
        ("qa", "RESULT: BLOCKED 권한", "qa/범위 준수"),
        ("reviewer", "RESULT: NEEDS_CONTEXT 입력 부족", "reviewer/범위 준수"),
        ("coder", "RESULT: FAIL", "coder/결과 실패"),
        ("scout", "RESULT: FAIL target=nosuchrole", "scout/결과 실패"),
        ("scout", "RESULT: FAIL target=unattributed", "scout/결과 실패"),
        ("scout", "RESULT: FAIL target=docs", "docs/결과 실패"),
    )
    bad = []
    for frm, sig, want in cases:
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp, roles=ROLES_ALL)
            r = run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", frm, "--signal", f"from={frm} | {sig}"], home)
            t41 = history_t41(home)
            if len(t41) != 1 or axis_of(t41[0]) != want or "[orig=" in t41[0]:
                bad.append((frm, sig, want, t41, r.stderr[:120]))
    check(f"기준 1 · 2: 검수자 귀속 사례 {len(cases)}꼴(target 없음 · 무효 → unattributed, 유효 → 그 역할, 비검수자 · BLOCKED 불변)", not bad, str(bad))
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=ROLES_ALL)
        run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa", "--signal", "sonnet: target=docs cause=boundary 검수 | from=qa | RESULT: FAIL 1"], home)
        t41 = history_t41(home)
        rows = ledger_rows(home)
        check("설명 칸의 target= · cause= 는 읽지 않음(unattributed, cause 칸 없음)",
              len(t41) == 1 and axis_of(t41[0]) == "unattributed/구현 정확성" and len(rows) == 1 and "cause" not in rows[0], f"{t41} {rows}")
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=ROLES_ALL)
        run(["bash", str(SCRIPTS / "t41-append.sh"), "unattributed", "구현 정확성", "수기 기록"], home)
        t41 = history_t41(home)
        check("수기 3인자 unattributed 는 general-purpose 로 바뀌지 않음", len(t41) == 1 and axis_of(t41[0]) == "unattributed/구현 정확성"
              and "[orig=" not in t41[0], str(t41))


CAUSES = ("spec-deviation", "spec-gap", "boundary", "regression", "test-gap", "fix-induced", "incomplete-fix", "doc-mismatch",
          "fact-error", "security", "false-claim", "env-process", "verifier-error")


def test_cause_field():
    bad = []
    for w in CAUSES:
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp, roles=ROLES_ALL)
            run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa", "--signal", f"from=qa | RESULT: FAIL target=docs cause={w}"], home)
            rows = ledger_rows(home)
            if len(rows) != 1 or rows[0].get("cause") != w:
                bad.append((w, rows))
    check("기준 3: 원인 낱말 열셋 각각이 대장 cause 칸으로", not bad, str(bad))
    cases = (
        ("RESULT: FAIL cause=nosuch", None),
        ("RESULT: FAIL cause=", None),
        ("RESULT: FAIL cause=boundaryX", None),
        ("RESULT: FAIL cause=Boundary", None),
        ("RESULT: FAIL cause=nosuch cause=boundary", None),
        ("RESULT: FAIL cause=boundary cause=regression", "boundary"),
        ("RESULT: FAIL target=main cause=doc-mismatch", "doc-mismatch"),
        ("RESULT: FAIL", None),
        ("RESULT: FAIL because=boundary", None),
        ("RESULT: FAIL x-cause=boundary", None),
        ("RESULT: FAIL (cause=boundary)", None),
        ("cause=boundary RESULT: FAIL", "boundary"),
        ("RESULT: FAIL 이유 cause=boundary", "boundary"),
        ("RESULT: FAIL 이유\tcause=boundary", "boundary"),
        ("RESULT: FAIL because=regression cause=boundary", "boundary"),
    )
    bad = []
    for sig, want in cases:
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp, roles=ROLES_ALL)
            r = run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa", "--signal", f"from=qa | {sig}"], home)
            rows = ledger_rows(home)
            if len(history_t41(home)) != 1 or len(rows) != 1 or rows[0].get("cause") != want or r.returncode != 0:
                bad.append((sig, want, rows, r.stderr[:120]))
    check(f"기준 3: 목록 밖 · 빈 값 · 둘 적힘(첫 것만) · 낱말 없음 {len(cases)}꼴, 줄은 늘 기록", not bad, str(bad))
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=ROLES_ALL)
        run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "coder", "--signal", "from=coder | RESULT: FAIL cause=regression"], home)
        rows = ledger_rows(home)
        check("비검수자 FAIL 도 cause 를 남김(귀속 coder/결과 실패 그대로)", len(rows) == 1 and rows[0].get("cause") == "regression"
              and rows[0]["role"] == "coder" and rows[0]["dim"] == "결과 실패", str(rows))


def hoist_fn(name):
    m = re.search(r"^t41_hoist\(\) \{\n.*?^\}\n", (SCRIPTS / name).read_text(encoding="utf-8"), re.DOTALL | re.MULTILINE)
    return m.group(0) if m else ""


def test_hoist_unit():
    fns = [hoist_fn(f) for f in ("agent-spawn-log.sh", "t41-subagent-stop.sh")]
    check("두 훅의 t41_hoist 글자가 같음", fns[0] != "" and fns[0] == fns[1], str([len(f) for f in fns]))
    long_plain = "RESULT: FAIL 검증 " + "가나다라 " * 30
    cases = (
        ("RESULT: FAIL", "RESULT: FAIL"),
        ("RESULT: FAIL target=x", "RESULT: FAIL target=x"),
        ("RESULT: FAIL target=x cause=y", "RESULT: FAIL target=x cause=y"),
        ("RESULT: FAIL cause=y target=x", "RESULT: FAIL target=x cause=y"),
        ("RESULT: FAIL (차단 6) target=x cause=y", "RESULT: FAIL target=x cause=y (차단 6)"),
        ("RESULT: FAIL(1) target=x", "RESULT: FAIL(1) target=x"),
        ("RESULT: FAIL(1) 앞말 target=x", "RESULT: FAIL(1) target=x 앞말"),
        ("RESULT: REJECT 설계 target=docs", "RESULT: REJECT target=docs 설계"),
        ("판정: REJECT 이유 cause=boundary", "판정: REJECT cause=boundary 이유"),
        ("FAIL 단언 target=main", "FAIL target=main 단언"),
        ("  RESULT: FAIL a target=x b target=y", "  RESULT: FAIL target=x a b target=y"),
        ("RESULT: FAIL a cause=p b cause=q", "RESULT: FAIL cause=p a b cause=q"),
        (long_plain, long_plain),
        ("RESULT: FAIL  두 칸  공백", "RESULT: FAIL  두 칸  공백"),
        ("RESULT: 실패 target=x", "RESULT: 실패 target=x"),
        ("RESULT: FAILx target=y", "RESULT: FAILx target=y"),
        ("RESULT: FAIL because=boundary", "RESULT: FAIL because=boundary"),
        ("RESULT: FAIL x-cause=boundary", "RESULT: FAIL x-cause=boundary"),
        ("RESULT: FAIL (cause=boundary)", "RESULT: FAIL (cause=boundary)"),
        ("RESULT: FAIL 이유\tcause=boundary", "RESULT: FAIL cause=boundary 이유"),
        ("RESULT: FAIL because=b 끝 cause=b", "RESULT: FAIL cause=b because=b 끝"),
        ("RESULT: FAIL xtarget=qa target=docs", "RESULT: FAIL target=qa x target=docs"),
        ("RESULT: FAIL(target=x) a target=y", "RESULT: FAIL(target=x) a target=y"),
        ("RESULT: FAIL(차단 cause=boundary) z cause=regression", "RESULT: FAIL(차단 cause=boundary) z cause=regression"),
    )
    bad = []
    for line, want in cases:
        r = subprocess.run(["bash", "-c", fns[0] + 'printf "%s\\n" "$1" | t41_hoist', "_", line], capture_output=True, text=True, check=False)
        if r.stdout != want + "\n":
            bad.append((line, want, r.stdout))
    r = subprocess.run(["bash", "-c", fns[0] + "printf '' | t41_hoist"], capture_output=True, text=True, check=False)
    if r.stdout != "" or r.returncode != 0:
        bad.append(("<빈 입력>", "", r.stdout))
    check(f"t41_hoist {len(cases) + 1}꼴: 토큰 없는 줄은 글자 그대로, 첫 target= · cause= 만 판정 토큰 뒤로", not bad, str(bad))


def read_by_append(line):
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=ROLES_ALL)
        run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa", "--signal", f"from=qa | {line}"], home)
        rows = ledger_rows(home)
        return (rows[0]["role"], rows[0].get("cause")) if len(rows) == 1 else None


def test_hoist_and_reader_pick_same_token():
    fn = hoist_fn("agent-spawn-log.sh")
    lines = ("RESULT: FAIL xtarget=qa target=docs", "RESULT: FAIL because=regression cause=boundary", "RESULT: FAIL x-cause=boundary",
             "RESULT: FAIL (cause=boundary)", "RESULT: FAIL 이유\tcause=boundary target=docs", "RESULT: FAIL(target=main) a target=docs",
             "RESULT: FAIL(차단 cause=boundary) z cause=regression", "RESULT: FAIL cause=nosuch target=docs cause=boundary",
             "RESULT: FAIL target=docs target=main cause=fact-error", "RESULT: FAIL atarget=planner")
    bad = []
    for line in lines:
        hoisted = subprocess.run(["bash", "-c", fn + 'printf "%s\\n" "$1" | t41_hoist', "_", line], capture_output=True, text=True,
                                 check=False).stdout.rstrip("\n")
        a, b = read_by_append(line), read_by_append(hoisted)
        if a is None or a != b:
            bad.append((line, hoisted, a, b))
    check(f"옮기기 전 · 뒤 줄에서 t41-append 가 같은 target · cause 를 고름({len(lines)}꼴)", not bad, str(bad))
    for hook in ("stop", "post"):
        got = []
        for line, want in (("RESULT: FAIL 이유\tcause=boundary", ("unattributed", "boundary")), ("RESULT: FAIL xtarget=qa target=docs", ("qa", None)),
                           ("RESULT: FAIL because=boundary", ("unattributed", None))):
            with tempfile.TemporaryDirectory() as tmp:
                home = make_home(tmp, roles=ROLES_ALL)
                if hook == "stop":
                    tp = Path(tmp) / "agent.jsonl"
                    write_transcript(tp, [f"요약\n{line}"])
                    run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                             {"hook_event_name": "SubagentStop", "agent_type": "qa", "agent_transcript_path": str(tp)})
                else:
                    run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home,
                             {"tool_name": "Agent", "tool_input": {"subagent_type": "qa", "description": "d"}, "tool_response": f"요약\n{line}"})
                rows = ledger_rows(home)
                res = (rows[0]["role"], rows[0].get("cause")) if len(rows) == 1 and len(history_t41(home)) == 1 else None
                if res != want:
                    got.append((line, want, res))
        check(f"훅 길({hook}): 탭 뒤 cause 읽힘 · xtarget 은 qa · because= 는 안 읽힘, 줄은 기록", not got, str(got))


def long_line():
    head, tail = "RESULT: FAIL (차단 여섯 건: ", ") target=docs cause=fact-error"
    return head + "가" * (100 - len(head) - len(tail)) + tail


def test_long_line_tokens_survive_cut():
    line = long_line()
    check("잘림 시험 줄은 100자", len(line) == 100, str(len(line)))
    for hook in ("stop", "post"):
        with tempfile.TemporaryDirectory() as tmp:
            home = make_home(tmp, roles=ROLES_ALL)
            if hook == "stop":
                tp = Path(tmp) / "agent.jsonl"
                write_transcript(tp, [f"요약\n{line}"])
                run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                         {"hook_event_name": "SubagentStop", "agent_type": "qa", "agent_transcript_path": str(tp)})
            else:
                run_hook(["bash", str(SCRIPTS / "agent-spawn-log.sh"), "post"], home,
                         {"tool_name": "Agent", "tool_input": {"subagent_type": "qa", "description": "d"}, "tool_response": f"요약\n{line}"})
            t41 = history_t41(home)
            rows = ledger_rows(home)
            check(f"잘림({hook}): 100자 줄에서 docs/구현 정확성 과 cause=fact-error 가 남음",
                  len(t41) == 1 and axis_of(t41[0]) == "docs/구현 정확성" and "target=docs cause=fact-error" in t41[0]
                  and len(rows) == 1 and rows[0].get("cause") == "fact-error", f"{t41} {rows}")


def test_feedback_family_unattributed_key():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=ROLES_ALL)
        ff = [sys.executable, "-I", str(SCRIPTS / "feedback_family.py")]
        r0 = run([*ff, "notice"], home)
        run(["bash", str(SCRIPTS / "t41-append.sh"), "--from", "qa", "--signal", "from=qa | RESULT: FAIL 1"], home)
        r1 = run([*ff, "notice"], home)
        r2 = run([*ff, "show", "fam-1"], home)
        try:
            key = json.loads(r2.stdout)["key"]
        except (ValueError, KeyError):
            key = None
        check("가짜 대장: feedback_family.py 가 auto:T41:unattributed/구현 정확성 계열을 만듦", key == "auto:T41:unattributed/구현 정확성",
              f"key={key} rc={r0.returncode},{r1.returncode},{r2.returncode} {r2.stdout[:200]} {r2.stderr[:200]}")


def test_find_actor_unattributed():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp, roles=ROLES_ALL)
        proj = home / ".claude/projects/p/S/subagents"
        proj.mkdir(parents=True)
        rtp = proj / "agent-q1.jsonl"
        write_transcript(rtp, ["RESULT: FAIL 1"])
        (proj / "agent-c1.jsonl").write_text("{}\n", encoding="utf-8")
        (proj / "agent-c1.meta.json").write_text('{"agentType": "coder"}', encoding="utf-8")
        r = run(["bash", str(SCRIPTS / "t41-ledger.sh"), "find-actor", str(rtp), "unattributed"], home)
        check("find-actor unattributed → 네 줄 모두 빈 칸(main 과 같은 길)", r.returncode == 0 and r.stdout == "\n\n\n\n", repr(r.stdout))
        stop = run_hook(["bash", str(SCRIPTS / "t41-subagent-stop.sh")], home,
                        {"hook_event_name": "SubagentStop", "agent_type": "qa", "session_id": "S", "agent_transcript_path": str(rtp)})
        rows = ledger_rows(home)
        check("qa FAIL(target 없음) 대장 행: role unattributed · 행위자 · n_cand 빈 칸",
              len(rows) == 1 and rows[0]["role"] == "unattributed" and rows[0]["actor"] == "" and rows[0]["actor_tp"] == ""
              and rows[0]["n_cand"] == "" and rows[0]["gap_s"] == "", f"{rows} {stop.stderr[:120]}")


for fn in (test_review_attribution_cases, test_cause_field, test_hoist_unit, test_hoist_and_reader_pick_same_token, test_long_line_tokens_survive_cut,
           test_feedback_family_unattributed_key, test_find_actor_unattributed,
           test_auto_monthly_vs_manual_rows, test_false_positive_lines_not_recorded, test_two_hooks_share_regex,
           test_signal_carries_desc_and_from, test_desc_words_do_not_change_axis, test_sync_desc_masked_and_fake_from_in_desc,
           test_subagent_stop_reads_meta_description,
           test_normalize_role_boundaries, test_append_role_alias, test_stop_role_alias, test_fixture1_subagent_stop_qap1, test_fixture2_sync_agentid_blocked,
           test_fixture3_async_ack_no_record, test_fixture4_result_pass_no_record,
           test_fixture5_agents_contract_line, test_san80_unchanged,
           test_target_override, test_citation_verifier_normalize, test_underscore_normalize):
    fn()

fail = 0
for name, ok, detail in results:
    print(f"{'OK  ' if ok else 'FAIL'} {name}")
    if not ok:
        print(f"       실제: {detail[:300]}")
    fail += 0 if ok else 1

print(f"\n{'ALL PASS' if fail == 0 else f'FAIL {fail}'} ({len(results)} checks)")
sys.exit(1 if fail else 0)
