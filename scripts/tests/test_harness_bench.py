"""harness-bench.sh 회귀 시험.

대상: 근거 경로 비교(심볼릭 링크 HOME/.claude 의 실경로 비교) · 지표 값 중복 거부 ·
      근거 실경로의 공백 거부 · 요약의 백슬래시 보존 · 도움말 범위 · gate 의 흔들림 폭 판정.

격리: 임시 HOME 을 만들고 HOME/.claude 를 HOME/real/claude 로 가는 심볼릭 링크로 둔다
      (실제 서버의 ~/.claude → workspace/.claude 구조 재현). 실제 _bench 는 건드리지 않는다.

실행: python3 ~/.claude/scripts/tests/test_harness_bench.py → 실패 0 이면 exit 0
REF: knowledge/harness/code-history/scripts__tests__test_harness_bench.py.md
"""

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
BENCH = str(SCRIPTS / "harness-bench.sh")
TOK = "attempts=1 interventions=0 qa_fail=0\n"

results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))


def make_home(tmp):
    home = Path(tmp) / "home"
    (home / "real/claude").mkdir(parents=True)
    (home / ".claude").symlink_to(home / "real/claude")
    (home / "work").mkdir()
    return home


def bench(home, *args):
    env = dict(os.environ, HOME=str(home))
    return subprocess.run(["bash", BENCH, *args], capture_output=True, text=True, env=env, check=False)


def evidence(path, text=TOK):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def record(home, bid, summary):
    bench(home, "init", "t", bid)
    return bench(home, "before", bid, summary)


def test_paths_resolved_both_sides():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        ok = evidence(home / "work/qa-report-ok.md")
        r = record(home, "b-ok", f"{TOK.strip()} path={ok}")
        check("bench: 정상 근거는 기록(기준선)", r.returncode == 0, f"{r.returncode} {r.stderr[:200]}")

        inb = evidence(home / ".claude/_bench/qa-report-b.md")
        r = record(home, "b-bench", f"{TOK.strip()} path={inb}")
        check("bench: _bench 안 근거는 심볼릭 HOME/.claude 로 적어도 거부", r.returncode == 3,
              f"{r.returncode} {r.stderr[:200]}")

        tr = evidence(home / ".claude/projects/p/s.jsonl")
        r = record(home, "b-tr", f"{TOK.strip()} path={tr}")
        check("bench: 세션 transcript jsonl 근거 허용(링크 HOME/.claude/projects)", r.returncode == 0,
              f"{r.returncode} {r.stderr[:200]}")


def test_duplicate_metric_rejected():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        ok = evidence(home / "work/qa-report-ok.md")
        r = record(home, "b-dup", f"attempts=1 attempts=2 interventions=0 qa_fail=0 path={ok}")
        check("bench: 같은 지표 두 값은 기록 거부", r.returncode == 3 and "지표마다 값 하나만" in r.stderr,
              f"{r.returncode} {r.stderr[:200]}")

        d = Path(home / ".claude/_bench")
        d.mkdir(exist_ok=True)
        cyc = "- 사이클 {n} (2026-10-01T00:00:0{n}+09:00): attempts=1 attempts=2 interventions=0 qa_fail=0 evidence=x evidence_sha=y\n"
        body = "# b\n\n## Before\n" + "".join(cyc.format(n=i) for i in (1, 2, 3)) \
            + "\n## After\n" + "".join(cyc.format(n=i) for i in (4, 5, 6))
        (d / "b-hand.md").write_text(body, encoding="utf-8")
        g = bench(home, "gate", "b-hand")
        check("bench: gate 는 중복 지표 사이클을 inconclusive 로", g.returncode == 2 and "중복" in g.stdout,
              f"{g.returncode} {g.stdout[:200]}")


def test_whitespace_and_backslash():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        real = evidence(home / "work/sp ace/qa-report-real.md")
        link = home / "work/qa-report-link.md"
        link.symlink_to(real)
        r = record(home, "b-sp", f"{TOK.strip()} path={link}")
        check("bench: 공백이 든 근거 실경로는 거부", r.returncode == 3, f"{r.returncode} {r.stderr[:200]}")

        ok = evidence(home / "work/qa-report-ok.md")
        r = record(home, "b-bs", f"{TOK.strip()} memo=a\\tb path={ok}")
        text = (home / ".claude/_bench/b-bs.md").read_text(encoding="utf-8")
        ncyc = sum(1 for ln in text.splitlines() if ln.startswith("- 사이클"))
        check("bench: 요약의 백슬래시는 이스케이프로 해석되지 않고 한 줄 유지",
              r.returncode == 0 and "memo=a\\tb" in text and ncyc == 1,
              f"{r.returncode} {r.stderr[:100]} {text[-300:]!r}")


def test_help_range():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        out = bench(home, "help").stdout
        check("bench: 도움말에 gate·report·list 포함", all(k in out for k in ("gate", "report", "list")), out)


def test_marker_only_on_measuring_actions():
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        marker = home / ".claude/_usage/bench-last"
        for act in (("list",), ("help",), ("report", "nope"), ("gate", "nope")):
            bench(home, *act)
            check(f"bench: {act[0]} 은 bench-last 를 찍지 않음", not marker.exists(), "")
        bench(home, "init", "t", "b-m")
        check("bench: init 은 bench-last 를 찍음", marker.exists(), "")
        marker.unlink()
        r = bench(home, "before", "b-m", TOK.strip())
        check("bench: 근거 없어 거부된 before(exit≠0)는 bench-last 를 찍지 않음", r.returncode != 0 and not marker.exists(), f"{r.returncode}")
        r = bench(home, "before", "없는ID", TOK.strip())
        check("bench: 존재하지 않는 벤치 ID before 실패도 마커 불변", r.returncode != 0 and not marker.exists(), f"{r.returncode}")
        r = bench(home, "init", "t", "b-m")
        check("bench: 중복 init 실패도 마커 불변", r.returncode != 0 and not marker.exists(), f"{r.returncode}")
        old = 1_000_000_000
        marker.touch()
        os.utime(marker, (old, old))
        bench(home, "before", "없는ID", TOK.strip())
        check("bench: 실패 호출 뒤 기존 마커 mtime 불변", int(marker.stat().st_mtime) == old, str(marker.stat().st_mtime))
        ok = evidence(home / "work/qa-report-m.md")
        r = bench(home, "before", "b-m", f"{TOK.strip()} path={ok}")
        check("bench: 성공한 before 는 마커 mtime 을 갱신", r.returncode == 0 and int(marker.stat().st_mtime) > old, f"{r.returncode} {r.stderr[:100]}")


def test_write_failure_is_failure():
    if os.geteuid() == 0:
        check("bench: 쓰기 실패 주입 시험은 root 에서 건너뜀(읽기 전용 폴더에도 쓰기 가능)", True, "")
        return
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        marker = home / ".claude/_usage/bench-last"
        ok = evidence(home / "work/qa-report-w.md")
        bench(home, "init", "t", "b-w")
        marker.unlink()
        marker.touch()
        os.utime(marker, (1_000_000_000, 1_000_000_000))
        bdir = home / ".claude/_bench"
        os.chmod(bdir, 0o555)
        try:
            r = bench(home, "before", "b-w", f"{TOK.strip()} path={ok}")
            check("bench: 읽기 전용이라 before 저장 실패 → 비0 종료·stderr·마커 mtime 불변",
                  r.returncode != 0 and "저장 실패" in r.stderr and int(marker.stat().st_mtime) == 1_000_000_000 and "✅" not in r.stdout, f"{r.returncode} {r.stderr[:160]} {r.stdout[:80]}")
            r = bench(home, "init", "t", "b-w2")
            check("bench: 읽기 전용이라 init 파일 생성 실패 → 비0 종료·파일 없음·마커 mtime 불변",
                  r.returncode != 0 and "생성 실패" in r.stderr and not (bdir / "b-w2.md").exists() and int(marker.stat().st_mtime) == 1_000_000_000 and "✅" not in r.stdout,
                  f"{r.returncode} {r.stderr[:160]} {r.stdout[:80]}")
        finally:
            os.chmod(bdir, 0o755)
        r = bench(home, "before", "b-w", f"{TOK.strip()} path={ok}")
        check("bench: 쓰기가 가능해지면 같은 호출이 성공하고 마커 갱신", r.returncode == 0 and int(marker.stat().st_mtime) > 1_000_000_000, f"{r.returncode} {r.stderr[:120]}")


def gate_case(home, bid, before, after):
    # WHY: gate 가 근거의 ctime 순서와 재사용을 다시 보므로 사이클마다 새 근거를 쓰고 바로 기록한다 (scripts/harness-bench.sh gate_evidence_check).
    bench(home, "init", "t", bid)
    for sec, rows in (("before", before), ("after", after)):
        if sec == "after":
            # WHY: 2026-12-23 gate 는 기록 시각(초)으로 정렬해 근거 ctime 순서를 본다. 마지막 before 와 첫 after 가
            # 같은 초면 after 줄이 앞에 정렬돼 판정 보류(exit 2)가 섞일 수 있다(scripts/harness-bench.sh gate_evidence_check).
            time.sleep(1.05)
        for i, (att, itv, qaf) in enumerate(rows):
            tok = f"attempts={att} interventions={itv} qa_fail={qaf}" + (" 무관작업개재=Y" if sec == "after" else "")
            ev = evidence(home / f"work/qa-report-{bid}-{sec}-{i:02d}.md", f"{tok} id={bid}-{sec}-{i}\n")
            r = bench(home, sec, bid, f"{tok} path={ev}")
            if r.returncode != 0:
                check(f"bench: {bid} {sec} 사이클 {i} 기록", False, f"{r.returncode} {r.stderr[:200]}")
    return bench(home, "gate", bid)


def attempts(*values):
    return [(v, 0, 0) for v in values]


def test_gate_noise_width():
    # WHY: 종료 코드만으로는 악화와 동점(1), 흔들림 안과 결박 실패(2)가 갈리지 않아 출력 문자열도 함께 단언한다.
    cases = (
        ("폭보다 큰 개선은 0", "g-big", attempts(5, 6, 5), attempts(1, 2, 1), 0, "PASS"),
        ("폭 안 개선은 2", "g-in", attempts(3, 2, 3), attempts(2, 3, 2), 2, "사이클 흔들림 안"),
        ("차이와 폭이 같으면 2", "g-eq", attempts(1, 1, 1), attempts(0, 0, 1), 2, "흔들림 폭 0.67"),
        ("부동소수 오차로 차이가 커지는 경계도 2", "g-eqf", attempts(2, 2, 2), attempts(1, 1, 2), 2, "사이클 흔들림 안"),
        ("분산 0 개선은 0", "g-zero", attempts(3, 3, 3), attempts(1, 1, 1), 0, "흔들림 폭 0.00"),
        ("동점은 1", "g-tie", attempts(2, 2, 2), attempts(2, 2, 2), 1, "동점"),
        ("한 지표 개선 + 한 지표 악화는 1", "g-mix", [(3, 1, 0)] * 3, [(1, 2, 0)] * 3, 1, "악화"),
        ("흔들림 안의 악화도 1", "g-worse", [(2, 3, 0), (3, 3, 0), (2, 3, 0)],
         [(3, 0, 0), (2, 0, 0), (3, 0, 0)], 1, "악화"),
        ("사이클 수가 다르면 각자의 수로 나눔(3 대 5)", "g-n35", attempts(1, 1, 1), attempts(0, 0, 0, 1, 1), 0, "PASS"),
        ("반올림하면 같아지는 악화도 1", "g-round", [(3, int(i == 0), 0) for i in range(21)],
         [(1, int(i == 0), 0) for i in range(20)], 1, "0.05 → 0.05 (흔들림 폭 0.14) 악화"),
        ("개선과 흔들림 안이 섞이면 0", "g-cw", [(9, 3, 0), (9, 2, 0), (9, 3, 0)], [(2, 2, 0), (2, 3, 0), (2, 2, 0)], 0,
         ("9.00 → 2.00 (흔들림 폭 0.00) 개선", "2.67 → 2.33 (흔들림 폭 0.94) 흔들림 안",
          "0.00 → 0.00 (흔들림 폭 0.00) 같음")),
        ("qa_fail 만 좋아져도 0", "g-qaf", [(1, 1, 3)] * 3, [(1, 1, 1)] * 3, 0, "PASS"),
        ("before 의 분산이 폭에 들어감", "g-bvar", attempts(0, 4, 2), attempts(1, 1, 1), 2, "흔들림 폭 2.31"),
    )
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        for name, bid, before, after, code, text in cases:
            g = gate_case(home, bid, before, after)
            texts = (text,) if isinstance(text, str) else text
            check(f"gate: {name}", g.returncode == code and all(t in g.stdout for t in texts),
                  f"{g.returncode} {g.stdout!r}")


def test_gate_judge_failure():
    real = shutil.which("awk")
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        g = gate_case(home, "g-awk", [(5, 7, 0)] * 3, [(1, 7, 0)] * 3)
        check("gate: 가짜 awk 없이는 0(대조)", g.returncode == 0, f"{g.returncode} {g.stdout!r}")
        fake = Path(tmp) / "bin/awk"
        fake.parent.mkdir()
        env = dict(os.environ, HOME=str(home), PATH=f"{fake.parent}{os.pathsep}{os.environ['PATH']}")
        for label, out in (("빈 출력", ""), ("모르는 낱말", "7.00 7.00 0.00 boom")):
            # WHY: judge_metric 호출만 둘째 인자가 b= 로 시작한다. interventions(before 7 7 7) 하나만 망가뜨리고 나머지는 진짜 awk 로 넘긴다.
            fake.write_text(f'#!/bin/sh\ncase "$2" in "b=7 7 7 ") echo "{out}"; exit 0 ;; esac\nexec {real} "$@"\n',
                            encoding="utf-8")
            fake.chmod(0o755)
            r = subprocess.run(["bash", BENCH, "gate", "g-awk"], capture_output=True, text=True, env=env, check=False)
            check(f"gate: 한 지표 판정이 {label}이면 다른 지표가 개선이어도 2",
                  r.returncode == 2 and "계산 실패: interventions" in r.stdout and "판정: " not in r.stdout,
                  f"{r.returncode} {r.stdout!r}")


for fn in (test_paths_resolved_both_sides, test_duplicate_metric_rejected, test_write_failure_is_failure,
           test_whitespace_and_backslash, test_help_range, test_marker_only_on_measuring_actions,
           test_gate_noise_width, test_gate_judge_failure):
    fn()

fail = 0
for name, ok, detail in results:
    print(f"{'OK  ' if ok else 'FAIL'} {name}")
    if not ok:
        print(f"       실제: {detail[:300]}")
    fail += 0 if ok else 1

print(f"\n{'ALL PASS' if fail == 0 else f'FAIL {fail}'} ({len(results)} checks)")
sys.exit(1 if fail else 0)
