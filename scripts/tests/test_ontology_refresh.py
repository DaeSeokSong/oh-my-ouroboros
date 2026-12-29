"""ontology-refresh.sh 의 커밋 단계 시험 (2026-12-29): 임시 HOME 만 쓴다. 추출할 파일이 0개인 길로 돌려 헤드리스 Claude 를 부르지 않는다.

가짜 pipeline · notify 는 불린 사실과 인자를 calls.log 에 적는다. test_real_* 은 진짜 ontology_auto_commit.py · ontology-commit.sh 를 임시 저장소에 붙인다.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from test_ontology_auto_commit import BASE_ENV, gate, git, graph, make_repo, write_hook

SCRIPTS = Path(__file__).resolve().parent.parent
# REF: scripts/harness-usage-check.sh 가 ontology-refresh.log 에서 세는 글자
COUNTED = ("finalize 완료", "이번 주기 skip", "갱신 시작")
PIPELINE = """#!/usr/bin/env bash
echo "pipeline $*" >> "$CALLS"
if [ "$1" = detect ]; then : > "$HOME/.claude/graphify-out/.graphify_uncached.txt"; exit "${DETECT_RC:-0}"; fi
if [ -n "${FINALIZE_SH:-}" ]; then bash "$FINALIZE_SH" || exit 99; fi
exit "${FINALIZE_RC:-0}"
"""
NOTIFY = """#!/usr/bin/env bash
echo "notify $*" >> "$CALLS"
printf '\\a'
"""
FAKE_AUTO = """import os, sys
with open(os.environ["CALLS"], "a") as f:
    f.write(f"auto isolated={sys.flags.isolated} args={sys.argv[1:]}\\n")
out = os.environb.get(b"AUTO_OUT", b"")
if out:
    os.write(1, out + b"\\n")
    os.write(2, b"auto stderr\\n")
sys.exit(int(os.environ.get("AUTO_RC", "0")))
"""
DONE = "맞음 · 노드 수\nAUTO: OK\n커밋 완료: abc1234 chore: test nightly (3건)"
UNSIGNED = "온톨로지 커밋은 됐으나 감시 서명이 빠짐: abc1234 (종료 코드 5, 로그: ontology-refresh.log). push 는 사용자가 직접"
UNKNOWN = "git 이나 파이썬 오류"
# REF: scripts/ci-gate-commit.sh 가 막을 때의 꼴. 까닭은 ❌ 줄이고 마지막 줄은 안내 문장이다
HOOK_LINE = "❌ ci-gate-commit FAILED — commit blocked (secret 탐지 — 후속 검사 생략)"
HOOK_OUT = f"AUTO: OK\n{HOOK_LINE}\n🔐 [SECRET DETECTED] graphify-out/a.md\n💡 해당 라인 확인 후 재커밋"
MODES = pytest.mark.parametrize("systemd", [True, False], ids=["systemd", "by_hand"])


def not_committed(cause, rc):
    return f"온톨로지 커밋 안 됨: {cause} (종료 코드 {rc}, 로그: ontology-refresh.log)"


class Home:
    def __init__(self, tmp_path):
        self.home = tmp_path / "home"
        self.claude = self.home / ".claude"
        self.calls_file = tmp_path / "calls.log"
        self.log_file = self.claude / "ontology-refresh.log"

    def install(self, fake_auto=True):
        scripts = self.claude / "scripts"
        scripts.mkdir(parents=True, exist_ok=True)
        shutil.copy(SCRIPTS / "ontology-refresh.sh", scripts)
        (scripts / "ontology-pipeline.sh").write_text(PIPELINE)
        (scripts / "claude-notify.sh").write_text(NOTIFY)
        if fake_auto:
            (scripts / "ontology_auto_commit.py").write_text(FAKE_AUTO)
        else:
            for name in ("ontology_auto_commit.py", "ontology-commit.sh", "oversight-append.sh"):
                shutil.copy(SCRIPTS / name, scripts)
        return self

    def run(self, systemd=True, **env):
        full = {k: v for k, v in BASE_ENV.items() if k != "INVOCATION_ID"}
        full.update(HOME=str(self.home), CALLS=str(self.calls_file), **env)
        cmd = [shutil.which("bash"), str(self.claude / "scripts/ontology-refresh.sh")]
        if not systemd:
            return subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, env=full, check=False, timeout=300).returncode
        # REF: config/systemd/user/claude-ontology-refresh.service 의 StandardOutput · StandardError=append
        with self.log_file.open("a") as out:
            return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=out, stderr=out, env=dict(full, INVOCATION_ID="x"), check=False, timeout=300).returncode

    def calls(self, kind):
        return [ln for ln in self.calls_file.read_text().splitlines() if ln.startswith(kind)]

    def log(self):
        return self.log_file.read_text()


@pytest.fixture
def fake(tmp_path):
    return Home(tmp_path).install()


def assert_log_clean(log):
    assert [log.count(w) for w in COUNTED] == [0, 0, 1], log
    assert "\a" not in log
    assert log.splitlines()[-1].endswith("===== 갱신 종료 (exit 0) =====")


@MODES
@pytest.mark.parametrize(("rc", "out", "message"), [
    pytest.param(0, "커밋할 것 없음 (스테이징된 graphify-out/ 변경 0건)", None, id="nothing"),
    pytest.param(0, DONE, "온톨로지 커밋 완료: abc1234. push 는 사용자가 직접", id="committed"),
    pytest.param(5, DONE, UNSIGNED, id="unsigned"),
    pytest.param(5, f"❌ x\n{DONE}", UNSIGNED, id="unsigned_with_cause_line"),
    pytest.param(3, "AUTO: OK\n❌ x", not_committed("다른 커밋이 도는 중", 3), id="busy"),
    pytest.param(4, "AUTO: OK\n❌ x", not_committed("커밋 메시지 파일이 없거나 비었거나 링크임", 4), id="no_message"),
    pytest.param(6, "AUTO: OK\n❌ x", not_committed("스테이징 뒤 바뀐 파일이 있음", 6), id="changed_after"),
    pytest.param(1, "어긋남 · 원격: x\nAUTO: STOP 원격, 노드 수", not_committed("AUTO: STOP 원격, 노드 수", 1), id="stop"),
    pytest.param(1, HOOK_OUT, not_committed(HOOK_LINE, 1), id="hook_blocked"),
    pytest.param(1, "❌ 앞\nAUTO: STOP 뒤", not_committed("AUTO: STOP 뒤", 1), id="last_is_stop"),
    pytest.param(1, "AUTO: STOP 앞\n❌ 뒤", not_committed("❌ 뒤", 1), id="last_is_hook"),
    pytest.param(1, "AUTO: OK\n경고 ❌ x\n까닭 AUTO: STOP x", not_committed(UNKNOWN, 1), id="mark_in_the_middle"),
    pytest.param(128, "AUTO: OK\nfatal: x", not_committed(UNKNOWN, 128), id="git_failed"),
    pytest.param(1, "", not_committed(UNKNOWN, 1), id="empty_output"),
])
def test_commit_result_decides_one_notice_and_keeps_exit_0(fake, systemd, rc, out, message):
    assert fake.run(systemd, AUTO_RC=str(rc), AUTO_OUT=out) == 0
    assert fake.calls("auto") == ["auto isolated=1 args=[]"]
    assert fake.calls("notify") == ([] if message is None else [f"notify ontology {message}"])
    log = fake.log()
    assert_log_clean(log)
    for line in [*out.splitlines(), "auto stderr"] if out else []:
        assert log.splitlines().count(line) == 1, log
    assert log.count(f"커밋 단계 끝 (종료 코드 {rc})") == 1


@pytest.mark.parametrize("locale", ["C", "C.UTF-8"])
def test_cause_line_is_found_in_a_byte_locale_and_next_to_broken_bytes(fake, locale):
    assert fake.run(LC_ALL=locale, AUTO_RC="1", AUTO_OUT=os.fsencode(HOOK_OUT) + b"\ncut \xec\x9e") == 0
    assert fake.calls("notify") == [f"notify ontology {not_committed(HOOK_LINE, 1)}"]


@pytest.mark.parametrize("rc", [1, 2, 130])
def test_failed_finalize_never_calls_the_commit(fake, rc):
    assert fake.run(FINALIZE_RC=str(rc)) == rc
    assert fake.calls("pipeline") == ["pipeline detect", "pipeline finalize"]
    assert fake.calls("auto") == []
    assert fake.calls("notify") == ["notify ontology 온톨로지 갱신 실패: finalize 단계 (빌드/export) (로그: ontology-refresh.log)"]


@pytest.mark.parametrize(("detect_rc", "rc", "notices"), [(2, 0, 0), (1, 1, 1)])
def test_skipped_or_failed_detect_never_calls_the_commit(fake, detect_rc, rc, notices):
    assert fake.run(DETECT_RC=str(detect_rc)) == rc
    assert fake.calls("pipeline") == ["pipeline detect"]
    assert fake.calls("auto") == [] and len(fake.calls("notify")) == notices


def test_missing_python_is_reported_as_not_committed(fake, tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    for tool in ("bash", "date", "cat", "tee", "stat", "mkdir", "rmdir", "grep", "find", "tail", "awk", "sed"):
        (bindir / tool).symlink_to(shutil.which(tool))
    assert fake.run(PATH=str(bindir)) == 0
    assert fake.calls("auto") == []
    assert fake.calls("notify") == [f"notify ontology {not_committed(UNKNOWN, 127)}"]


STAGE = 'cd "$HOME/.claude" && printf "%s\\n" "$NEW_GRAPH" > graphify-out/graph.json && git add graphify-out/graph.json\n'


def real_run(tmp_path, nodes=110, after_stage="", new_graph=None, **env):
    repo = make_repo(tmp_path, new=None)
    home = Home(tmp_path)
    home.home.mkdir()
    home.claude.symlink_to(repo, target_is_directory=True)
    home.install(fake_auto=False)
    finalize = tmp_path / "finalize.sh"
    finalize.write_text("true\n" if nodes is None else STAGE + after_stage)
    before = git(repo, "rev-parse", "HEAD")
    rc = home.run(FINALIZE_SH=str(finalize), NEW_GRAPH=new_graph or graph(nodes or 0), ONTOLOGY_COMMIT_TEST="1", ONTOLOGY_COMMIT_REPO=str(repo), **env)
    assert rc == 0, home.log()
    assert_log_clean(home.log())
    return repo, home, before


def staged(repo):
    return git(repo, "diff", "--cached", "--name-only").split()


def assert_not_committed(repo, home, before, cause, rc):
    assert git(repo, "rev-parse", "HEAD") == before and staged(repo) == ["graphify-out/graph.json"], home.log()
    assert home.calls("notify") == [f"notify ontology {not_committed(cause, rc)}"], home.log()
    assert not (repo / "_audit/oversight.tsv").exists()


def test_real_commit_end_to_end(tmp_path):
    repo, home, before = real_run(tmp_path)
    assert git(repo, "rev-parse", "HEAD~1") == before and staged(repo) == [], home.log()
    assert git(repo, "show", "--name-only", "--format=%s", "HEAD").split("\n\n") == ["chore: test nightly", "graphify-out/graph.json\n"]
    short = git(repo, "rev-parse", "--short=7", "HEAD").strip()
    assert home.calls("notify") == [f"notify ontology 온톨로지 커밋 완료: {short}. push 는 사용자가 직접"]
    row = (repo / "_audit/oversight.tsv").read_text().rstrip("\n").split("\t")
    assert row[1:] == ["harness", "commit", f"{short} 온톨로지 자동 추출분", "사용자 상시 허락(2026-12-28 매니저 세션 · 2026-12-29 밤 작업)", "main"]
    assert git(repo, "rev-list", "--count", "@{upstream}..HEAD").strip() == "1"


def test_real_nothing_staged_sends_nothing(tmp_path):
    repo, home, before = real_run(tmp_path, nodes=None)
    assert git(repo, "rev-parse", "HEAD") == before and home.calls("notify") == [] and "커밋할 것 없음" in home.log()


def test_real_failed_check_keeps_staging_and_names_the_check(tmp_path):
    assert_not_committed(*real_run(tmp_path, nodes=200), "AUTO: STOP 노드 수", 1)


def test_real_running_commit_keeps_staging(tmp_path):
    assert_not_committed(*real_run(tmp_path, after_stage=": > .git/index.lock\n"), "다른 커밋이 도는 중", 3)


@pytest.mark.parametrize("spoil", ["rm $M", ": > $M", "rm $M; ln -s ../.gitignore $M"], ids=["missing", "empty", "link"])
def test_real_unusable_message_file_keeps_staging(tmp_path, spoil):
    after = f"M=graphify-out/.commit-msg; {spoil}\n"
    assert_not_committed(*real_run(tmp_path, after_stage=after), "커밋 메시지 파일이 없거나 비었거나 링크임", 4)


def test_real_change_after_staging_keeps_staging(tmp_path):
    assert_not_committed(*real_run(tmp_path, after_stage="echo >> graphify-out/graph.json\n"), "스테이징 뒤 바뀐 파일이 있음", 6)


def test_real_secret_gate_sends_only_its_failure_line(tmp_path):
    fake_key = "AKIA" + "ABCDEFGHIJKLMNOP"
    after = f"cp '{SCRIPTS / 'ci-gate-commit.sh'}' scripts/ci-gate-commit.sh\n"
    assert_not_committed(*real_run(tmp_path, after_stage=after, new_graph=f'{graph(110)[:-1]}, "k": "{fake_key}"}}'), HOOK_LINE, 1)


def test_real_silent_hook_keeps_staging_and_the_next_run_commits(tmp_path):
    repo, home, before = real_run(tmp_path, after_stage='printf "#!/usr/bin/env bash\\nexit 1\\n" > scripts/ci-gate-commit.sh\n')
    assert_not_committed(repo, home, before, UNKNOWN, 1)
    write_hook(gate(repo))
    assert home.run(ONTOLOGY_COMMIT_TEST="1", ONTOLOGY_COMMIT_REPO=str(repo)) == 0
    assert git(repo, "rev-parse", "HEAD~1") == before and staged(repo) == [], home.log()


def test_real_failed_signature_is_reported_as_committed(tmp_path):
    stub = tmp_path / "sign_fails.sh"
    stub.write_text('echo "❌ x"; exit 1\n')
    repo, home, before = real_run(tmp_path, ONTOLOGY_COMMIT_OVERSIGHT=str(stub))
    assert git(repo, "rev-parse", "HEAD~1") == before and staged(repo) == [], home.log()
    short = git(repo, "rev-parse", "--short=7", "HEAD").strip()
    assert home.calls("notify") == [f"notify ontology {UNSIGNED.replace('abc1234', short)}"]


def test_pipeline_notifies_only_failures_and_keeps_the_success_mark():
    lines = (SCRIPTS / "ontology-pipeline.sh").read_text().splitlines()
    assert [ln.split("()")[0] for ln in lines if "claude-notify.sh" in ln] == ["notify_fail"]
    assert [ln.strip()[:16] for ln in lines if "finalize 완료" in ln] == ['log "finalize 완료']


def test_service_time_limit_matches_the_comment_in_the_script():
    unit = (SCRIPTS.parent / "config/systemd/user/claude-ontology-refresh.service").read_text()
    assert "\nTimeoutStartSec=7200\n" in unit
    assert "TimeoutStartSec=7200" in (SCRIPTS / "ontology-refresh.sh").read_text()


@pytest.mark.parametrize(("message", "changed", "warned"), [(True, True, True), (True, False, False), (False, True, False)])
def test_session_start_alert_keeps_its_condition_and_command(tmp_path, message, changed, warned):
    repo = make_repo(tmp_path, new=110 if changed else None)
    if not message:
        (repo / "graphify-out/.commit-msg").unlink()
    home = tmp_path / "home"
    home.mkdir()
    (home / ".claude").symlink_to(repo, target_is_directory=True)
    shutil.copy(SCRIPTS / "harness-usage-check.sh", repo / "scripts")
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "systemctl").write_text("#!/bin/sh\nexit 1\n")
    (bindir / "systemctl").chmod(0o755)
    env = dict(BASE_ENV, HOME=str(home), PATH=f"{bindir}{os.pathsep}{BASE_ENV['PATH']}")
    out = subprocess.run(["bash", str(repo / "scripts/harness-usage-check.sh")], capture_output=True, text=True, env=env, cwd=tmp_path, check=False, timeout=300).stdout
    lines = [ln for ln in out.splitlines() if "ONTOLOGY_COMMIT_PENDING" in ln]
    assert len(lines) == int(warned), out
    if warned:
        assert "커밋하지 못했거나 지금 커밋하는 중" in lines[0]
        assert " python3 -I ~/.claude/scripts/ontology_auto_commit.py 를 백그라운드로" in lines[0]
