"""Tests for scripts/search-budget-log.sh (intent/2026-12-02-research-search-budget-rules.md, success criterion 4).

Isolation: a temp HOME. The hook needs nothing else from the harness, so no scripts link is made, and the hook has
no test-only switch.

Run: uv run --no-project --with pytest python -m pytest scripts/tests/test_search_budget_log.py -q
"""

import json
import os
import pathlib
import subprocess
import time

import pytest

HOOK = pathlib.Path(__file__).resolve().parent.parent / "search-budget-log.sh"
COLS = [
    "ts",
    "phase",
    "key",
    "context",
    "sub_k",
    "sub_total",
    "followup",
    "cap",
    "actual",
    "exhausted",
    "gaps",
    "report",
]
DIRECTIVE = "[검색 예산] 상한=12 맥락=research 하위질문=2/4"
REPORT = "[검색 예산 보고] 상한=12 실제=9 소진=아니오 공백=1"


@pytest.fixture
def home(tmp_path):
    (tmp_path / ".claude").mkdir()
    return tmp_path


def log_path(home):
    return home / ".claude/_audit/search-budget.tsv"


def run(home, phase, payload, raw=None):
    data = raw if raw is not None else json.dumps(payload, ensure_ascii=False)
    return subprocess.run(
        ["bash", str(HOOK), phase],
        input=data,
        text=True,
        capture_output=True,
        check=False,
        timeout=30,
        env={**os.environ, "HOME": str(home)},
    )


def post(home, prompt, response, sub="searcher"):
    payload = {
        "tool_name": "Agent",
        "tool_input": {"subagent_type": sub, "description": "d", "prompt": prompt},
        "tool_response": response,
    }
    return run(home, "post", payload)


def rows(home):
    p = log_path(home)
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        cells = line.split("\t")
        assert len(cells) == 12, line
        out.append(dict(zip(COLS, cells)))
    return out


def transcript(tmp, name, prompt, final_text):
    f = tmp / f"agent-{name}.jsonl"
    lines = [
        {"type": "user", "message": {"role": "user", "content": prompt}},
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "중간 글"}],
            },
        },
        {
            "type": "user",
            "message": {
                "role": "user",
                "content": [{"type": "tool_result", "content": "x"}],
            },
        },
        {
            "type": "assistant",
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": final_text}],
            },
        },
    ]
    f.write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in lines) + "\n",
        encoding="utf-8",
    )
    return f


def test_non_searcher_writes_nothing(home, tmp_path):
    r = post(home, DIRECTIVE, "done\nagentId: abc123", sub="coder")
    assert r.returncode == 0 and r.stdout == ""
    tp = transcript(tmp_path, "abc", DIRECTIVE, REPORT)
    r = run(home, "stop", {"agent_type": "coder", "agent_transcript_path": str(tp)})
    assert r.returncode == 0 and not log_path(home).exists()


def test_post_async_writes_start_only(home):
    r = post(
        home,
        f"본문\n{DIRECTIVE} 후속=예\n끝",
        "Async agent launched successfully. agentId: a1b2",
    )
    assert r.returncode == 0 and r.stdout == ""
    (row,) = rows(home)
    assert (
        row["phase"] == "start" and row["key"] == "-" and row["context"] == "research"
    )
    assert (row["sub_k"], row["sub_total"], row["followup"], row["cap"]) == (
        "2",
        "4",
        "예",
        "12",
    )
    assert [row[c] for c in ("actual", "exhausted", "gaps", "report")] == ["-"] * 4
    assert row["ts"].startswith("20")


def test_post_without_directive(home):
    post(
        home,
        "그냥 조사해 줘",
        {
            "agentId": "a1b2",
            "result": "[검색 예산 보고] 상한=없음 실제=14 소진=해당없음 공백=0",
        },
    )
    start, end = rows(home)
    assert (
        start["cap"] == "없음"
        and start["context"] == "-"
        and start["followup"] == "-"
        and start["sub_k"] == "-"
    )
    assert (
        end["phase"] == "end"
        and end["key"] == "a1b2"
        and end["context"] == "-"
        and end["followup"] == "-"
    )
    assert (
        end["cap"],
        end["actual"],
        end["exhausted"],
        end["gaps"],
        end["report"],
    ) == ("없음", "14", "해당없음", "0", "있음")


def test_post_sync_writes_start_and_end(home):
    resp = f"핵심 결과\n내용\n{REPORT}\nRESULT: DONE\nagentId: Zz9_1"
    post(home, DIRECTIVE, resp)
    start, end = rows(home)
    assert start["phase"] == "start" and end["phase"] == "end"
    assert end["key"] == "Zz9" or end["key"] == "Zz9_1"
    assert (end["context"], end["sub_k"], end["sub_total"], end["followup"]) == (
        "research",
        "2",
        "4",
        "아니오",
    )
    assert (
        end["cap"],
        end["actual"],
        end["exhausted"],
        end["gaps"],
        end["report"],
    ) == ("12", "9", "아니오", "1", "있음")


def test_post_sync_without_report_line(home):
    post(home, DIRECTIVE, "보고만 있고 줄이 없음\nagentId: k1")
    _, end = rows(home)
    assert (
        end["cap"],
        end["actual"],
        end["exhausted"],
        end["gaps"],
        end["report"],
    ) == ("-", "-", "-", "-", "없음")


def test_post_uses_last_report_line(home):
    post(
        home,
        DIRECTIVE,
        "[검색 예산 보고] 상한=1 실제=1 소진=예 공백=0\n[검색 예산 보고] 상한=12 실제=3 소진=아니오 공백=2\nagentId: k2",
    )
    _, end = rows(home)
    assert (end["actual"], end["gaps"]) == ("3", "2")


def test_stop_reads_transcript(home, tmp_path):
    tp = transcript(
        tmp_path, "a9f3", f"작업\n{DIRECTIVE} 후속=예", f"결과\n{REPORT}\nRESULT: DONE"
    )
    r = run(home, "stop", {"agent_type": "searcher", "agent_transcript_path": str(tp)})
    assert r.returncode == 0 and r.stdout == ""
    (end,) = rows(home)
    assert (
        end["phase"] == "end" and end["key"] == "a9f3" and end["context"] == "research"
    )
    assert (end["sub_k"], end["sub_total"], end["followup"]) == ("2", "4", "예")
    assert (
        end["cap"],
        end["actual"],
        end["exhausted"],
        end["gaps"],
        end["report"],
    ) == ("12", "9", "아니오", "1", "있음")


def test_stop_without_report_or_directive(home, tmp_path):
    tp = transcript(tmp_path, "b7", "지시문 줄 없음", "보고 줄 없음")
    run(home, "stop", {"agent_type": "searcher", "agent_transcript_path": str(tp)})
    (end,) = rows(home)
    assert (end["context"], end["followup"], end["cap"], end["report"]) == (
        "-",
        "-",
        "-",
        "없음",
    )


def test_stop_role_falls_back_to_meta(home, tmp_path):
    tp = transcript(tmp_path, "c5", DIRECTIVE, REPORT)
    (tmp_path / "agent-c5.meta.json").write_text(
        json.dumps({"agentType": "searcher"}), encoding="utf-8"
    )
    run(home, "stop", {"agent_transcript_path": str(tp)})
    assert len(rows(home)) == 1
    other = transcript(tmp_path, "d6", DIRECTIVE, REPORT)
    (tmp_path / "agent-d6.meta.json").write_text(
        json.dumps({"agentType": "coder"}), encoding="utf-8"
    )
    run(home, "stop", {"agent_transcript_path": str(other)})
    assert len(rows(home)) == 1


def test_stop_does_not_fall_back_to_parent_transcript(home, tmp_path):
    tp = transcript(tmp_path, "e1", DIRECTIVE, REPORT)
    run(home, "stop", {"agent_type": "searcher", "transcript_path": str(tp)})
    assert not log_path(home).exists()


def test_invalid_values_are_dashed_and_raw_text_not_written(home):
    prompt = "[검색 예산] 상한=abc 맥락=<script>alert(1)</script> 하위질문=9/x 후속=네 상한=7 evil=EVILRAW"
    report = (
        "[검색 예산 보고] 상한=1\t2 실제=99999 소진=maybe 공백=-3 실제=5 `rm -rf` $(id)"
    )
    post(home, prompt, f"{report}\nagentId: ../x/y")
    start, end = rows(home)
    assert (
        start["context"],
        start["cap"],
        start["sub_k"],
        start["sub_total"],
        start["followup"],
    ) == ("기타", "-", "-", "-", "-")
    assert (end["cap"], end["actual"], end["exhausted"], end["gaps"]) == (
        "-",
        "-",
        "-",
        "-",
    )
    assert end["key"] == "-"
    raw = log_path(home).read_text(encoding="utf-8")
    for bad in ("abc", "script", "EVILRAW", "maybe", "rm -rf", "$(id)", "99999", "../"):
        assert bad not in raw


def test_overlong_and_newline_values(home):
    long_num = "9" * 5000
    post(
        home,
        f"[검색 예산] 맥락=research 상한={long_num}\n하위질문=1/1",
        f"[검색 예산 보고] 상한=\n실제={long_num}\nagentId: k",
    )
    start, end = rows(home)
    assert (
        start["cap"] == "-" and start["context"] == "research" and start["sub_k"] == "-"
    )
    assert (end["report"], end["cap"], end["actual"]) == (
        "있음",
        "-",
        "-",
    ) and "9999" not in log_path(home).read_text(encoding="utf-8")


def test_directive_must_start_the_line(home):
    post(home, f"인용: {DIRECTIVE}", "Async agent launched")
    (row,) = rows(home)
    assert row["context"] == "-" and row["cap"] == "없음"


def test_bad_inputs_exit_zero_and_write_nothing(home, tmp_path):
    for phase, raw in (
        ("post", "{not json"),
        ("post", ""),
        ("stop", "{not json"),
        ("stop", ""),
        ("bogus", "{}"),
    ):
        r = run(home, phase, None, raw=raw)
        assert r.returncode == 0 and r.stdout == "", (phase, raw)
    r = run(
        home,
        "stop",
        {
            "agent_type": "searcher",
            "agent_transcript_path": str(tmp_path / "nope.jsonl"),
        },
    )
    assert r.returncode == 0 and r.stdout == ""
    assert not log_path(home).exists()


def test_symlinked_log_is_not_written(home, tmp_path):
    audit = home / ".claude/_audit"
    audit.mkdir()
    target = tmp_path / "victim.txt"
    target.write_text("keep\n", encoding="utf-8")
    log_path(home).symlink_to(target)
    r = post(home, DIRECTIVE, f"{REPORT}\nagentId: k")
    assert r.returncode == 0 and target.read_text(encoding="utf-8") == "keep\n"


def test_symlinked_audit_dir_is_not_written(home, tmp_path):
    real = tmp_path / "elsewhere"
    real.mkdir()
    (home / ".claude/_audit").symlink_to(real)
    r = post(home, DIRECTIVE, f"{REPORT}\nagentId: k")
    assert r.returncode == 0 and list(real.iterdir()) == []


def test_large_input_finishes_in_time(home):
    big = "가나다 " * 1_000_000
    t0 = time.time()
    r = post(home, f"{DIRECTIVE}\n{big}", f"{big}\n{REPORT}\nagentId: kbig")
    assert r.returncode == 0 and time.time() - t0 < 5
    assert [x["phase"] for x in rows(home)] == ["start", "end"]


def test_large_transcript_finishes_in_time(home, tmp_path):
    tp = transcript(tmp_path, "big1", DIRECTIVE, f"{REPORT}\nRESULT: DONE")
    with tp.open("a", encoding="utf-8") as fh:
        fh.write(
            json.dumps(
                {"type": "user", "message": {"content": "가나다 " * 1_000_000}},
                ensure_ascii=False,
            )
            + "\n"
        )
    t0 = time.time()
    r = run(home, "stop", {"agent_type": "searcher", "agent_transcript_path": str(tp)})
    assert r.returncode == 0 and time.time() - t0 < 5
    assert len(rows(home)) == 1


def jsonl(path, items):
    path.write_text(
        "\n".join(json.dumps(x, ensure_ascii=False) for x in items) + "\n",
        encoding="utf-8",
    )


def handback(msg):
    return {
        "type": "assistant",
        "message": {
            "content": [
                {
                    "type": "tool_use",
                    "name": "SubagentHandback",
                    "input": {"message": msg},
                }
            ]
        },
    }


def user(prompt):
    return {"type": "user", "message": {"role": "user", "content": prompt}}


def text_msg(text):
    return {
        "type": "assistant",
        "message": {"content": [{"type": "text", "text": text}]},
    }


def stop(home, tp):
    return run(
        home, "stop", {"agent_type": "searcher", "agent_transcript_path": str(tp)}
    )


def test_stop_reads_report_from_handback_tool_use(home, tmp_path):
    tp = tmp_path / "agent-hb01.jsonl"
    jsonl(
        tp,
        [
            user(f"조사\n{DIRECTIVE}"),
            {
                "type": "assistant",
                "message": {"content": [{"type": "thinking", "thinking": "x"}]},
            },
            handback(f"핵심\n{REPORT}\n\nRESULT: DONE"),
        ],
    )
    stop(home, tp)
    (end,) = rows(home)
    assert end["key"] == "hb01" and (end["actual"], end["gaps"], end["report"]) == (
        "9",
        "1",
        "있음",
    )
    assert (end["context"], end["sub_k"], end["cap"]) == ("research", "2", "12")


def test_stop_report_in_text_block_only(home, tmp_path):
    tp = tmp_path / "agent-tx01.jsonl"
    jsonl(tp, [user(DIRECTIVE), text_msg(f"결과\n{REPORT}")])
    stop(home, tp)
    (end,) = rows(home)
    assert (end["actual"], end["report"]) == ("9", "있음")


def test_stop_text_and_handback_in_same_record(home, tmp_path):
    tp = tmp_path / "agent-both1.jsonl"
    old = "[검색 예산 보고] 상한=12 실제=1 소진=예 공백=0"
    jsonl(tp, [user(DIRECTIVE), text_msg(old), handback(REPORT)])
    stop(home, tp)
    (end,) = rows(home)
    assert end["actual"] == "9"
    tp2 = tmp_path / "agent-both2.jsonl"
    msg = {
        "type": "assistant",
        "message": {
            "content": [
                {"type": "text", "text": "설명"},
                {
                    "type": "tool_use",
                    "name": "SubagentHandback",
                    "input": {"message": REPORT},
                },
            ]
        },
    }
    jsonl(tp2, [user(DIRECTIVE), msg])
    stop(home, tp2)
    assert rows(home)[-1]["actual"] == "9"


def test_stop_handback_message_not_a_string(home, tmp_path):
    tp = tmp_path / "agent-ns01.jsonl"
    other = {
        "type": "assistant",
        "message": {
            "content": [
                {"type": "tool_use", "name": "Read", "input": {"message": REPORT}}
            ]
        },
    }
    jsonl(
        tp,
        [
            user(DIRECTIVE),
            handback({"x": REPORT}),
            handback(None),
            handback(["a"]),
            other,
        ],
    )
    r = stop(home, tp)
    assert r.returncode == 0
    (end,) = rows(home)
    assert (end["actual"], end["report"]) == ("-", "없음")


def test_stop_report_before_short_closing_text(home, tmp_path):
    tp = tmp_path / "agent-cl01.jsonl"
    jsonl(
        tp,
        [
            user(DIRECTIVE),
            handback(f"핵심\n{REPORT}\n\nRESULT: DONE"),
            text_msg("완료했습니다."),
        ],
    )
    stop(home, tp)
    (end,) = rows(home)
    assert (end["actual"], end["gaps"], end["report"]) == ("9", "1", "있음")


def test_stop_last_report_across_messages_wins(home, tmp_path):
    tp = tmp_path / "agent-cl02.jsonl"
    early = "[검색 예산 보고] 상한=12 실제=2 소진=예 공백=0"
    jsonl(
        tp, [user(DIRECTIVE), text_msg(f"중간\n{early}"), handback(f"핵심\n{REPORT}")]
    )
    stop(home, tp)
    (end,) = rows(home)
    assert (end["actual"], end["exhausted"], end["gaps"]) == ("9", "아니오", "1")


def test_stop_ignores_text_before_final_handback(home, tmp_path):
    tp = tmp_path / "agent-nr01.jsonl"
    jsonl(
        tp,
        [
            user(DIRECTIVE),
            text_msg(f"웹 글 인용\n{REPORT}"),
            handback("핵심\nRESULT: DONE"),
        ],
    )
    stop(home, tp)
    (end,) = rows(home)
    assert (end["actual"], end["report"]) == ("-", "없음")


def test_stop_ignores_earlier_handback(home, tmp_path):
    tp = tmp_path / "agent-nr02.jsonl"
    jsonl(
        tp,
        [user(DIRECTIVE), handback(f"중간\n{REPORT}"), handback("최종\nRESULT: DONE")],
    )
    stop(home, tp)
    (end,) = rows(home)
    assert (end["actual"], end["report"]) == ("-", "없음")


def test_stop_without_handback_uses_only_last_text(home, tmp_path):
    tp = tmp_path / "agent-nr03.jsonl"
    jsonl(tp, [user(DIRECTIVE), text_msg(f"앞\n{REPORT}"), text_msg("마지막 글")])
    stop(home, tp)
    (end,) = rows(home)
    assert (end["actual"], end["report"]) == ("-", "없음")
    tp2 = tmp_path / "agent-nr04.jsonl"
    jsonl(
        tp2,
        [user(DIRECTIVE), text_msg("앞"), text_msg(f"끝\n{REPORT}"), text_msg("   ")],
    )
    stop(home, tp2)
    assert (rows(home)[-1]["actual"], rows(home)[-1]["report"]) == ("9", "있음")


def test_stop_no_report_anywhere(home, tmp_path):
    tp = tmp_path / "agent-cl03.jsonl"
    jsonl(
        tp,
        [
            user(DIRECTIVE),
            text_msg("중간"),
            handback("핵심\nRESULT: DONE"),
            text_msg("완료했습니다."),
        ],
    )
    stop(home, tp)
    (end,) = rows(home)
    assert (end["actual"], end["report"]) == ("-", "없음")


def test_stop_first_directive_and_last_report_win(home, tmp_path):
    tp = tmp_path / "agent-two01.jsonl"
    d2 = "[검색 예산] 상한=3 맥락=단발 하위질문=1/1"
    r1 = "[검색 예산 보고] 상한=1 실제=1 소진=예 공백=0"
    jsonl(tp, [user(f"{DIRECTIVE}\n{d2}"), handback(f"{r1}\n{REPORT}")])
    stop(home, tp)
    (end,) = rows(home)
    assert (end["context"], end["cap"], end["actual"], end["gaps"]) == (
        "research",
        "12",
        "9",
        "1",
    )


def test_boundary_values(home):
    post(home, "[검색 예산] 상한=0 맥락=research", "x")
    post(home, "[검색 예산] 상한=1000 맥락=research", "x")
    post(home, "[검색 예산] 상한=999 맥락=research", "x")
    post(home, "[검색 예산] 상한=001 맥락=research", "x")
    r = [x for x in rows(home) if x["phase"] == "start"]
    assert [x["cap"] for x in r] == ["-", "-", "999", "-"]
    post(
        home,
        DIRECTIVE,
        "[검색 예산 보고] 상한=1000 실제=10000 소진=예 공백=10000\nagentId: kb1",
    )
    post(
        home,
        DIRECTIVE,
        "[검색 예산 보고] 상한=999 실제=9999 소진=예 공백=0\nagentId: kb2",
    )
    ends = [x for x in rows(home) if x["phase"] == "end"]
    assert (ends[-2]["cap"], ends[-2]["actual"], ends[-2]["gaps"]) == ("-", "-", "-")
    assert (ends[-1]["cap"], ends[-1]["actual"], ends[-1]["gaps"]) == (
        "999",
        "9999",
        "0",
    )


def test_key_fallback_only_from_line_head_in_last_five_lines(home):
    post(home, DIRECTIVE, f"본문 agentId: AAAA1111BBBB2222 끝\n{REPORT}")
    post(home, DIRECTIVE, f"agentId: BBBB\n1\n2\n3\n4\n5\n{REPORT}")
    post(home, DIRECTIVE, f"본문\n{REPORT}\nagentId: CCCC3333")
    ends = [x for x in rows(home) if x["phase"] == "end"]
    assert [x["key"] for x in ends] == ["-", "-", "CCCC3333"]
    assert "AAAA1111" not in log_path(home).read_text(encoding="utf-8")


def test_stderr_is_silent_for_readonly_log_and_nul_input(home):
    audit = home / ".claude/_audit"
    audit.mkdir()
    log_path(home).write_text("keep\n", encoding="utf-8")
    log_path(home).chmod(0o444)
    r = post(home, DIRECTIVE, f"{REPORT}\nagentId: k")
    assert r.returncode == 0 and r.stderr == "" and r.stdout == ""
    log_path(home).chmod(0o644)
    r = run(
        home,
        "post",
        None,
        raw='{"tool_input":{"subagent_type":"searcher","prompt":"a\\u0000b"},"x":"\x00"}',
    )
    assert r.returncode == 0 and r.stderr == ""


def test_three_million_lines_finish_in_time(home, tmp_path):
    many = "a\n" * 3_000_000
    t0 = time.time()
    post(home, many + DIRECTIVE, "끝\n" + REPORT)
    assert time.time() - t0 < 5
    t0 = time.time()
    post(home, DIRECTIVE, many + REPORT)
    assert time.time() - t0 < 5
    ends = [x for x in rows(home) if x["phase"] == "end"]
    assert ends[0]["report"] == "있음" and ends[1]["report"] == "있음"
    tp = tmp_path / "agent-many1.jsonl"
    jsonl(tp, [user(many + DIRECTIVE), handback(many + REPORT)])
    t0 = time.time()
    stop(home, tp)
    assert time.time() - t0 < 5


def make_agent(tmp_path, agent_id, agent_type="searcher", prompt=DIRECTIVE, meta=True):
    session = tmp_path / "sess.jsonl"
    session.write_text("{}\n", encoding="utf-8")
    sub = tmp_path / "sess" / "subagents"
    sub.mkdir(parents=True, exist_ok=True)
    if meta:
        (sub / f"agent-{agent_id}.meta.json").write_text(
            json.dumps({"agentType": agent_type}), encoding="utf-8"
        )
    jsonl(sub / f"agent-{agent_id}.jsonl", [user(prompt)])
    return session


def cancel(home, session, task_id, field="task_id"):
    return run(
        home,
        "cancel",
        {
            "tool_name": "TaskStop",
            "transcript_path": str(session),
            "tool_input": {field: task_id},
        },
    )


def test_cancel_logs_searcher(home, tmp_path):
    s = make_agent(tmp_path, "a1b2", prompt=f"{DIRECTIVE} 후속=예")
    r = cancel(home, s, "a1b2")
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""
    (row,) = rows(home)
    assert (
        row["phase"],
        row["key"],
        row["context"],
        row["sub_k"],
        row["sub_total"],
    ) == ("cancel", "a1b2", "research", "2", "4")
    assert (row["followup"], row["cap"]) == ("예", "12")
    assert [row[c] for c in ("actual", "exhausted", "gaps", "report")] == ["-"] * 4
    cancel(home, s, "a1b2", field="shell_id")
    assert [x["key"] for x in rows(home)] == ["a1b2", "a1b2"]


def test_cancel_ignores_non_searcher_missing_meta_and_bad_ids(home, tmp_path):
    s = make_agent(tmp_path, "c0de", agent_type="coder")
    cancel(home, s, "c0de")
    s = make_agent(tmp_path, "nometa", meta=False)
    cancel(home, s, "nometa")
    s = make_agent(tmp_path, "okid")
    for bad in ("../../etc/passwd", "../sess/subagents/agent-okid", "a/b", "", ".."):
        r = cancel(home, s, bad)
        assert r.returncode == 0
    run(
        home,
        "cancel",
        {"transcript_path": "/nope/x.txt", "tool_input": {"task_id": "okid"}},
    )
    run(home, "cancel", {"tool_input": {"task_id": "okid"}})
    assert not log_path(home).exists()


def test_cancel_without_readable_directive(home, tmp_path):
    s = make_agent(tmp_path, "nodir", prompt="지시문 줄 없음")
    cancel(home, s, "nodir")
    (row,) = rows(home)
    assert (row["phase"], row["context"], row["followup"], row["cap"]) == (
        "cancel",
        "-",
        "-",
        "-",
    )
