"""Aggregate the searcher budget log into a GFM table for the monthly harness audit.

What: reads ~/.claude/_audit/search-budget.tsv (12 tab columns written by scripts/search-budget-log.sh) and prints one
table row per spawn context plus a total row: spawn counts, cap min/median/max, finished-search counts, actual
search-count min/median/max, exhausted count and ratio, mean gaps, follow-up count, cancel count, spawns without an end
line. Lines under the table explain the missing-end column and give the distribution of the sub-question total.
How: `uv run python3 scripts/search_budget_report.py [--days N] [--file PATH]` (default 30 days). Standard library only,
the file is only read, never written. Lines whose column count is not 12, whose ts cannot be parsed or whose phase is
not start/end/cancel are skipped and counted at the end. end and cancel lines with a key other than `-` count once per
key (last line wins), those with key `-` count each. Missing-end = max(0, start - end) per row; the total row pools
all lines. Exhausted ratio = exhausted `예` / end lines with a report line, integer percent, `-` when the divisor is 0.
Why: the user decided on 2026-12-02 to log the budgets used and revise the numbers monthly
(intent/2026-12-02-research-search-budget-rules.md, success criterion 5); the audit step turns this table into a
decision item and never changes rules by itself.
NEVER: copy raw text from the log into the output. Numeric cells count only digits, and a context outside the five known
values is shown as `기타`, so a hostile line cannot break the table or inject markup.
"""

import argparse
import re
import statistics
import sys
from datetime import datetime, timedelta
from pathlib import Path

DEFAULT_FILE = Path.home() / ".claude" / "_audit" / "search-budget.tsv"
COLUMNS = 12
CONTEXTS = ("research", "paper-read", "단발", "기타", "-")
KNOWN = {"research", "paper-read", "단발", "-"}
NUMBER = re.compile(r"[0-9]{1,6}")
HEADERS = (
    "맥락", "소집(start)", "상한 기재", "상한 최소", "상한 중앙", "상한 최대", "끝난 조사(end)", "보고 줄 있음",
    "실제 최소", "실제 중앙", "실제 최대", "소진 예", "소진 비율", "공백 평균", "후속 소집", "취소", "끝 기록 없음",
)
MISSING_NOTE = (
    "끝 기록 없음 = 소집(start) − 끝난 조사(end). 진행 중 · 비정상 종료 · 취소가 섞인 값이다. "
    "취소만 센 값은 «취소» 열이다."
)
MAX_DAYS = 3650


def num(text):
    return int(text) if NUMBER.fullmatch(text) else None


def parse_ts(text, now):
    # WHY: 0001-01-01 makes astimezone() raise OverflowError/OSError (found by independent review 2026-12-02)
    try:
        ts = datetime.fromisoformat(text)
        return ts.astimezone() if ts.tzinfo is None else ts.astimezone(now.tzinfo)
    except (ValueError, OverflowError, OSError):
        return None


def load_rows(path, days, now):
    if not path.is_file():
        return [], 0
    rows, skipped = [], 0
    since = now - timedelta(days=days)
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        cols = line.split("\t")
        if len(cols) != COLUMNS or cols[1] not in ("start", "end", "cancel"):
            skipped += 1
            continue
        ts = parse_ts(cols[0], now)
        if ts is None:
            skipped += 1
            continue
        if ts >= since:
            cols[3] = cols[3] if cols[3] in KNOWN else "기타"
            rows.append(cols)
    return rows, skipped


def dedup_ends(rows):
    last = {}
    for i, r in enumerate(rows):
        if r[1] != "start" and r[2] != "-":
            last[(r[1], r[2])] = i
    return [r for i, r in enumerate(rows) if r[1] == "start" or r[2] == "-" or last[(r[1], r[2])] == i]


def fmt(value):
    if value is None:
        return "-"
    return str(int(value)) if value == int(value) else f"{value:.1f}"


def spread(values):
    if not values:
        return ["-", "-", "-"]
    return [fmt(min(values)), fmt(statistics.median(values)), fmt(max(values))]


def ratio(part, whole):
    return f"{(200 * part + whole) // (2 * whole)}%" if whole else "-"


def cells(starts, ends, cancels):
    caps = [n for n in (num(r[7]) for r in starts) if n is not None]
    actuals = [n for n in (num(r[8]) for r in ends) if n is not None]
    gaps = [n for n in (num(r[10]) for r in ends) if n is not None]
    reported = sum(r[11] == "있음" for r in ends)
    exhausted = sum(r[9] == "예" for r in ends)
    return [
        str(len(starts)), str(len(caps)), *spread(caps),
        str(len(ends)), str(reported), *spread(actuals),
        str(exhausted), ratio(exhausted, reported), fmt(round(sum(gaps) / len(gaps), 1)) if gaps else "-",
        str(sum(r[6] == "예" for r in starts)), str(len(cancels)), str(max(0, len(starts) - len(ends))),
    ]


def render(path, days, now):
    rows, skipped = load_rows(path, days, now)
    rows = dedup_ends(rows)
    skipped_line = f"건너뛴 줄: {skipped}건" if skipped else ""
    if not rows:
        return "\n".join(filter(None, [f"기록 없음 (최근 {days}일)", skipped_line]))
    starts = [r for r in rows if r[1] == "start"]
    ends = [r for r in rows if r[1] == "end"]
    cancels = [r for r in rows if r[1] == "cancel"]
    lines = [
        f"검색 예산 집계 (최근 {days}일)", "",
        "| " + " | ".join(HEADERS) + " |", "|" + "---|" * len(HEADERS),
    ]
    for ctx in CONTEXTS:
        s = [r for r in starts if r[3] == ctx]
        e = [r for r in ends if r[3] == ctx]
        c = [r for r in cancels if r[3] == ctx]
        if s or e or c:
            lines.append("| " + " | ".join([ctx, *cells(s, e, c)]) + " |")
    lines.append("| " + " | ".join(["합계", *cells(starts, ends, cancels)]) + " |")
    totals = {}
    for r in starts:
        k, n = num(r[4]), num(r[5])
        if k == 1 and n is not None:
            totals[n] = totals.get(n, 0) + 1
    dist = " · ".join(f"{n}개 {totals[n]}건" for n in sorted(totals)) or "-"
    lines += ["", MISSING_NOTE, f"하위 질문 전체 수 분포(조사 한 건당 한 번): {dist}"]
    if skipped_line:
        lines.append(skipped_line)
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description="검색 예산 기록 집계 (읽기 전용)")
    ap.add_argument("--days", type=int, default=30, help=f"최근 N일 (1~{MAX_DAYS}, 기본 30)")
    ap.add_argument("--file", type=Path, default=DEFAULT_FILE, help="기록 파일 경로")
    args = ap.parse_args(argv)
    if not 1 <= args.days <= MAX_DAYS:
        ap.error(f"--days 는 1 ~ {MAX_DAYS} 이어야 합니다")
    print(render(args.file, args.days, datetime.now().astimezone()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
