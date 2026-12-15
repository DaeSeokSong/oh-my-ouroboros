"""하네스 매니저 세션을 세션 id 로 지정한다(intent/2026-12-08-monthly-feedback-review.md 개정 3, docs/superpowers/plans/2026-12-15-manager-direct-family-fix.md 묶음 가).

계약:
- 정본은 기기 로컬 파일 ~/.claude/_usage/manager-session.json 하나({"sid", "name", "set_at"})이고 이 스크립트만 쓴다(임시 파일에 쓰고 os.replace).
- 읽기와 «살아 있는 세션» 은 띠 수집기 band_server_collect 의 read_manager · read_sessions 를 그대로 쓴다(server.json 의 세션 목록과 같은 기준).
- 띠는 이 파일을 읽지 않는다. 수집기가 server.json 의 manager 칸(sid 또는 null)으로 옮긴다.
사용법: python3 ~/.claude/scripts/manager_session.py show | set <세션 id 전체> | pick | clear
종료 코드: show 는 0 지정된 세션이 살아 있음 · 3 지정 없음 · 4 지정된 세션이 목록에 없음. set · pick 은 지정하면 0, 거부 · 취소면 1.
clear 는 지웠거나 이미 없으면 0, 지울 수 없으면(폴더 · 권한) 1. 인자 오류(모르는 명령 · set 에 id 없음)는 argparse 의 2.
set · pick 은 지정하는 세션의 이름이 MANAGER 가 아니면 지정은 하고(0) 경고 한 줄을 낸다(하네스 폴더 쓰기 권한은 scripts/scope-gate.sh 가 세션 이름으로 가른다).
"""
import argparse
import importlib.util
import pathlib
import re
import sys
import time

# WHY: 이 스크립트도 띠 쪽 스크립트처럼 python3 -I 로 돌 수 있다(-I 는 스크립트 폴더를 sys.path 에 넣지 않는다). 옆의 수집기 파일을 경로로 읽어 같은 판정을 쓴다.
_spec = importlib.util.spec_from_file_location("band_server_collect", pathlib.Path(__file__).resolve().parent / "band_server_collect.py")
srv = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(srv)

PICK_NUM = re.compile(r"[0-9]{1,4}")
HOW = "python3 ~/.claude/scripts/manager_session.py pick"
# NEVER: mods/harness-mod/hooks/band/review.js 의 MANAGER 와 따로 바꾸지 않는다(시험: scripts/tests/test_manager_session.py 가 두 값을 대조).
MANAGER = "[Harness] Manager"
# WHY: 이 범위 밖의 시각은 time.localtime 이 예외를 내거나(아주 큰 수) 뜻 없는 날짜(음수 · 0)가 된다. 상한은 band/review.js 의 isTs 와 같은 1e11 초.
MAX_TS = 10 ** 11


def live_sessions():
    return srv.read_sessions(srv.SESS_DIR) or []


def designate(path, s):
    path.parent.mkdir(parents=True, exist_ok=True)
    srv.write_atomic(path, {"sid": s["sid"], "name": s["name"], "set_at": int(time.time())})
    print(f"매니저 세션을 지정했습니다: {s['sid']} ({s['name'] or '이름 없음'})")
    if s["name"] != MANAGER:
        print(f"경고: 이 세션의 이름이 {MANAGER} 가 아닙니다. 하네스 폴더를 고칠 권한은 세션 이름으로 갈리므로, 이 세션은 물음을 받아도 하네스 파일을 고치지 못할 수 있습니다.",
              file=sys.stderr)
    return 0


def fmt_time(ts):
    if not isinstance(ts, int) or not 0 < ts < MAX_TS:
        return "알 수 없음"
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))
    except (OverflowError, OSError, ValueError):
        return "알 수 없음"


def cmd_show(path):
    m = srv.read_manager(path)
    if m is None:
        print(f"매니저 세션: 지정 없음. 지정하려면: {HOW}")
        return 3
    print(f"매니저 세션: {m['sid']} · 지정 때 이름 {m['name'] or '없음'} · 지정 시각 {fmt_time(m['set_at'])}")
    now = next((s for s in live_sessions() if s["sid"] == m["sid"]), None)
    if now is None:
        print(f"지금: 세션 목록에 없습니다. 다시 지정해 주십시오: {HOW}")
        return 4
    print(f"지금: 살아 있음 · 지금 이름 {now['name'] or '없음'} · 상태 {now['status'] or '모름'}")
    return 0


def cmd_set(path, sid):
    if not srv.SID.fullmatch(sid):
        print("거부: 세션 id 전체(8-4-4-4-12 소문자 16진수)를 주십시오. 앞부분만은 받지 않습니다.", file=sys.stderr)
        return 1
    s = next((x for x in live_sessions() if x["sid"] == sid), None)
    if s is None:
        print("거부: 살아 있는 세션이 아닙니다(show 나 pick 으로 목록을 보십시오).", file=sys.stderr)
        return 1
    return designate(path, s)


def cmd_pick(path):
    live = live_sessions()
    if not live:
        print("살아 있는 세션이 없어 지정하지 않았습니다.", file=sys.stderr)
        return 1
    for i, s in enumerate(live, 1):
        print(f"{i}) {s['sid']}  {s['name'] or '(이름 없음)'}  {s['status'] or '-'}")
    try:
        line = input("매니저로 지정할 번호(빈 줄이면 취소): ").strip()
    except EOFError:
        line = ""
    if not PICK_NUM.fullmatch(line) or not 1 <= int(line) <= len(live):
        print("지정하지 않았습니다.", file=sys.stderr)
        return 1
    return designate(path, live[int(line) - 1])


def cmd_clear(path):
    try:
        path.unlink()
        print("매니저 세션 지정을 지웠습니다.")
    except FileNotFoundError:
        print("매니저 세션 지정이 이미 없습니다.")
    except OSError as e:
        print(f"지우지 못했습니다({type(e).__name__}): {path} 를 직접 확인해 주십시오.", file=sys.stderr)
        return 1
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description="하네스 매니저 세션 지정(세션 id)")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("show")
    sub.add_parser("set").add_argument("sid")
    sub.add_parser("pick")
    sub.add_parser("clear")
    a = p.parse_args(argv)
    path = srv.MANAGER_FILE
    if a.cmd == "show":
        return cmd_show(path)
    if a.cmd == "set":
        return cmd_set(path, a.sid)
    if a.cmd == "pick":
        return cmd_pick(path)
    return cmd_clear(path)


if __name__ == "__main__":
    sys.exit(main())
