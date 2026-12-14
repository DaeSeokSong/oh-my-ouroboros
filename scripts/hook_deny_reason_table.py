"""hook-deny.tsv 의 bash-write-check 차단을 사유 범주 × 호출자 종류 건수 표로 낸다(읽기 전용).

역할: intent/2026-12-13-bash-deny-reason-column.md 성공 기준 3 · docs/superpowers/plans/2026-12-14-bash-deny-reason-column.md 제약 9.
사용법: python3 -I scripts/hook_deny_reason_table.py [--since YYYY-MM-DD] [--until YYYY-MM-DD] [--log PATH] [--agent-runs DIR]
  기본 경로는 ~/.claude/_audit/hook-deny.tsv 와 ~/.claude/_usage/agent-runs 다. 날짜는 기록 시각의 날짜 부분과 비교하고 양 끝을 포함한다.
계약:
  - 읽기만 한다. 표준 출력에 마크다운 표 하나와 각주를 낸다. 기록을 읽지 못하면 한 줄 알리고 종료 코드 1.
  - 훅 칸이 bash-write-check 인 줄만 센다. 일곱 칸 줄은 일곱째 칸(범주)으로, 여섯 칸 옛 줄은 «미기록» 으로 센다.
  - 호출자 종류: caller 가 main 이면 main, 아니면 agent-runs 의 launch · stop 줄(agent_id · 종류 칸)에서 agent_id 앞 8자로 찾고
    못 찾으면 «미확인» 이다.
  - 세션 · agent id 는 출력하지 않는다. 범주 이름이 소문자 · 하이픈 꼴이 아니거나 칸 수 · 시각 · streak 가 형식 밖인 줄은
    싣지 않고 «형식 밖» 건수로만 센다. 형식 밖 줄은 시각을 못 읽을 수 있어 기간과 무관하게 파일 전체에서 세고,
    다른 훅 줄은 기간 안만 센다(출력 항목 이름에 밝힌다).
  - 범주 목록을 따로 두지 않는다(정본은 scripts/hook-deny-wrap.sh 의 REASON_CATS). 기록에 있는 이름을 그대로 센다.
"""
import argparse
import os
import re
from collections import Counter
from pathlib import Path

HOOK = "bash-write-check"
DAY_RX = re.compile(r"\d{4}-\d{2}-\d{2}")
TIME_RX = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[+-]\d{4}")
STREAK_RX = re.compile(r"[0-9]+")
CAT_RX = re.compile(r"[a-z][a-z-]{0,31}")
TYPE_RX = re.compile(r"[A-Za-z0-9_.:-]{1,40}")
UNRECORDED, UNKNOWN = "미기록", "미확인"


def day(s):
    if not DAY_RX.fullmatch(s):
        raise argparse.ArgumentTypeError("YYYY-MM-DD 꼴이어야 합니다")
    return s


def read_lines(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None


def agent_types(d):
    kinds = {}
    if not d.is_dir():
        return kinds
    for f in sorted(d.glob("[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9].tsv")):
        for ln in read_lines(f) or ():
            c = ln.split("\t")
            if len(c) > 5 and c[3] in ("launch", "stop") and "-" not in (c[4], c[5]) and c[4] and TYPE_RX.fullmatch(c[5]):
                # WHY: hook-deny-wrap.sh keeps only [A-Za-z0-9_.-] of agent_id and cuts it to 8, so the key is built the same way.
                kinds[re.sub(r"[^A-Za-z0-9_.-]", "", c[4])[:8]] = c[5]
    return kinds


def main(argv=None):
    ap = argparse.ArgumentParser(description="bash-write-check 차단 사유 범주 × 호출자 종류 건수(읽기 전용)")
    ap.add_argument("--since", type=day, help="이 날짜부터(포함), YYYY-MM-DD")
    ap.add_argument("--until", type=day, help="이 날짜까지(포함), YYYY-MM-DD")
    ap.add_argument("--log", help="hook-deny.tsv 경로")
    ap.add_argument("--agent-runs", help="_usage/agent-runs 폴더 경로")
    a = ap.parse_args(argv)
    home = Path(os.path.expanduser("~")) / ".claude"
    log = Path(a.log) if a.log else home / "_audit/hook-deny.tsv"
    lines = read_lines(log)
    if lines is None:
        print(f"기록을 읽지 못했습니다: {log}")
        return 1
    kinds = agent_types(Path(a.agent_runs) if a.agent_runs else home / "_usage/agent-runs")
    cnt, bad, other_hooks = Counter(), 0, 0
    for ln in lines:
        if ln.startswith("time\t"):
            continue
        c = ln.split("\t")
        # WHY: a line failing TIME_RX has no date to compare with --since/--until (2026-12-14 review), so «형식 밖» is
        # counted over the whole file, not the window.
        if len(c) not in (6, 7) or not TIME_RX.fullmatch(c[0]) or not STREAK_RX.fullmatch(c[5]) \
                or (len(c) == 7 and not (CAT_RX.fullmatch(c[6]) or (c[6] == "-" and c[3] != HOOK))):
            bad += 1
            continue
        d = c[0][:10]
        if (a.since and d < a.since) or (a.until and d > a.until):
            continue
        if c[3] != HOOK:
            other_hooks += 1
            continue
        kind = "main" if c[2] == "main" else kinds.get(c[2], UNKNOWN)
        cnt[UNRECORDED if len(c) == 6 else c[6], kind] += 1

    span = f"{a.since or '처음'} ~ {a.until or '끝'}"
    print(f"## {HOOK} 차단 사유 범주 × 호출자 종류 ({span})\n")
    if not cnt:
        print("창 안에 센 줄이 없습니다.")
    else:
        cat_tot, kind_tot = Counter(), Counter()
        for (cat, kind), n in cnt.items():
            cat_tot[cat] += n
            kind_tot[kind] += n
        cats = sorted(cat_tot, key=lambda x: (x == UNRECORDED, -cat_tot[x], x))
        cols = sorted(kind_tot, key=lambda x: (x != "main", x == UNKNOWN, -kind_tot[x], x))
        print("| 범주 | " + " | ".join(cols) + " | 합계 |")
        print("|---|" + "---:|" * (len(cols) + 1))
        for cat in cats:
            print(f"| {cat} | " + " | ".join(str(cnt[cat, k]) for k in cols) + f" | {cat_tot[cat]} |")
        print("| 합계 | " + " | ".join(str(kind_tot[k]) for k in cols) + f" | {sum(cat_tot.values())} |")
    print()
    print(f"- {UNRECORDED}: 사유 칸이 없는 옛 줄(여섯 칸). {UNKNOWN}: agent-runs 기록에서 종류를 찾지 못한 호출자.")
    print(f"- 세지 않은 줄: 다른 훅(기간 안) {other_hooks}건 · 형식 밖(기간과 무관하게 전체) {bad}건.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
