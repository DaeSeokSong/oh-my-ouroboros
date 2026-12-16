"""ntfy 알림: 다른 사용자 소유 _usage 폴더 건너뛰기 · 늦은 전달 표시 회귀 시험.

실제 네트워크·실제 ~/.claude 를 쓰지 않는다: HOME 은 임시 폴더, PATH 앞에 가짜 curl · stat · date 를 둔다.
가짜 stat 은 «주인 번호» 질의(%u)에만 다른 값을 돌려주고 나머지는 진짜 stat 으로 넘긴다. 가짜 date 는 `date +%s` 만 고정 시각으로 바꾼다.
스크립트에는 시험용 환경변수·플래그가 없다(D_SCRIPTS 는 이 시험 파일이 대상 사본을 고르는 손잡이다).
실행: python3 scripts/tests/test_ntfy_foreign_owner_late_label.py (pytest 로도 수집된다).
REF: docs/superpowers/plans/2026-12-16-ntfy-foreign-owner-and-late-label.md
"""

import calendar
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

SCRIPTS = Path(os.environ.get("D_SCRIPTS", Path(__file__).resolve().parent.parent))
NOTIFY = SCRIPTS / "claude-notify.sh"
FLUSH = SCRIPTS / "ntfy-flush.sh"
DAY = "20261001"
KST = timezone(timedelta(hours=9))
NOW = calendar.timegm((2026, 12, 16, 3, 0, 0))
REAL_STAT = shutil.which("stat")
REAL_DATE = shutil.which("date")


def iso(epoch):
    return datetime.fromtimestamp(epoch, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def script(path, body):
    path.write_text("#!/bin/bash\n" + body, encoding="utf-8")
    path.chmod(0o755)


def make_root(tmp, fake_stat=None, fake_now=False):
    root = Path(tmp)
    bindir = root / "bin"
    bindir.mkdir()
    script(
        bindir / "curl",
        'cfg=""; out=""\n'
        'while [ "$#" -gt 0 ]; do\n'
        '  case "$1" in -o) out="$2"; shift 2 ;; -K) cfg=$(cat); shift 2 ;; -w|--max-time) shift 2 ;; *) shift ;; esac\n'
        'done\n'
        'title=$(printf "%s\\n" "$cfg" | sed -n \'s/^header = "Title: \\(.*\\)"$/\\1/p\')\n'
        'data=$(printf "%s\\n" "$cfg" | sed -n \'s/^data-raw = "\\(.*\\)"$/\\1/p\')\n'
        'printf "%s\\t%s\\n" "$title" "$data" >> "$FAKE_CURL_LOG"\n'
        'printf "{}" > "$out"\n'
        'printf "%s 0.001" "${FAKE_CURL_HTTP:-200}"\n',
    )
    path = str(bindir) + os.pathsep + os.environ.get("PATH", "")
    if fake_stat:
        statdir = root / "statbin"
        statdir.mkdir()
        script(
            statdir / "stat",
            'case "$*" in\n'
            '  *%u*) case "$FAKE_STAT_MODE" in foreign) echo 99999 ;; junk) echo abc ;; *) exit 1 ;; esac; exit 0 ;;\n'
            'esac\n'
            'exec "$REAL_STAT" "$@"\n',
        )
        path = str(statdir) + os.pathsep + path
    if fake_now:
        datedir = root / "datebin"
        datedir.mkdir()
        script(
            datedir / "date",
            'if [ "$#" -eq 1 ] && [ "$1" = "+%s" ]; then echo "$FAKE_NOW"; exit 0; fi\n'
            'exec "$REAL_DATE" "$@"\n',
        )
        path = str(datedir) + os.pathsep + path
    env = dict(os.environ)
    for key in ("CLAUDE_HOME", "CLAUDE_NOTIFY_DRYRUN", "CLAUDE_NOTIFY_SKIP", "CODE_EARN_BACKGROUND_CHILD",
                "CLAUDE_JOB_DIR", "NTFY_DAILY_CAP", "NTFY_RESERVE", "NTFY_FLUSH_MAX",
                "CLAUDE_NOTIFY_FLUSH_ONLY", "USER_NTFY_TOPIC", "TMUX", "DISPLAY"):
        env.pop(key, None)
    env.update({
        "HOME": str(root), "PATH": path, "NTFY_DAY": DAY, "USER_NTFY_TOPIC": "test-topic",
        "FAKE_CURL_LOG": str(root / "curl.log"), "FAKE_STAT_MODE": "foreign", "REAL_STAT": REAL_STAT,
        "REAL_DATE": REAL_DATE, "FAKE_NOW": str(NOW), "TZ": "KST-9",
    })
    (root / ".claude" / "_usage").mkdir(parents=True)
    return root, env


def queue_path(root):
    return root / ".claude" / "_usage" / "ntfy-queue.tsv"


def add_queue(root, msg, ts, kind="final", title="[t: P]", tries=0):
    row = "\t".join((ts, "s", kind, "default", "tag", title, msg, str(tries)))
    with queue_path(root).open("a", encoding="utf-8") as out:
        out.write(row + "\n")


def curl_calls(root):
    path = root / "curl.log"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def snapshot(root):
    base = root / ".claude"
    return {str(p.relative_to(base)): (p.stat().st_size, p.stat().st_mtime_ns) if p.is_file() else None
            for p in sorted(base.rglob("*"))}


def run_flush(env):
    return subprocess.run(["bash", str(FLUSH)], check=False, env=env, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL, timeout=90, cwd="/")


def run_notify(env, *extra):
    return subprocess.run(["bash", str(NOTIFY), "Proj", "현재 알림", *extra], check=False, env=env,
                          capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30, cwd="/")


def sent_title(ts, **make_kwargs):
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp, fake_now=True, **make_kwargs)
        add_queue(root, "old", ts)
        assert run_flush(env).returncode == 0
        calls = curl_calls(root)
        return calls[0].split("\t")[0] if calls else None


def local(epoch):
    return datetime.fromtimestamp(epoch, KST)


def test_foreign_owner_notify_touches_nothing():
    for mode in ("foreign", "fail", "junk"):
        with tempfile.TemporaryDirectory() as tmp:
            root, env = make_root(tmp, fake_stat=True)
            env["FAKE_STAT_MODE"] = mode
            add_queue(root, "q", "2026-09-30T00:00:00Z")
            (root / ".claude" / "_usage" / "ntfy-20261001.count").write_text("3\n")
            before = snapshot(root)
            for extra_env in ({}, {"CLAUDE_NOTIFY_FLUSH_ONLY": "1"}):
                proc = run_notify(dict(env, **extra_env))
                assert proc.returncode == 0, (mode, proc.stderr)
            assert snapshot(root) == before, mode
            assert not (root / ".claude" / "_audit").exists(), mode
            assert curl_calls(root) == [], mode


def test_foreign_owner_flush_touches_nothing():
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp, fake_stat=True)
        add_queue(root, "q", "2026-09-30T00:00:00Z")
        before = snapshot(root)
        proc = run_flush(env)
        assert proc.returncode == 0
        assert snapshot(root) == before
        assert not (root / ".claude" / "_audit").exists()
        assert curl_calls(root) == []


def test_same_owner_still_sends_and_logs():
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp)
        proc = run_notify(env)
        assert proc.returncode == 0
        assert len(curl_calls(root)) == 1
        log = (root / ".claude" / "_audit" / "ntfy-send.tsv").read_text(encoding="utf-8").splitlines()
        assert len(log) == 1 and log[0].endswith("\tsent"), log


def test_missing_usage_dir_proceeds_as_before():
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp, fake_stat=True)
        shutil.rmtree(root / ".claude" / "_usage")
        proc = run_notify(env)
        assert proc.returncode == 0
        assert len(curl_calls(root)) == 1
        assert (root / ".claude" / "_usage").is_dir()


def test_symlinked_usage_dir_is_judged_by_final_target():
    if os.getuid() == 0:
        return
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp)
        usage = root / ".claude" / "_usage"
        usage.rmdir()
        usage.symlink_to("/usr")
        proc = run_notify(env)
        assert proc.returncode == 0
        assert curl_calls(root) == []
        assert not (root / ".claude" / "_audit").exists()
        assert list(Path("/usr").glob("ntfy-*")) == []


def test_late_label_same_day_uses_local_hhmm():
    at = NOW - 11 * 60
    assert local(at).date() == local(NOW).date()
    assert sent_title(iso(at)) == f"늦은 전달 · 발생 {local(at):%H:%M} [t: P]"


def test_late_label_other_local_day_adds_month_day():
    at = NOW - 30 * 3600
    assert sent_title(iso(at)) == f"늦은 전달 · 발생 {local(at):%m-%d %H:%M} [t: P]" == "늦은 전달 · 발생 12-15 06:00 [t: P]"


def test_late_label_uses_local_day_not_utc_day():
    near_midnight = NOW - 11 * 3600
    assert iso(near_midnight) == "2026-12-15T16:00:00Z"
    assert sent_title(iso(near_midnight)) == "늦은 전달 · 발생 01:00 [t: P]"
    before_midnight = NOW - 12 * 3600 - 60
    assert iso(before_midnight) == "2026-12-15T14:59:00Z"
    assert sent_title(iso(before_midnight)) == "늦은 전달 · 발생 12-15 23:59 [t: P]"


def test_late_label_threshold_is_over_600_seconds():
    assert sent_title(iso(NOW - 5 * 60)) == "[t: P]"
    assert sent_title(iso(NOW - 600)) == "[t: P]"
    assert sent_title(iso(NOW - 601)).startswith("늦은 전달 · 발생 ")


def test_no_label_for_future_or_unparseable_time():
    assert sent_title(iso(NOW + 120)) == "[t: P]"
    for bad in ("garbage", "", "2026-12-15", "2026-02-30T00:00:00Z", "2026-12-15T00:00:00+09:00", "yesterday"):
        assert sent_title(bad) == "[t: P]", bad


def test_current_notification_never_gets_label():
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp, fake_now=True)
        assert run_notify(env).returncode == 0
        calls = curl_calls(root)
        assert len(calls) == 1 and "늦은 전달" not in calls[0], calls


def test_hook_path_labels_queued_item_not_current_one():
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp, fake_now=True)
        add_queue(root, "old", iso(NOW - 3600))
        assert run_notify(env).returncode == 0
        calls = curl_calls(root)
        assert len(calls) == 1 and calls[0].startswith("늦은 전달 · 발생 11:00 [t: P]\told"), calls
        queued = queue_path(root).read_text(encoding="utf-8")
        assert "현재 알림" in queued and "늦은 전달" not in queued, queued


def test_failed_send_requeues_without_label_so_it_never_stacks():
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp, fake_now=True)
        at = iso(NOW - 3600)
        add_queue(root, "old", at)
        assert run_flush(dict(env, FAKE_CURL_HTTP="500")).returncode == 0
        assert curl_calls(root)[0].startswith("늦은 전달 · 발생 11:00 [t: P]")
        fields = queue_path(root).read_text(encoding="utf-8").rstrip("\n").split("\t")
        assert fields[0] == at and fields[5] == "[t: P]", fields
        assert run_flush(dict(env, FAKE_CURL_HTTP="200", NTFY_FLUSH_BACKOFF_SEC="0")).returncode == 0
        second = curl_calls(root)[1].split("\t")[0]
        assert second == "늦은 전달 · 발생 11:00 [t: P]", second


def test_label_stays_within_200_codepoints():
    with tempfile.TemporaryDirectory() as tmp:
        root, env = make_root(tmp, fake_now=True)
        add_queue(root, "old", iso(NOW - 3600), title="[t: " + "가" * 300 + "]")
        assert run_flush(env).returncode == 0
        title = curl_calls(root)[0].split("\t")[0]
        assert title.startswith("늦은 전달 · 발생 11:00 ") and len(title) == 200, len(title)


if __name__ == "__main__":
    failed = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("PASS", name)
            except AssertionError as exc:
                failed += 1
                print("FAIL", name, exc)
    sys.exit(1 if failed else 0)
