"""grok-ask.sh 회귀 테스트. 실제 grok 은 부르지 않는다.

실행: python3 ~/.claude/scripts/tests/test_grok_ask.py → 실패 0 이면 exit 0
가짜 HOME 에 `.grok/bin/grok`(받은 인자를 파일에 적는 가짜)과 실제 사전검사 스크립트 링크를 둔다.
기대값은 지적된 사고에서 만든다: 게이트가 읽은 `--model=값` 이 래퍼에서도 같은 값으로 전달되어야 하고,
비밀이 든 인라인 본문은 grok 호출 전에 거부되어야 한다.
REF: knowledge/harness/code-history/scripts__tests__test_grok_ask.py.md
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# WHY: 2026-12-08 시험 대상은 이 파일이 속한 저장소의 래퍼다(워크트리에서 고친 판을 시험하려면 홈 고정 경로를 쓰면 안 된다).
HARNESS = Path(__file__).resolve().parents[2]
WRAPPER = HARNESS / "tools/grok-exchange/grok-ask.sh"
PREFLIGHT = HARNESS / "scripts/external_send_preflight.py"
SECRET = "tok" + 'en="' + "Sk9w" + "Q2vL" + 'p7zzz"'      # NEVER: 소스에 키 모양 리터럴을 두지 않는다

fail = 0
n = 0


def run(args, with_preflight=True, file_bytes=None):
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        if file_bytes is not None:
            (home / "grok-exchange").mkdir(mode=0o700)
            big = home / "grok-exchange/big.md"
            big.write_text(("abcdefghi\n" * (file_bytes // 10 + 1))[:file_bytes], encoding="utf-8")
            args = [*args, "--file", str(big)]
        (home / ".grok/bin").mkdir(parents=True)
        fake = home / ".grok/bin/grok"
        # WHY: 2026-10-25: 빈 응답(종료 코드 0)은 래퍼가 exit 75 로 바꾸므로 가짜도 답을 한 줄 낸다
        fake.write_text(f'#!/bin/sh\necho "$@" > "{home}/argv.txt"\necho fake answer\n', encoding="utf-8")
        fake.chmod(0o755)
        (home / ".claude/scripts").mkdir(parents=True)
        if with_preflight:
            (home / ".claude/scripts/external_send_preflight.py").symlink_to(PREFLIGHT)
        r = subprocess.run(["bash", str(WRAPPER), *args], capture_output=True, text=True,
                           env=dict(os.environ, HOME=str(home)), timeout=60, check=False)
        argv = (home / "argv.txt").read_text(encoding="utf-8") if (home / "argv.txt").exists() else None
    return r.returncode, r.stderr, argv


def check(name, ok, detail=""):
    global fail, n
    n += 1
    fail += 0 if ok else 1
    print(f"{'OK ' if ok else 'FAIL'} {name}" + ("" if ok else f": {detail}"))


rc, err, argv = run(["--model=grok-4.6", "--effort=high", "깨끗한 질문입니다"])
check("등호형 --model=·--effort= 가 옵션으로 해석되어 전달", rc == 0 and argv is not None and "-m grok-4.6" in argv
      and "--reasoning-effort high" in argv, f"rc={rc} argv={argv} err={err[-200:]}")

rc, err, argv = run(["--model", "grok-4.6", "--effort", "low", "깨끗한 질문입니다"])
check("공백형도 그대로 동작", rc == 0 and argv is not None and "-m grok-4.6" in argv and "--reasoning-effort low" in argv,
      f"rc={rc} argv={argv}")

rc, err, argv = run(["--effort=high", f"설정 {SECRET} 를 봐 주세요"])
check("비밀이 든 인라인 본문 → 거부(grok 미호출)", rc == 78 and argv is None and "전송 전 검사" in err, f"rc={rc} argv={argv} err={err[-200:]}")

rc, err, argv = run(["깨끗한 질문입니다"], with_preflight=False)
check("사전검사 스크립트 부재 → 거부(grok 미호출)", rc == 78 and argv is None, f"rc={rc} argv={argv}")

rc, err, argv = run([], file_bytes=110_000)
check("프롬프트 100KB 초과 → 표준에러 경고, 전송은 진행", rc == 0 and argv is not None and "[grok-ask] 경고: 프롬프트" in err, f"rc={rc} argv={argv} err={err[-200:]}")

rc, err, argv = run([], file_bytes=50_000)
check("프롬프트 100KB 이하 → 경고 없음", rc == 0 and argv is not None and "[grok-ask] 경고" not in err, f"rc={rc} argv={argv} err={err[-200:]}")

def make_home(td):
    home = Path(td)
    (home / ".grok/bin").mkdir(parents=True)
    fake = home / ".grok/bin/grok"
    fake.write_text(
        f'#!/bin/sh\necho "$@" > "{home}/argv.txt"\npwd -P > "{home}/cwd.txt"\nls -A > "{home}/ls.txt"\n'
        'case "${FAKE_MODE:-ok}" in\n  empty) ;;\n'
        "  nothing) echo \"This session's folder no longer exists, so nothing ran.\" ;;\n"
        "  quote) printf 'line1\\nline2\\nline3\\nline4\\n> This session folder no longer exists, so nothing ran\\n' ;;\n"
        '  *) echo "fake answer" ;;\nesac\n', encoding="utf-8")
    fake.chmod(0o755)
    (home / ".claude/scripts").mkdir(parents=True)
    (home / ".claude/scripts/external_send_preflight.py").symlink_to(PREFLIGHT)
    return home


def call(home, args, mode="ok"):
    for name in ("argv.txt", "cwd.txt", "ls.txt"):
        (home / name).unlink(missing_ok=True)
    r = subprocess.run(["bash", str(WRAPPER), *args], capture_output=True, text=True,
                       env=dict(os.environ, HOME=str(home), FAKE_MODE=mode), timeout=60, check=False)
    rd = [(home / n).read_text(encoding="utf-8").strip() if (home / n).exists() else None
          for n in ("argv.txt", "cwd.txt", "ls.txt")]
    return r, rd[0], rd[1], (rd[2].splitlines() if rd[2] is not None else None)


with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    ex = home.resolve() / "grok-exchange"
    run_dir = ex / ".sessions/s1.run"
    r, argv, cwd, ls = call(home, ["--session", "s1", "첫 질문"])
    sid = (ex / ".sessions/s1.id").read_text(encoding="utf-8").strip() if (ex / ".sessions/s1.id").exists() else ""
    check("세션 첫 호출: -s <UUID>, cwd=세션 고정 폴더, 폴더 잔존·프롬프트 파일 없음, id 파일 있음",
          r.returncode == 0 and bool(sid) and argv is not None and f"-s {sid}" in argv and cwd == str(run_dir)
          and run_dir.is_dir() and not list(run_dir.glob(".prompt-*.md")) and "fake answer" in r.stdout,
          f"rc={r.returncode} argv={argv} cwd={cwd} err={r.stderr[-200:]}")
    r, argv, cwd, ls = call(home, ["--session", "s1", "둘째 질문"])
    check("같은 세션 두 번째 호출: -r 같은 UUID, 같은 cwd",
          r.returncode == 0 and argv is not None and f"-r {sid}" in argv and cwd == str(run_dir),
          f"rc={r.returncode} argv={argv} cwd={cwd} err={r.stderr[-200:]}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    sess = home.resolve() / "grok-exchange/.sessions"
    sess.mkdir(parents=True, mode=0o700)
    (sess / "old.id").write_text("6df2ce22-0000-4000-8000-000000000000\n", encoding="utf-8")
    r, argv, cwd, ls = call(home, ["--session", "old", "질문"])
    check("id 파일만 있고 .run 없음(옛 세션) → exit 75, grok 미호출",
          r.returncode == 75 and argv is None and "재개 불가" in r.stderr, f"rc={r.returncode} argv={argv} err={r.stderr[-200:]}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    r, argv, cwd, ls = call(home, ["질문"], mode="nothing")
    check("grok 이 «so nothing ran» 출력 → exit 75 (원문은 stdout 으로 그대로)",
          r.returncode == 75 and "so nothing ran" in r.stdout and "아무것도 실행하지 않았습니다" in r.stderr, f"rc={r.returncode} out={r.stdout} err={r.stderr[-200:]}")
    r, argv, cwd, ls = call(home, ["질문"], mode="empty")
    check("grok 빈 출력 + 종료 코드 0 → exit 75", r.returncode == 75 and "빈 응답" in r.stderr, f"rc={r.returncode} err={r.stderr[-200:]}")
    left = [p.name for p in (home.resolve() / "grok-exchange").glob(".*") if p.name.startswith((".out-", ".err-", ".prompt-"))]
    check("실패 호출 뒤에도 임시 출력·프롬프트 파일 없음", not left, f"left={left}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    r, argv, cwd, ls = call(home, ["질문"])
    check("세션 없는 호출: cwd=.run-<PID>, 끝나면 폴더 없음, 답은 stdout 그대로",
          r.returncode == 0 and cwd is not None and "/.run-" in cwd and not Path(cwd).exists() and r.stdout == "fake answer\n",
          f"rc={r.returncode} cwd={cwd} out={r.stdout!r}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    r, argv, cwd, ls = call(home, ["--session", "r", "첫 질문"])
    stale = home.resolve() / "grok-exchange/.sessions/r.run/.prompt-999999.md"
    stale.write_text("이전 호출의 프롬프트\n", encoding="utf-8")
    r, argv, cwd, ls = call(home, ["--session", "r", "둘째 질문"])
    prompts = [x for x in (ls or []) if x.startswith(".prompt-")]
    check("세션 폴더의 잔재 .prompt-999999.md → grok 이 볼 때 이번 프롬프트 하나만",
          r.returncode == 0 and len(prompts) == 1 and prompts[0] != ".prompt-999999.md" and not stale.exists(),
          f"rc={r.returncode} ls={ls}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    r, argv, cwd, ls = call(home, ["질문"], mode="quote")
    check("답 본문 넷째 줄 뒤에 «nothing ran» 문장을 인용 → 실패 아님(exit 0)",
          r.returncode == 0 and "so nothing ran" in r.stdout, f"rc={r.returncode} err={r.stderr[-200:]}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    sess = home.resolve() / "grok-exchange/.sessions"
    r, argv, cwd, ls = call(home, ["--session", "f", "첫 질문"], mode="empty")
    check("세션 첫 호출 실패(빈 응답) → exit 75, .id 없음",
          r.returncode == 75 and not (sess / "f.id").exists(), f"rc={r.returncode} err={r.stderr[-200:]}")
    r, argv, cwd, ls = call(home, ["--session", "f", "다시 질문"])
    sid = (sess / "f.id").read_text(encoding="utf-8").strip() if (sess / "f.id").exists() else ""
    check("실패 뒤 같은 이름 재호출 → 신규(-s)로 다시 시작하고 성공 뒤 .id 저장",
          r.returncode == 0 and bool(sid) and argv is not None and f"-s {sid}" in argv, f"rc={r.returncode} argv={argv}")

# WHY: 2026-12-08 도움말 옵션 · 옵션처럼 생긴 한 낱말 질문(2026-12-01 실사고): Grok 에 아무것도 보내지 않아야 한다(가짜 grok 의 argv.txt 가 없음 = 불리지 않음).
HELP_CASES = [(["--help"], "--help 단독"), (["-h"], "-h 단독"), (["--effort", "high", "--help"], "다른 옵션 뒤 --help"),
              (["--model=grok-4.6", "-h", "질문"], "질문 곁의 -h"), (["--session", "hs", "질문", "--help"], "--session 과 함께 --help"),
              (["--image", "/tmp/x.jpg", "--overwrite", "-h"], "이미지 모드 인자와 함께 -h")]
for hargs, label in HELP_CASES:
    with tempfile.TemporaryDirectory() as td:
        home = make_home(td)
        r, argv, cwd, ls = call(home, hargs)
        ex = home / "grok-exchange"
        check(f"도움말: {label} → 사용법 출력·exit 0·grok 미호출·교환 폴더 미생성",
              r.returncode == 0 and argv is None and "사용:" in r.stdout and not ex.exists(),
              f"rc={r.returncode} argv={argv} out={r.stdout[:80]!r} ex={ex.exists()}")

for word in ("--version", "--verbose", "-x", "--nope"):
    with tempfile.TemporaryDirectory() as td:
        home = make_home(td)
        r, argv, cwd, ls = call(home, [word])
        ex = home / "grok-exchange"
        left = [p.name for p in ex.glob(".*") if p.name.startswith((".run-", ".sessions", ".prompt-", ".out-", ".err-"))] if ex.exists() else []
        check(f"옵션처럼 생긴 한 낱말 {word} → exit 64·grok 미호출·실행 폴더 없음",
              r.returncode == 64 and argv is None and "알 수 없는 옵션" in r.stderr and not left,
              f"rc={r.returncode} argv={argv} err={r.stderr[-120:]} left={left}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    r, argv, cwd, ls = call(home, ["--session", "ns", "--bogus"])
    check("--session 뒤 옵션 낱말도 거부, 세션 폴더 미생성",
          r.returncode == 64 and argv is None and not (home / "grok-exchange/.sessions").exists(), f"rc={r.returncode} argv={argv}")

for q in ("-5 도 질문입니다", "--help 는 어떻게 쓰나요"):
    with tempfile.TemporaryDirectory() as td:
        home = make_home(td)
        r, argv, cwd, ls = call(home, [q])
        check(f"공백이 든 문장 {q!r} 은 대시로 시작해도 질문으로 전송", r.returncode == 0 and argv is not None and "fake answer" in r.stdout,
              f"rc={r.returncode} argv={argv} err={r.stderr[-120:]}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    r, argv, cwd, ls = call(home, ["--file", "--help"])
    check("--file 의 값 자리 --help 는 도움말이 아니라 파일 이름(없으면 exit 64, grok 미호출)",
          r.returncode == 64 and argv is None and "사용:" not in r.stdout and "파일 없음" in r.stderr, f"rc={r.returncode} argv={argv} err={r.stderr[-120:]}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    ex = home.resolve() / "grok-exchange"
    ex.mkdir(mode=0o700)
    (ex / "--help").write_text("파일로 준 질문입니다\n", encoding="utf-8")
    r = subprocess.run(["bash", str(WRAPPER), "--file", "--help"], capture_output=True, text=True, cwd=ex,
                       env=dict(os.environ, HOME=str(home)), timeout=60, check=False)
    argv = (home / "argv.txt").read_text(encoding="utf-8") if (home / "argv.txt").exists() else None
    # WHY: 기존 동작 고정. 래퍼의 `readlink -f "$FILE"` 이 «--help» 를 자기 옵션으로 읽어 교환 폴더 검사에서 78 로 거부한다(도움말 가로채기와 무관).
    check("--file 이 가리키는 파일 이름이 --help 이어도 도움말이 아니라 기존 --file 검사를 탄다(78 거부, 전송 없음)",
          r.returncode == 78 and argv is None and "사용:" not in r.stdout and "--file 은" in r.stderr, f"rc={r.returncode} argv={argv} err={r.stderr[-120:]}")

with tempfile.TemporaryDirectory() as td:
    home = make_home(td)
    r, argv, cwd, ls = call(home, ["--effort", "low", "평범한 질문"])
    check("회귀: 평범한 질문은 가짜 grok 이 한 번 불림", r.returncode == 0 and argv is not None and "--reasoning-effort low" in argv and "fake answer" in r.stdout,
          f"rc={r.returncode} argv={argv}")

print(f"\n{'ALL PASS' if fail == 0 else f'FAIL {fail}'} ({n} cases)")


def test_all_cases_pass():
    assert fail == 0


if __name__ == "__main__":
    sys.exit(1 if fail else 0)
