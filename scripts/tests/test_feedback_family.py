"""feedback_family.py · feedback_review.py family-* 시험: 계열 횟수 · 3의 배수 물음 · 한 번만 쓰는 요약 · 월간 보고 대상 · 통로 분리 · 깨진 등록부 · 나쁜 값 · 쓰기 범위 · 결정 기록(families.jsonl).

의뢰서 intent/2026-12-08-monthly-feedback-review.md 개정 1 의 성공 기준을 시험 이름에 적는다(기준 1 · 2 · 3 · 4). 기준 5(세션 시작 점검)는
scripts/tests/test_usage_check_t41_note.py, 기준 6(띠 글자)은 mods/harness-mod/tests/feedback.test.ts, 물음 글 · 기록용 명령 · 새 진입점의 게이트 판정은
scripts/tests/test_plan_confirm_gate.py 에 있다. 파일 끝의 원인 · 신호 계열 묶음은 intent/2026-12-24-feedback-fires-per-cause.md 의 기준을 percause1 ~ 4 · 7 로 적는다. 2026-12-08 1차 검수 반송의 차단 A ~ D · main 설계 보정 1 · 2 는 시험 이름 앞에 «차단 A» 처럼 적는다.
격리: 임시 HOME 에 .claude/{_usage,_evolve} 를 짓고 스크립트를 HOME 을 바꿔 부른다(실제 ~/.claude 는 읽지도 쓰지도 않는다). 요약 글은 지어낸 것이다.
실행: uv run -q --with pytest python -m pytest scripts/tests/test_feedback_family.py -q -p no:cacheprovider
"""
import fcntl
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = str(ROOT / "scripts" / "feedback_family.py")
REVIEW = str(ROOT / "scripts" / "feedback_review.py")
sys.path.insert(0, str(ROOT / "scripts"))
import feedback_family as ff

HEADER = "id\tsource\t생성일\tbench_id\tstatus\t요약\tnote"
A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
RECORD_COMMANDS = {"status", "todo", "monthly", "show", "notice", "new", "add", "describe", "answer", "reports", "attach"}


@pytest.fixture
def home(tmp_path):
    (tmp_path / ".claude" / "_usage").mkdir(parents=True)
    (tmp_path / ".claude" / "_evolve").mkdir()
    return tmp_path


def env(home, **extra):
    return {**os.environ, "HOME": str(home), **extra}


def run(home, *args, script=SCRIPT):
    r = subprocess.run([sys.executable, "-I", script, *args], check=False, env=env(home), capture_output=True, text=True, timeout=30)
    return r.returncode, r.stdout, r.stderr


def jrun(home, *args, script=SCRIPT):
    rc, out, _ = run(home, *args, script=script)
    return rc, (json.loads(out) if out.strip() else None)


def reg_path(home):
    return home / ".claude" / "_evolve" / "feedback-families.json"


def reg(home):
    return json.loads(reg_path(home).read_text(encoding="utf-8"))


def ledger(home, rows):
    lines = [HEADER] + [f"{cid}\t{src}\t2026-12-08\t-\t{st}\t{text}\t" for cid, src, st, text in rows]
    (home / ".claude" / "_evolve" / "candidates.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")


# WHY: 2026-12-24 부터 source 가 T41 인 자동 집계 줄은 사용자 물음이 아니라 «원인 붙이기» 신호다. 물음 규칙 자체를 보는 시험은 source 를 AGG 로 두어 «그 밖의 계열»(auto:AGG:…)로 만든다.
def agg(n, axis="coder/검증", month="2026-12"):
    return f"{axis}: 자동 집계 {month} ×{n}"


def start(home, rows=()):
    ledger(home, list(rows))
    assert run(home, "notice")[0] == 0 and reg_path(home).exists()


def claim(home, sid=A):
    return jrun(home, "family-claim", sid, script=REVIEW)


def adopt(home, fid, mult):
    return run(home, "family-adopt", fid, str(mult), script=REVIEW)[0]


def link(home, fid, h):
    return run(home, "family-link", fid, h, script=REVIEW)


def family_of(home, text_part):
    out = jrun(home, "status")[1]
    return next(f for f in out["families"] if text_part in f["text"])


def git_commit(home, msg="c1", when=None):
    repo = home / ".claude"
    g = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-C", str(repo)]
    e = env(home, **({"GIT_COMMITTER_DATE": when, "GIT_AUTHOR_DATE": when} if when else {}))
    if not (repo / ".git").exists():
        subprocess.run([*g, "init", "-q"], check=True, env=e)
    (repo / "f.txt").write_text(msg, encoding="utf-8")
    subprocess.run([*g, "add", "f.txt"], check=True, env=e)
    subprocess.run([*g, "commit", "-q", "-m", msg], check=True, env=e)
    return subprocess.run([*g, "rev-parse", "--short=7", "HEAD"], check=True, env=e, capture_output=True, text=True).stdout.strip()


def test_criterion1_third_case_asks_once_skips_4_and_5_asks_again_at_6_and_done_restarts(home):
    start(home)
    for n in (1, 2):
        ledger(home, [("T41-1", "AGG", "pending", agg(n))])
        assert claim(home)[0] == 3
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    rc, out = claim(home, A)
    assert rc == 0 and out["mult"] == 3 and out["stage"] == 1 and out["count"] == 3 and out["block"] is False
    assert claim(home, B)[0] == 3
    for n in (4, 5):
        ledger(home, [("T41-1", "AGG", "pending", agg(n))])
        assert claim(home)[0] == 3
    ledger(home, [("T41-1", "AGG", "pending", agg(6))])
    rc, out = claim(home, B)
    assert rc == 0 and out["mult"] == 6 and out["stage"] == 2
    assert jrun(home, "status")[1]["ask_due"] == 0
    rc, _, err = run(home, "done", script=REVIEW)
    assert rc == 0, err
    out = jrun(home, "status")[1]
    assert out["families"] == [] and out["ask_due"] == 0
    assert claim(home)[0] == 3
    ledger(home, [("T41-1", "AGG", "pending", agg(8))])
    assert claim(home)[0] == 3
    ledger(home, [("T41-1", "AGG", "pending", agg(9))])
    rc, out = claim(home)
    assert rc == 0 and out["mult"] == 3 and out["stage"] == 1 and out["count"] == 3


def test_correction1_jump_2_to_7_asks_once_at_6(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(2))])
    assert claim(home)[0] == 3
    ledger(home, [("T41-1", "AGG", "pending", agg(7))])
    rc, out = claim(home)
    assert rc == 0 and (out["mult"], out["count"], out["stage"]) == (6, 7, 2)
    assert claim(home)[0] == 3
    ledger(home, [("T41-1", "AGG", "pending", agg(8))])
    assert claim(home)[0] == 3


def test_correction2_pattern_row_counts_three_and_aggregate_row_is_capped(home):
    start(home)
    ledger(home, [("T40-1", "T40", "pending", "지어낸 반복 요청 ×44")])
    assert family_of(home, "반복 요청")["count"] == ff.PATTERN_TIMES == 3
    rc, out = claim(home)
    assert rc == 0 and (out["mult"], out["stage"]) == (3, 1)
    ledger(home, [("T40-1", "T40", "expired", "지어낸 반복 요청 ×44"), ("T40-2", "T40", "pending", "지어낸 반복 요청 ×5")])
    assert family_of(home, "반복 요청")["count"] == 6
    ledger(home, [("T41-9", "AGG", "pending", agg(5000000, "big/x"))])
    assert family_of(home, "big/x")["count"] == ff.AGG_MAX == 999


def test_criterion1_per_case_rows_count_by_rows_and_session_grouping(home):
    start(home)
    ledger(home, [(f"T12-{i}", "T12", "pending", f"지어낸 교정 {i}") for i in (1, 2, 3, 4)])
    rc, out, _ = run(home, "new", "T12-1", "T12-2")
    fid = out.strip()
    assert rc == 0 and re.fullmatch(r"fam-[0-9]+", fid)
    assert claim(home)[0] == 3
    assert run(home, "add", fid, "T12-3")[0] == 0
    rc, c = claim(home)
    assert rc == 0 and c["family"] == fid and c["mult"] == 3
    assert run(home, "add", fid, "T12-4")[0] == 0
    assert claim(home)[0] == 3
    assert run(home, "add", fid, "T12-4")[0] == 3


def test_criterion1_concurrent_claims_have_one_winner(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    sids = [f"{i:08x}-0000-4000-8000-000000000000" for i in range(8)]
    procs = [subprocess.Popen([sys.executable, "-I", REVIEW, "family-claim", s], env=env(home), stdout=subprocess.PIPE, stderr=subprocess.PIPE) for s in sids]
    codes = [p.wait(timeout=30) for p in procs]
    assert sorted(codes) == [0] + [3] * 7
    (fam,) = reg(home)["families"].values()
    assert fam["asked"] == 3 and fam["asked_by"] == sids[codes.index(0)]


def test_criterion1_closed_or_expired_rows_keep_the_cycle_count(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(2))])
    assert family_of(home, "coder/검증")["count"] == 2
    ledger(home, [("T41-1", "AGG", "expired", agg(2)), ("T41-2", "AGG", "pending", agg(1, month="2027-01"))])
    assert family_of(home, "coder/검증")["count"] == 3
    rc, c = claim(home)
    out = jrun(home, "status")[1]
    assert rc == 0 and c["count"] == 3 and [(f["id"], f["count"]) for f in out["families"]] == [(c["family"], 3)]


def test_rejected_family_is_asked_again_at_the_next_multiple(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    fid = claim(home)[1]["family"]
    assert run(home, "answer", fid, "3", "reject")[0] == 0
    ledger(home, [("T41-1", "AGG", "pending", agg(6))])
    rc, c = claim(home)
    assert rc == 0 and c["family"] == fid and c["mult"] == 6


def test_criterion2_summary_is_written_once_and_kept(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(1))])
    assert run(home, "notice")[0] == 0
    fid = family_of(home, "coder/검증")["id"]
    texts = ("검증 빠뜨림", "검수 단계에서 시험 실행을 건너뛰어 FAIL 이 났다 · 통과 선언 전에 증거가 없었기 때문", "예시 하나: 지어낸 함수의 경계값 시험을 돌리지 않음")
    assert run(home, "describe", fid, *texts)[0] == 0
    before = reg_path(home).read_bytes()
    rc, _, err = run(home, "describe", fid, "다른 제목", "다른 요약", "다른 예시")
    assert rc == 3 and "이미" in err and reg_path(home).read_bytes() == before
    for n in (2, 5):
        ledger(home, [("T41-1", "AGG", "pending", agg(n))])
        claim(home)
        f = family_of(home, "coder/검증")
        assert (f["title"], f["summary"], f["example"]) == texts
    rc, show = jrun(home, "show", fid)
    assert rc == 0 and (show["title"], show["summary"], show["example"]) == texts


def test_criterion3_stage_numbers_for_3_6_9_12(home):
    start(home)
    got = []
    for n in (3, 6, 9, 12):
        ledger(home, [("T41-1", "AGG", "pending", agg(n))])
        rc, o = claim(home)
        assert rc == 0
        got.append((o["mult"], o["stage"], o["block"]))
    assert got == [(3, 1, False), (6, 2, False), (9, 3, False), (12, 3, True)]
    assert claim(home)[0] == 3


def make_monthly_fixture(home):
    start(home)
    names = ["a", "b", "c", "d", "e", "h", "g"]
    ledger(home, [(f"T41-{n}", "AGG", "pending", agg(2 if n == "d" else 3, f"{n}/x")) for n in names])
    assert run(home, "notice")[0] == 0
    fam = {v["key"].split(":")[-1].split("/")[0]: k for k, v in reg(home)["families"].items()}
    claimed = [claim(home)[1]["family"] for _ in range(5)]
    assert sorted(claimed) == sorted(fam[n] for n in "abceh")
    return fam


def test_criterion4_adopted_with_commit_is_processed_and_reject_hold_stay_targets(home):
    fam = make_monthly_fixture(home)
    assert adopt(home, fam["a"], 3) == 0
    h = git_commit(home, "feat: 지어낸 규칙 반영")
    assert link(home, fam["a"], "0" * 7)[0] == 1
    assert link(home, fam["a"], h)[0] == 0
    assert run(home, "answer", fam["b"], "3", "reject")[0] == 0
    assert run(home, "answer", fam["c"], "3", "hold")[0] == 0
    assert adopt(home, fam["e"], 3) == 0
    rc, m = jrun(home, "monthly")
    assert rc == 0
    assert [(p["id"], p["mult"], p["commit"], p["subject"]) for p in m["processed"]] == [(fam["a"], 3, h, "feat: 지어낸 규칙 반영")]
    reasons = {t["id"]: t["reason"] for t in m["targets"]}
    assert reasons == {fam["b"]: "reject", fam["c"]: "hold", fam["d"]: "under3", fam["e"]: "adopt-no-commit", fam["h"]: "unanswered", fam["g"]: "due-unasked"}
    assert m["counts"] == {"processed": 1, "targets": 6, "unassigned": 0, "unattached": 0}
    assert run(home, "done", script=REVIEW)[0] == 0
    st = json.loads(run(home, "status", script=REVIEW)[1])
    assert st["families"] == {"targets": 0, "processed": 0, "unassigned": 0, "unattached": 0}
    m = jrun(home, "monthly")[1]
    assert m["processed"] == [] and m["targets"] == []


def test_blockC_processed_only_at_the_highest_reached_multiple(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    fid = claim(home)[1]["family"]
    assert adopt(home, fid, 3) == 0
    assert link(home, fid, git_commit(home))[0] == 0
    assert [p["id"] for p in jrun(home, "monthly")[1]["processed"]] == [fid]
    ledger(home, [("T41-1", "AGG", "pending", agg(6))])
    m = jrun(home, "monthly")[1]
    assert m["processed"] == [] and [(t["id"], t["reason"]) for t in m["targets"]] == [(fid, "due-unasked")]
    assert claim(home)[1]["mult"] == 6
    assert jrun(home, "monthly")[1]["targets"][0]["reason"] == "unanswered"
    assert adopt(home, fid, 6) == 0
    assert jrun(home, "monthly")[1]["targets"][0]["reason"] == "adopt-no-commit"
    time.sleep(1)
    assert link(home, fid, git_commit(home, "c2"))[0] == 0
    p = jrun(home, "monthly")[1]["processed"]
    assert [(x["id"], x["mult"]) for x in p] == [(fid, 6)]


@pytest.mark.parametrize("order", ["3-then-6", "6-then-3"])
def test_blockC_the_highest_multiple_answer_decides_regardless_of_order(home, order):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(6))])
    fid = claim(home)[1]["family"]
    if order == "3-then-6":
        assert adopt(home, fid, 3) == 0 and run(home, "answer", fid, "6", "reject")[0] == 0
    else:
        assert run(home, "answer", fid, "6", "reject")[0] == 0 and adopt(home, fid, 3) == 0
    assert jrun(home, "monthly")[1]["targets"][0]["reason"] == "reject"
    assert adopt(home, fid, 6) == 0
    assert jrun(home, "monthly")[1]["targets"][0]["reason"] == "adopt-no-commit"


def test_blockA_record_channel_cannot_adopt_link_or_claim(home):
    assert set(ff.COMMANDS) == RECORD_COMMANDS
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3)), ("T12-1", "T12", "pending", "지어낸 교정")])
    assert run(home, "notice")[0] == 0
    fid = next(iter(reg(home)["families"]))
    h = git_commit(home)
    tries = [("answer", fid, "3", "adopt"), ("answer", fid, "0", "adopt"), ("claim-ask", A), ("link", fid, h), ("family-adopt", fid, "3"),
             ("family-link", fid, h), ("family-claim", A), ("adopt", fid, "3")]
    for name in sorted(ff.COMMANDS):
        tries += [(name,), (name, fid), (name, fid, "3", "adopt"), (name, A), (name, fid, h), (name, "T12-1", fid)]
    for args in tries:
        run(home, *args)
        f = reg(home)["families"][fid]
        assert f["asked"] == 0 and all(d["answer"] != "adopt" and d["commit"] is None for d in f["decisions"]), args
    assert run(home, "answer", fid, "3", "adopt")[0] == 1


def test_blockA_link_needs_a_commit_after_the_adopt_answer_and_never_overwrites(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    old = git_commit(home, "옛 커밋", when="2001-01-01T00:00:00Z")
    fid = claim(home)[1]["family"]
    assert link(home, fid, old)[0] == 3
    assert adopt(home, fid, 3) == 0
    rc, _, err = link(home, fid, old)
    assert rc == 3 and "앞선" in err
    new = git_commit(home, "새 커밋")
    assert link(home, fid, new)[0] == 0
    assert link(home, fid, new)[0] == 0
    newer = git_commit(home, "더 새 커밋")
    before = reg_path(home).read_bytes()
    rc, _, err = link(home, fid, newer)
    assert rc == 3 and "덮어쓰지" in err and reg_path(home).read_bytes() == before
    assert jrun(home, "show", fid)[1]["adopted"][0]["commit"] == new


def test_review_status_carries_family_counts(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(1)), ("T12-1", "T12", "pending", "지어낸 교정")])
    assert run(home, "done", script=REVIEW)[0] == 0
    ledger(home, [("T41-1", "AGG", "pending", agg(2)), ("T12-1", "T12", "pending", "지어낸 교정"), ("T12-2", "T12", "pending", "지어낸 교정 2")])
    before = reg_path(home).read_bytes()
    st = json.loads(run(home, "status", script=REVIEW)[1])
    assert st["families"] == {"targets": 1, "processed": 0, "unassigned": 1, "unattached": 0}
    assert reg_path(home).read_bytes() == before
    assert run(home, "notice")[0] == 0
    st = json.loads(run(home, "status", script=REVIEW)[1])
    assert st["families"] == {"targets": 1, "processed": 0, "unassigned": 1, "unattached": 0}


def test_blockE_monthly_binds_machine_rows_before_listing(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(2, "new/x")), ("T41-2", "AGG", "pending", agg(4, "other/y"))])
    assert reg(home)["families"] == {}
    rc, m = jrun(home, "monthly")
    assert rc == 0
    fams = reg(home)["families"]
    by_key = {v["key"]: k for k, v in fams.items()}
    got = sorted((t["id"], t["reason"], t["count"]) for t in m["targets"])
    assert got == sorted([(by_key["auto:AGG:new/x"], "under3", 2), (by_key["auto:AGG:other/y"], "due-unasked", 4)])
    assert m["counts"]["targets"] == 2
    assert run(home, "done", script=REVIEW)[0] == 0


def test_blockE_monthly_without_registry_writes_nothing(home):
    ledger(home, [("T41-1", "AGG", "pending", agg(2))])
    assert jrun(home, "monthly") == (2, {"state": None, "reason": "no-registry"})
    assert not reg_path(home).exists()


def test_blockF_record_channel_cannot_change_membership(home):
    assert "move" not in ff.COMMANDS
    start(home)
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정"), ("T12-2", "T12", "pending", "지어낸 교정 2"), ("T41-1", "AGG", "pending", agg(3))])
    f1 = run(home, "new", "T12-1")[1].strip()
    f2 = run(home, "new", "T12-2")[1].strip()
    assert run(home, "notice")[0] == 0
    before = dict(reg(home)["map"])
    auto = before["T41-1"]
    for name in sorted(ff.COMMANDS) + ["move", "family-move"]:
        for args in ((name, "T12-1", f2), (name, f2, "T12-1"), (name, "T41-1", f1), (name, f1, "T41-1"), (name, "T12-1"), (name, "T41-1")):
            run(home, *args)
            assert reg(home)["map"] == before, args
    assert run(home, "move", "T12-1", f2)[0] == 1
    assert run(home, "new", "T12-1")[0] == 3 and run(home, "add", f2, "T12-1")[0] == 3
    assert run(home, "new", "T41-1")[0] == 3 and run(home, "add", f1, "T41-1")[0] == 3
    assert reg(home)["map"] == before and auto == before["T41-1"]


def test_new_and_add_refuse_machine_keyed_rows_before_and_after_binding(home):
    # WHY: 기계 열쇠 줄(자동 집계 · 반복 패턴)은 notice · monthly 가 묶는다. 세션이 new · add 로 먼저 집어 가면 열쇠와 다른 계열에 묶인다(2026-12-08 검수 3회차 비차단 라).
    start(home)
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정"), ("T41-1", "AGG", "pending", agg(2)), ("T40-1", "T40", "pending", "지어낸 반복 요청 ×5")])
    f1 = run(home, "new", "T12-1")[1].strip()
    for bound in (False, True):
        if bound:
            assert run(home, "notice")[0] == 0
            assert {"T41-1", "T40-1"} <= set(reg(home)["map"])
        before = reg(home)
        for cid in ("T41-1", "T40-1"):
            assert run(home, "new", cid)[0] == 3, (bound, cid)
            assert run(home, "add", f1, cid)[0] == 3, (bound, cid)
            assert reg(home) == before, (bound, cid)


def test_blockF_processed_shows_how_many_more_came_after(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    fid = claim(home)[1]["family"]
    assert adopt(home, fid, 3) == 0 and link(home, fid, git_commit(home, "feat: 지어낸 반영"))[0] == 0
    ledger(home, [("T41-1", "AGG", "pending", agg(5))])
    (p,) = jrun(home, "monthly")[1]["processed"]
    assert (p["mult"], p["count"], p["after"], p["subject"]) == (3, 5, 2, "feat: 지어낸 반영")


def test_same_multiple_later_written_answer_wins_even_if_its_clock_is_earlier(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(6))])
    fid = claim(home)[1]["family"]
    r = reg(home)
    now = r["families"][fid]["asked_at"]
    r["families"][fid]["decisions"] = [{"cycle": r["cycle"], "mult": 6, "answer": "reject", "at": now, "commit": None, "subject": None},
                                       {"cycle": r["cycle"], "mult": 6, "answer": "adopt", "at": now - 30, "commit": None, "subject": None}]
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    assert jrun(home, "monthly")[1]["targets"][0]["reason"] == "adopt-no-commit"


def test_ledger_text_is_cleaned_in_todo_show_and_monthly(home):
    start(home)
    dirty = "지어낸" + chr(0x202E) + "교정" + chr(0x85) + "끝"
    ledger(home, [("T12-1", "T12", "pending", dirty), ("T12-2", "T12", "pending", dirty)])
    todo = run(home, "todo")[1]
    fid = run(home, "new", "T12-2")[1].strip()
    outs = [todo, run(home, "show", fid)[1], run(home, "monthly")[1]]
    for out in outs:
        assert chr(0x202E) not in out and "\\u202e" not in out and chr(0x85) not in out and "\\u0085" not in out
    assert "지어낸 교정 끝" in todo


def test_done_fails_whole_when_the_family_lock_is_held(home):
    start(home, [("T41-1", "AGG", "pending", agg(1))])
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    before = reg_path(home).read_bytes()
    fd = os.open(home / ".claude" / "_evolve" / "feedback-families.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run(home, "done", script=REVIEW)[0] == 4
    finally:
        os.close(fd)
    assert reg_path(home).read_bytes() == before and not (home / ".claude" / "_usage" / "feedback-review.json").exists()


def test_answer_needs_an_asked_multiple(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    assert run(home, "notice")[0] == 0
    fid = family_of(home, "coder/검증")["id"]
    assert adopt(home, fid, 3) == 3
    claim(home)
    assert adopt(home, fid, 6) == 3
    assert adopt(home, fid, 3) == 0
    assert link(home, fid, "abcdef0")[0] == 1


def test_decision_history_drops_the_oldest_past_cycle_entry(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    fid = claim(home)[1]["family"]
    r = reg(home)
    past = r["cycle"] - 1000
    r["families"][fid]["decisions"] = [{"cycle": past, "mult": 3, "answer": "hold", "at": past + i, "commit": None, "subject": None}
                                       for i in range(ff.MAX_DECISIONS)]
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    assert run(home, "answer", fid, "3", "reject")[0] == 0
    ds = reg(home)["families"][fid]["decisions"]
    assert len(ds) == ff.MAX_DECISIONS and ds[0]["at"] == past + 1 and ds[-1]["answer"] == "reject"


def test_notice_once_per_new_list(home):
    start(home)
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정")])
    out = run(home, "notice")[1]
    assert out.startswith("FEEDBACK_FAMILY_TODO: 계열 밖 후보 1건 · 요약 전 계열 0개") and "사용자 보고 없이" in out
    assert run(home, "notice")[1] == ""
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정"), ("T41-1", "AGG", "pending", agg(1))])
    out = run(home, "notice")[1]
    assert "계열 밖 후보 1건 · 요약 전 계열 1개" in out
    rc, out, _ = run(home, "todo")
    assert rc == 0 and "T12-1" in out and "요약 전 계열 1개" in out and "지시가 아니다" in out


def test_status_shows_machine_key_before_sync_and_claim_syncs(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(4))])
    out = jrun(home, "status")[1]
    assert out["families"][0]["id"] is None and out["ask_due"] == 1
    rc, c = claim(home)
    assert rc == 0 and c["mult"] == 3 and jrun(home, "status")[1]["families"][0]["id"] == c["family"]


def test_gated_family_move_changes_the_family(home):
    start(home)
    ledger(home, [(f"T12-{i}", "T12", "pending", f"지어낸 교정 {i}") for i in (1, 2)])
    f1 = run(home, "new", "T12-1")[1].strip()
    f2 = run(home, "new", "T12-2")[1].strip()
    assert run(home, "family-move", "T12-1", f2, script=REVIEW)[0] == 0
    assert jrun(home, "show", f2)[1]["count"] == 2 and jrun(home, "show", f1)[1]["count"] == 0
    assert run(home, "family-move", "T12-9", f2, script=REVIEW)[0] == 3
    assert run(home, "family-move", "T12-1", "fam-99", script=REVIEW)[0] == 3
    assert run(home, "family-move", "../x", f2, script=REVIEW)[0] == 1


def test_show_lists_every_candidate_id_and_adopted_history_across_cycles(home):
    start(home)
    ledger(home, [(f"T12-{i}", "T12", "pending", f"지어낸 교정 {i}") for i in range(15)])
    fid = run(home, "new", *[f"T12-{i}" for i in range(15)])[1].strip()
    claim(home)
    assert adopt(home, fid, 15) == 0
    h = git_commit(home)
    assert link(home, fid, h)[0] == 0
    assert run(home, "done", script=REVIEW)[0] == 0
    s = jrun(home, "show", fid)[1]
    assert len(s["ids"]) == 15 and len(s["rows"]) == 10 and s["decisions"] == []
    assert [(x["mult"], x["stage"], x["commit"]) for x in s["adopted"]] == [(15, 3, h)]


def test_blockB_bad_machine_keys_become_loose_rows_and_the_registry_stays_valid(home):
    start(home)
    ledger(home, [("T40-1", "T40", "pending", "지어낸 반복" + chr(0x2028) + "요청 ×5"), ("T41-1", "AGG", "pending", agg(3, "x" * 420))])
    rc, out, _ = run(home, "notice")
    assert rc == 0 and "계열 밖 후보 2건" in out
    assert jrun(home, "status")[0] == 0 and reg(home)["families"] == {}
    assert run(home, "new", "T40-1")[0] == 0 and jrun(home, "status")[0] == 0


def test_blockB_save_refuses_a_registry_that_would_read_as_broken(home, monkeypatch):
    start(home)
    before = reg_path(home).read_bytes()
    bad = ff.fresh([], int(time.time()))
    bad["seq"] = 1
    bad["families"]["fam-1"] = {"key": "auto:T41:" + "x" * 400, "title": None, "summary": None, "example": None, "asked": 0, "asked_at": None,
                                "asked_by": None, "created": int(time.time()), "decisions": []}
    monkeypatch.setenv("HOME", str(home))
    assert ff.save(bad, int(time.time())) is False
    assert reg_path(home).read_bytes() == before and jrun(home, "status")[0] == 0


BROKEN = ["{", '{"version": 2}', "[]", json.dumps({"version": 1, "cycle": 1, "seq": 0, "families": {}, "map": {}, "base": {}, "notice": None, "x": 1}),
          json.dumps({"version": 1, "cycle": 4102444800, "seq": 0, "families": {}, "map": {}, "base": {}, "notice": None}),
          json.dumps({"version": 1, "cycle": 1, "seq": 0, "families": {}, "map": {"T12-1": "fam-1"}, "base": {}, "notice": None})]


@pytest.mark.parametrize("raw", BROKEN)
def test_broken_registry_is_never_rewritten_and_is_reported(home, raw):
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정"), ("T41-1", "AGG", "pending", agg(3))])
    reg_path(home).write_text(raw, encoding="utf-8")
    for args in (("new", "T12-1"), ("add", "fam-1", "T12-1"), ("describe", "fam-1", "가", "나", "다"), ("answer", "fam-1", "3", "reject")):
        assert run(home, *args)[0] == 2, args
    rc, out, _ = run(home, "notice")
    assert rc == 0 and out.strip() == ff.BROKEN_LINE
    for args in (("family-claim", A), ("family-adopt", "fam-1", "3"), ("family-move", "T12-1", "fam-1")):
        assert run(home, *args, script=REVIEW)[0] == 2
    assert reg_path(home).read_text(encoding="utf-8") == raw
    assert jrun(home, "status") == (2, {"state": None, "reason": "broken"})
    assert jrun(home, "monthly") == (2, {"state": None, "reason": "broken"})
    rc, _, err = run(home, "done", script=REVIEW)
    assert rc == 0 and "깨져" in err and reg_path(home).read_text(encoding="utf-8") == raw
    assert (home / ".claude" / "_usage" / "feedback-review.json").exists()


def test_links_are_refused(home, tmp_path_factory):
    outside = tmp_path_factory.mktemp("outside")
    target = outside / "victim.json"
    target.write_text("keep", encoding="utf-8")
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    reg_path(home).symlink_to(target)
    assert run(home, "notice")[1].strip() == ff.BROKEN_LINE
    assert run(home, "new", "T41-1")[0] == 2 and run(home, "family-claim", A, script=REVIEW)[0] == 2
    assert target.read_text(encoding="utf-8") == "keep" and reg_path(home).is_symlink()
    evolve = home / ".claude" / "_evolve"
    moved = outside / "evolve"
    evolve.rename(moved)
    evolve.symlink_to(moved)
    (moved / "feedback-families.json").unlink()
    assert run(home, "notice")[0] == 4
    assert not (moved / "feedback-families.json").exists()


@pytest.mark.parametrize("args", [
    ("describe", "fam-0", "가", "나", "다"), ("describe", "../x", "가", "나", "다"), ("describe", "FAM-1", "가", "나", "다"),
    ("describe", "fam-1x", "가", "나", "다"), ("describe", "xfam-1", "가", "나", "다"), ("describe", "fam-1234567", "가", "나", "다"),
    ("describe", "fam-1", "가\n둘", "나", "다"), ("describe", "fam-1", "가", "나\r", "다"), ("describe", "fam-1", "가" * 41, "나", "다"),
    ("describe", "fam-1", "가", "나" * 201, "다"), ("describe", "fam-1", " ", "나", "다"), ("describe", "fam-1", "가", "나", "다" + chr(0x202E)),
    ("describe", "fam-1", "가" + chr(0x061C), "나", "다"), ("describe", "fam-1", "가" + chr(0xE0041), "나", "다"), ("describe", "fam-1", "가" + chr(0x00AD), "나", "다"),
    ("move", "T41-1", "fam-1"), ("new", "../T12-1"), ("new", "T12-1", "T12-1"), ("answer", "fam-1", "4", "reject"), ("answer", "fam-1", "3", "maybe"), ("answer", "fam-1", "03", "hold"),
    ("answer", "fam-1x", "3", "hold"), ("show", "fam-x"), ("show", "fam-1 "), ("status", "x"), ("claim-ask", A), ("link", "fam-1", "abcdef0"), ("bogus",), (),
])
def test_bad_values_are_refused(home, args):
    start(home, [("T41-1", "AGG", "pending", agg(1))])
    before = reg_path(home).read_bytes()
    assert run(home, *args)[0] == 1
    assert reg_path(home).read_bytes() == before


@pytest.mark.parametrize("args", [("family-claim", "nope"), ("family-adopt", "fam-1x", "3"), ("family-adopt", "fam-1", "4"), ("family-link", "fam-1", "XYZ1234")])
def test_gated_entry_points_refuse_bad_values(home, args):
    start(home, [("T41-1", "AGG", "pending", agg(1))])
    before = reg_path(home).read_bytes()
    assert run(home, *args, script=REVIEW)[0] == 1
    assert reg_path(home).read_bytes() == before


def test_invalid_utf8_argument_is_a_value_error_without_temp_files(home):
    start(home)
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정")])
    fid = run(home, "new", "T12-1")[1].strip()
    before = reg_path(home).read_bytes()
    r = subprocess.run([sys.executable, "-I", SCRIPT, "describe", fid, b"\xff\xfe", "요약", "예시"], env=env(home), capture_output=True, timeout=30, check=False)
    assert r.returncode == 1 and reg_path(home).read_bytes() == before
    assert [p.name for p in (home / ".claude" / "_evolve").iterdir() if p.name.endswith(".tmp")] == []


def test_tabs_become_spaces_and_spaces_collapse(home):
    start(home)
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정")])
    fid = run(home, "new", "T12-1")[1].strip()
    assert run(home, "describe", fid, "제목\t하나", "  요약   하나 ", "예시")[0] == 0
    show = jrun(home, "show", fid)[1]
    assert show["title"] == "제목 하나" and show["summary"] == "요약 하나"


def tree(root):
    out = {}
    for d, _dirs, files in os.walk(root):
        if ".git" in Path(d).parts:
            continue
        for f in files:
            p = Path(d) / f
            if p.name.startswith("feedback-families."):
                continue
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


def test_every_command_writes_only_the_registry(home):
    ledger(home, [("T12-1", "T12", "pending", "지어낸 교정"), ("T12-2", "T12", "pending", "지어낸 교정 2"), ("T41-1", "AGG", "pending", agg(1))])
    (home / ".claude" / "_usage" / "candidates-reviewed-last").write_text("", encoding="utf-8")
    (home / ".claude" / "_usage" / "feedback-review.json").write_text("{}", encoding="utf-8")
    (home / ".claude" / "rules").mkdir()
    (home / ".claude" / "rules" / "a.md").write_text("규칙", encoding="utf-8")
    run(home, "notice")
    body = (home / ".claude" / "_evolve" / "candidates.tsv").read_text(encoding="utf-8").replace("×1", "×4")
    (home / ".claude" / "_evolve" / "candidates.tsv").write_text(body, encoding="utf-8")
    h = git_commit(home)
    before = tree(home)
    fid = run(home, "new", "T12-1")[1].strip()
    args = {"status": (), "todo": (), "monthly": (), "show": (fid,), "notice": (), "new": ("T12-2",), "add": (fid, "T12-2"),
            "describe": (fid, "가", "나", "다"), "answer": (fid, "3", "hold"), "reports": (fid,), "attach": (fid, "none")}
    assert set(args) == set(ff.COMMANDS)
    auto = claim(home)[1]["family"]
    rcs = {name: run(home, name, *args[name])[0] for name in ff.COMMANDS}
    assert adopt(home, auto, 3) == 0 and link(home, auto, h)[0] == 0
    assert run(home, "family-move", "T12-2", auto, script=REVIEW)[0] == 0
    # WHY: 결정 기록(계획 2026-12-16-feedback-log.md 2-1)만 예외다. answer 는 물음을 맡지 않은 fid 라 거부(3)되어 줄이 없고, adopt · link 가 한 줄씩이다.
    after = tree(home)
    log = after.pop(".claude/_audit/feedback-log/families.jsonl", None)
    events = [json.loads(x)["event"] for x in (home / ".claude" / "_audit" / "feedback-log" / "families.jsonl").read_text(encoding="utf-8").splitlines()]
    assert log is not None and after == before and rcs["answer"] == 3 and events == ["adopt", "link"]
    leftovers = [p.name for p in (home / ".claude" / "_evolve").iterdir() if p.name.endswith(".tmp")]
    assert leftovers == [] and oct(reg_path(home).stat().st_mode & 0o777) == oct(0o600)


def test_bad_ranges_match_the_band():
    src = (ROOT / "mods" / "harness-mod" / "hooks" / "band" / "model.js").read_text(encoding="utf-8")
    body = re.search(r"export const STRIP_RANGES = \[(.*?)\]\n", src, re.DOTALL).group(1)
    band = {(int(a, 16), int(b, 16)) for a, b in re.findall(r"\[(0x[0-9a-fA-F]+), (0x[0-9a-fA-F]+)\]", body)}
    assert band == set(ff.BAD_RANGES) and len(band) == 13


def test_contract_with_the_band_and_the_gate():
    band = (ROOT / "mods" / "harness-mod" / "hooks" / "band" / "feedback.js").read_text(encoding="utf-8")
    m = re.search(r"export const FAM_ID = /\^(.+)\$/", band)
    assert m and m.group(1) == ff.FAM_ID.pattern
    assert re.search(r"export const ASK_STEP = (\d+)", band).group(1) == str(ff.ASK_STEP)
    assert re.search(r"const CAUSE_ID = /\^(.+)\$/", band).group(1).replace(r"\d", "[0-9]") == ff.CAUSE_ID.pattern
    skill = (ROOT / "skills" / "learn-from-feedback" / "SKILL.md").read_text(encoding="utf-8")
    for name in ("FAMILY_SECTION", "SIGNAL_SECTION"):
        path, section = re.search(rf"export const {name} = '([^§']+) § ([^']+)'", band).groups()
        assert path == "skills/learn-from-feedback/SKILL.md" and f"\n## {section}\n" in skill
    assert "\n## 계열 묶기와 첫 요약\n" in skill
    gate = json.loads((ROOT / "config" / "plan-confirm-gate.json").read_text(encoding="utf-8"))
    assert gate["record_commands"] == ["~/.claude/scripts/oversight-append.sh", "~/.claude/scripts/feedback_family.py", "~/.claude/scripts/band_papers.py"]
    wiring = (ROOT / "mods" / "harness-mod" / "hooks" / "register.js").read_text(encoding="utf-8")
    assert "/scripts/feedback_review.py', 'family-claim'" in wiring and "'claim-ask'" not in wiring


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="no /usr/bin/python3")
def test_runs_with_the_band_interpreter(home):
    start(home, [("T41-1", "AGG", "pending", agg(1))])
    r = subprocess.run(["/usr/bin/python3", "-I", SCRIPT, "status"], check=False, env=env(home), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and json.loads(r.stdout)["state"] == "ok"


# REF: 2026-12-15 의뢰서 개정 3 · 계획 2026-12-15-manager-direct-family-fix.md 3절 묶음 나 4 · 5번(결정의 선택 칸 by · note · consulted 와 월간 manager 목록).
NOTE = "검수 반송 표 머리 검사를 coder 반환 앞 훅에 더한다"
CONSULTED = "a1b2c3d4:origin:yes,e5f6a7b8:handoff:no:c9d0e1f2,0a1b2c3d:none:no"
CONSULTED_ROWS = [{"sid8": "a1b2c3d4", "via": "origin", "replied": True}, {"sid8": "e5f6a7b8", "via": "handoff", "replied": False, "from": "c9d0e1f2"},
                  {"sid8": "0a1b2c3d", "via": "none", "replied": False}]


def asked_family(home, n=3):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(n))])
    return claim(home)[1]["family"]


def last_decision(home, fid):
    return reg(home)["families"][fid]["decisions"][-1]


def test_rev3_manager_reject_records_the_three_fields_and_monthly_lists_it(home):
    fid = asked_family(home)
    rc, out, err = run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", NOTE, "--consulted", CONSULTED)
    assert rc == 0 and out.strip() == f"{fid} 3 reject", err
    d = last_decision(home, fid)
    assert (d["by"], d["note"], d["consulted"], d["answer"], d["commit"]) == ("manager", NOTE, CONSULTED_ROWS, "reject", None)
    m = jrun(home, "monthly")[1]
    assert m["manager"] == [{"id": fid, "title": None, "mult": 3, "answer": "reject", "note": NOTE, "commit": None, "subject": None, "consulted": 2, "replied": 1,
                             "live": True}]
    assert [(t["id"], t["reason"]) for t in m["targets"]] == [(fid, "reject")]
    assert jrun(home, "show", fid)[1]["decisions"][-1]["by"] == "manager"


def test_rev3_manager_adopt_through_the_gated_entry_carries_the_commit_into_the_monthly_list(home):
    fid = asked_family(home)
    assert run(home, "family-adopt", fid, "3", "--consulted", "a1b2c3d4:origin:yes", "--note", NOTE, "--by", "manager", script=REVIEW)[0] == 0
    h = git_commit(home, "feat: 지어낸 매니저 반영")
    assert link(home, fid, h)[0] == 0
    d = last_decision(home, fid)
    assert (d["by"], d["consulted"], d["commit"]) == ("manager", [{"sid8": "a1b2c3d4", "via": "origin", "replied": True}], h)
    m = jrun(home, "monthly")[1]
    assert [(p["id"], p["commit"]) for p in m["processed"]] == [(fid, h)]
    assert [(x["answer"], x["note"], x["commit"], x["subject"], x["consulted"], x["replied"]) for x in m["manager"]] == [("adopt", NOTE, h, "feat: 지어낸 매니저 반영", 1, 1)]


def test_rev3_calls_without_the_fields_write_the_old_six_key_decision_and_monthly_has_no_manager_key(home):
    fid = asked_family(home, 6)
    assert run(home, "answer", fid, "3", "hold")[0] == 0
    assert adopt(home, fid, 6) == 0
    ds = reg(home)["families"][fid]["decisions"]
    assert [set(d) for d in ds] == [ff.DEC_KEYS, ff.DEC_KEYS]
    assert [(d["answer"], d["commit"], d["subject"]) for d in ds] == [("hold", None, None), ("adopt", None, None)]
    m = jrun(home, "monthly")[1]
    assert set(m) == {"state", "cycle", "processed", "targets", "unassigned", "unattached", "counts"}
    assert "by" not in jrun(home, "show", fid)[1]["decisions"][0]


def test_rev3_old_and_malformed_fields_read_as_user_and_are_not_rewritten(home):
    fid = asked_family(home)
    r = reg(home)
    c = r["cycle"]
    old = [{"cycle": c, "mult": 3, "answer": "reject", "at": c, "commit": None, "subject": None},
           {"cycle": c, "mult": 3, "answer": "reject", "at": c, "commit": None, "subject": None, "by": "boss", "note": "가\n나", "consulted": "x"},
           {"cycle": c, "mult": 3, "answer": "reject", "at": c, "commit": None, "subject": None, "by": "manager", "consulted": [{"sid8": "ABCDEFGH", "via": "origin", "replied": True}]},
           {"cycle": c, "mult": 3, "answer": "reject", "at": c, "commit": None, "subject": None, "by": "user"}]
    r["families"][fid]["decisions"] = old
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    m = jrun(home, "monthly")[1]
    assert m["manager"] == [{"id": fid, "title": None, "mult": 3, "answer": "reject", "note": None, "commit": None, "subject": None, "consulted": 0, "replied": 0,
                             "live": False}]
    views = jrun(home, "show", fid)[1]["decisions"]
    assert views[0] == old[0] and [(v["by"], v["note"], v["consulted"]) for v in views[1:]] == [("user", None, []), ("manager", None, []), ("user", None, [])]
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", NOTE)[0] == 0
    assert reg(home)["families"][fid]["decisions"][:4] == old


def test_rev3_monthly_lists_only_this_cycle(home):
    fid = asked_family(home)
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", "지난 주기 까닭")[0] == 0
    assert run(home, "done", script=REVIEW)[0] == 0
    assert "manager" not in jrun(home, "monthly")[1]
    ledger(home, [("T41-1", "AGG", "pending", agg(6))])
    assert claim(home)[1]["mult"] == 3
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", "이번 주기 까닭")[0] == 0
    assert [x["note"] for x in jrun(home, "monthly")[1]["manager"]] == ["이번 주기 까닭"]


def test_rev3_repeated_manager_answers_are_all_listed_in_written_order_and_the_later_one_decides(home):
    fid = asked_family(home)
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", "첫 판단")[0] == 0
    assert run(home, "family-adopt", fid, "3", "--by", "manager", "--note", "다시 본 판단", script=REVIEW)[0] == 0
    assert run(home, "answer", fid, "3", "reject")[0] == 0
    m = jrun(home, "monthly")[1]
    assert [(x["answer"], x["note"], x["live"]) for x in m["manager"]] == [("reject", "첫 판단", False), ("adopt", "다시 본 판단", False)]
    assert m["targets"][0]["reason"] == "reject"
    assert run(home, "family-adopt", fid, "3", "--by", "manager", "--note", "마지막 판단", script=REVIEW)[0] == 0
    assert [x["live"] for x in jrun(home, "monthly")[1]["manager"]] == [False, False, True]


def test_rev3_live_flag_follows_the_same_answer_as_processed_when_a_smaller_multiple_comes_later(home):
    fid = asked_family(home, 6)
    assert run(home, "family-adopt", fid, "6", "--by", "manager", "--note", "6회 반영", script=REVIEW)[0] == 0
    h = git_commit(home, "feat: 지어낸 6회 반영")
    assert link(home, fid, h)[0] == 0
    assert run(home, "answer", fid, "3", "reject")[0] == 0
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", "3회 까닭")[0] == 0
    m = jrun(home, "monthly")[1]
    assert [(p["id"], p["mult"], p["commit"]) for p in m["processed"]] == [(fid, 6, h)]
    assert [(x["mult"], x["answer"], x["commit"], x["live"]) for x in m["manager"]] == [(6, "adopt", h, True), (3, "reject", None, False)]


def test_rev3_live_flag_after_a_user_answer_at_the_same_multiple(home):
    fid = asked_family(home)
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", "가")[0] == 0
    assert [x["live"] for x in jrun(home, "monthly")[1]["manager"]] == [True]
    assert run(home, "answer", fid, "3", "hold")[0] == 0
    m = jrun(home, "monthly")[1]
    assert [x["live"] for x in m["manager"]] == [False] and m["targets"][0]["reason"] == "hold"


def test_rev3_live_flag_ignores_answers_written_in_other_families(home):
    start(home)
    ledger(home, [("T41-1", "AGG", "pending", agg(3, "a/x")), ("T41-2", "AGG", "pending", agg(3, "b/x"))])
    f1, f2 = claim(home)[1]["family"], claim(home)[1]["family"]
    assert run(home, "answer", f1, "3", "reject", "--by", "manager", "--note", "가")[0] == 0
    assert run(home, "answer", f2, "3", "hold")[0] == 0
    assert [(x["id"], x["live"]) for x in jrun(home, "monthly")[1]["manager"]] == [(f1, True)]


@pytest.mark.parametrize("consulted, want", [
    ("a1b2c3d4:origin:yes,a1b2c3d4:handoff:yes:c9d0e1f2", (1, 1)),
    ("a1b2c3d4:handoff:no:c9d0e1f2,a1b2c3d4:handoff:yes:0a1b2c3d", (1, 1)),
    ("a1b2c3d4:origin:no,a1b2c3d4:handoff:yes:c9d0e1f2,e5f6a7b8:origin:no", (2, 1)),
    ("a1b2c3d4:origin:no,e5f6a7b8:handoff:no:c9d0e1f2", (2, 0)),
    ("c9d0e1f2:none:no,0a1b2c3d:none:no", (0, 0)),
    ("a1b2c3d4:handoff:yes:c9d0e1f2,c9d0e1f2:none:no", (1, 1)),
    (None, (0, 0)),
])
def test_rev3_monthly_counts_distinct_sessions_not_entries(home, consulted, want):
    fid = asked_family(home)
    extra = ("--consulted", consulted) if consulted else ()
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", "가", *extra)[0] == 0
    (x,) = jrun(home, "monthly")[1]["manager"]
    assert (x["consulted"], x["replied"]) == want


def test_rev3_boundary_values_are_accepted(home):
    fid = asked_family(home)
    many = ",".join(f"{i:08x}:origin:no" for i in range(ff.MAX_IDS))
    assert run(home, "answer", fid, "3", "reject", "--by", "manager", "--note", "가" * ff.SUBJECT_MAX, "--consulted", many)[0] == 0
    d = last_decision(home, fid)
    assert len(d["note"]) == ff.SUBJECT_MAX and len(d["consulted"]) == ff.MAX_IDS
    assert run(home, "answer", fid, "3", "hold", "--note", "  사용자\t보류   까닭 ")[0] == 0
    assert (last_decision(home, fid)["by"], last_decision(home, fid)["note"], last_decision(home, fid)["consulted"]) == ("user", "사용자 보류 까닭", [])
    assert run(home, "answer", fid, "3", "hold", "--by", "user")[0] == 0
    assert (last_decision(home, fid)["by"], last_decision(home, fid)["note"]) == ("user", None)
    assert run(home, "answer", fid, "3", "reject", "--consulted", "a1b2c3d4:none:no")[0] == 0
    assert last_decision(home, fid)["by"] == "user"
    assert [x["note"] for x in jrun(home, "monthly")[1]["manager"]] == ["가" * ff.SUBJECT_MAX]


BAD_EXTRA = [("--by", "boss", "--note", "x"), ("--by", "manager"), ("--by", "Manager", "--note", "x"), ("--note", "가\n나"), ("--note", "가" * 81),
             ("--note", " "), ("--note", "가" + chr(0x202E)), ("--note",), ("--other", "x"), ("--by", "manager", "--by", "manager", "--note", "x"),
             ("--consulted", "1234567:origin:yes"), ("--consulted", "123456789:origin:yes"), ("--consulted", "ABCDEF12:origin:yes"),
             ("--consulted", "12345678:handoff:yes"), ("--consulted", "12345678:origin:yes:abcdef12"), ("--consulted", "12345678:none:yes"),
             ("--consulted", "12345678:self:yes"), ("--consulted", "12345678:origin:maybe"), ("--consulted", ""), ("--consulted", "12345678:origin:yes,"),
             ("--consulted", A + ":origin:yes"), ("--consulted", "12345678:handoff:no:xyz"),
             ("--consulted", "a1b2c3d4:origin:yes,a1b2c3d4:origin:yes"), ("--consulted", "a1b2c3d4:handoff:no:c9d0e1f2,e5f6a7b8:origin:no,a1b2c3d4:handoff:no:c9d0e1f2"),
             ("--consulted", ",".join(f"{i:08x}:origin:no" for i in range(ff.MAX_IDS + 1)))]


@pytest.mark.parametrize("extra", BAD_EXTRA)
@pytest.mark.parametrize("entry", ["answer", "family-adopt"])
def test_rev3_bad_fields_are_refused_and_the_registry_is_unchanged(home, entry, extra):
    fid = asked_family(home)
    before = reg_path(home).read_bytes()
    args = ("answer", fid, "3", "reject", *extra) if entry == "answer" else ("family-adopt", fid, "3", *extra)
    assert run(home, *args, script=SCRIPT if entry == "answer" else REVIEW)[0] == 1
    assert reg_path(home).read_bytes() == before


def test_rev3_manager_hold_and_record_channel_adopt_are_refused(home):
    fid = asked_family(home)
    before = reg_path(home).read_bytes()
    assert run(home, "answer", fid, "3", "hold", "--by", "manager", "--note", "x")[0] == 1
    assert run(home, "answer", fid, "3", "adopt", "--by", "manager", "--note", "x")[0] == 1
    assert reg_path(home).read_bytes() == before


# REF: 2026-12-16 의뢰서 개정 5 · 계획 docs/superpowers/plans/2026-12-16-feedback-log.md 2-1 · 2-4 · 4절 1 · 3(결정 기록 families.jsonl).
LOG_KEYS = ["ts", "event", "family", "title", "mult", "stage", "answer", "by", "note", "consulted", "commit", "subject", "cycle"]
TS = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


def log_path(home):
    return home / ".claude" / "_audit" / "feedback-log" / "families.jsonl"


def log_lines(home):
    p = log_path(home)
    return [json.loads(x) for x in p.read_text(encoding="utf-8").split("\n") if x] if p.exists() else []


def test_rev5_answer_adopt_and_link_each_append_one_line_with_the_planned_fields(home):
    fid = asked_family(home, 6)
    cycle = reg(home)["cycle"]
    assert run(home, "answer", fid, "3", "hold")[0] == 0
    assert run(home, "answer", fid, "6", "reject", "--by", "manager", "--note", NOTE, "--consulted", CONSULTED)[0] == 0
    assert run(home, "family-adopt", fid, "6", script=REVIEW)[0] == 0
    h = git_commit(home, "feat: 지어낸 기록 반영")
    assert link(home, fid, h)[0] == 0
    lines = log_lines(home)
    assert [list(x) for x in lines] == [LOG_KEYS] * 4 and all(TS.fullmatch(x["ts"]) for x in lines)
    assert [{k: v for k, v in x.items() if k != "ts"} for x in lines] == [
        {"event": "answer", "family": fid, "title": None, "mult": 3, "stage": 1, "answer": "hold", "by": "user", "note": None, "consulted": [],
         "commit": None, "subject": None, "cycle": cycle},
        {"event": "answer", "family": fid, "title": None, "mult": 6, "stage": 2, "answer": "reject", "by": "manager", "note": NOTE, "consulted": CONSULTED_ROWS,
         "commit": None, "subject": None, "cycle": cycle},
        {"event": "adopt", "family": fid, "title": None, "mult": 6, "stage": 2, "answer": "adopt", "by": "user", "note": None, "consulted": [],
         "commit": None, "subject": None, "cycle": cycle},
        {"event": "link", "family": fid, "title": None, "mult": 6, "stage": 2, "answer": "adopt", "by": "user", "note": None, "consulted": [],
         "commit": h, "subject": "feat: 지어낸 기록 반영", "cycle": cycle}]
    raw = log_path(home).read_bytes()
    assert raw.endswith(b"\n") and raw.count(b"\n") == 4 and "지어낸".encode() in raw
    assert oct(log_path(home).stat().st_mode & 0o777) == oct(0o644) and oct(log_path(home).parent.stat().st_mode & 0o777) == oct(0o755)


def test_rev5_repeated_answer_adds_a_line_each_time_and_title_is_carried(home):
    fid = asked_family(home)
    assert run(home, "describe", fid, "지어낸 제목", "요약", "예시")[0] == 0
    for _ in range(2):
        assert run(home, "answer", fid, "3", "reject")[0] == 0
    assert [(x["event"], x["title"], x["answer"]) for x in log_lines(home)] == [("answer", "지어낸 제목", "reject")] * 2
    assert len(reg(home)["families"][fid]["decisions"]) == 2


def test_rev5_refused_failed_and_already_linked_calls_add_no_line(home):
    fid = asked_family(home)
    assert run(home, "answer", fid, "6", "reject")[0] == 3
    assert run(home, "answer", "fam-99", "3", "reject")[0] == 3
    assert run(home, "answer", fid, "3", "adopt")[0] == 1
    assert run(home, "answer", fid, "3", "reject", "--by", "manager")[0] == 1
    assert run(home, "family-adopt", fid, "6", script=REVIEW)[0] == 3
    assert link(home, fid, git_commit(home))[0] == 3
    for name in ("status", "todo", "monthly", "notice", "show"):
        run(home, name, *((fid,) if name == "show" else ()))
    assert run(home, "family-claim", A, script=REVIEW)[0] == 3
    assert not log_path(home).exists()
    assert adopt(home, fid, 3) == 0
    h = git_commit(home, "c2")
    assert link(home, fid, h)[0] == 0
    assert len(log_lines(home)) == 2
    rc, out, _ = link(home, fid, h)
    assert rc == 0 and "이미 있음" in out and len(log_lines(home)) == 2
    lock = home / ".claude" / "_evolve" / "feedback-families.lock"
    fd = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run(home, "answer", fid, "3", "hold")[0] == 4
    finally:
        os.close(fd)
    evolve = home / ".claude" / "_evolve"
    evolve.chmod(0o555)
    try:
        assert run(home, "answer", fid, "3", "hold")[0] == 5
    finally:
        evolve.chmod(0o755)
    assert len(log_lines(home)) == 2


def test_rev5_missing_or_broken_registry_adds_no_line(home):
    ledger(home, [("T41-1", "AGG", "pending", agg(3))])
    assert run(home, "answer", "fam-1", "3", "reject")[0] == 2
    reg_path(home).write_text("{", encoding="utf-8")
    assert run(home, "answer", "fam-1", "3", "reject")[0] == 2
    assert run(home, "family-adopt", "fam-1", "3", script=REVIEW)[0] == 2
    assert not log_path(home).exists()


@pytest.mark.parametrize("block", ["dir-link", "file-link", "audit-link", "read-only", "fifo"])
def test_rev5_blocked_log_leaves_the_decision_and_exit_code_alone(home, tmp_path_factory, block):
    if block == "read-only" and os.geteuid() == 0:
        pytest.skip("root ignores directory modes")
    outside = tmp_path_factory.mktemp("outside")
    audit = home / ".claude" / "_audit"
    if block == "audit-link":
        audit.symlink_to(outside)
    else:
        audit.mkdir()
        if block == "dir-link":
            (audit / "feedback-log").symlink_to(outside)
        else:
            (audit / "feedback-log").mkdir()
    if block == "file-link":
        (audit / "feedback-log" / "families.jsonl").symlink_to(outside / "victim.jsonl")
    if block == "fifo":
        os.mkfifo(audit / "feedback-log" / "families.jsonl")
    fid = asked_family(home)
    if block == "read-only":
        (audit / "feedback-log").chmod(0o555)
    try:
        rc, out, err = run(home, "answer", fid, "3", "reject")
    finally:
        if block == "read-only":
            (audit / "feedback-log").chmod(0o755)
    assert rc == 0 and out.strip() == f"{fid} 3 reject"
    assert err.count("feedback_log: 기록 실패(") == 1 and err.endswith(")\n")
    d = last_decision(home, fid)
    assert (d["answer"], d["mult"], set(d)) == ("reject", 3, ff.DEC_KEYS)
    assert list(outside.iterdir()) == []
    assert run(home, "family-adopt", fid, "3", script=REVIEW)[0] == 0 and last_decision(home, fid)["answer"] == "adopt"
    assert list(outside.iterdir()) == []


def test_rev5_monthly_targets_matches_monthly_and_never_writes(home, monkeypatch):
    fam = make_monthly_fixture(home)
    assert run(home, "answer", fam["b"], "3", "reject", "--by", "manager", "--note", NOTE)[0] == 0
    rows = [f"T41-{n}\tAGG\t2026-12-08\t-\t{'rejected' if n == 'c' else 'pending'}\t{agg(2 if n == 'd' else 3, n + '/x')}\t{'hold: 지어낸 사유' if n == 'c' else ''}"
            for n in "abcdehg"]
    (home / ".claude" / "_evolve" / "candidates.tsv").write_text("\n".join([HEADER, *rows, f"T41-z\tAGG\t2026-12-08\t-\tpending\t{agg(4, 'z/new')}"]) + "\n",
                                                                 encoding="utf-8")
    before, logged = reg_path(home).read_bytes(), log_path(home).read_bytes()
    monkeypatch.setenv("HOME", str(home))
    v = ff.monthly_targets()
    assert log_path(home).read_bytes() == logged and not (log_path(home).parent / "monthly.jsonl").exists()
    assert reg_path(home).read_bytes() == before and "auto:AGG:z/new" not in json.dumps(reg(home), ensure_ascii=False)
    rc, m = jrun(home, "monthly")
    assert rc == 0 and list(v) == ["processed", "targets", "manager", "counts"]
    assert v["processed"] == m["processed"] and v["manager"] == m["manager"] and v["counts"] == m["counts"]
    assert [{k: x for k, x in t.items() if k != "candidates"} for t in v["targets"]] == m["targets"]
    cands = {t["id"]: t["candidates"] for t in v["targets"]}
    assert cands[fam["c"]] == [{"id": "T41-c", "status": "rejected", "note": "hold: 지어낸 사유"}]
    assert cands[fam["d"]] == [{"id": "T41-d", "status": "pending", "note": ""}]
    assert [{"id": "T41-z", "status": "pending", "note": ""}] in cands.values()


# REF: 2026-12-17 사용자 지시 «families.jsonl 은 변경사항 생기면 자동으로 커밋» — append_log 가 줄을 쓴 직후 audit-history-autocommit.sh 를 백그라운드로 한 번 부른다.
def fake_autocommit(home, body="exit 0"):
    d = home / ".claude" / "scripts"
    d.mkdir(parents=True, exist_ok=True)
    (d / "audit-history-autocommit.sh").write_text(f'#!/usr/bin/env bash\necho x >> "{home}/autocommit.marks"\n{body}\n', encoding="utf-8")
    return home / "autocommit.marks"


def wait_marks(marks, n=1):
    end = time.monotonic() + 5
    while time.monotonic() < end:
        if marks.exists() and len(marks.read_text().split()) >= n:
            break
        time.sleep(0.05)
    time.sleep(0.3)
    return len(marks.read_text().split()) if marks.exists() else 0


def test_autocommit_without_script_is_a_silent_noop(home):
    fid = asked_family(home)
    rc, out, err = run(home, "answer", fid, "3", "reject")
    assert rc == 0 and out.strip() == f"{fid} 3 reject" and err == "" and len(log_lines(home)) == 1
    assert not (home / ".claude" / "scripts").exists() and not (home / "autocommit.marks").exists()


@pytest.mark.parametrize("body", ["exit 0", "exit 1"])
def test_autocommit_script_runs_once_after_the_log_line_and_changes_nothing(home, body):
    fid = asked_family(home)
    assert run(home, "answer", fid, "3", "hold")[:2] == (0, f"{fid} 3 hold\n")
    marks = fake_autocommit(home, body)
    rc, out, err = run(home, "answer", fid, "3", "reject")
    assert (rc, out.strip(), err) == (0, f"{fid} 3 reject", "")
    assert wait_marks(marks) == 1
    assert [x["answer"] for x in log_lines(home)] == ["hold", "reject"]


def test_autocommit_not_called_when_no_line_was_written(home):
    fid = asked_family(home)
    marks = fake_autocommit(home)
    assert run(home, "answer", fid, "6", "reject")[0] == 3
    assert run(home, "answer", fid, "3", "adopt")[0] == 1
    assert wait_marks(marks, 1) == 0
    audit = home / ".claude" / "_audit"
    audit.mkdir()
    (home / "outside").mkdir()
    (audit / "feedback-log").symlink_to(home / "outside")
    rc, _out, err = run(home, "answer", fid, "3", "reject")
    assert rc == 0 and err.count("feedback_log: 기록 실패(") == 1
    assert wait_marks(marks, 1) == 0


# REF: 2026-12-21 의뢰서 intent/2026-12-21-family-link-target-adoption.md R4 · R5 · 개정 1(link 의 --mult, 수리 길 relink). 명세 .scratch/<session>/spec-family-link.md.
C0 = "c0ffee0"
EXTRA = {"by": "manager", "note": "지어낸 조치", "consulted": [{"sid8": "95fa5281", "via": "origin", "replied": True}]}


def shaped(home, rows, msg="feat: 지어낸 반영", when=None):
    fid = asked_family(home, 72)
    h = git_commit(home, msg, when=when)
    r = reg(home)
    c, at = r["cycle"], int(time.time()) - 5
    r["families"][fid]["decisions"] = [{"cycle": c if cyc is None else c + cyc, "mult": m, "answer": a, "at": at, "commit": h if x == "H" else x,
                                        "subject": None if x is None else "지어낸 제목", **EXTRA} for m, a, x, *rest in rows for cyc in (rest[0] if rest else None,)]
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    return fid, h


def commits(home, fid):
    return [(d["mult"], d["answer"], d["commit"]) for d in reg(home)["families"][fid]["decisions"]]


def link_m(home, fid, h, m):
    return run(home, "family-link", fid, h, "--mult", str(m), script=REVIEW)


def relink(home, fid, h, m):
    return run(home, "family-relink", fid, h, str(m), script=REVIEW)


def test_rev6_criterion1_two_empty_adopts_need_mult_and_the_named_one_gets_the_commit(home):
    fid = asked_family(home, 72)
    assert adopt(home, fid, 69) == 0 and adopt(home, fid, 72) == 0
    h = git_commit(home, "docs: 지어낸 69회 반영")
    before = reg_path(home).read_bytes()
    rc, _, err = link(home, fid, h)
    assert rc == 3 and "--mult <배수> 로 지정하십시오: 빈 채택 답 69, 72" in err and reg_path(home).read_bytes() == before
    assert link_m(home, fid, h, 69)[0] == 0
    assert [(m, x) for m, _, x in commits(home, fid)] == [(69, h), (72, None)]
    h2 = git_commit(home, "docs: 지어낸 72회 반영")
    assert link(home, fid, h2)[0] == 0
    assert [(m, x) for m, _, x in commits(home, fid)] == [(69, h), (72, h2)]
    assert [(x["event"], x["mult"], x["commit"]) for x in log_lines(home)] == [("adopt", 69, None), ("adopt", 72, None), ("link", 69, h), ("link", 72, h2)]


def test_rev6_real_1221_shape_relink_then_link_with_mult_restores_both(home):
    rows = [(3 * k, "adopt", f"{k:07x}") for k in range(1, 17)] + [(51, "reject", None), (54, "hold", None), (69, "adopt", None), (72, "adopt", "H")]
    fid, h69 = shaped(home, rows, msg="docs: 지어낸 69회 반영")
    old = reg(home)["families"][fid]["decisions"]
    rc, out, err = relink(home, fid, h69, 69)
    assert rc == 0 and out.strip() == f"{fid} commit={h69} 72->69", err
    new = reg(home)["families"][fid]["decisions"]
    assert new[:18] == old[:18]
    assert (new[18]["commit"], new[18]["subject"], new[19]["commit"], new[19]["subject"]) == (h69, "docs: 지어낸 69회 반영", None, None)
    assert {k: v for k, v in new[18].items() if k not in ("commit", "subject")} == {k: v for k, v in old[18].items() if k not in ("commit", "subject")}
    before = reg_path(home).read_bytes()
    assert relink(home, fid, h69, 69)[0] == 3 and reg_path(home).read_bytes() == before
    assert relink(home, fid, h69, 72)[0] == 0 and relink(home, fid, h69, 69)[0] == 0
    assert reg_path(home).read_bytes() == before
    h72 = git_commit(home, "docs: 지어낸 72회 반영")
    assert link_m(home, fid, h72, 72)[0] == 0
    assert [(m, x) for m, _, x in commits(home, fid)[18:]] == [(69, h69), (72, h72)]
    lines = log_lines(home)
    assert [(x["event"], x["mult"], x["commit"], x.get("from_mult")) for x in lines] == [
        ("relink", 69, h69, 72), ("relink", 72, h69, 69), ("relink", 69, h69, 72), ("link", 72, h72, None)]
    assert list(lines[0]) == [*LOG_KEYS, "from_mult"] and list(lines[-1]) == LOG_KEYS
    assert (lines[0]["by"], lines[0]["note"], lines[0]["subject"]) == ("manager", "지어낸 조치", "docs: 지어낸 69회 반영")


# REF: 명세 spec_check 2) 상태 × 사건 표. 칸마다 (결정 줄, 사건, 배수, 기대 rc, 기대 커밋 줄 | None = 그대로, 기록 줄 수, stderr 조각).
TABLE = [
    ("empty-one-top", [(3, "adopt", C0), (6, "adopt", None)], "link", None, 0, [C0, "H"], 1, ""),
    ("empty-one-top", [(3, "adopt", C0), (6, "adopt", None)], "mult", 6, 0, [C0, "H"], 1, ""),
    ("empty-one-top", [(3, "adopt", "H"), (6, "adopt", None)], "relink", 6, 0, [None, "H"], 1, ""),
    ("empty-one-not-top", [(3, "adopt", None), (6, "adopt", C0)], "link", None, 3, None, 0, "빈 채택 답 3"),
    ("empty-one-not-top", [(3, "adopt", None), (6, "adopt", C0)], "mult", 3, 0, ["H", C0], 1, ""),
    ("empty-one-not-top", [(3, "adopt", None), (6, "adopt", "H")], "relink", 3, 0, ["H", None], 1, ""),
    ("empty-two", [(3, "adopt", None), (6, "adopt", None)], "link", None, 3, None, 0, "빈 채택 답 3, 6"),
    ("empty-two", [(3, "adopt", None), (6, "adopt", None)], "mult", 3, 0, ["H", None], 1, ""),
    ("empty-two", [(3, "adopt", None), (6, "adopt", None), (9, "adopt", "H")], "relink", 3, 0, ["H", None, None], 1, ""),
    ("same-hash", [(3, "adopt", C0), (6, "adopt", "H")], "link", None, 0, None, 0, ""),
    ("same-hash", [(3, "adopt", "H"), (6, "adopt", C0)], "mult", 3, 0, None, 0, ""),
    ("same-hash", [(3, "adopt", "H"), (6, "adopt", C0)], "relink", 3, 3, None, 0, "옮길 곳이 같음"),
    ("other-hash", [(3, "adopt", C0)], "link", None, 3, None, 0, "덮어쓰지"),
    ("other-hash", [(3, "adopt", C0)], "mult", 3, 3, None, 0, "덮어쓰지"),
    ("other-hash", [(3, "adopt", C0), (6, "adopt", "H")], "relink", 3, 3, None, 0, "덮어쓰지"),
]


@pytest.mark.parametrize("state, rows, event, m, want_rc, want, n_log, msg", TABLE, ids=[f"{t[0]}-{t[2]}" for t in TABLE])
def test_rev6_state_by_event_table(home, state, rows, event, m, want_rc, want, n_log, msg):
    fid, h = shaped(home, rows)
    before = reg_path(home).read_bytes()
    rc, out, err = link(home, fid, h) if event == "link" else link_m(home, fid, h, m) if event == "mult" else relink(home, fid, h, m)
    assert rc == want_rc, err
    assert msg in err
    if want is None:
        assert reg_path(home).read_bytes() == before
    else:
        assert [x for _, _, x in commits(home, fid)] == [h if w == "H" else w for w in want]
    assert len(log_lines(home)) == n_log
    if want_rc == 0 and want is None:
        assert "이미 있음" in out


# REF: 명세 spec_check 4) 반례 — 각 시험은 조건 하나만 어긴다. 기대는 모두 거부 · 등록부 그대로 · 기록 줄 없음.
COUNTER = [
    ("link-mult-no-answer", [(3, "adopt", None), (6, "adopt", None)], "mult", 9, 3, "9회 채택 답이 없습니다", None),
    ("link-mult-reject", [(3, "adopt", None), (6, "reject", None)], "mult", 6, 3, "6회 채택 답이 없습니다", None),
    ("link-mult-other-cycle", [(3, "adopt", None), (6, "adopt", None, -100)], "mult", 6, 3, "6회 채택 답이 없습니다", None),
    ("link-mult-older-commit", [(3, "adopt", None)], "mult", 3, 3, "앞선", "2001-01-01T00:00:00Z"),
    ("link-two-empty-no-mult", [(3, "adopt", None), (6, "adopt", None), (9, "adopt", C0)], "link", None, 3, "빈 채택 답 3, 6", None),
    ("link-one-empty-not-top", [(3, "adopt", C0), (6, "adopt", None), (9, "adopt", C0)], "link", None, 3, "빈 채택 답 6", None),
    ("relink-h-nowhere", [(3, "adopt", C0), (6, "adopt", None)], "relink", 6, 3, "0개", None),
    ("relink-h-twice", [(3, "adopt", "H"), (6, "adopt", "H"), (9, "adopt", None)], "relink", 9, 3, "2개", None),
    ("relink-h-other-cycle", [(3, "adopt", "H", -100), (6, "adopt", None)], "relink", 6, 3, "0개", None),
    ("relink-y-missing", [(3, "adopt", "H"), (6, "adopt", None)], "relink", 9, 3, "9회 채택 답이 없습니다", None),
    ("relink-y-reject", [(3, "adopt", "H"), (6, "reject", None)], "relink", 6, 3, "6회 채택 답이 없습니다", None),
    ("relink-y-other-cycle", [(3, "adopt", "H"), (6, "adopt", None, -100)], "relink", 6, 3, "6회 채택 답이 없습니다", None),
    ("relink-y-filled", [(3, "adopt", "H"), (6, "adopt", C0)], "relink", 6, 3, "덮어쓰지", None),
    ("relink-x-is-y", [(3, "adopt", "H")], "relink", 3, 3, "옮길 곳이 같음", None),
    ("relink-h-before-y", [(3, "adopt", "H"), (6, "adopt", None)], "relink", 6, 3, "앞선", "2001-01-01T00:00:00Z"),
]


@pytest.mark.parametrize("name, rows, event, m, want_rc, msg, when", COUNTER, ids=[t[0] for t in COUNTER])
def test_rev6_counterexamples_refuse_and_change_nothing(home, name, rows, event, m, want_rc, msg, when):
    fid, h = shaped(home, rows, when=when)
    before = reg_path(home).read_bytes()
    rc, _, err = link(home, fid, h) if event == "link" else link_m(home, fid, h, m) if event == "mult" else relink(home, fid, h, m)
    assert (rc, msg in err) == (want_rc, True), err
    assert reg_path(home).read_bytes() == before and log_lines(home) == []


@pytest.mark.parametrize("entry", ["link", "mult", "relink"])
def test_rev6_hash_not_in_the_repository_is_a_value_error(home, entry):
    fid, _ = shaped(home, [(3, "adopt", "abcdef0"), (6, "adopt", None)])
    before = reg_path(home).read_bytes()
    rc, _, err = link(home, fid, "abcdef0") if entry == "link" else link_m(home, fid, "abcdef0", 6) if entry == "mult" else relink(home, fid, "abcdef0", 6)
    assert rc == 1 and "커밋 abcdef0 없음" in err
    assert reg_path(home).read_bytes() == before and log_lines(home) == []


# WHY: F · H 는 실제 계열 id · 실제 커밋으로 바꾼다. 3회 · 6회 채택 답이 비어 있어 꼴 검사가 느슨해지면 잇기가 성공해 시험이 실패한다.
BAD_SHAPES = [("family-link", "F", "H", "--mult", "4"), ("family-link", "F", "H", "--mult", "-3"), ("family-link", "F", "H", "--mult", "abc"),
              ("family-link", "F", "H", "--mult", "03"), ("family-link", "F", "H", "--mult", "0"), ("family-link", "F", "H", "--mult", ""),
              ("family-link", "F", "H", "--mult", "3", "--mult", "3"), ("family-link", "--mult", "3", "F", "H"), ("family-link", "F", "--mult", "3", "H"),
              ("family-link", "F", "H", "--mul", "3"), ("family-link", "F", "H", "--other", "3"), ("family-link", "F", "H", "--mult"),
              ("family-link", "F", "H", "3"), ("family-link", "F"), ("family-link", "F", "XYZ1234", "--mult", "3"),
              ("family-relink", "F", "H"), ("family-relink", "F", "H", "3", "6"), ("family-relink", "F", "H", "4"), ("family-relink", "F", "H", "-3"),
              ("family-relink", "F", "H", "abc"), ("family-relink", "F", "H", "--mult"), ("family-relink", "F", "H", "--mult", "3"),
              ("family-relink", "fam-1x", "H", "3"), ("family-relink", "F", "XYZ1234", "3"), ("family-relink",)]


@pytest.mark.parametrize("args", BAD_SHAPES)
def test_rev6_bad_argument_shapes_are_usage_errors(home, args):
    fid, h = shaped(home, [(3, "adopt", None), (6, "adopt", None), (9, "adopt", "H")])
    before = reg_path(home).read_bytes()
    assert run(home, *[fid if a == "F" else h if a == "H" else a for a in args], script=REVIEW)[0] == 1
    assert reg_path(home).read_bytes() == before and log_lines(home) == []


def test_rev6_record_channel_has_no_relink(home):
    fid, h = shaped(home, [(3, "adopt", "H"), (6, "adopt", None)])
    before = reg_path(home).read_bytes()
    assert "relink" not in ff.COMMANDS and run(home, "relink", fid, h, "6")[0] == 1 and run(home, "family-relink", fid, h, "6")[0] == 1
    assert reg_path(home).read_bytes() == before


# REF: 2026-12-21 반송 1(reviewer 지적 1 · qa 생존 변이 L10 · R12): 같은 배수에 채택 답이 여럿이면 link · relink 모두 나중에 적힌 답이 대상이고, 앞선 답은 빈 답 셈에서 빠진다.
H1 = "b1b1b1b"
DUP = [
    ("mult-picks-later", [(72, "adopt", None), (72, "adopt", None)], "mult", 72, 0, [None, "H"], ""),
    ("relink-picks-later", [(72, "adopt", None), (72, "adopt", None), (3, "adopt", "H")], "relink", 72, 0, [None, "H", None], ""),
    ("no-mult-earlier-dup-ignored-later-filled", [(72, "adopt", None), (72, "adopt", H1)], "link", None, 3, None, "덮어쓰지"),
    ("no-mult-earlier-dup-ignored-links-75", [(72, "adopt", None), (72, "adopt", H1), (75, "adopt", None)], "link", None, 0, [None, H1, "H"], ""),
]


@pytest.mark.parametrize("name, rows, event, m, want_rc, want, msg", DUP, ids=[t[0] for t in DUP])
def test_rev6_same_multiple_duplicates_target_the_later_answer(home, name, rows, event, m, want_rc, want, msg):
    fid, h = shaped(home, rows)
    before = reg_path(home).read_bytes()
    rc, _, err = link(home, fid, h) if event == "link" else link_m(home, fid, h, m) if event == "mult" else relink(home, fid, h, m)
    assert (rc, msg in err) == (want_rc, True), err
    if want is None:
        assert reg_path(home).read_bytes() == before and log_lines(home) == []
    else:
        assert [x for _, _, x in commits(home, fid)] == [h if w == "H" else w for w in want] and len(log_lines(home)) == 1


# REF: 2026-12-24 의뢰서 intent/2026-12-24-feedback-fires-per-cause.md · 계획 docs/superpowers/plans/2026-12-24-feedback-fires-per-cause.md 4.2. 시험 이름의 «기준 N» 은 그 의뢰서의 성공 기준이다.
CAUSE_CASES = json.loads((ROOT / "mods" / "harness-mod" / "tests" / "cause-cases.js").read_text(encoding="utf-8").split("export const CAUSE_CASES = ", 1)[1])
REAL_TABLE = ROOT / "knowledge" / "harness" / "feedback-causes.md"
SENTENCE, JOB = "지어낸문장하나", "지어낸일하나"
UNREAD = "FEEDBACK_CAUSES_UNREAD: 원인 표 knowledge/harness/feedback-causes.md 를 다 읽지 못해({}) "


def sig(n, cid="T41-20261208-14", month="2026-12", axis="coder/구현 정확성"):
    return (cid, "T41", "pending", agg(n, axis, month))


def causes_path(home):
    p = home / ".claude" / "knowledge" / "harness" / "feedback-causes.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def table(home, *one, two=("C950",), extra=""):
    lines = ["# 피드백 원인 표", "", "## 1. 두 번 이상 난 원인", "", "| 번호 | 그 실패를 막았을 문장 | 건수 | 일 | 지난 건 | 이미 있는 글 | 상태 |", "|---|---|---|---|---|---|---|",
             *[f"| {c} | {SENTENCE} | {n} | {j} | {JOB} 12-01 | 없음 | 아직 모이지 않음 |" for c, n, j in one], "", "### 고쳐서 멈춘 원인", "", "| 계열 | 문장 |", "|---|---|",
             "| fam-14 | 글 |", "", "## 2. 한 번 난 원인", "", "| 번호 | 날짜 | 일 | 실패한 경우 |", "|---|---|---|---|", *[f"| {c} | 12-02 | {JOB} | {SENTENCE} |" for c in two], extra]
    causes_path(home).write_text("\n".join(lines), encoding="utf-8")


def fam_by(home, key):
    return next(((k, v) for k, v in reg(home)["families"].items() if v["key"] == key), (None, None))


def unattached(home):
    return jrun(home, "status")[1]["unattached"]


def asked_signal(home, n=3, *one):
    table(home, *(one or [("C901", 2, 2)]))
    start(home)
    ledger(home, [sig(n)])
    rc, c = claim(home)
    assert rc == 0 and c == {"family": c["family"], "signal": n // 3 * 3}
    return c["family"]


@pytest.mark.parametrize("case", CAUSE_CASES, ids=[c["name"] for c in CAUSE_CASES])
def test_cause_shared_input_reads_the_same_as_the_band(case):
    p = ff.parse_causes(case["text"])
    assert ("broken" if p is None else {"rows": [list(r) for r in p[0]], "once": len(p[1]), "bad": p[2]}) == case["want"]


@pytest.mark.skipif(not REAL_TABLE.exists(), reason="원인 표 없음(공개본)")
def test_cause_real_table_is_read_whole(home, monkeypatch):
    causes_path(home).write_bytes(REAL_TABLE.read_bytes())
    monkeypatch.setenv("HOME", str(home))
    t = ff.causes()
    assert (t["state"], t["bad"], t["why"]) == ("ok", 0, "") and len(t["ids"]) >= 90 and any(ff.times_of(r) for r in t["rows"])


@pytest.mark.parametrize("shape, state, why", [("missing", "none", "표 없음"), ("dir", "broken", "파일을 열지 못함 또는 1 MiB 초과"), ("no-permission", "broken", "파일을 열지 못함 또는 1 MiB 초과"),
                                               ("1MiB", "ok", ""), ("1MiB+1", "broken", "파일을 열지 못함 또는 1 MiB 초과"), ("no-heading", "broken", "절 제목 없음"), ("bad-row", "ok", "못 읽은 줄 1"),
                                               ("lone-cr", "ok", "못 읽은 줄 1"), ("bad-utf8", "ok", "")])
def test_cause_file_states_never_break_status_done_or_monthly(home, monkeypatch, shape, state, why):
    start(home)
    table(home, ("C901", 3, 2))
    p = causes_path(home)
    raw = p.read_bytes()
    if shape == "dir":
        p.unlink()
        p.mkdir()
    elif shape == "missing":
        p.unlink()
    elif shape == "no-permission":
        if os.geteuid() == 0:
            pytest.skip("root ignores file modes")
        p.chmod(0)
    else:
        p.write_bytes({"1MiB": raw + b"x" * (2**20 - len(raw)), "1MiB+1": raw + b"x" * (2**20 - len(raw) + 1), "no-heading": raw.replace(b"## 2.", b"## 9."), "bad-row": raw + b"\nC902 | x |\n",
                       "lone-cr": raw.replace(b" |\n\n### ", b" |\r| C902 | x | 3 | 2 | y | z | w |\n\n### "), "bad-utf8": raw + b"\n\xff\xfe\n"}[shape])
    monkeypatch.setenv("HOME", str(home))
    t = ff.causes()
    assert (t["state"], t["why"]) == (state, why)
    n = 1 if shape in ("1MiB", "bad-row", "bad-utf8") else 0
    assert jrun(home, "status")[1]["ask_due"] == n
    rc, out, err = run(home, "monthly")
    assert rc == 0 and json.loads(out)["counts"]["targets"] == n
    assert (err.startswith(UNREAD.format(why)) and err.count("\n") == 1) if why and shape != "missing" else err == ""
    rc, out, done_err = run(home, "done", script=REVIEW)
    assert rc == 0 and json.loads(out)["state"] == "ok" and done_err == err
    assert json.loads(run(home, "status", script=REVIEW)[1])["families"]["targets"] == n


def test_cause_twelve_thousand_duplicate_rows_are_linear():
    t0 = time.monotonic()
    p = ff.parse_causes("## 1. 두 번\n" + f"| C901 | {SENTENCE} | 3 | 2 | a | b | c |\n" * 12000 + "## 2. 한 번\n")
    assert p == ([], [], 12000) and time.monotonic() - t0 < 3


def test_percause1_three_unrelated_failures_signal_the_manager_and_ask_nothing(home):
    table(home, ("C901", 3, 1), ("C902", 2, 2))
    start(home)
    ledger(home, [sig(3)])
    st = jrun(home, "status")[1]
    assert (st["families"], st["family_total"], st["ask_due"], st["signal_due"], st["unattached"]) == ([], 0, 0, 1, 3)
    rc, c = claim(home)
    assert rc == 0 and list(c.items()) == [("family", c["family"]), ("signal", 3)]
    st = jrun(home, "status")[1]
    assert (st["families"], st["family_total"], st["ask_due"], st["signal_due"], st["unattached"]) == ([], 0, 0, 0, 3)
    assert claim(home, B)[0] == 3
    ledger(home, [sig(5)])
    assert claim(home, B)[0] == 3


def test_percause2_a_cause_asks_once_per_multiple_and_only_from_two_jobs(home):
    table(home)
    start(home)
    for n, jobs, want in [(3, 1, None), (2, 2, None), (3, 2, 3), (5, 2, None), (6, 2, 6), (5, 2, None), (8, 3, None), (11, 3, 9), (8, 3, None), (11, 3, None), (12, 3, 12)]:
        table(home, ("C901", n, jobs))
        rc, c = claim(home)
        if want is None:
            assert (rc, c) == (3, None), (n, jobs)
        else:
            assert c == {"family": c["family"], "mult": want, "count": n, "stage": min(3, want // 3), "block": want == 12, "cause": "C901"} and claim(home, B)[0] == 3
    fid, f = fam_by(home, "cause:C901")
    assert f["title"] == "C901" and [(x["id"], x["cause"], x["count"], x["asked"]) for x in jrun(home, "status")[1]["families"]] == [(fid, "C901", 12, 12)]


def test_percause2_one_job_seven_then_two_jobs_eight_asks_six_once(home):
    table(home, ("C901", 7, 1))
    start(home)
    assert claim(home)[0] == 3
    table(home, ("C901", 8, 2))
    c = claim(home)[1]
    assert (c["mult"], c["count"]) == (6, 8) and claim(home)[0] == 3


def test_percause3_stage_follows_the_cause_count(home):
    table(home)
    start(home)
    got = []
    for n in (3, 6, 9, 12):
        table(home, ("C901", n, 2))
        c = claim(home)[1]
        got.append((c["stage"], c["block"]))
    assert got == [(1, False), (2, False), (3, False), (3, True)]


def numbers(o):
    return [x for v in (o.values() if isinstance(o, dict) else o) for x in numbers(v)] if isinstance(o, (dict, list)) else [o]


def test_percause4_role_axis_total_is_in_no_status_or_monthly_output(home):
    table(home)
    start(home, [sig(100)])
    ledger(home, [sig(105)])
    fid = claim(home)[1]["family"]
    r = reg(home)
    r["families"][fid]["decisions"] = [{"cycle": r["cycle"], "mult": 105, "answer": "adopt", "at": r["cycle"], "commit": None, "subject": None, "by": "manager", "note": "글", "consulted": []}]
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    st, m = jrun(home, "status")[1], jrun(home, "monthly")[1]
    for v in numbers(st) + numbers(m):
        assert v != 105 and "105" not in (v if isinstance(v, str) else ""), v
    assert m["processed"] == m["targets"] == [] and m["unattached"] == [{"id": fid, "axis": "coder/구현 정확성", "new": 5}] and m["counts"]["unattached"] == st["unattached"] == 5
    assert [(x["id"], x["mult"], x["answer"]) for x in m["manager"]] == [(fid, None, "adopt")]
    assert run(home, "done", script=REVIEW)[0] == 0
    assert json.loads(run(home, "status", script=REVIEW)[1])["families"] == {"targets": 0, "processed": 0, "unassigned": 0, "unattached": 5}


def test_percause7_two_before_done_and_one_after_ask_at_three(home):
    table(home, ("C901", 2, 2))
    start(home)
    assert claim(home)[0] == 3 and run(home, "done", script=REVIEW)[0] == 0
    table(home, ("C901", 3, 2))
    assert claim(home)[1]["mult"] == 3


def test_percause7_a_finished_cause_stays_finished_after_done_and_asks_again_at_six(home):
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    fid = claim(home)[1]["family"]
    assert adopt(home, fid, 3) == 0 and link(home, fid, git_commit(home))[0] == 0
    assert [(p["id"], p["title"], p["mult"]) for p in jrun(home, "monthly")[1]["processed"]] == [(fid, "C901", 3)]
    assert run(home, "done", script=REVIEW)[0] == 0
    assert claim(home)[0] == 3 and reg(home)["families"][fid]["asked"] == 3
    m = jrun(home, "monthly")[1]
    assert m["processed"] == m["targets"] == [] and [d["mult"] for d in jrun(home, "show", fid)[1]["decisions"]] == [3]
    table(home, ("C901", 6, 2))
    assert [(t["id"], t["reason"]) for t in jrun(home, "monthly")[1]["targets"]] == [(fid, "due-unasked")]
    assert claim(home)[1]["mult"] == 6
    assert [(x["event"], x["title"]) for x in log_lines(home)] == [("adopt", "C901"), ("link", "C901")]


def test_percause_done_keeps_signals_with_hand_rows_and_resets_the_other_families(home):
    table(home)
    start(home)
    hand, pat = ("T41-20261214-01", "T41", "pending", "coder/방향 이탈: 지어낸 신호"), ("T40-1", "T40", "pending", "지어낸 반복 요청 ×5")
    ledger(home, [sig(2), pat])
    assert run(home, "notice")[0] == 0
    fid = fam_by(home, "auto:T41:coder/구현 정확성")[0]
    ledger(home, [sig(4), pat, hand])
    r = reg(home)
    r["map"][hand[0]] = fid
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    assert claim(home)[1]["family"] != fid and claim(home) == (0, {"family": fid, "signal": 3})
    late = sig(2, "T41-20261224-01", axis="qa/범위 준수")
    ledger(home, [sig(4), pat, hand, late])
    before = reg(home)
    assert unattached(home) == 7 and json.loads(run(home, "done", script=REVIEW)[1])["families"] == {"targets": 0, "processed": 0, "unassigned": 0, "unattached": 7}
    after = reg(home)
    assert after["families"][fid] == before["families"][fid] and unattached(home) == 7
    assert after["base"] == {"T40-1": 3} and jrun(home, "status")[1]["families"] == [] and fam_by(home, "pattern:지어낸 반복 요청")[1]["asked"] == 0
    assert run(home, "attach", fid, "none", "none", "none")[0] == 0 and unattached(home) == 4
    for rows in ([sig(4), pat, hand, late], []):
        ledger(home, rows)
        assert run(home, "done", script=REVIEW)[0] == 0 and reg(home)["base"]["T41-20261208-14"] == 3
    ledger(home, [sig(4), pat, hand, late])
    assert unattached(home) == 4


def test_attach_takes_exactly_the_asked_number_and_logs_one_line(home):
    fid = asked_signal(home, 7, ("C901", 2, 2), ("C902", 3, 1))
    rc, out, err = run(home, "attach", fid, "C902", "C901", "none", "C902", "C950", "none")
    assert rc == 0 and out == f"{fid} attached 6\n", err
    f = reg(home)["families"][fid]
    assert (f["asked"], f["asked_at"], f["asked_by"]) == (0, None, None) and unattached(home) == 1 and reg(home)["base"] == {"T41-20261208-14": 6}
    (line,) = log_lines(home)
    assert list(line) == LOG_KEYS and {k: v for k, v in line.items() if k != "ts"} == {
        "event": "attach", "family": fid, "title": None, "mult": 6, "stage": None, "answer": None, "by": "manager", "note": "C902×2 · C901 · none×2 · C950", "consulted": [],
        "commit": None, "subject": None, "cycle": reg(home)["cycle"]}
    before = reg_path(home).read_bytes()
    assert run(home, "attach", fid, *["none"] * 6)[0] == 3 and reg_path(home).read_bytes() == before and claim(home)[0] == 3
    ledger(home, [sig(9)])
    assert claim(home) == (0, {"family": fid, "signal": 3})


def test_attach_spreads_over_the_rows_of_two_months(home):
    table(home)
    start(home, [sig(4)])
    ledger(home, [sig(6), sig(5, "T41-20270102-01", "2027-01")])
    fid = claim(home)[1]["family"]
    assert run(home, "attach", fid, *["none"] * 6)[0] == 0
    assert reg(home)["base"] == {"T41-20261208-14": 6, "T41-20270102-01": 4} and unattached(home) == 1


@pytest.mark.parametrize("words, change, msg", [
    (["none"] * 2, None, "3개"), (["none"] * 4, None, "3개"), (["C901", "C777", "none"], None, "없는 번호 C777"), (["none"] * 3, "broken", "절 제목 없음"), (["none"] * 3, "missing", "표 없음"),
    (["none"] * 3, "bad-row", "못 읽은 줄 1"), (["none"] * 3, "row-gone", "0건뿐"), (["none"] * 3, "row-shrunk", "2건뿐"), (["C901", "C950", "none"], None, None)])
def test_attach_refusals_change_nothing_and_say_why(home, words, change, msg):
    fid = asked_signal(home)
    if change == "broken":
        causes_path(home).write_text("## 1. 두 번\n", encoding="utf-8")
    elif change == "missing":
        causes_path(home).unlink()
    elif change == "bad-row":
        table(home, ("C901", 2, 2), ("C902", "두", 2))
    elif change:
        ledger(home, [sig(2)] if change == "row-shrunk" else [])
    before = reg_path(home).read_bytes()
    for _ in range(2 if msg else 1):
        rc, out, err = run(home, "attach", fid, *words)
        assert (rc, out == "") == ((3, True) if msg else (0, False)) and (msg or "") in err, err
    assert (reg_path(home).read_bytes() == before and log_lines(home) == []) is bool(msg)


def test_attach_refuses_families_without_a_signal(home):
    table(home, ("C901", 2, 2))
    start(home)
    table(home, ("C901", 3, 2))
    ledger(home, [sig(2), ("T41-1", "AGG", "pending", agg(3))])
    c1, c2 = claim(home)[1]["family"], claim(home)[1]["family"]
    before = reg_path(home).read_bytes()
    for fid, msg in [(c1, "신호 계열이 아닙니다"), (c2, "신호 계열이 아닙니다"), (fam_by(home, "auto:T41:coder/구현 정확성")[0], "신호가 없습니다"), ("fam-99", "없는 계열")]:
        rc, _, err = run(home, "attach", fid, *["none"] * 3)
        assert rc == 3 and msg in err and reg_path(home).read_bytes() == before


@pytest.mark.parametrize("words", [[], ["C"], ["C1234567"], ["c901"], ["None"], ["C901 "], [""], ["cause:C901"], ["C９０１"], ["none\n"]])
def test_attach_bad_words_are_usage_errors(home, words):
    fid = asked_signal(home)
    before = reg_path(home).read_bytes()
    assert run(home, "attach", fid, *words, *(["none"] * 2 if words else []))[0] == 1 and run(home, "attach", fid + "x", "none", "none", "none")[0] == 1
    assert reg_path(home).read_bytes() == before


def test_attach_over_fifty_and_a_long_note_is_cut_at_a_whole_number(home):
    ids = [f"C{i}" for i in range(901, 946)]
    fid = asked_signal(home, 90, *[(c, 2, 2) for c in ids])
    assert run(home, "attach", fid, *ids, *["C901"] * 45)[0] == 0 and unattached(home) == 0
    note = log_lines(home)[0]["note"]
    assert len(note) <= 80 and note.split(" · ") == ["C901×46", *ids[1:len(note.split(" · "))]] and len(note) + len(" · C999") > 80
    ledger(home, [sig(150)])
    assert claim(home)[1]["signal"] == 60 and run(home, "attach", fid, *["C902"] * 60)[0] == 0 and log_lines(home)[1]["note"] == "C902×60"


def test_signal_of_a_dead_session_comes_back_inside_the_next_one(home):
    fid = asked_signal(home)
    ledger(home, [sig(5)])
    assert claim(home, B)[0] == 3 and jrun(home, "monthly")[1]["unattached"][0]["new"] == 5
    assert run(home, "done", script=REVIEW)[0] == 0 and claim(home, B)[0] == 3
    ledger(home, [sig(6)])
    assert claim(home, B) == (0, {"family": fid, "signal": 6})
    rc, _, err = run(home, "attach", fid, *["none"] * 3)
    assert rc == 3 and "6개" in err and run(home, "attach", fid, *["none"] * 6)[0] == 0 and unattached(home) == 0


def test_attach_while_more_failures_arrived_keeps_the_rest(home):
    fid = asked_signal(home)
    ledger(home, [sig(7)])
    assert run(home, "attach", fid, *["none"] * 6)[0] == 3 and run(home, "attach", fid, *["none"] * 3)[0] == 0 and unattached(home) == 4
    before = reg_path(home).read_bytes()
    assert run(home, "attach", fid, *["none"] * 3)[0] == run(home, "answer", fid, "3", "hold")[0] == 3 and reg_path(home).read_bytes() == before
    assert claim(home) == (0, {"family": fid, "signal": 3})


def test_signal_whose_ledger_row_shrank_waits_for_the_next_multiple(home):
    fid = asked_signal(home)
    ledger(home, [sig(1)])
    before = reg(home)["families"][fid]
    assert claim(home)[0] == 3 and run(home, "answer", fid, "3", "hold")[0] == 3 and run(home, "done", script=REVIEW)[0] == 0
    assert reg(home)["families"][fid] == before and unattached(home) == 1
    ledger(home, [sig(6)])
    assert claim(home) == (0, {"family": fid, "signal": 6})


def test_cause_that_never_asked_takes_no_answer(home):
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    assert run(home, "notice")[0] == 0
    fid = fam_by(home, "cause:C901")[0]
    for one in [("C901", 3, 2), ("C901", 2, 2)]:
        table(home, one)
        before = reg_path(home).read_bytes()
        assert run(home, "answer", fid, "3", "hold")[0] == adopt(home, fid, 3) == 3 and reg_path(home).read_bytes() == before
    assert claim(home)[0] == 3 and jrun(home, "monthly")[1]["targets"] == []


def test_signal_takes_no_answer_but_an_old_adoption_can_still_get_its_commit(home):
    fid = asked_signal(home)
    before = reg_path(home).read_bytes()
    for args, script in [(("answer", fid, "3", "reject"), SCRIPT), (("family-adopt", fid, "3"), REVIEW)]:
        rc, _, err = run(home, *args, script=script)
        assert rc == 3 and "attach" in err and reg_path(home).read_bytes() == before
    h = git_commit(home)
    rc, _, err = link(home, fid, h)
    assert rc == 3 and "이번 주기" not in err
    r = reg(home)
    old = {"cycle": r["cycle"] - 100, "mult": 3, "answer": "adopt", "at": r["cycle"] - 100, "commit": None, "subject": None}
    r["families"][fid]["decisions"] = [old, {**old, "cycle": r["cycle"] - 50}]
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    assert link_m(home, fid, h, 3)[0] == 0 and [x for _, _, x in commits(home, fid)] == [None, h]
    rc, _, err = relink(home, fid, h, 6)
    assert rc == 3 and "이번 주기" not in err and relink(home, fid, "abcdef1", 3)[0] == 1


def test_cause_answers_of_past_cycles_can_be_linked_and_moved(home):
    table(home)
    start(home)
    fid = None
    for n in (3, 6):
        table(home, ("C901", n, 2))
        fid = claim(home)[1]["family"]
        assert adopt(home, fid, n) == 0
    assert run(home, "done", script=REVIEW)[0] == 0
    assert [(t["id"], t["reason"]) for t in jrun(home, "monthly")[1]["targets"]] == [(fid, "adopt-no-commit")]
    h = git_commit(home)
    assert "빈 채택 답 3, 6" in link(home, fid, h)[2] and link_m(home, fid, h, 6)[0] == 0 and relink(home, fid, h, 3)[0] == 0
    assert [x for _, _, x in commits(home, fid)] == [h, None]


def test_membership_of_causes_and_signals_cannot_be_mixed(home):
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    ledger(home, [sig(3), ("T12-1", "T12", "pending", "지어낸 교정"), ("T12-2", "T12", "pending", "지어낸 교정 2"), ("T41-20261222-03", "T41", "pending", "main/맥락 누락: 사람이 적음"),
                  ("X-1", "cause", "pending", "C901")])
    f1 = run(home, "new", "T12-1")[1].strip()
    assert "계열 없는 기계 열쇠 1개" in run(home, "todo")[1] and run(home, "notice")[0] == 0
    c, s = fam_by(home, "cause:C901")[0], fam_by(home, "auto:T41:coder/구현 정확성")[0]
    before = reg_path(home).read_bytes()
    for args in [("add", c, "T12-2"), ("add", s, "T12-2"), ("add", s, "T41-20261222-03"), ("add", f1, "C901"), ("new", "C901")]:
        assert run(home, *args)[0] == 3, args
    for cid in ("C901", "T41-20261208-14"):
        err = run(home, "new", cid)[2]
        assert "family-move" not in err and "옮길 수 없습니다" in err
    for args in [("T12-2", c), ("T12-2", s), ("T41-20261222-03", s), ("C901", f1), ("T41-20261208-14", f1)]:
        assert run(home, "family-move", *args, script=REVIEW)[0] == 3, args
    assert reg_path(home).read_bytes() == before
    todo = run(home, "todo")[1]
    assert "계열 밖 후보 3건" in todo and "X-1 [cause]" in todo and "요약 전 계열 1개" in todo and "기존 계열 0개" in todo and "C901 [" not in todo
    assert run(home, "family-move", "T12-2", f1, script=REVIEW)[0] == 0 and run(home, "add", f1, "X-1")[0] == 0


def test_user_questions_go_before_signals(home):
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    ledger(home, [sig(30), ("T40-1", "T40", "pending", "지어낸 반복 요청 ×5"), ("T40-2", "T40", "pending", "지어낸 반복 요청 ×6")])
    got = [claim(home)[1] for _ in range(3)]
    assert [(c.get("mult"), c.get("cause"), c.get("signal")) for c in got] == [(6, None, None), (3, "C901", None), (None, None, 30)] and claim(home)[0] == 3
    assert "cause" not in got[0]


def test_new_registry_does_not_ask_passed_multiples_again(home):
    table(home, ("C901", 11, 5), ("C902", 7, 1), ("C903", 2, 2))
    start(home)
    fid, f = fam_by(home, "cause:C901")
    assert (f["asked"], f["asked_at"], f["asked_by"]) == (9, None, None) and len(reg(home)["families"]) == 1 and reg(home)["base"] == {}
    m = jrun(home, "monthly")[1]
    assert claim(home)[0] == 3 and m["targets"] == m["processed"] == []
    table(home, ("C901", 12, 5))
    assert [(t["id"], t["reason"]) for t in jrun(home, "monthly")[1]["targets"]] == [(fid, "due-unasked")]
    assert run(home, "answer", fid, "12", "hold")[0] == 3 and run(home, "answer", fid, "9", "hold")[0] == 0
    c = claim(home)[1]
    assert (c["family"], c["mult"]) == (fid, 12)


def test_merged_and_removed_causes(home):
    table(home)
    start(home)
    table(home, ("C901", 3, 2), ("C902", 3, 2))
    f1, f2 = claim(home)[1]["family"], claim(home)[1]["family"]
    assert run(home, "answer", f2, "3", "hold")[0] == 0 and len(jrun(home, "monthly")[1]["targets"]) == 2
    table(home, ("C901", 6, 2))
    c = claim(home)[1]
    assert (c["family"], c["mult"]) == (f1, 6) and claim(home)[0] == 3
    assert [x["id"] for x in jrun(home, "status")[1]["families"]] == [x["id"] for x in jrun(home, "monthly")[1]["targets"]] == [f1]
    assert reg(home)["families"][f2]["asked"] == 3 and jrun(home, "show", f2)[1]["count"] == 0


def test_cause_dropped_below_its_question_keeps_asked_and_stays_unanswered(home):
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    fid = claim(home)[1]["family"]
    for one in [("C901", 2, 2), ("C901", 3, 1)]:
        table(home, one)
        assert [(x["cause"], x["count"], x["asked"]) for x in jrun(home, "status")[1]["families"]] == [("C901", 0, 3)]
        assert run(home, "done", script=REVIEW)[0] == 0 and claim(home)[0] == 3
        assert [(t["id"], t["reason"], t["count"]) for t in jrun(home, "monthly")[1]["targets"]] == [(fid, "unanswered", one[1])]
    table(home, ("C901", 9, 2))
    assert claim(home)[1]["mult"] == 9 and adopt(home, fid, 6) == 0 and link(home, fid, git_commit(home))[0] == 0
    table(home, ("C901", 8, 2))
    m = jrun(home, "monthly")[1]
    assert m["processed"] == [] and [t["reason"] for t in m["targets"]] == ["unanswered"]
    assert run(home, "answer", fid, "9", "reject")[0] == 0 and jrun(home, "monthly")[1]["targets"][0]["reason"] == "reject"
    assert run(home, "answer", fid, "9", "hold")[0] == 0 and jrun(home, "monthly")[1]["targets"][0]["reason"] == "hold"
    assert run(home, "done", script=REVIEW)[0] == 0 and jrun(home, "monthly")[1]["targets"] == []


def test_unread_table_is_reported_every_time_and_other_causes_still_ask(home):
    start(home)
    assert run(home, "notice")[1] == "" and run(home, "monthly")[2] == ""
    table(home, ("C901", 3, 2), ("C902", "세", 2))
    ledger(home, [sig(1), ("T12-1", "T12", "pending", "지어낸 교정")])
    lines = run(home, "notice")[1].splitlines()
    assert len(lines) == 2 and lines[0].startswith("FEEDBACK_FAMILY_TODO: 계열 밖 후보 1건 · 요약 전 계열 0개") and lines[1].startswith(UNREAD.format("못 읽은 줄 1"))
    assert run(home, "notice")[1].splitlines() == lines[1:] and claim(home)[1]["cause"] == "C901"
    fid = fam_by(home, "cause:C901")[0]
    causes_path(home).unlink()
    assert run(home, "notice")[1].startswith(UNREAD.format("표 없음"))
    rc, out, err = run(home, "monthly")
    assert rc == 0 and json.loads(out)["targets"] == [] and err.startswith(UNREAD.format("표 없음")) and err.count("\n") == 1
    assert claim(home)[0] == 3 and run(home, "done", script=REVIEW)[0] == 0 and reg(home)["families"][fid]["asked"] == 3
    table(home, ("C901", 5, 2))
    assert run(home, "notice")[1] == "" and claim(home)[0] == 3


def test_monthly_record_lists_a_cause_without_ledger_candidates_and_no_table_text_leaks(home, monkeypatch):
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    ledger(home, [sig(3)])
    fid, s = claim(home)[1]["family"], claim(home)[1]["family"]
    outs = [run(home, *a) for a in [("status",), ("todo",), ("monthly",), ("show", fid), ("show", s), ("notice",), ("attach", s, "C901", "C950", "C777"), ("attach", s, "C901", "C950", "none"),
                                    ("answer", fid, "3", "hold")]]
    monkeypatch.setenv("HOME", str(home))
    v = ff.monthly_targets()
    assert list(v) == ["processed", "targets", "manager", "counts"] and [(t["id"], t["candidates"]) for t in v["targets"]] == [(fid, [])] and v["counts"]["unattached"] == 0
    seen = "".join(o + e for _, o, e in outs) + reg_path(home).read_text(encoding="utf-8") + log_path(home).read_text(encoding="utf-8")
    assert SENTENCE not in seen and JOB not in seen and "C901" in seen


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="no /usr/bin/python3")
def test_attach_and_causes_run_with_the_system_interpreter(home):
    fid = asked_signal(home)
    for args in [("status",), ("monthly",), ("attach", fid, "C901", "none", "C950")]:
        r = subprocess.run(["/usr/bin/python3", "-I", SCRIPT, *args], check=False, env=env(home), capture_output=True, text=True, timeout=30)
        assert r.returncode == 0 and r.stderr == "", args
    assert unattached(home) == 0


# REF: 계획 2026-12-24-feedback-fires-per-cause.md 3.1 의 reports. history 줄 꼴은 2026-12-23 ~ 24 의 실제 _audit/history.md, 세션 기록 꼴은 tools/review-fail-analysis/tests 의 fixture 를 따른다.
SECRET = "password = " + "hunter2"


def auto(tid, role="qa", day="2026-12-24", task="sonnet5.6(high): 지어낸 검수 | "):
    return f"- {day} T41: coder/구현 정확성 — {f'[t41id:{tid}] ' if tid else ''}{task}from={role} | RESULT: FAIL target=coder cause=boundary"


HAND = "- 2026-12-24 T41: coder/구현 정확성 — [t41id:feed0001] 지어낸 사람 기록: 명세의 표에 빠진 줄이 있어 다시 함"


def history(home, *lines):
    p = home / ".claude" / "_audit" / "history.md"
    p.parent.mkdir(exist_ok=True)
    p.write_text("\n".join(["# history", *lines]) + "\n", encoding="utf-8")


def sessions(home, *tids, role="qa", broken=False):
    ledger_file = home / ".claude" / "_evolve" / "t41-ledger.jsonl"
    with ledger_file.open("a", encoding="utf-8") as fh:
        for tid in tids:
            d = home / ".claude" / "projects" / "-fake-proj" / f"{tid}-aaaa" / "subagents"
            d.mkdir(parents=True)
            body = [{"type": "user", "message": {"content": f"지시문\n{SECRET}"}, "timestamp": "2026-12-23T16:00:00.123Z"},
                    {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "SubagentHandback", "input": {"message": f"보고 {tid}\n{SECRET}\nRESULT: FAIL target=coder cause=boundary"}}]}}]
            (d / f"agent-{tid}.jsonl").write_text(("{깨짐\n" if broken else "") + "\n".join(json.dumps(o, ensure_ascii=False) for o in body) + "\n", encoding="utf-8")
            (d / f"agent-{tid}.meta.json").write_text(json.dumps({"description": "sonnet5.6(high): 지어낸 검수", "agentType": role}, ensure_ascii=False), encoding="utf-8")
            fh.write(json.dumps({"id": tid, "ts": "2026-12-24T01:19:05+09:00", "session": f"{tid}-aaaa", "reporter": f"agent-{tid}"}) + "\n")


def out_dirs(home):
    d = home / ".claude" / ".scratch" / "feedback-reports"
    return sorted(d.iterdir()) if d.is_dir() else []


def six_failures(home):
    start(home, [sig(2)])
    ids = [f"0000000{i}" for i in range(1, 7)]
    history(home, *[auto(t) for t in ids[:3]], HAND, *[auto(t) for t in ids[3:]], auto("99999999").replace("coder/", "qa/"))
    sessions(home, *ids)
    ledger(home, [sig(5)])
    fid = claim(home)[1]["family"]
    ledger(home, [sig(6)])
    return fid, ids


@pytest.mark.parametrize("python", [sys.executable, "/usr/bin/python3"])
def test_reports_lists_the_oldest_unattached_reports_and_writes_only_its_new_folder(home, python):
    if not Path(python).exists():
        pytest.skip("no /usr/bin/python3")
    fid, ids = six_failures(home)
    tool = ROOT / "tools" / "review-fail-analysis"
    before, raw, listed = tree(home), reg_path(home).read_bytes(), sorted(p.name for p in tool.iterdir())
    r = subprocess.run([python, "-I", SCRIPT, "reports", fid], check=False, env=env(home), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and "찾지 못했습니다" not in r.stderr, r.stderr
    got = [ln.split("\t") for ln in r.stdout.splitlines()]
    assert [t for t, _ in got] == ids[2:5]
    (d,) = out_dirs(home)
    assert re.fullmatch(rf"[0-9]{{8}}T[0-9]{{6}}Z-{fid}-\w+", d.name) and oct(d.stat().st_mode & 0o777) == oct(0o700)
    for tid, p in got:
        text = Path(p).read_text(encoding="utf-8")
        assert Path(p).is_absolute() and Path(p).parent == (d / "digest").resolve() and f"보고 {tid}" in text and "hunter2" not in text and "[가림]" in text
    after = tree(home)
    assert reg_path(home).read_bytes() == raw and {k: v for k, v in after.items() if not k.startswith(f".claude/.scratch/feedback-reports/{d.name}/")} == before
    assert sorted(p.name for p in tool.iterdir()) == listed and not (tool / "__pycache__").exists()


def test_reports_twice_in_a_second_use_two_folders_and_work_while_the_lock_is_held(home):
    fid, ids = six_failures(home)
    fd = os.open(home / ".claude" / "_evolve" / "feedback-families.lock", os.O_RDWR)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        ps = [subprocess.Popen([sys.executable, "-I", SCRIPT, "reports", fid], env=env(home), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(3)]
        outs = [p.communicate(timeout=30)[0] for p in ps]
    finally:
        os.close(fd)
    assert [p.returncode for p in ps] == [0] * 3 and all([ln[:8] for ln in o.splitlines()] == ids[2:5] for o in outs) and len(out_dirs(home)) == 3


def test_reports_finds_teammate_roles_and_counts_what_it_cannot_find(home):
    start(home)
    gone = "sonnet5.6(high): 기록이 지워진 검수 | "
    history(home, auto("aaaa0001", role="unit5-qa"), auto(None), auto("bbbb0002", task=gone), auto("cccc0003", task=""), auto("dddd0004", role="plug:in-qa"), auto("eeee0005", task=gone))
    sessions(home, "aaaa0001", role="unit5-qa")
    sessions(home, "cccc0003", "dddd0004")
    ledger(home, [sig(6)])
    fid = claim(home)[1]["family"]
    rc, out, err = run(home, "reports", fid)
    assert rc == 0 and [ln[:8] for ln in out.splitlines()] == ["aaaa0001", "cccc0003", "dddd0004"]
    assert "새 실패 6건 가운데 3건은 보고를 찾지 못했습니다" in err


def test_reports_keep_the_place_of_a_line_without_an_id(home):
    start(home, [sig(1)])
    ids = ["aaaa0001", "aaaa0002", "aaaa0003", "aaaa0004"]
    history(home, auto(ids[0]), auto(ids[1]), auto(None), auto(ids[2]), auto(ids[3]))
    sessions(home, *ids)
    ledger(home, [sig(5)])
    fid = claim(home)[1]["family"]
    rc, out, err = run(home, "reports", fid)
    assert rc == 0 and [ln[:8] for ln in out.splitlines()] == ids[1:3] and "3건 가운데 1건" in err


def test_reports_cover_every_day_and_role_mark_and_survive_a_broken_byte_elsewhere(home):
    start(home)
    ids = ["aaaa0001", "aaaa0002", "aaaa0003"]
    orig = "[orig=weird-agent] "
    history(home, auto(ids[0], day="2026-12-20"), auto(ids[1], "weird-agent", "2026-12-22", orig), auto(ids[2], "weird-agent", task=orig + "지어낸 검수 | "))
    with (home / ".claude" / "_audit" / "history.md").open("ab") as f:
        f.write(b"- 2026-12-01 \xec\x9d other line\n")
    sessions(home, *ids)
    ledger(home, [sig(3)])
    fid = claim(home)[1]["family"]
    rc, out, err = run(home, "reports", fid)
    assert rc == 0 and [ln[:8] for ln in out.splitlines()] == ids and "찾지 못했습니다" not in err


def test_reports_when_history_has_fewer_lines_than_the_ledger_count(home):
    start(home)
    history(home, auto("aaaa0001"), auto("aaaa0002"))
    sessions(home, "aaaa0001", "aaaa0002")
    ledger(home, [sig(3)])
    fid = claim(home)[1]["family"]
    rc, out, err = run(home, "reports", fid)
    assert rc == 0 and [ln[:8] for ln in out.splitlines()] == ["aaaa0001", "aaaa0002"] and "3건 가운데 1건" in err


def test_monthly_after_uses_the_table_count_even_when_the_cause_is_one_day(home):
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    fid = claim(home)[1]["family"]
    assert adopt(home, fid, 3) == 0 and link(home, fid, git_commit(home))[0] == 0
    table(home, ("C901", 5, 1))
    assert [(p["mult"], p["count"], p["after"]) for p in jrun(home, "monthly")[1]["processed"]] == [(3, 5, 2)]


@pytest.mark.parametrize("lines", [(), (auto(None),) * 3, (HAND,) * 3, (auto("bbbb0002"), auto("bbbb0003"), auto("bbbb0004"))])
def test_reports_with_nothing_found_still_succeeds(home, lines):
    fid = asked_signal(home)
    if lines:
        history(home, *lines)
    sessions(home)
    rc, out, err = run(home, "reports", fid)
    assert (rc, out) == (0, "") and "3건 가운데 3건" in err and len(out_dirs(home)) == (1 if lines and "bbbb0002" in lines[0] else 0)


def test_reports_follow_the_same_share_as_attach_when_a_hand_row_is_in_the_family(home):
    start(home, [sig(2)])
    ids = [f"0000000{i}" for i in range(1, 8)]
    history(home, *[auto(t) for t in ids[:5]])
    sessions(home, *ids)
    hand =("T41-20261207-01", "T41", "pending", "coder/방향 이탈: 지어낸 신호")
    ledger(home, [hand, sig(4)])
    assert run(home, "notice")[0] == 0
    fid = fam_by(home, "auto:T41:coder/구현 정확성")[0]
    r = reg(home)
    r["map"][hand[0]] = fid
    reg_path(home).write_text(json.dumps(r), encoding="utf-8")
    assert claim(home)[1]["signal"] == 3
    ledger(home, [hand, sig(5)])
    rc, out, err = run(home, "reports", fid)
    assert rc == 0 and [ln[:8] for ln in out.splitlines()] == ids[2:4] and "3건 가운데 1건" in err
    table(home)
    assert run(home, "attach", fid, *["none"] * 3)[0] == 0
    ledger(home, [hand, sig(7)])
    history(home, *[auto(t) for t in ids])
    assert claim(home)[1]["signal"] == 3 and [ln[:8] for ln in run(home, "reports", fid)[1].splitlines()] == ids[4:7]


def test_reports_refusals_and_bad_arguments_write_nothing(home):
    assert run(home, "reports", "fam-1")[0] == 2
    table(home)
    start(home)
    table(home, ("C901", 3, 2))
    ledger(home, [sig(2)])
    c = claim(home)[1]["family"]
    assert run(home, "notice")[0] == 0
    s = fam_by(home, "auto:T41:coder/구현 정확성")[0]
    before = tree(home)
    for args, want in [((c,), 3), ((s,), 3), (("fam-99",), 3), ((), 1), ((s, s), 1), ((s, "--out"), 1), (("fam-1x",), 1), (("../x",), 1)]:
        assert run(home, "reports", *args)[0] == want, args
    assert tree(home) == before and not (home / ".claude" / ".scratch").exists()


@pytest.mark.parametrize("block", ["scratch-link", "reports-link", "reports-file"])
def test_reports_never_follow_a_link_out(home, tmp_path_factory, block):
    fid, _ = six_failures(home)
    outside, scratch = tmp_path_factory.mktemp("outside"), home / ".claude" / ".scratch"
    if block == "scratch-link":
        scratch.symlink_to(outside)
    else:
        scratch.mkdir()
        (scratch / "feedback-reports").symlink_to(outside) if block == "reports-link" else (scratch / "feedback-reports").write_text("x", encoding="utf-8")
    rc, out, err = run(home, "reports", fid)
    assert (rc, out) == (5, "") and "링크" in err and [p for p in outside.rglob("*") if p.is_file()] == []


def test_reports_work_when_the_harness_home_itself_is_a_link(home, tmp_path_factory):
    fid, ids = six_failures(home)
    moved = tmp_path_factory.mktemp("real") / "claude"
    (home / ".claude").rename(moved)
    (home / ".claude").symlink_to(moved)
    rc, out, _ = run(home, "reports", fid)
    assert rc == 0 and [ln.split("\t")[0] for ln in out.splitlines()] == ids[2:5] and out.count(str(moved.resolve())) == 3


@pytest.mark.parametrize("damage", ["broken-record", "bad-date", "no-ledger"])
def test_reports_failure_keeps_the_registry_and_a_second_call_starts_over(home, damage):
    start(home)
    ids = ["aaaa0001", "aaaa0002", "aaaa0003"]
    good = [auto(t) for t in ids]
    history(home, *good[:2], good[2].replace("2026-12-24", "2026-13-45") if damage == "bad-date" else good[2])
    sessions(home, *ids, broken=damage == "broken-record")
    led = home / ".claude" / "_evolve" / "t41-ledger.jsonl"
    if damage == "no-ledger":
        led.rename(led.with_suffix(".bak"))
    ledger(home, [sig(3)])
    fid = claim(home)[1]["family"]
    before = reg_path(home).read_bytes()
    rc, out, err = run(home, "reports", fid)
    assert (rc, out) == (5, "") and err.count("feedback_family: 보고 뽑기 실패(") == 1 and "Traceback" not in err and reg_path(home).read_bytes() == before
    history(home, *good)
    if damage == "no-ledger":
        led.with_suffix(".bak").rename(led)
    if damage == "broken-record":
        for p in (home / ".claude" / "projects").rglob("*.jsonl"):
            p.write_text(p.read_text(encoding="utf-8").replace("{깨짐\n", ""), encoding="utf-8")
    assert len(run(home, "reports", fid)[1].splitlines()) == 3 and len(out_dirs(home)) == 2


def test_reports_without_the_extract_tool_say_so(home, tmp_path_factory):
    fid, _ = six_failures(home)
    alone = tmp_path_factory.mktemp("alone") / "scripts" / "feedback_family.py"
    alone.parent.mkdir()
    alone.write_bytes(Path(SCRIPT).read_bytes())
    rc, out, err = run(home, "reports", fid, script=str(alone))
    assert (rc, out) == (2, "") and "extract.py" in err and out_dirs(home) == []


# REF: 계획 3.1 append_log · 3.8. attach 와 원인 answer 뒤에만, 표를 다 읽은 때만 인자 causes 로 부른다.
def test_autocommit_gets_causes_only_after_attach_and_cause_answers_with_a_whole_table(home):
    fid = asked_signal(home)
    marks = fake_autocommit(home)
    script = home / ".claude" / "scripts" / "audit-history-autocommit.sh"
    script.write_text(f'#!/usr/bin/env bash\necho "[$#:$*]" >> "{marks}"\n', encoding="utf-8")
    assert run(home, "attach", fid, "none", "none", "none")[0] == 0 and wait_marks(marks) == 1
    table(home, ("C901", 3, 2))
    ledger(home, [sig(3), ("T40-1", "T40", "pending", "지어낸 반복 요청 ×5")])
    a, b = claim(home)[1], claim(home)[1]
    c, p = (a["family"], b["family"]) if "cause" in a else (b["family"], a["family"])
    for i, (args, scr) in enumerate([(("answer", c, "3", "hold"), SCRIPT), (("answer", p, "3", "hold"), SCRIPT), (("family-adopt", c, "3"), REVIEW)], 2):
        assert run(home, *args, script=scr)[0] == 0 and wait_marks(marks, i) == i
    table(home, ("C901", 3, 2), ("C902", "세", 2))
    assert run(home, "answer", c, "3", "reject")[0] == 0 and wait_marks(marks, 5) == 5
    causes_path(home).unlink()
    assert run(home, "answer", c, "3", "reject")[0] == 0 and wait_marks(marks, 6) == 6
    assert marks.read_text().split() == ["[1:causes]", "[1:causes]", "[0:]", "[0:]", "[0:]", "[0:]"]


def test_attach_commits_the_edited_table_alone_through_the_real_script(home, monkeypatch):
    for k in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{k}_NAME", "t")
        monkeypatch.setenv(f"GIT_{k}_EMAIL", "t@example.invalid")
    fid = asked_signal(home)
    repo = home / ".claude"
    (repo / "scripts").mkdir()
    (repo / "scripts" / "audit-history-autocommit.sh").write_bytes((ROOT / "scripts" / "audit-history-autocommit.sh").read_bytes())
    git_commit(home)
    g = ["git", "-C", str(repo)]
    subprocess.run([*g, "add", "knowledge"], check=True, env=env(home))
    subprocess.run([*g, "commit", "-q", "-m", "table"], check=True, env=env(home))
    table(home, ("C901", 3, 2))
    (repo / "f.txt").write_text("남의 일", encoding="utf-8")
    subprocess.run([*g, "add", "f.txt"], check=True, env=env(home))
    assert run(home, "attach", fid, "C901", "none", "none")[0] == 0

    def last():
        return subprocess.run([*g, "show", "--name-only", "--format=%s", "HEAD"], check=True, env=env(home), capture_output=True, text=True).stdout.split("\n")
    end = time.monotonic() + 10
    while time.monotonic() < end and last()[0] != "chore: Record feedback causes":
        time.sleep(0.1)
    assert [x for x in last() if x] == ["chore: Record feedback causes", "knowledge/harness/feedback-causes.md"]
