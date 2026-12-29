"""pattern-detect.sh 가 mod 가 넣은 글(피드백 계열 물음 · 원인 붙이기 · 결정 팝업 확인 · 양식 팝업 확인)을 세지 않는지 확인.

격리: 임시 HOME 에 .claude/{_evolve,_audit,_usage} 를 짓고 scripts/ 는 실제 폴더로 심볼릭 링크한다.
      실제 ~/.claude 원장은 읽지도 쓰지도 않는다(test_loop_wiring.py 와 같은 방식).
실행: uv run --offline --no-project python scripts/tests/test_pattern_detect_mod_text.py
REF: knowledge/harness/code-history/scripts__pattern-detect.sh.md
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))


def make_home(tmp):
    home = Path(tmp)
    claude = home / ".claude"
    for d in ("_evolve", "_audit", "_usage"):
        (claude / d).mkdir(parents=True, exist_ok=True)
    (claude / "scripts").symlink_to(SCRIPTS)
    return home


def detect(prompts):
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        lines = [json.dumps({"ts": ts, "cwd": "/x", "prompt": p}, ensure_ascii=False) for p in prompts]
        (home / ".claude/_evolve/prompts.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        env = dict(os.environ, HOME=str(home))
        r = subprocess.run(["bash", str(SCRIPTS / "pattern-detect.sh"), "3"], capture_output=True,
                           text=True, env=env, cwd=str(SCRIPTS.parent), check=False)
        f = home / ".claude/_evolve/candidates.tsv"
        rows = [ln for ln in f.read_text(encoding="utf-8").splitlines()
                if ln and not ln.startswith("id\t")] if f.exists() else []
        return r.stdout.strip(), rows


def test_all():
    markers = ["[피드백 계열 물음]", "[원인 붙이기]", "[결정 팝업 확인]", "[양식 팝업 확인]"]

    for m in markers:
        out, rows = detect([f"{m} 확정 채택 감지기가 자동 글을 세지 않게 고침 안건"] * 4)
        check(f"가) {m} 머리 글 4번 -> 후보 0 · stdout 빈 값", rows == [] and out == "", f"{rows} / {out[:100]}")

    real = [f"[피드백 계열 물음] fam-2 · {n}회({n}회 물음) · 제재 3단계 · 경고를 차단으로 올리는 안 포함 · 확정 시 훅 변경"
            for n in (18, 18, 18, 18)]
    out, rows = detect(real)
    check("나) 실제 꼴 글 4번 -> 0건", rows == [] and out == "", f"{rows} / {out[:100]}")
    varied = [f"[피드백 계열 물음] fam-2 · {n}회({n}회 물음) · 제재 3단계 · 경고를 차단으로 올리는 안 포함 · 확정 시 훅 변경"
              for n in (18, 19, 20, 21)]
    out, rows = detect(varied)
    check("나) 횟수 숫자만 다른 네 줄 -> 0건", rows == [] and out == "", f"{rows} / {out[:100]}")

    for m in markers:
        for pad in ("  ", "\t", " \t "):
            out, rows = detect([f"{pad}{m} 확정 채택 감지기가 자동 글을 세지 않게 고침 안건"] * 4)
            check(f"다) 앞 공백 {pad!r} + {m} -> 0건", rows == [] and out == "", f"{rows} / {out[:100]}")

    for m in markers:
        out, rows = detect([f"아까 {m} 답은 어떻게 됐어"] * 4)
        check(f"라) 문장 가운데 {m} 사람 글 -> 후보 1줄", len(rows) == 1 and out != "", f"{rows} / {out[:100]}")

    for variant in ["[결정 팝업] 확정 채택 감지기가 자동 글을 세지 않게 고침 안건",
                    "[결정 팝업 확인 ] 확정 채택 감지기가 자동 글을 세지 않게 고침 안건",
                    "피드백 계열 물음 확정 채택 감지기가 자동 글을 세지 않게 고침 안건"]:
        out, rows = detect([variant] * 4)
        check(f"마) 표지 글자 다른 꼴 {variant[:14]!r} -> 후보 1줄", len(rows) == 1 and out != "", f"{rows} / {out[:100]}")

    out, rows = detect(["토큰 사용량 점검 부탁합니다"] * 4)
    check("바) 평범한 사람 글 4번 -> 후보 1줄(정규식 생존)", len(rows) == 1 and "토큰 사용량 점검" in out, f"{rows} / {out[:100]}")

    mixed = (["[피드백 계열 물음] fam-9 · 3회 물음 · 제재 단계 · 감지기 안건"] * 4
             + ["[결정 팝업 확인] 채택 확정 감지기 안건 선택지"] * 4
             + ["[양식 팝업 확인] 채택 확정 감지기 안건 양식"] * 4
             + ["토큰 사용량 점검 부탁합니다"] * 4)
    out, rows = detect(mixed)
    check("사) 자동 글과 사람 글 혼합 -> 사람 글만 잡힘",
          len(rows) == 1 and "토큰 사용량 점검" in rows[0] and "물음" not in out and "팝업" not in out,
          f"{rows} / {out[:100]}")


test_all()
fails = [(n, d) for n, ok, d in results if not ok]
for n, ok, d in results:
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else f"  <- {d}"))
if fails:
    print(f"FAILED {len(fails)}/{len(results)}")
    sys.exit(1)
print(f"ALL PASS ({len(results)} checks)")
