"""월간 피드백 검토 시점의 상태를 읽고 쓰는 유일한 길(intent/2026-12-08-monthly-feedback-review.md).

역할: 마지막 피드백 검토 시각 · 미룸 시각 · 닫은 뒤 다시 묻는 시각 · 물음을 맡은 세션을 기기 로컬 상태 파일 하나에 둔다.
  상태 띠(mods/harness-mod)는 남은 시간을, 결정 팝업(mods/decision-popup)은 물음 창을 이 스크립트로만 읽고 쓴다.
  시간 상한(RETRY_SECONDS · ASKING_TTL · RUNNING_TTL)은 이 파일에만 두고, mod 는 status 가 준 시각과 판정을 쓴다.
상태 파일: ~/.claude/_usage/feedback-review.json (git 비추적, 0600). 시각은 모두 UTC 초(정수)다.
  {"version": 1, "last_review": 초, "deferred_until": 초|null, "retry_at": 초|null, "owner": 세션 id|null,
   "owner_at": 초|null, "owner_seen": 초|null, "phase": "asking"|"running"|null}
  deferred_until 은 사용자가 고른 미룸, retry_at 은 창을 고르지 않고 닫아 잠깐 쉬는 시각이다(섞지 않는다).
  owner_seen 은 맡은 세션의 창이 아직 떠 있다고 마지막으로 알린 시각(beat)이다. claim · assign 때 owner_at 과 같은 값으로 시작한다.
  파일이 없으면 last_review 는 ~/.claude/_usage/candidates-reviewed-last 의 수정 시각으로 읽고(source marker), init 이 그 값으로 파일을 굳힌다.
  파일이 생긴 뒤에는 마커를 보지 않는다(사람 판정 하나가 검토 시점까지의 카운트를 되돌리지 않게, 카운트는 done 으로만 되돌린다). 마커의 뜻과 갱신 규칙은 그대로다.
  깨진 JSON · 모르는 version · 미래 시각 · 음수 · 꼴이 틀린 값 · 링크 파일은 상태 없음으로 읽고, done 으로 덮어쓰기 전에는 고치지 않는다(init 도 덮어쓰지 않는다).
시각: due_at = max(next_review(last_review), deferred_until) 은 띠 칸이 보이는 시각, ask_at = max(due_at, retry_at) 은 물음이 허용되는 시각이다.
  next_review 는 last_review 의 날짜보다 뒤에(같은 날은 시각과 무관하게 뺀다) 처음 오는 «그달의 마지막 금요일» 15:00(아래 시간대의 벽시계)이고 status 의 next_due 도 이 값이다. 미룸 시각은 금요일로 옮기지 않는다.
  남은 시간은 시각의 차라 세는 프로세스가 없다.
맡김의 만료: asking 은 owner_seen + ASKING_TTL, running 은 owner_at + RUNNING_TTL 이 지나면 맡은 세션이 살아 있어도 맡김이 없는 것으로 본다
  (claim 이 넘겨받고, 같은 세션이 다시 맡으면 owner_at 이 새 값이 되어 다시 묻는다).
명령: python3 -I scripts/feedback_review.py <명령> ...
  status                         기계가 읽는 JSON 한 줄. 상태가 있으면 exit 0, 없으면 {"state": null, "reason": ...} 와 exit 2
  init                           파일이 없고 마커가 있으면 last_review = 마커 수정 시각으로 파일을 만든다. 파일이 있으면 그대로 0(깨졌으면 2, 덮어쓰지 않음)
  defer <수량> <단위> [--sid 세션]  단위 minute|hour|day|month (분|시간|일|월, 월 = 30일). 수량은 1~999999 정수, 합계 365일까지.
                                 만료 전의 맡김이 있으면 --sid 가 맡은 세션이어야 한다(아니면 3). 맡김 · retry_at 을 지운다
  claim <세션> [--alive a,b]     ask_at 이 지났고 맡김이 없거나 만료됐거나 맡은 세션이 --alive 목록에 없으면 이 세션이 맡는다(phase asking).
                                 --alive 를 주지 않으면 맡은 세션을 살아 있다고 본다(목록 없이 만료 전의 남의 선점을 풀지 않는다)
  assign <맡은 세션> <넘길 세션>   맡은 세션만 다른 세션에 넘긴다(phase asking, 받은 세션의 띠가 쉬는 때 창을 띄운다)
  start <세션>                   맡은 세션이 «지금 이 세션에서 진행» 을 골랐다(phase running, owner_at = 지금, 다른 세션은 묻지 않는다)
  beat <세션>                    맡은 세션의 asking 창이 아직 떠 있다(owner_seen = 지금). 맡은 세션이 아니거나 asking 이 아니면 3
  release <세션>                 맡은 세션이 고르지 않고 창을 닫았거나 «나중에» 라고 답했다. 맡김을 풀고 retry_at = 지금 + RETRY_SECONDS(deferred_until 은 그대로)
  done                           월간 보고가 끝났다. last_review = 지금, 미룸 · retry_at · 맡김을 지운다(상태가 없거나 깨졌어도 새로 쓴다).
                                 먼저 feedback_family.reset_cycle 로 계열 횟수를 0 부터로 되돌린다(개정 1 개-2. 원인 계열과 원인 붙이기 신호 계열은
                                 횟수 · 물은 배수를 그대로 둔다, intent/2026-12-24-feedback-fires-per-cause.md). 그 잠금 · 저장이 실패하면
                                 이 상태도 바꾸지 않고 4 · 5 로 끝나 다시 부르면 둘이 함께 바뀐다. 계열 등록부가 깨졌으면 그것은 고치지 않고 이 상태만 바꾼다.
                                 되돌리기 전에 그 순간의 보고 대상(feedback_family.monthly_targets)을 찍고, 상태 저장까지 성공하면
                                 ~/.claude/_audit/feedback-log/monthly.jsonl 에 한 줄을 덧붙인다(2026-12-16 개정 5, 칸은 그 폴더의 README.md).
                                 최선 시도라 이 줄 쓰기가 실패해도 종료 코드는 그대로이고 stderr 경고 한 줄만 낸다. 실패로 끝난 done 은 줄을 쓰지 않는다
  family-claim <세션>             피드백 계열의 3의 배수 물음 하나를, 물음이 없으면 원인 붙이기 신호 하나를 맡는다(상태 띠가 프로세스로 부른다).
                                 feedback_family.claim 의 JSON · 종료 코드 그대로(신호는 {"family", "signal"} 둘, 원인 물음에는 cause 가 더 있다)
  family-adopt <계열> <배수> [선택 칸]  «확정:» 답 뒤 채택 답을 적는다(feedback_family.record_adopt). 선택 칸 --by · --note · --consulted 의
                                 꼴은 feedback_family.py 머리(매니저가 스스로 정한 채택은 --by manager, 2026-12-15 개정 3)
  family-link <계열> <해시> [--mult <배수>]  채택 답에 반영 커밋을 잇는다(feedback_family.link_commit, 채택 답보다 앞선 커밋 · 이미 이어진 커밋은 거부).
                                 커밋이 빈 배수별 마지막 채택 답이 둘 이상이거나 빈 답 하나가 가장 큰 배수가 아니면 --mult 로 답의 배수를 지정해야 한다
  family-relink <계열> <해시> <배수>  수리 전용. 이미 이어진 커밋을 그 배수의 빈 채택 답으로 옮긴다(feedback_family.relink_commit, 2026-12-21 R5).
                                 해시는 등록부에 적힌 글자 그대로(예: 10자) 준다
  family-move <후보> <계열>        월간 보고에서 사용자가 묶음을 고칠 때 후보를 다른 계열로 옮긴다(feedback_family.move_candidate, 2026-12-08 2차 검수 차단 F)
                                 WHY: 이 다섯은 계획 확정 게이트의 기록용 통로(feedback_family.py) 밖에 둔다. 기록용 통로만으로 사용자 판정 없이
                                 월간 보고의 «처리됨» 을 꾸밀 수 있었다(2026-12-08 1차 검수 차단 A). 이 파일은 확정 전에 막힌다.
  성공한 명령도 status 와 같은 JSON 한 줄을 낸다. 세션 id · 수량 · --alive 항목은 전체 일치로 검사한다(끝 줄바꿈 · 앞뒤 공백도 exit 1).
종료 코드: 0 성공 · 1 사용법 · 값 오류 · 2 상태 없음 · 3 거부(시점 전 · 다른 세션이 맡음 · 맡은 세션 아님) · 4 잠금 실패 · 5 저장 실패
쓰기는 같은 폴더의 잠금 파일(fcntl.flock, 최대 LOCK_WAIT 초) 안에서 상태를 다시 읽고 임시 파일 → os.replace 로 바꿔 넣는다.
시간대: 서버 등록부 config/hosts/<호스트>.json 의 timezone(IANA 이름)이 있으면 그것, 없거나 틀리면 서버 시간대.
  검토 시점의 금요일 15:00 계산과 status 의 due_local · ask_local · last_local 글자에 쓴다.
대기 건수: ~/.claude/_evolve/candidates.tsv 의 미결 3종을 count_pending 이 유형별로 센다(읽기만 한다).
  계열 건수: status 의 families 는 feedback_family.summary()(판정 대상 · 처리됨 계열 수, 계열 밖 후보 수, 원인을 안 붙인 새 실패 수 unattached, 등록부가 없으면 null)다.
REF: skills/learn-from-feedback/SKILL.md § 월간 보고
"""
import fcntl
import json
import os
import re
import stat
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

sys.path.insert(0, str(Path(__file__).resolve().parent))
import feedback_family
from harness_registry import RegistryError, lookup

# WHY: 2026-12-24 사용자 원문 «매달 점검을 마지막 주 금요일로 해. 만약 5주짜리 한 달인데 마지막주에 금요일이 포함 안 되어 있다면 4주째에 하는 거지.»
# 이는 그달의 마지막 금요일과 같다(intent/2026-12-08-monthly-feedback-review.md 개정 7). 15시는 같은 날의 «앞으로도 금요일 오후 3시로 설정하고» 다.
REVIEW_WEEKDAY = 4
REVIEW_HOUR = 15
# WHY: intent/2026-12-08-monthly-feedback-review.md 의 미룸 단위 «월» 은 30일이다. 검토 시점(그달의 마지막 금요일)과 따로다.
MONTH_SECONDS = 30 * 86400
# WHY: 창을 고르지 않고 닫으면 3600초(1시간) 뒤에 다시 묻는다. 바로 다시 띄우면 5초 다시 그리기마다 창이 되살아나고, 하루를 넘기면 «한 달마다 잊지 않고» 가 흐려진다(intent/2026-12-08-monthly-feedback-review.md 2절).
RETRY_SECONDS = 3600
# WHY: 2026-12-08 검수 차단 1: 맡은 세션이 살아 있는 채 답하지 않거나(모바일 물음 · 사람 아닌 닫힘) 보고를 끝내지 않으면 영영 다시 묻지 않았다.
# 답을 기다리는 맡김은 마지막 생존 표시(beat, 띠가 창이 열려 있을 때 600초마다)에서 3600초, 진행 중인 월간 보고는 시작에서 하루(86400초)가 지나면 만료로 본다.
ASKING_TTL = RETRY_SECONDS
RUNNING_TTL = 86400
MAX_DEFER = 365 * 86400
# WHY: 같은 기계의 시계라 미래 시각은 원래 없다. 파일 시각과 time.time() 의 반올림 차만 60초까지 받는다.
SKEW = 60
# WHY: 띠는 이 스크립트를 timeout 4초, 팝업은 5초 안에 부른다. 잠금은 읽고 바꿔 넣는 동안만(수 ms) 잡히므로 2초 안에 못 잡으면 기다리지 않고 exit 4 로 돌아간다.
LOCK_WAIT = 2.0
MAX_BYTES = 4096
UNITS = {"minute": 60, "분": 60, "hour": 3600, "시간": 3600, "day": 86400, "일": 86400, "month": MONTH_SECONDS, "월": MONTH_SECONDS}
AMOUNT = re.compile(r"[1-9][0-9]{0,5}")
SID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
PENDING = {"pending", "pending-bench", "pending-approval"}
KIND = {"T12": "correction", "T40": "pattern", "T41": "agent"}
AGG = re.compile(r": 자동 집계 \d{4}-\d{2} ×(\d{1,9})$")
KEYS = ("last_review", "deferred_until", "retry_at", "owner", "owner_at", "owner_seen", "phase")
FREE = {"owner": None, "owner_at": None, "owner_seen": None, "phase": None}


def paths():
    usage = Path(os.path.expanduser("~/.claude/_usage"))
    return usage, usage / "feedback-review.json", usage / "feedback-review.lock", usage / "candidates-reviewed-last"


def is_ts(v, limit):
    return type(v) is int and 0 < v <= limit


def sid_ok(v):
    return isinstance(v, str) and SID.fullmatch(v) is not None


def fresh(last):
    return {"last_review": last, "deferred_until": None, "retry_at": None, **FREE}


def valid(obj, now):
    if not isinstance(obj, dict) or type(obj.get("version")) is not int or obj["version"] != 1 or set(obj) - {"version", *KEYS}:
        return None
    s = {k: obj.get(k) for k in KEYS}
    if not is_ts(s["last_review"], now + SKEW) or not (s["deferred_until"] is None or is_ts(s["deferred_until"], now + MAX_DEFER + SKEW)):
        return None
    if not (s["retry_at"] is None or is_ts(s["retry_at"], now + RETRY_SECONDS + SKEW)):
        return None
    if s["owner"] is None:
        if any(s[k] is not None for k in ("owner_at", "owner_seen", "phase")):
            return None
    elif not (sid_ok(s["owner"]) and is_ts(s["owner_at"], now + SKEW) and is_ts(s["owner_seen"], now + SKEW) and s["phase"] in ("asking", "running")):
        return None
    return s


def load(now):
    _, state, _, marker = paths()
    try:
        st = state.lstat()
    except FileNotFoundError:
        try:
            mtime = int(marker.stat().st_mtime)
        except OSError:
            return None, "none", "no-state"
        if not is_ts(mtime, now + SKEW):
            return None, "none", "bad-marker"
        return fresh(mtime), "marker", ""
    except OSError:
        return None, "none", "unreadable"
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
        return None, "none", "broken"
    try:
        obj = json.loads(state.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None, "none", "broken"
    s = valid(obj, now)
    return (s, "file", "") if s else (None, "none", "broken")


def next_review(last):
    tz = zone()[0]
    week = timedelta(days=7)
    day = datetime.fromtimestamp(last, tz).date() + timedelta(days=1)
    while day.weekday() != REVIEW_WEEKDAY or (day + week).month == day.month:
        day += timedelta(days=1)
    # WHY: 날짜에 15시를 새로 붙여 그날의 UTC 오프셋을 고른다. last 의 오프셋을 쓰면 그 사이에 서머타임이 바뀔 때(America/New_York 2026-03-08) 3600초 틀린다.
    return int(datetime(day.year, day.month, day.day, REVIEW_HOUR, tzinfo=tz).timestamp())


def due_at(s):
    return max(next_review(s["last_review"]), s["deferred_until"] or 0)


def ask_at(s):
    return max(due_at(s), s["retry_at"] or 0)


def expires_at(s):
    if s["owner"] is None:
        return None
    return s["owner_at"] + RUNNING_TTL if s["phase"] == "running" else s["owner_seen"] + ASKING_TTL


def held(s, now):
    return s["owner"] is not None and now < expires_at(s)


def zone():
    try:
        name = lookup("host", "timezone", default=None)
    except (RegistryError, ValueError, OSError):
        name = None
    if isinstance(name, str):
        try:
            return ZoneInfo(name), name
        except (ZoneInfoNotFoundError, ValueError):
            pass
    return None, ""


def fmt_local(ts, tz):
    d = datetime.fromtimestamp(ts, tz) if tz else datetime.fromtimestamp(ts).astimezone()
    return d.strftime("%Y-%m-%d %H:%M")


def count_pending(path):
    # WHY: 2026-12-08 개정 1(intent/2026-12-08-monthly-feedback-review.md)로 판정 단위는 계열(feedback_family.summary, status 의 families)이 됐다. 이 함수는 대장의 미결 줄을 보조로 세며 자동 집계 줄은 줄 수와 횟수 합을 따로 낸다.
    out = {"correction": 0, "pattern": 0, "agent": 0, "other": 0, "agg_rows": 0, "agg_total": 0}
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    for line in text.splitlines():
        c = line.split("\t")
        if len(c) < 6 or c[0] == "id" or c[4] not in PENDING:
            continue
        m = AGG.search(c[5])
        if m:
            out["agg_rows"] += 1
            out["agg_total"] += int(m.group(1))
        else:
            out[KIND.get(c[1], "other")] += 1
    out["total"] = out["correction"] + out["pattern"] + out["agent"] + out["other"] + out["agg_rows"]
    return out


def report(s, source, now):
    tz, tzname = zone()
    due, ask, exp = due_at(s), ask_at(s), expires_at(s)
    return {"state": "ok", "source": source, "now": now, **s, "next_due": next_review(s["last_review"]),
            "due_at": due, "remaining": due - now, "ask_at": ask, "ask_remaining": ask - now,
            "owner_expires_at": exp, "owner_expired": exp is not None and now >= exp, "retry_seconds": RETRY_SECONDS,
            "due_local": fmt_local(due, tz), "ask_local": fmt_local(ask, tz), "last_local": fmt_local(s["last_review"], tz),
            "timezone": tzname, "pending": count_pending(Path(os.path.expanduser("~/.claude/_evolve/candidates.tsv"))),
            "families": feedback_family.summary()}


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False))


def save(s):
    usage, state, _, _ = paths()
    body = json.dumps({"version": 1, **s}, ensure_ascii=False) + "\n"
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(dir=usage, prefix=".feedback-review.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(body)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, state)
        return True
    except OSError:
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


def locked(fn):
    usage, _, lock, _ = paths()
    try:
        usage.mkdir(mode=0o700, parents=True, exist_ok=True)
        fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError:
        print("feedback_review: 잠금 파일을 열지 못했습니다", file=sys.stderr)
        return 4
    try:
        end = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    print("feedback_review: 잠금 실패(상태는 건드리지 않음)", file=sys.stderr)
                    return 4
                time.sleep(0.05)
        now = int(time.time())
        s, source, reason = load(now)
        rc, new = fn(s, now, source)
        if rc != 0:
            if rc == 2:
                emit({"state": None, "reason": reason})
            return rc
        if new is not None:
            if not save(new):
                print("feedback_review: 상태 저장 실패", file=sys.stderr)
                return 5
            s, source = new, "file"
        emit(report(s, source, now))
        return 0
    finally:
        os.close(fd)


def owned(s, sid):
    return s is not None and s["owner"] == sid


def bad_sid():
    print("feedback_review: 세션 id 꼴이 아닙니다", file=sys.stderr)
    return 1


def only_owner(sid, change):
    return lambda s, now, _src: (2, None) if s is None else (3, None) if not owned(s, sid) else (0, change(s, now))


def main(argv):
    usage = ("사용법: feedback_review.py status | init | defer <수량> <단위> [--sid 세션] | claim <세션> [--alive a,b] | "
             "assign <세션> <세션> | start <세션> | beat <세션> | release <세션> | done | family-claim <세션> | family-adopt <계열> <배수> [--by user|manager] [--note <한 줄>] [--consulted <목록>] | family-link <계열> <해시> [--mult <배수>] | family-relink <계열> <해시> <배수> | family-move <후보> <계열>")
    if not argv:
        print(usage, file=sys.stderr)
        return 1
    cmd, args = argv[0], argv[1:]
    if cmd == "family-claim" and len(args) == 1:
        return feedback_family.claim(args[0])
    if cmd == "family-adopt" and len(args) >= 2:
        return feedback_family.record_adopt(*args)
    if cmd == "family-link" and (len(args) == 2 or (len(args) == 4 and args[2] == "--mult")):
        return feedback_family.link_commit(args[0], args[1], *args[3:])
    if cmd == "family-relink" and len(args) == 3:
        return feedback_family.relink_commit(*args)
    if cmd == "family-move" and len(args) == 2:
        return feedback_family.move_candidate(*args)
    if cmd == "status" and not args:
        now = int(time.time())
        s, source, reason = load(now)
        if s is None:
            emit({"state": None, "reason": reason})
            return 2
        emit(report(s, source, now))
        return 0
    if cmd == "init" and not args:
        return locked(lambda s, now, src: (2, None) if s is None else (0, s if src == "marker" else None))
    if cmd == "done" and not args:
        seen = {}

        def done(s, now, _src):
            # WHY: 보고 대상은 reset_cycle 이 횟수를 0 으로 돌리기 전에 찍고, 줄은 done 이 상태 저장까지 성공한 뒤에만 쓴다(계획 2026-12-16-feedback-log.md 2-2).
            # WHY: 월간 대상 만들기의 예외가 done(횟수 되돌리기 · 상태 저장)을 막지 않게 한다(계획 2026-12-16-feedback-log.md 2-4 최선 시도, 2026-12-16 qa 비차단 2).
            try:
                view = feedback_family.monthly_targets()
            except Exception as e:  # noqa: BLE001
                print(f"feedback_log: 기록 실패(월간 대상 만들기 {type(e).__name__})", file=sys.stderr)
                view = None
            seen.update(start=s["last_review"] if s else None, now=now, view=view)
            rc = feedback_family.reset_cycle()
            return (rc, None) if rc in (4, 5) else (0, fresh(now))
        rc = locked(done)
        if rc == 0 and seen.get("view") is not None:
            rel = f"_audit/feedback-log/monthly/{time.strftime('%Y-%m', time.gmtime(seen['now']))}.md"
            try:
                rep = rel if stat.S_ISREG((Path(os.path.expanduser("~/.claude")) / rel).lstat().st_mode) else None
            except OSError:
                rep = None
            v, iso = seen["view"], feedback_family.iso
            feedback_family.append_log("monthly.jsonl", {"ts": iso(seen["now"]), "period_start": iso(seen["start"]) if seen["start"] else None,
                                                         "period_end": iso(seen["now"]), **v, "report": rep})
        return rc
    if cmd == "defer" and len(args) in (2, 4) and (len(args) == 2 or args[2] == "--sid"):
        sid = args[3] if len(args) == 4 else None
        if sid is not None and not sid_ok(sid):
            return bad_sid()
        if not AMOUNT.fullmatch(args[0]) or args[1] not in UNITS or int(args[0]) * UNITS[args[1]] > MAX_DEFER:
            print("feedback_review: 수량은 양의 정수, 단위는 minute|hour|day|month(분|시간|일|월), 합계 365일까지입니다", file=sys.stderr)
            return 1
        secs = int(args[0]) * UNITS[args[1]]

        def defer(s, now, _src):
            if s is None:
                return 2, None
            if held(s, now) and s["owner"] != sid:
                return 3, None
            return 0, {**s, **FREE, "deferred_until": now + secs, "retry_at": None}
        return locked(defer)
    if cmd == "claim" and len(args) in (1, 3) and (len(args) == 1 or args[1] == "--alive"):
        alive = args[2].split(",") if len(args) == 3 else None
        if not sid_ok(args[0]) or (alive is not None and not all(sid_ok(a) for a in alive)):
            return bad_sid()
        sid = args[0]

        def claim(s, now, _src):
            if s is None:
                return 2, None
            if held(s, now) and s["owner"] == sid:
                return 0, None
            if now < ask_at(s) or (held(s, now) and (alive is None or s["owner"] in alive)):
                return 3, None
            return 0, {**s, "owner": sid, "owner_at": now, "owner_seen": now, "phase": "asking"}
        return locked(claim)
    if cmd == "assign" and len(args) == 2:
        if not all(sid_ok(a) for a in args):
            return bad_sid()
        return locked(only_owner(args[0], lambda s, now: {**s, "owner": args[1], "owner_at": now, "owner_seen": now, "phase": "asking"}))
    if cmd in ("start", "beat", "release") and len(args) == 1:
        if not sid_ok(args[0]):
            return bad_sid()
        if cmd == "start":
            return locked(only_owner(args[0], lambda s, now: {**s, "owner_at": now, "phase": "running"}))
        if cmd == "beat":
            return locked(lambda s, now, _src: (2, None) if s is None else (3, None) if not owned(s, args[0]) or s["phase"] != "asking"
                          else (0, {**s, "owner_seen": now}))
        return locked(only_owner(args[0], lambda s, now: {**s, **FREE, "retry_at": now + RETRY_SECONDS}))
    print(usage, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
