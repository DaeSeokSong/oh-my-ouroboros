"""feedback_review.py 시험: 상태 없음 · init · 깨진 상태 · 미룸 · 맡김(동시 호출 · 만료 · 생존 표시) · 넘김 · 닫음 · 검토 끝 · 검토 시점(그달의 마지막 금요일 15시) · 대기 건수 · 월간 기록(monthly.jsonl).

격리: 임시 HOME 에 .claude/{_usage,_evolve} 를 짓고 스크립트를 HOME 을 바꿔 부른다(실제 ~/.claude 는 읽지도 쓰지도 않는다).
서버 등록부는 HOME 이 아니라 스크립트 위치 아래 config/hosts 에서 읽으므로, 시간대나 금요일 시점의 값을 단언하는 시험은 임시 사본(fake_repo)에 가짜 등록부를 두고 TZ 를 주거나 set_zone 으로 시간대를 고정한다.
상한 값(3600 · 86400)은 스크립트 상수가 아니라 숫자로 적는다(상수를 바꾸면 시험이 깨지게, 2026-12-08 검수 2회차).
실행: uv run -q --with pytest python -m pytest scripts/tests/test_feedback_review.py -q -p no:cacheprovider
"""
import calendar
import fcntl
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import feedback_review as fr

SCRIPT = str(Path(__file__).resolve().parents[1] / "feedback_review.py")
DAY = 86400
HOUR = 3600
A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
C = "33333333-3333-4333-8333-333333333333"


@pytest.fixture
def home(tmp_path):
    (tmp_path / ".claude" / "_usage").mkdir(parents=True)
    (tmp_path / ".claude" / "_evolve").mkdir()
    return tmp_path


def run(home, *args, script=SCRIPT, tz=None):
    env = {**os.environ, "HOME": str(home), **({"TZ": tz} if tz else {})}
    r = subprocess.run([sys.executable, "-I", script, *args], check=False, env=env, capture_output=True, text=True, timeout=30)
    out = json.loads(r.stdout) if r.stdout.strip() else None
    return r.returncode, out


def state_path(home):
    return home / ".claude" / "_usage" / "feedback-review.json"


def marker_path(home):
    return home / ".claude" / "_usage" / "candidates-reviewed-last"


def write_state(home, **kw):
    s = {"version": 1, "last_review": int(time.time()) - DAY, "deferred_until": None, "retry_at": None,
         "owner": None, "owner_at": None, "owner_seen": None, "phase": None, **kw}
    if s["owner"] is not None and "owner_seen" not in kw:
        s["owner_seen"] = s["owner_at"]
    state_path(home).write_text(json.dumps(s), encoding="utf-8")


def overdue(home, **kw):
    # WHY: 검토 시점은 마지막 검토에서 가장 멀어야 35일 15시간 + 서머타임 3600초 뒤라 36일 전 검토는 어느 날에 돌아도 시점이 지났다.
    write_state(home, last_review=int(time.time()) - 36 * DAY, **kw)


def next_last_friday(day):
    while True:
        day += timedelta(days=1)
        if day.day == max(week[calendar.FRIDAY] for week in calendar.monthcalendar(day.year, day.month)):
            return day


@pytest.fixture
def set_zone(monkeypatch):
    # WHY: 지금보다 60초(SKEW) 넘게 뒤인 last_review 는 상태 파일에서 broken 으로 읽힌다. 미래 사례는 next_review 를 직접 부르고 시간대를 여기서 고정한다.
    def use(tz, via):
        monkeypatch.setenv("TZ", tz if via == "server" else "UTC")
        time.tzset()
        monkeypatch.setattr(fr, "zone", lambda: (ZoneInfo(tz), tz) if via == "registry" else (None, ""))
    yield use
    monkeypatch.undo()
    time.tzset()


def fake_repo(tmp_path_factory, timezone=None):
    root = tmp_path_factory.mktemp("repo")
    (root / "scripts").mkdir()
    for name in ("feedback_review.py", "feedback_family.py", "harness_registry.py"):
        shutil.copyfile(Path(SCRIPT).parent / name, root / "scripts" / name)
    hosts = root / "config" / "hosts"
    hosts.mkdir(parents=True)
    (hosts / f"{socket.gethostname()}.json").write_text(json.dumps({"timezone": timezone} if timezone else {}), encoding="utf-8")
    return str(root / "scripts" / "feedback_review.py")


def at(text, tz="Asia/Seoul"):
    return int(datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(tz)).timestamp())


def body(home):
    return state_path(home).read_text(encoding="utf-8")


def test_no_state_and_no_marker_is_hidden(home):
    rc, out = run(home, "status")
    assert rc == 2 and out == {"state": None, "reason": "no-state"}
    for args in (("claim", A), ("defer", "1", "day"), ("init",)):
        assert run(home, *args)[0] == 2
    assert not state_path(home).exists()


def test_marker_reads_until_init_then_the_file_wins(home, tmp_path_factory):
    marker_path(home).touch()
    t = at("2026-12-08 14:21:40")
    os.utime(marker_path(home), (t, t))
    rc, out = run(home, "status", script=fake_repo(tmp_path_factory), tz="Asia/Seoul")
    assert rc == 0 and out["source"] == "marker" and out["last_review"] == t
    assert out["due_at"] == at("2026-12-25 15:00:00") and out["remaining"] == out["due_at"] - out["now"]
    assert not state_path(home).exists()
    rc, out = run(home, "init")
    assert rc == 0 and out["source"] == "file" and out["last_review"] == t
    later = int(time.time()) - 60
    os.utime(marker_path(home), (later, later))
    rc, out = run(home, "status")
    assert out["source"] == "file" and out["last_review"] == t
    before = body(home)
    assert run(home, "init")[0] == 0
    assert body(home) == before


def test_concurrent_init_makes_one_file_with_one_value(home):
    marker_path(home).touch()
    t = int(time.time()) - 5 * DAY
    os.utime(marker_path(home), (t, t))
    env = {**os.environ, "HOME": str(home)}
    procs = [subprocess.Popen([sys.executable, "-I", SCRIPT, "init"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(6)]
    assert [p.wait(timeout=30) for p in procs] == [0] * 6
    assert json.loads(body(home))["last_review"] == t
    assert [p.name for p in (home / ".claude" / "_usage").iterdir() if p.name.startswith(".feedback-review.")] == []


@pytest.mark.parametrize("raw", [
    "not json",
    json.dumps({"version": 1, "last_review": int(time.time()) + 3600}),
    json.dumps({"version": 1, "last_review": -5}),
    json.dumps({"version": 1, "last_review": True}),
    json.dumps({"version": 2, "last_review": 1000}),
    json.dumps({"version": True, "last_review": 1000}),
    json.dumps({"version": 1, "last_review": 1000, "owner": A}),
    json.dumps({"version": 1, "last_review": 1000, "owner": A, "owner_at": 1000, "phase": "asking"}),
    json.dumps({"version": 1, "last_review": 1000, "owner": "../evil", "owner_at": 1000, "owner_seen": 1000, "phase": "asking"}),
    json.dumps({"version": 1, "last_review": 1000, "owner": A + "\n", "owner_at": 1000, "owner_seen": 1000, "phase": "asking"}),
    json.dumps({"version": 1, "last_review": 1000, "owner": " " + A, "owner_at": 1000, "owner_seen": 1000, "phase": "asking"}),
    json.dumps({"version": 1, "last_review": 1000, "deferred_until": int(time.time()) + 400 * DAY}),
    json.dumps({"version": 1, "last_review": 1000, "retry_at": int(time.time()) + 2 * HOUR}),
    json.dumps({"version": 1, "last_review": 1000, "owner_seen": 1000}),
    json.dumps({"version": 1, "last_review": 1000, "extra": 1}),
    json.dumps([1, 2]),
])
def test_broken_state_reads_as_none_and_is_not_repaired(home, raw):
    state_path(home).write_text(raw, encoding="utf-8")
    marker_path(home).touch()
    rc, out = run(home, "status")
    assert rc == 2 and out == {"state": None, "reason": "broken"}
    for args in (("init",), ("claim", A), ("defer", "1", "hour"), ("release", A), ("start", A), ("beat", A), ("assign", A, B)):
        assert run(home, *args)[0] == 2
    assert body(home) == raw
    rc, out = run(home, "done")
    assert rc == 0 and out["source"] == "file"


def test_symlinked_state_is_none(home, tmp_path_factory):
    other = tmp_path_factory.mktemp("x") / "s.json"
    other.write_text(json.dumps({"version": 1, "last_review": 1000}), encoding="utf-8")
    state_path(home).symlink_to(other)
    assert run(home, "status")[0] == 2


@pytest.mark.parametrize("amount,unit,secs", [("5", "minute", 300), ("3", "hour", 3 * HOUR), ("2", "day", 2 * DAY),
                                              ("1", "month", 30 * DAY), ("10", "분", 600), ("12", "월", 360 * DAY), ("365", "일", 365 * DAY)])
def test_defer_units_store_the_right_time_and_block_asking(home, amount, unit, secs):
    overdue(home, retry_at=int(time.time()) + 100)
    before = int(time.time())
    rc, out = run(home, "defer", amount, unit)
    after = int(time.time())
    assert rc == 0
    assert before + secs <= out["deferred_until"] <= after + secs
    assert out["due_at"] == out["ask_at"] == out["deferred_until"] and out["retry_at"] is None and out["owner"] is None
    assert run(home, "claim", A)[0] == 3


def test_defer_never_moves_the_due_time_earlier(home):
    write_state(home, last_review=int(time.time()))
    rc, out = run(home, "defer", "5", "minute")
    assert rc == 0 and out["due_at"] == out["next_due"]


@pytest.mark.parametrize("amount,unit", [("0", "day"), ("-1", "day"), ("1.5", "day"), ("abc", "hour"), ("9999999", "minute"),
                                         ("366", "day"), ("13", "month"), ("1", "week"), ("01", "day"), (" 1", "day"),
                                         ("5\n", "day"), ("5 ", "day"), ("5", "day\n")])
def test_bad_defer_amounts_are_refused(home, amount, unit):
    write_state(home)
    before = body(home)
    assert run(home, "defer", amount, unit)[0] == 1
    assert body(home) == before


def test_defer_checks_the_holder_while_a_hold_is_live(home):
    now = int(time.time())
    overdue(home, owner=A, owner_at=now - 5, phase="asking")
    before = body(home)
    assert run(home, "defer", "1", "day")[0] == 3
    assert run(home, "defer", "1", "day", "--sid", B)[0] == 3
    assert body(home) == before
    rc, out = run(home, "defer", "1", "day", "--sid", A)
    assert rc == 0 and out["owner"] is None and out["owner_at"] is None and out["owner_seen"] is None and out["phase"] is None
    overdue(home, owner=A, owner_at=now - 2 * HOUR, owner_seen=now - 3601, phase="asking")
    assert run(home, "defer", "1", "day")[0] == 0


def test_claim_rules(home):
    write_state(home, last_review=int(time.time()))
    assert run(home, "claim", A)[0] == 3
    overdue(home)
    rc, out = run(home, "claim", A)
    assert rc == 0 and out["owner"] == A and out["phase"] == "asking" and out["owner_seen"] == out["owner_at"]
    assert run(home, "claim", A)[0] == 0
    assert run(home, "claim", B)[0] == 3
    assert run(home, "claim", B, "--alive", f"{A},{B}")[0] == 3
    rc, out = run(home, "claim", B, "--alive", f"{B},{C}")
    assert rc == 0 and out["owner"] == B
    assert run(home, "claim", "nope")[0] == 1
    assert run(home, "claim", C, "--alive", "a,b")[0] == 1


@pytest.mark.parametrize("bad", [A + "\n", " " + A, A + " ", "0C7530CD-4CC9-47A1-9DF0-AB9103F6E70D", A[:-1]])
def test_session_ids_must_match_whole(home, bad):
    overdue(home, owner=B, owner_at=int(time.time()), phase="asking")
    before = body(home)
    for args in (("claim", bad), ("claim", C, "--alive", f"{C},{bad}"), ("assign", B, bad), ("assign", bad, C), ("start", bad),
                 ("beat", bad), ("release", bad), ("defer", "1", "day", "--sid", bad)):
        assert run(home, *args)[0] == 1, args
    assert body(home) == before


def test_asking_hold_expires_3600s_after_the_last_beat(home):
    now = int(time.time())
    overdue(home, owner=B, owner_at=now - 2 * HOUR, owner_seen=now - 600, phase="asking")
    out = run(home, "status")[1]
    assert out["owner_expired"] is False and out["owner_expires_at"] == now - 600 + 3600
    assert run(home, "claim", A, "--alive", f"{A},{B}")[0] == 3
    overdue(home, owner=B, owner_at=now - 2 * HOUR, owner_seen=now - 3600 + 30, phase="asking")
    assert run(home, "claim", A, "--alive", f"{A},{B}")[0] == 3
    overdue(home, owner=B, owner_at=now - 2 * HOUR, owner_seen=now - 3600 - 1, phase="asking")
    assert run(home, "status")[1]["owner_expired"] is True
    rc, out = run(home, "claim", A, "--alive", f"{A},{B}")
    assert rc == 0 and out["owner"] == A and out["owner_expired"] is False


def test_running_hold_expires_86400s_after_start_without_beats(home):
    now = int(time.time())
    overdue(home, owner=B, owner_at=now - 86400 + 30, owner_seen=now - 86400 + 30, phase="running")
    out = run(home, "status")[1]
    assert out["owner_expires_at"] == now - 86400 + 30 + 86400
    assert run(home, "claim", A, "--alive", f"{A},{B}")[0] == 3
    overdue(home, owner=B, owner_at=now - 86400 - 1, owner_seen=now - 86400 - 1, phase="running")
    assert run(home, "claim", A, "--alive", f"{A},{B}")[0] == 0


def test_beat_keeps_an_open_window_alive_and_only_for_the_asking_holder(home):
    now = int(time.time())
    overdue(home, owner=A, owner_at=now - 2 * HOUR, owner_seen=now - 3500, phase="asking")
    assert run(home, "beat", B)[0] == 3
    rc, out = run(home, "beat", A)
    assert rc == 0 and out["owner_seen"] >= now and out["owner_at"] == now - 2 * HOUR
    assert out["owner_expires_at"] == out["owner_seen"] + 3600
    assert run(home, "claim", B, "--alive", f"{A},{B}")[0] == 3
    overdue(home, owner=A, owner_at=now - 5, phase="running")
    assert run(home, "beat", A)[0] == 3


def test_beat_when_the_handed_over_window_opens_late_restarts_the_3600s(home):
    now = int(time.time())
    overdue(home, owner=B, owner_at=now - 3300, owner_seen=now - 3300, phase="asking")
    assert run(home, "status")[1]["owner_expires_at"] == now - 3300 + 3600
    rc, out = run(home, "beat", B)
    assert rc == 0 and out["owner_expires_at"] >= now + 3600 > (now - 3300) + 3600
    assert run(home, "claim", A, "--alive", f"{A},{B}")[0] == 3


def test_same_session_reclaims_an_expired_hold_with_a_new_time(home):
    now = int(time.time())
    overdue(home, owner=A, owner_at=now - 2 * HOUR, owner_seen=now - 3600 - 5, phase="asking")
    rc, out = run(home, "claim", A)
    assert rc == 0 and out["owner"] == A and out["owner_at"] >= now
    overdue(home, owner=A, owner_at=now - 10, phase="asking")
    rc, out = run(home, "claim", A)
    assert rc == 0 and out["owner_at"] == now - 10


def test_old_window_actions_fail_after_another_session_takes_over(home):
    now = int(time.time())
    overdue(home, owner=B, owner_at=now - 5, phase="asking")
    before = body(home)
    for args in (("defer", "1", "day", "--sid", A), ("start", A), ("assign", A, C), ("release", A), ("beat", A)):
        assert run(home, *args)[0] == 3, args
    assert body(home) == before


def test_assign_and_start(home):
    now = int(time.time())
    overdue(home, owner=A, owner_at=now - 50, phase="asking")
    rc, out = run(home, "assign", A, B)
    assert rc == 0 and out["owner"] == B and out["phase"] == "asking" and out["owner_seen"] == out["owner_at"] >= now
    overdue(home, owner=B, owner_at=now - 500, phase="asking")
    rc, out = run(home, "start", B)
    assert rc == 0 and out["phase"] == "running" and out["owner_at"] >= now
    assert out["owner_expires_at"] == out["owner_at"] + 86400


def test_release_sets_only_retry_at(home):
    now = int(time.time())
    deferred = now - 2 * HOUR
    overdue(home, owner=A, owner_at=now - 5, phase="asking", deferred_until=deferred)
    due = run(home, "status")[1]["due_at"]
    before = int(time.time())
    rc, out = run(home, "release", A)
    assert rc == 0 and out["owner"] is None and out["phase"] is None
    assert out["deferred_until"] == deferred and out["due_at"] == due and out["remaining"] < 0
    assert before + 3600 <= out["retry_at"] <= int(time.time()) + 3600
    assert out["ask_at"] == out["retry_at"] and out["ask_remaining"] > 3500
    assert run(home, "claim", C)[0] == 3
    overdue(home, retry_at=now - 1)
    assert run(home, "claim", C)[0] == 0


def test_done_resets_count_to_the_next_last_friday(home, tmp_path_factory):
    now = int(time.time())
    write_state(home, last_review=now - 40 * DAY, deferred_until=now + 3600, retry_at=now + 100, owner=A, owner_at=now, phase="running")
    before = int(time.time())
    rc, out = run(home, "done", script=fake_repo(tmp_path_factory), tz="Asia/Seoul")
    assert rc == 0 and before <= out["last_review"] <= int(time.time())
    due = next_last_friday(datetime.fromtimestamp(out["last_review"], ZoneInfo("Asia/Seoul")).date())
    assert out["due_at"] == at(f"{due} 15:00")
    assert out["due_at"] == out["ask_at"] == out["next_due"] and out["remaining"] == out["due_at"] - out["now"]
    assert out["deferred_until"] is None and out["retry_at"] is None and out["owner"] is None and out["phase"] is None
    assert oct(state_path(home).stat().st_mode & 0o777) == oct(0o600)


@pytest.mark.parametrize("via", ["server", "registry"])
@pytest.mark.parametrize("tz,last,due", [
    ("Asia/Seoul", "2026-12-08 14:21:40", "2026-12-25 15:00"),
    ("Asia/Seoul", "2026-11-26 23:59:59", "2026-11-27 15:00"),
    ("Asia/Seoul", "2026-11-27 00:00:00", "2026-12-25 15:00"),
    ("Asia/Seoul", "2026-11-27 14:59:59", "2026-12-25 15:00"),
    ("Asia/Seoul", "2026-11-27 15:00:00", "2026-12-25 15:00"),
    ("Asia/Seoul", "2026-11-27 23:59:59", "2026-12-25 15:00"),
    ("Asia/Seoul", "2026-10-31 12:00:00", "2026-11-27 15:00"),
    ("Asia/Seoul", "2025-12-31 12:00:00", "2026-01-30 15:00"),
    ("Asia/Seoul", "2024-02-01 12:00:00", "2024-02-23 15:00"),
    ("Asia/Seoul", "2026-11-27 12:00:00", "2026-12-25 15:00"),
    ("America/New_York", "2026-11-26 22:00:00", "2026-11-27 15:00"),
    ("America/New_York", "2026-02-28 12:00:00", "2026-03-27 15:00"),
    ("America/New_York", "2026-10-30 12:00:00", "2026-11-27 15:00"),
    ("Europe/Berlin", "2026-03-27 12:00:00", "2026-04-24 15:00"),
    ("Europe/Berlin", "2026-09-25 12:00:00", "2026-10-30 15:00"),
])
def test_next_review_is_the_last_friday_15h_after_the_last_date(home, tmp_path_factory, via, tz, last, due):
    script = fake_repo(tmp_path_factory, tz if via == "registry" else None)
    write_state(home, last_review=at(last, tz))
    rc, out = run(home, "status", script=script, tz=tz if via == "server" else "UTC")
    assert rc == 0 and out["timezone"] == (tz if via == "registry" else "")
    assert out["due_local"] == out["ask_local"] == due
    assert out["next_due"] == out["due_at"] == at(due, tz) and type(out["next_due"]) is int


@pytest.mark.parametrize("via", ["server", "registry"])
@pytest.mark.parametrize("tz,last,due", [
    ("Asia/Seoul", "2026-12-25 00:00:00", "2027-01-29 15:00"),
    ("Asia/Seoul", "2026-12-25 14:59:00", "2027-01-29 15:00"),
    ("Asia/Seoul", "2026-12-25 15:01:00", "2027-01-29 15:00"),
    ("Asia/Seoul", "2026-12-25 23:59:00", "2027-01-29 15:00"),
    ("Asia/Seoul", "2026-12-26 00:01:00", "2027-01-29 15:00"),
    ("Asia/Seoul", "2027-01-28 12:00:00", "2027-01-29 15:00"),
    ("Asia/Seoul", "2027-02-01 12:00:00", "2027-02-26 15:00"),
    ("Asia/Seoul", "2027-12-30 12:00:00", "2027-12-31 15:00"),
    ("Asia/Seoul", "2027-12-31 12:00:00", "2028-01-28 15:00"),
    ("Asia/Seoul", "2028-02-01 12:00:00", "2028-02-25 15:00"),
    # WHY: 아래 두 줄은 같은 순간(2026-12-24 17:00 UTC)이고 시간대마다 날짜가 달라 다음 시점이 갈린다.
    ("Asia/Seoul", "2026-12-25 02:00:00", "2027-01-29 15:00"),
    ("America/New_York", "2026-12-24 12:00:00", "2026-12-25 15:00"),
])
def test_next_review_for_dates_ahead_of_the_clock(set_zone, via, tz, last, due):
    set_zone(tz, via)
    assert fr.next_review(at(last, tz)) == at(due, tz)


@pytest.mark.parametrize("via", ["server", "registry"])
@pytest.mark.parametrize("tz", ["Asia/Seoul", "America/New_York", "Europe/Berlin"])
def test_next_review_matches_the_calendar_on_every_day(set_zone, via, tz):
    set_zone(tz, via)
    day = date(2026, 1, 1)
    while day.year < 2033:
        want = at(f"{next_last_friday(day)} 15:00", tz)
        assert [fr.next_review(at(f"{day} {t}", tz)) for t in ("00:00:00", "15:00:00", "23:59:59")] == [want] * 3, day
        day += timedelta(days=1)


def test_next_review_uses_the_server_zone_when_the_registry_name_is_unknown(home, tmp_path_factory):
    write_state(home, last_review=at("2026-12-08 14:21:40"))
    out = run(home, "status", script=fake_repo(tmp_path_factory, "Nowhere/Nothing"), tz="Asia/Seoul")[1]
    assert out["timezone"] == "" and out["next_due"] == at("2026-12-25 15:00")


@pytest.mark.parametrize("last,rule,deferred,due", [
    ("2026-11-07 15:00", "2026-11-27 15:00", "2026-12-07 09:13", "2026-12-07 09:13"),
    ("2026-11-07 15:00", "2026-11-27 15:00", "2026-11-27 15:00", "2026-11-27 15:00"),
    ("2026-11-07 15:00", "2026-11-27 15:00", "2026-11-25 10:00", "2026-11-27 15:00"),
    ("2026-12-08 14:21", "2026-12-25 15:00", "2026-12-25 16:00", "2026-12-25 16:00"),
])
def test_a_later_deferral_is_kept_as_chosen_and_an_earlier_one_waits_for_friday(home, tmp_path_factory, last, rule, deferred, due):
    write_state(home, last_review=at(last), deferred_until=at(deferred))
    out = run(home, "status", script=fake_repo(tmp_path_factory), tz="Asia/Seoul")[1]
    assert out["next_due"] == at(rule) and out["due_at"] == out["ask_at"] == at(due) and out["due_local"] == due


def test_status_fields(home):
    overdue(home)
    out = run(home, "status")[1]
    assert out["retry_seconds"] == 3600
    assert out["owner_expires_at"] is None and out["owner_expired"] is False
    assert "manager_free_at" not in out


def test_concurrent_claims_have_one_winner(home):
    overdue(home)
    env = {**os.environ, "HOME": str(home)}
    sids = [f"{i:08x}-0000-4000-8000-000000000000" for i in range(8)]
    procs = [subprocess.Popen([sys.executable, "-I", SCRIPT, "claim", s], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for s in sids]
    codes = [p.wait(timeout=30) for p in procs]
    assert sorted(codes) == [0] + [3] * 7
    assert run(home, "status")[1]["owner"] == sids[codes.index(0)]


def test_lock_held_returns_4_without_writing(home):
    overdue(home)
    before = body(home)
    fd = os.open(home / ".claude" / "_usage" / "feedback-review.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run(home, "claim", A)[0] == 4
    finally:
        os.close(fd)
    assert body(home) == before


def test_count_pending_by_kind(home):
    rows = [
        "id\tsource\t생성일\tbench_id\tstatus\t요약\tnote",
        "T12-1\tT12\t2026-12-01\t-\tpending\t교정 하나\t",
        "T12-2\tT12\t2026-12-01\t-\trejected\t닫힌 교정\t",
        "T40-1\tT40\t2026-12-01\t-\tpending-bench\t반복\t",
        "T41-1\tT41\t2026-12-01\t-\tpending\tcoder/검증: 사람이 적은 신호\t",
        "T41-2\tT41\t2026-12-01\t-\tpending\tqa/검증: 자동 집계 2026-12 ×7\t",
        "T41-3\tT41\t2026-12-01\t-\tpending-approval\tcoder/중단: 자동 집계 2026-11 ×3\t",
        "T41-4\tT41\t2026-11-01\t-\texpired\tcoder/중단: 자동 집계 2026-10 ×9\t",
        "X-1\taudit\t2026-12-01\t-\tpending\t감사\t",
        "짧은 줄",
    ]
    (home / ".claude" / "_evolve" / "candidates.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    write_state(home)
    out = run(home, "status")[1]
    assert out["pending"] == {"correction": 1, "pattern": 1, "agent": 1, "other": 1, "agg_rows": 2, "agg_total": 10, "total": 6}


def test_missing_ledger_gives_null_pending(home):
    write_state(home)
    assert run(home, "status")[1]["pending"] is None


def test_fmt_local_uses_the_given_zone():
    ts = 1765170000
    assert fr.fmt_local(ts, UTC) == "2025-12-08 05:00"
    assert fr.fmt_local(ts, fr.ZoneInfo("Asia/Seoul")) == "2025-12-08 14:00"


@pytest.mark.skipif(not Path("/usr/bin/python3").exists(), reason="no /usr/bin/python3")
def test_runs_with_the_band_interpreter(home):
    env = {**os.environ, "HOME": str(home)}
    r = subprocess.run(["/usr/bin/python3", "-I", SCRIPT, "done"], check=False, env=env, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0 and json.loads(r.stdout)["state"] == "ok"


def test_mod_contract_strings_match():
    root = Path(__file__).resolve().parents[2] / "mods"
    band = (root / "harness-mod" / "hooks" / "band" / "review.js").read_text(encoding="utf-8")
    popup = (root / "decision-popup" / "hooks" / "register.tsx").read_text(encoding="utf-8")
    wiring = (root / "harness-mod" / "hooks" / "register.js").read_text(encoding="utf-8")
    for name in ("REVIEW_OPENED", "REVIEW_ASK_HEAD", "REVIEW_BEAT_ARG"):
        pat = re.compile(rf"export const {name} = '([^']+)'")
        b, p = pat.search(band), pat.search(popup)
        assert b and p and b.group(1) == p.group(1), name
    for name in ("REVIEW_OPENED", "REVIEW_ASK_HEAD"):
        assert f"text.startsWith({name})" in wiring
    assert "callReview($, REVIEW_BEAT_ARG)" in wiring
    assert "args === REVIEW_BEAT_ARG" in popup
    assert "return { text: `${REVIEW_OPENED}.` }" in popup
    assert "${REVIEW_ASK_HEAD} " in popup


# REF: 2026-12-16 의뢰서 개정 5 · 계획 docs/superpowers/plans/2026-12-16-feedback-log.md 2-2 · 2-4 · 4절 2 · 3(월간 기록 monthly.jsonl).
FAMILY = str(Path(__file__).resolve().parents[1] / "feedback_family.py")


def family(home, *args):
    r = subprocess.run([sys.executable, "-I", FAMILY, *args], check=False, env={**os.environ, "HOME": str(home)}, capture_output=True, text=True, timeout=30)
    return r.returncode, (json.loads(r.stdout) if r.stdout.strip().startswith("{") else r.stdout)


def monthly_log(home):
    p = home / ".claude" / "_audit" / "feedback-log" / "monthly.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").split("\n") if x] if p.exists() else []


def ledger(home, rows):
    lines = ["id\tsource\t생성일\tbench_id\tstatus\t요약\tnote"] + [f"{cid}\tAGG\t2026-12-01\t-\t{st}\t{text}\t{note}" for cid, st, text, note in rows]
    (home / ".claude" / "_evolve" / "candidates.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def test_rev5_done_appends_the_monthly_targets_taken_before_the_reset(home):
    last = int(time.time()) - 35 * DAY
    write_state(home, last_review=last)
    ledger(home, [])
    assert family(home, "notice")[0] == 0
    ledger(home, [("T41-1", "pending", "a/x: 자동 집계 2026-12 ×3", ""), ("T41-2", "pending", "b/x: 자동 집계 2026-12 ×4", "")])
    assert family(home, "notice")[0] == 0
    assert [run(home, "family-claim", A)[1]["family"] for _ in range(2)] == ["fam-2", "fam-1"]
    assert family(home, "answer", "fam-1", "3", "reject", "--by", "manager", "--note", "지어낸 까닭")[0] == 0
    ledger(home, [("T41-1", "rejected", "a/x: 자동 집계 2026-12 ×3", "hold: 지어낸 사유"), ("T41-2", "pending", "b/x: 자동 집계 2026-12 ×4", "")])
    rc, m = family(home, "monthly")
    assert rc == 0 and not monthly_log(home)
    month = time.strftime("%Y-%m", time.gmtime())
    report = home / ".claude" / "_audit" / "feedback-log" / "monthly" / f"{month}.md"
    report.parent.mkdir(parents=True)
    report.write_text("지어낸 보고서", encoding="utf-8")
    rc, out = run(home, "done")
    assert rc == 0
    (line,) = monthly_log(home)
    assert list(line) == ["ts", "period_start", "period_end", "processed", "targets", "manager", "counts", "report"]
    assert line["period_start"] == iso(last) and line["ts"] == line["period_end"] == iso(out["last_review"])
    assert line["processed"] == m["processed"] and line["manager"] == m["manager"] and line["counts"] == m["counts"]
    assert [{k: v for k, v in t.items() if k != "candidates"} for t in line["targets"]] == m["targets"]
    assert {t["id"]: t["candidates"] for t in line["targets"]} == {"fam-1": [{"id": "T41-1", "status": "rejected", "note": "hold: 지어낸 사유"}],
                                                                    "fam-2": [{"id": "T41-2", "status": "pending", "note": ""}]}
    assert line["report"] == f"_audit/feedback-log/monthly/{month}.md"
    assert family(home, "status")[1]["families"] == []
    report.unlink()
    assert run(home, "done")[0] == 0
    second = monthly_log(home)[1]
    assert second["report"] is None and second["targets"] == [] and second["manager"] == [] and second["period_start"] == line["period_end"]


def test_rev5_done_without_or_with_broken_registry_writes_null_lists(home):
    marker_path(home).touch()
    assert run(home, "done")[0] == 0
    (line,) = monthly_log(home)
    assert (line["processed"], line["targets"], line["manager"], line["counts"], line["report"]) == (None, None, None, {"registry": "no-registry"}, None)
    reg = home / ".claude" / "_evolve" / "feedback-families.json"
    reg.write_text("{", encoding="utf-8")
    assert run(home, "done")[0] == 0
    assert monthly_log(home)[1]["counts"] == {"registry": "broken"} and reg.read_text(encoding="utf-8") == "{"


def test_rev5_failed_done_writes_no_line(home):
    overdue(home)
    before = body(home)
    fd = os.open(home / ".claude" / "_usage" / "feedback-review.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run(home, "done")[0] == 4
    finally:
        os.close(fd)
    fd = os.open(home / ".claude" / "_evolve" / "feedback-families.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run(home, "done")[0] == 4
    finally:
        os.close(fd)
    assert body(home) == before
    if os.geteuid() != 0:
        usage = home / ".claude" / "_usage"
        usage.chmod(0o555)
        try:
            assert run(home, "done")[0] == 5
        finally:
            usage.chmod(0o755)
        assert body(home) == before
    assert not (home / ".claude" / "_audit").exists()


@pytest.mark.parametrize("block", ["dir-link", "read-only"])
def test_rev5_blocked_monthly_log_keeps_done_result(home, tmp_path_factory, block):
    if block == "read-only" and os.geteuid() == 0:
        pytest.skip("root ignores directory modes")
    outside = tmp_path_factory.mktemp("outside")
    log = home / ".claude" / "_audit" / "feedback-log"
    log.parent.mkdir()
    if block == "dir-link":
        log.symlink_to(outside)
    else:
        log.mkdir()
        log.chmod(0o555)
    overdue(home)
    try:
        r = subprocess.run([sys.executable, "-I", SCRIPT, "done"], check=False, env={**os.environ, "HOME": str(home)}, capture_output=True, text=True, timeout=30)
    finally:
        if block == "read-only":
            log.chmod(0o755)
    assert r.returncode == 0 and json.loads(r.stdout)["state"] == "ok" and r.stderr.count("feedback_log: 기록 실패(") == 1
    s = json.loads(body(home))
    assert s["owner"] is None and int(time.time()) - s["last_review"] <= 5
    assert list(outside.iterdir()) == [] and (block == "dir-link" or list(log.iterdir()) == [])


def test_usage_errors(home):
    assert run(home)[0] == 1
    assert run(home, "status", "x")[0] == 1
    assert run(home, "claim", A, "--other", B)[0] == 1
    assert run(home, "defer", "1", "day", "--who", A)[0] == 1
    assert run(home, "bogus")[0] == 1


# REF: 2026-12-17 사용자 지시 «families.jsonl 은 변경사항 생기면 자동으로 커밋» — done 이 monthly.jsonl 을 쓴 직후 audit-history-autocommit.sh 를 백그라운드로 한 번 부른다.
def fake_autocommit(home, body="exit 0"):
    d = home / ".claude" / "scripts"
    d.mkdir(parents=True, exist_ok=True)
    (d / "audit-history-autocommit.sh").write_text(f'#!/usr/bin/env bash\necho x >> "{home}/autocommit.marks"\n{body}\n', encoding="utf-8")
    return home / "autocommit.marks"


def wait_marks(marks):
    end = time.monotonic() + 5
    while time.monotonic() < end and not marks.exists():
        time.sleep(0.05)
    time.sleep(0.3)
    return len(marks.read_text().split()) if marks.exists() else 0


def raw_done(home):
    r = subprocess.run([sys.executable, "-I", SCRIPT, "done"], check=False, env={**os.environ, "HOME": str(home)}, capture_output=True, text=True, timeout=30)
    return r.returncode, json.loads(r.stdout)["state"], r.stderr


def test_done_without_autocommit_script_is_a_silent_noop(home):
    overdue(home)
    assert raw_done(home) == (0, "ok", "") and len(monthly_log(home)) == 1
    assert not (home / ".claude" / "scripts").exists()


@pytest.mark.parametrize("body", ["exit 0", "exit 1"])
def test_done_runs_autocommit_script_once_and_keeps_result(home, body):
    overdue(home)
    marks = fake_autocommit(home, body)
    assert raw_done(home) == (0, "ok", "")
    assert wait_marks(marks) == 1 and len(monthly_log(home)) == 1


def test_failed_done_or_blocked_log_does_not_call_autocommit(home):
    overdue(home)
    marks = fake_autocommit(home)
    fd = os.open(home / ".claude" / "_usage" / "feedback-review.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        assert run(home, "done")[0] == 4
    finally:
        os.close(fd)
    assert wait_marks(marks) == 0
    (home / ".claude" / "_audit").mkdir()
    (home / "outside").mkdir()
    (home / ".claude" / "_audit" / "feedback-log").symlink_to(home / "outside")
    rc, state, err = raw_done(home)
    assert (rc, state) == (0, "ok") and err.count("feedback_log: 기록 실패(") == 1
    assert wait_marks(marks) == 0
