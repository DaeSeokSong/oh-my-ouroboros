"""Tests for scripts/search_budget_report.py with hand-made TSV logs (plan 2026-12-02 section 5)."""

import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "search_budget_report.py"
spec = importlib.util.spec_from_file_location("search_budget_report", SCRIPT)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

TZ = timezone(timedelta(hours=9))
NOW = datetime(2026, 12, 2, 21, 0, 0, tzinfo=TZ)


def ts(days_ago=1):
    return (NOW - timedelta(days=days_ago)).isoformat(timespec="seconds")


def start(ctx="research", k="1", total="2", follow="아니오", cap="12", when=None):
    return "\t".join([when or ts(), "start", "-", ctx, k, total, follow, cap, "-", "-", "-", "-"])


def end(key="a1", ctx="research", k="1", total="2", follow="아니오", cap="12", actual="9", exh="아니오", gaps="1",
        report="있음", when=None):
    return "\t".join([when or ts(), "end", key, ctx, k, total, follow, cap, actual, exh, gaps, report])


def run(tmp_path, lines, days=30):
    p = tmp_path / "log.tsv"
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return mod.render(p, days, NOW)


def table_rows(out):
    rows = {}
    for line in out.splitlines():
        if line.startswith("| ") and not line.startswith("| 맥락"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            rows[cells[0]] = dict(zip(mod.HEADERS[1:], cells[1:]))
    return rows


def test_counts_per_context_and_total(tmp_path):
    out = run(tmp_path, [start("research"), start("research"), start("paper-read"), start("단발"), start("-", cap="없음")])
    rows = table_rows(out)
    assert list(rows) == ["research", "paper-read", "단발", "-", "합계"]
    assert rows["research"]["소집(start)"] == "2"
    assert rows["paper-read"]["소집(start)"] == "1"
    assert rows["합계"]["소집(start)"] == "5"
    assert rows["합계"]["상한 기재"] == "4"


def test_empty_contexts_hidden_and_other_bucket(tmp_path):
    rows = table_rows(run(tmp_path, [start("research"), start("<script>")]))
    assert list(rows) == ["research", "기타", "합계"]


def test_cap_min_median_max(tmp_path):
    rows = table_rows(run(tmp_path, [start(cap="6"), start(cap="8"), start(cap="12"), start(cap="없음")]))
    r = rows["research"]
    assert (r["상한 기재"], r["상한 최소"], r["상한 중앙"], r["상한 최대"]) == ("3", "6", "8", "12")


def test_median_one_decimal(tmp_path):
    rows = table_rows(run(tmp_path, [start(cap="6"), start(cap="9")]))
    assert rows["research"]["상한 중앙"] == "7.5"


def test_actual_distribution_exhausted_gaps_report(tmp_path):
    lines = [end("a", actual="4", exh="아니오", gaps="0"), end("b", actual="9", exh="예", gaps="1"),
             end("c", actual="14", exh="예", gaps="2", report="있음"), end("d", actual="-", exh="-", gaps="-", report="없음")]
    r = table_rows(run(tmp_path, lines))["research"]
    assert (r["끝난 조사(end)"], r["보고 줄 있음"]) == ("4", "3")
    assert (r["실제 최소"], r["실제 중앙"], r["실제 최대"]) == ("4", "9", "14")
    assert r["소진 예"] == "2"
    assert r["공백 평균"] == "1"


def test_gap_mean_decimal(tmp_path):
    r = table_rows(run(tmp_path, [end("a", gaps="0"), end("b", gaps="1")]))["research"]
    assert r["공백 평균"] == "0.5"


def test_followup_count(tmp_path):
    r = table_rows(run(tmp_path, [start(follow="예"), start(follow="예"), start(follow="아니오"), start(follow="-")]))["research"]
    assert r["후속 소집"] == "2"


def test_missing_end_and_negative_guard(tmp_path):
    r = table_rows(run(tmp_path, [start(), start(), start(), end("a")]))["research"]
    assert r["끝 기록 없음"] == "2"
    r = table_rows(run(tmp_path, [start(), end("a"), end("b"), end("c")]))["research"]
    assert r["끝 기록 없음"] == "0"


def test_duplicate_key_counts_last_only(tmp_path):
    out = run(tmp_path, [end("a", actual="3"), end("a", actual="7"), end("b", actual="5")])
    r = table_rows(out)["research"]
    assert r["끝난 조사(end)"] == "2"
    assert (r["실제 최소"], r["실제 최대"]) == ("5", "7")


def test_dash_key_end_lines_each_counted(tmp_path):
    r = table_rows(run(tmp_path, [end("-", actual="3"), end("-", actual="4")]))["research"]
    assert r["끝난 조사(end)"] == "2"


def test_end_with_dash_context_counts_in_dash_row(tmp_path):
    rows = table_rows(run(tmp_path, [start("research"), end("a", ctx="-")]))
    assert rows["-"]["끝난 조사(end)"] == "1"
    assert rows["research"]["끝난 조사(end)"] == "0"
    assert rows["합계"]["끝 기록 없음"] == "0"


def test_sub_total_distribution_counts_k1_only(tmp_path):
    out = run(tmp_path, [start(k="1", total="4"), start(k="2", total="4"), start(k="1", total="4"),
                         start(k="1", total="2"), start(k="-", total="-")])
    assert "하위 질문 전체 수 분포(조사 한 건당 한 번): 2개 1건 · 4개 2건" in out


def test_broken_lines_skipped_and_counted(tmp_path):
    lines = [start(), "a\tb\tc", "not-a-date\tstart\t-\tresearch\t1\t1\t-\t12\t-\t-\t-\t-", start() + "\textra", end("x", actual="2")]
    out = run(tmp_path, lines)
    assert table_rows(out)["research"]["소집(start)"] == "1"
    assert "건너뛴 줄: 3건" in out


def test_unknown_phase_skipped(tmp_path):
    out = run(tmp_path, [start(), f"{ts()}\tmid\t-\tresearch\t1\t1\t-\t5\t-\t-\t-\t-"])
    assert "건너뛴 줄: 1건" in out


def cancel(key="c1", ctx="research", when=None):
    return "\t".join([when or ts(), "cancel", key, ctx, "1", "2", "-", "12", "-", "-", "-", "-"])


def test_cancel_lines_counted_per_context(tmp_path):
    out = run(tmp_path, [start(), start("paper-read"), cancel("c1"), cancel("c2", "paper-read"), cancel("c3", "-")])
    rows = table_rows(out)
    assert rows["research"]["취소"] == "1"
    assert rows["paper-read"]["취소"] == "1"
    assert rows["-"]["취소"] == "1"
    assert rows["합계"]["취소"] == "3"
    assert "건너뛴 줄" not in out


def test_cancel_duplicate_key_once_and_dash_key_each(tmp_path):
    rows = table_rows(run(tmp_path, [cancel("c1"), cancel("c1"), cancel("-"), cancel("-")]))
    assert rows["research"]["취소"] == "3"


def test_cancel_and_end_same_key_do_not_dedup_each_other(tmp_path):
    r = table_rows(run(tmp_path, [end("a"), cancel("a")]))["research"]
    assert (r["끝난 조사(end)"], r["취소"]) == ("1", "1")


def test_exhausted_ratio_rounds_and_dash_on_zero_divisor(tmp_path):
    lines = [end("a", exh="예"), end("b", exh="아니오"), end("c", exh="아니오")]
    assert table_rows(run(tmp_path, lines))["research"]["소진 비율"] == "33%"
    assert table_rows(run(tmp_path, [end("a", exh="예"), end("b", exh="예"), end("c", exh="아니오")]))["합계"]["소진 비율"] == "67%"
    assert table_rows(run(tmp_path, [end("a", exh="예", report="없음")]))["research"]["소진 비율"] == "-"
    assert table_rows(run(tmp_path, [start()]))["research"]["소진 비율"] == "-"


def test_extreme_dates_are_skipped_not_fatal(tmp_path):
    low = "0001-01-01T00:00:00\tstart\t-\tresearch\t1\t1\t-\t5\t-\t-\t-\t-"
    high = "9999-12-31T23:59:59+23:59\tstart\t-\tresearch\t1\t1\t-\t5\t-\t-\t-\t-"
    out = run(tmp_path, [low])
    assert "건너뛴 줄: 1건" in out
    out = run(tmp_path, [low, high, start()])
    assert int(table_rows(out)["합계"]["소집(start)"]) >= 1


def test_missing_end_note_under_table(tmp_path):
    out = run(tmp_path, [start()])
    assert mod.MISSING_NOTE in out
    assert "끝 기록 없음 = 소집(start) − 끝난 조사(end). 진행 중 · 비정상 종료 · 취소가 섞인 값이다. 취소만 센 값은 «취소» 열이다." in out
    assert out.index(mod.MISSING_NOTE) > out.rindex("| 합계")


def test_out_of_period_lines_ignored_not_skipped(tmp_path):
    out = run(tmp_path, [start(when=ts(40)), start(when=ts(2))], days=30)
    assert table_rows(out)["합계"]["소집(start)"] == "1"
    assert "건너뛴 줄" not in out
    assert "(최근 7일)" in run(tmp_path, [start()], days=7)


def test_empty_and_missing_file(tmp_path):
    assert run(tmp_path, []).startswith("기록 없음")
    assert mod.render(tmp_path / "none.tsv", 30, NOW).startswith("기록 없음")
    assert run(tmp_path, [start(when=ts(90))]).startswith("기록 없음")


def test_hostile_values_do_not_break_table(tmp_path):
    bad = "<img src=x onerror=alert(1)>|x"
    lines = [start(bad, k=bad, total=bad, cap=bad, follow=bad), end("k", ctx=bad, actual="9|9", exh=bad, gaps="<b>", report=bad)]
    out = run(tmp_path, lines)
    assert "<img" not in out and "<b>" not in out and "onerror" not in out
    table = [ln for ln in out.splitlines() if ln.startswith("|")]
    assert len({ln.count("|") for ln in table}) == 1
    assert table_rows(out)["기타"]["소집(start)"] == "1"


def test_cli_default_days_and_bad_days(tmp_path, capsys):
    p = tmp_path / "log.tsv"
    p.write_text(start(when=datetime.now().astimezone().isoformat(timespec="seconds")) + "\n", encoding="utf-8")
    assert mod.main(["--file", str(p)]) == 0
    assert "최근 30일" in capsys.readouterr().out
    with pytest.raises(SystemExit):
        mod.main(["--file", str(p), "--days", "0"])
    assert mod.main(["--file", str(tmp_path / "none.tsv")]) == 0
    assert capsys.readouterr().out.startswith("기록 없음")


def test_read_only(tmp_path):
    p = tmp_path / "log.tsv"
    p.write_text(start() + "\n", encoding="utf-8")
    before = (p.read_bytes(), p.stat().st_mtime_ns)
    mod.render(p, 30, NOW)
    assert (p.read_bytes(), p.stat().st_mtime_ns) == before
