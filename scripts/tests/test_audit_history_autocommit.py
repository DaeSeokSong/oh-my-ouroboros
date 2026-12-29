"""audit-history-autocommit.sh 시험: 덧붙임만 임시 저장소에서 자동 커밋, 그 밖은 건너뜀.

REF: knowledge/harness/code-history/scripts__tests__test_audit_history_autocommit.py.md
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "audit-history-autocommit.sh"
ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
    GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=ENV, check=True).stdout


def make_repo(tmp_path):
    repo = tmp_path / "repo"
    (repo / "_audit").mkdir(parents=True)
    git(repo, "init", "-q")
    (repo / "_audit/history.md").write_text("a\nb\n")
    (repo / "other.txt").write_text("x\n")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    return repo


def run(repo):
    r = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=dict(ENV, AUDIT_REPO=str(repo)), check=False)
    assert r.returncode == 0 and r.stdout == ""


def count(repo):
    return int(git(repo, "rev-list", "--count", "HEAD").strip())


def test_append_only_commits_without_other_staged(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    (repo / "other.txt").write_text("y\n")
    git(repo, "add", "other.txt")
    run(repo)
    assert count(repo) == 2
    assert git(repo, "show", "--name-only", "--format=%s", "HEAD").split() == ["chore:", "Record", "audit", "history", "lines", "_audit/history.md"]
    assert git(repo, "diff", "--cached", "--name-only").split() == ["other.txt"]
    assert not (repo / "_usage/audit-autocommit.lock").exists()


def test_deleted_line_skips(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nB\nc\n")
    run(repo)
    assert count(repo) == 1


def test_index_lock_skips(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    (repo / ".git/index.lock").write_text("")
    run(repo)
    assert count(repo) == 1


def test_no_change_skips(tmp_path):
    repo = make_repo(tmp_path)
    run(repo)
    assert count(repo) == 1


def test_lock_dir_contention_skips(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    (repo / "_usage/audit-autocommit.lock").mkdir(parents=True)
    run(repo)
    assert count(repo) == 1
    assert (repo / "_usage/audit-autocommit.lock").exists()


def test_staged_differs_from_worktree_skips(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    git(repo, "add", "_audit/history.md")
    (repo / "_audit/history.md").write_text("a\nb\nc\nd\n")
    run(repo)
    assert count(repo) == 1


def test_rebase_in_progress_skips(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    (repo / ".git/rebase-merge").mkdir()
    run(repo)
    assert count(repo) == 1


# REF: 2026-12-17 사용자 지시 «families.jsonl 은 변경사항 생기면 자동으로 커밋» — 대상 파일을 families.jsonl · monthly.jsonl 까지 넓혔다.
FAM = "_audit/feedback-log/families.jsonl"
MON = "_audit/feedback-log/monthly.jsonl"


def make_repo3(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/feedback-log").mkdir()
    (repo / FAM).write_text('{"n":1}\n')
    (repo / MON).write_text('{"m":1}\n')
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init2")
    return repo


def subjects(repo):
    return git(repo, "log", "--format=%s").splitlines()[:-2]


def test_families_append_commits_only_that_file_with_its_subject(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / FAM).write_text('{"n":1}\n{"n":2}\n')
    (repo / "other.txt").write_text("y\n")
    git(repo, "add", "other.txt")
    run(repo)
    assert subjects(repo) == ["chore: Record feedback family log lines"]
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == [FAM]
    assert git(repo, "diff", "--cached", "--name-only").split() == ["other.txt"]
    assert not (repo / "_usage/audit-autocommit.lock").exists()


def test_monthly_append_commits_with_its_subject(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / MON).write_text('{"m":1}\n{"m":2}\n')
    run(repo)
    assert subjects(repo) == ["chore: Record monthly feedback review lines"]
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == [MON]


def test_all_three_changed_make_three_commits_in_order(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    (repo / FAM).write_text('{"n":1}\n{"n":2}\n')
    (repo / MON).write_text('{"m":1}\n{"m":2}\n')
    run(repo)
    assert subjects(repo) == ["chore: Record monthly feedback review lines", "chore: Record feedback family log lines", "chore: Record audit history lines"]
    assert "history.md" in (repo / "_usage/maintenance.log").read_text() and "families.jsonl" in (repo / "_usage/maintenance.log").read_text()
    run(repo)
    assert count(repo) == 5


def test_families_deleted_line_skips_but_other_files_still_commit(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / FAM).write_text('{"n":9}\n')
    (repo / MON).write_text('{"m":1}\n{"m":2}\n')
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    run(repo)
    assert subjects(repo) == ["chore: Record monthly feedback review lines", "chore: Record audit history lines"]
    assert (repo / FAM).read_text() == '{"n":9}\n' and git(repo, "status", "--short", "--", "_audit").split() == ["M", FAM]
    assert FAM in (repo / "_usage/maintenance.log").read_text()


def test_untracked_families_is_skipped_and_others_commit(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/feedback-log").mkdir()
    (repo / FAM).write_text('{"n":1}\n')
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    run(repo)
    assert count(repo) == 2 and git(repo, "status", "--short", "--", "_audit").split() == ["??", "_audit/feedback-log/"]


def test_staged_differs_from_worktree_skips_only_that_file(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / FAM).write_text('{"n":1}\n{"n":2}\n')
    git(repo, "add", FAM)
    (repo / FAM).write_text('{"n":1}\n{"n":2}\n{"n":3}\n')
    (repo / MON).write_text('{"m":1}\n{"m":2}\n')
    run(repo)
    assert subjects(repo) == ["chore: Record monthly feedback review lines"]


def test_missing_files_do_not_break_history_commit(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    run(repo)
    assert count(repo) == 2


# REF: 2026-12-18 개정 2 — 커밋 실패 시 사유를 적고 AUDIT_RETRY_SLEEP 초 뒤 한 번만 더 시도한다(intent/2026-11-16-audit-history-autocommit.md).
def run_env(repo, **extra):
    r = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=dict(ENV, AUDIT_REPO=str(repo), **extra), check=False)
    assert r.returncode == 0 and r.stdout == ""
    return r


def install_hook(repo, body):
    hook = repo / ".git/hooks/pre-commit"
    hook.write_text("#!/bin/sh\n" + body)
    hook.chmod(0o755)


def fail_first_hook(repo):
    flag, runs = repo / "hook-flag", repo / "hook-runs"
    install_hook(repo, f"echo x >> '{runs}'\nif [ ! -e '{flag}' ]; then : > '{flag}'; echo '거부 사유 시험' >&2; exit 1; fi\nexit 0\n")
    return runs


def log_text(repo):
    return (repo / "_usage/maintenance.log").read_text()


def fake_sleep(tmp_path):
    d, rec = tmp_path / "fakebin", tmp_path / "sleep-args"
    d.mkdir()
    s = d / "sleep"
    s.write_text(f"#!/bin/sh\necho \"$1\" >> '{rec}'\n")
    s.chmod(0o755)
    return {"PATH": f"{d}:{os.environ['PATH']}"}, rec


def test_retry_after_first_hook_rejection_commits_once_and_logs_reason(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    runs = fail_first_hook(repo)
    run_env(repo, AUDIT_RETRY_SLEEP="0")
    assert count(repo) == 2 and runs.read_text().split() == ["x", "x"]
    log = log_text(repo)
    assert "커밋 실패(1/2)" in log and "사유: 거부 사유 시험" in log and "커밋(재시도 성공)" in log
    assert not (repo / "_usage/audit-autocommit.lock").exists()


def test_two_rejections_log_reason_twice_and_stop_without_third_try(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    runs = repo / "hook-runs"
    install_hook(repo, f"echo x >> '{runs}'\necho '거부 사유 시험' >&2\nexit 1\n")
    r = run_env(repo, AUDIT_RETRY_SLEEP="0")
    assert r.stderr == "" and count(repo) == 1 and runs.read_text().split() == ["x", "x"]
    log = log_text(repo)
    assert log.count("사유: 거부 사유 시험") == 2 and "커밋 실패(1/2)" in log and "커밋 실패(2/2)" in log
    assert not (repo / "_usage/audit-autocommit.lock").exists()
    assert git(repo, "status", "--short", "--", "_audit").split() == ["M", "_audit/history.md"]


def test_reason_is_single_line_and_cut_at_200_chars(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    install_hook(repo, "printf 'L1\\nL2 %s\\n' \"$(printf 'z%.0s' $(seq 1 300))\" >&2\nexit 1\n")
    run_env(repo, AUDIT_RETRY_SLEEP="0")
    first = next(ln for ln in log_text(repo).splitlines() if "커밋 실패(1/2)" in ln)
    reason = first.split("사유: ", 1)[1]
    assert reason.startswith("L1 L2 zzz") and len(reason) == 200


def test_state_change_between_attempts_skips_second_try(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    runs = repo / "hook-runs"
    install_hook(repo, f"echo x >> '{runs}'\nmkdir -p '{repo}/.git/rebase-merge'\necho '거부 사유 시험' >&2\nexit 1\n")
    run_env(repo, AUDIT_RETRY_SLEEP="0")
    assert count(repo) == 1 and runs.read_text().split() == ["x"]
    log = log_text(repo)
    assert log.count("사유: 거부 사유 시험") == 1 and "재시도 전에 다른 git 작업이 진행 중" in log


def test_others_committed_between_attempts_skips_second_try(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    runs = repo / "hook-runs"
    install_hook(repo, f"echo x >> '{runs}'\necho '거부 사유 시험' >&2\nexit 1\n")
    fakes, _ = fake_sleep(tmp_path)
    bindir = tmp_path / "fakebin"
    (bindir / "sleep").write_text(
        f"#!/bin/sh\ncd '{repo}' && GIT_CONFIG_GLOBAL=/dev/null git -c user.name=t -c user.email=t@t commit -q --no-verify -m human -- _audit/history.md\n"
    )
    run_env(repo, AUDIT_RETRY_SLEEP="0", **fakes)
    assert count(repo) == 2 and git(repo, "log", "-1", "--format=%s").strip() == "human"
    assert runs.read_text().split() == ["x"] and log_text(repo).count("사유: 거부 사유 시험") == 1
    assert "재시도 전에 이미 처리됨(바뀐 게 없음 등) — 끝" in log_text(repo)


def test_first_attempt_nothing_to_do_stays_silent(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    run_env(repo, AUDIT_RETRY_SLEEP="0")
    assert "이미 처리됨" not in log_text(repo) and count(repo) == 3


def test_lines_appended_during_wait_go_into_second_commit(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    fail_first_hook(repo)
    fakes, _ = fake_sleep(tmp_path)
    (tmp_path / "fakebin/sleep").write_text(f"#!/bin/sh\necho d >> '{repo}/_audit/history.md'\n")
    run_env(repo, AUDIT_RETRY_SLEEP="0", **fakes)
    assert count(repo) == 2 and git(repo, "show", "HEAD:_audit/history.md") == "a\nb\nc\nd\n"
    assert git(repo, "status", "--short", "--", "_audit").strip() == ""


def test_real_index_has_no_staged_file_after_failed_first_attempt(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    fail_first_hook(repo)
    seen = tmp_path / "staged-at-sleep"
    fakes, _ = fake_sleep(tmp_path)
    (tmp_path / "fakebin/sleep").write_text(f"#!/bin/sh\ncd '{repo}' && git diff --cached --name-only > '{seen}'\n")
    run_env(repo, AUDIT_RETRY_SLEEP="0", **fakes)
    assert seen.read_text() == "" and count(repo) == 2
    assert "스테이징분과 워킹 트리가 다름" not in log_text(repo)


def test_retry_failure_of_one_file_does_not_block_next_file(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    (repo / MON).write_text('{"m":1}\n{"m":2}\n')
    install_hook(repo, "git diff --cached --name-only | grep -q history.md && { echo '거부 사유 시험' >&2; exit 1; }\nexit 0\n")
    run_env(repo, AUDIT_RETRY_SLEEP="0")
    assert subjects(repo) == ["chore: Record monthly feedback review lines"]
    assert log_text(repo).count("사유: 거부 사유 시험") == 2


# REF: 2026-12-24 계획 docs/superpowers/plans/2026-12-24-feedback-fires-per-cause.md 3.8 — 첫 인자가 정확히 causes 일 때만 원인 표를 대상에 더한다.
CAUSES = "knowledge/harness/feedback-causes.md"
SAID = "chore: Record feedback causes"


def causes_repo(tmp_path, tracked=True):
    repo = make_repo3(tmp_path)
    (repo / CAUSES).parent.mkdir(parents=True)
    (repo / CAUSES).write_text("| C1 | 2 |\n| C2 | 1 |\n")
    if tracked:
        git(repo, "add", CAUSES)
        git(repo, "commit", "-q", "-m", "table")
    (repo / "other.txt").write_text("y\n")
    git(repo, "add", "other.txt")
    return repo


def run_args(repo, *args):
    r = subprocess.run(["bash", str(SCRIPT), *args], capture_output=True, text=True, env=dict(ENV, AUDIT_REPO=str(repo), AUDIT_RETRY_SLEEP="0"), check=False)
    assert r.returncode == 0 and r.stdout == r.stderr == ""


def set_table(repo, state):
    if state in ("one-line", "staged-differs", "index-lock", "rebase"):
        (repo / CAUSES).write_text("| C1 | 3 |\n| C2 | 1 |\n")
    elif state == "deleted-line":
        (repo / CAUSES).write_text("| C1 | 2 |\n")
    if state == "staged-differs":
        git(repo, "add", CAUSES)
        (repo / CAUSES).write_text("| C1 | 4 |\n| C2 | 1 |\n")
    elif state == "index-lock":
        (repo / ".git/index.lock").write_text("")
    elif state == "rebase":
        (repo / ".git/rebase-merge").mkdir()


@pytest.mark.parametrize("args", [(), ("causes",), ("cause",), ("causes ",), ("CAUSES",), ("x", "causes"), ("",)])
@pytest.mark.parametrize("state", ["unchanged", "one-line", "deleted-line", "staged-differs", "untracked", "index-lock", "rebase"])
def test_causes_table_by_argument_and_state(tmp_path, args, state):
    repo = causes_repo(tmp_path, tracked=state != "untracked")
    set_table(repo, state)
    before = count(repo)
    run_args(repo, *args)
    if args == ("causes",) and state in ("one-line", "deleted-line"):
        assert count(repo) == before + 1 and git(repo, "show", "--name-only", "--format=%s", "HEAD").split("\n")[:3] == [SAID, "", CAUSES]
        assert git(repo, "status", "--short", "--", CAUSES) == ""
    else:
        assert count(repo) == before
    if state != "staged-differs":
        assert git(repo, "diff", "--cached", "--name-only").split() == ["other.txt"]


def test_causes_argument_keeps_the_append_only_rule_of_the_other_files(tmp_path):
    repo = causes_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nB\n")
    (repo / FAM).write_text('{"n":1}\n{"n":2}\n')
    set_table(repo, "one-line")
    before = count(repo)
    run_args(repo, "causes")
    assert git(repo, "log", "--format=%s", "-2").splitlines() == [SAID, "chore: Record feedback family log lines"] and count(repo) == before + 2
    assert git(repo, "status", "--short", "--", "_audit").split() == ["M", "_audit/history.md"] and "삭제·수정 있음" in log_text(repo)
    set_table(repo, "deleted-line")
    install_hook(repo, "echo '거부 사유 시험' >&2\nexit 1\n")
    run_args(repo, "causes")
    assert count(repo) == before + 2 and "커밋 실패(2/2)" in log_text(repo)
    (repo / ".git/hooks/pre-commit").unlink()
    run_args(repo, "causes")
    assert count(repo) == before + 3 and git(repo, "status", "--short", "--", CAUSES) == ""


# REF: intent/2026-10-19-subagent-contribution-lineage.md 개정 1 — 첫 인자가 정확히 lineage 일 때만 _audit/lineage 의 날짜 파일과 서버 파일을 더한다.
LIN = "_audit/lineage/host1"
LSAID = "chore: Record harness lineage"


def lineage_repo(tmp_path):
    repo = make_repo3(tmp_path)
    (repo / LIN).mkdir(parents=True)
    (repo / LIN / "2026-12-27.jsonl").write_text('{"d":27}\n')
    (repo / LIN / "server.jsonl").write_text('{"s":1}\n')
    (repo / "other.txt").write_text("y\n")
    git(repo, "add", "other.txt")
    return repo


def last(repo):
    return git(repo, "log", "-1", "--format=%s").strip(), git(repo, "show", "--name-only", "--format=", "HEAD").split()


def staged(repo):
    return git(repo, "diff", "--cached", "--name-only").split(), git(repo, "ls-files", "--", "_audit/lineage").split()


@pytest.mark.parametrize("args", [(), ("causes",), ("lineage ",), ("x", "lineage")])
def test_lineage_is_left_alone_without_its_argument(tmp_path, args):
    repo = lineage_repo(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    before = count(repo)
    run_args(repo, *args)
    assert count(repo) == before + 1 and last(repo)[1] == ["_audit/history.md"] and staged(repo) == (["other.txt"], [])


def test_new_lineage_files_go_into_one_commit_then_appends_into_the_next(tmp_path):
    repo = lineage_repo(tmp_path)
    before = count(repo)
    run_args(repo, "lineage")
    assert count(repo) == before + 1 and last(repo) == (LSAID, [f"{LIN}/2026-12-27.jsonl", f"{LIN}/server.jsonl"])
    assert staged(repo)[0] == ["other.txt"] and not (repo / "_usage/audit-autocommit.lock").exists()
    run_args(repo, "lineage")
    assert count(repo) == before + 1
    (repo / LIN / "2026-12-28.jsonl").write_text('{"d":28}\n')
    (repo / LIN / "server.jsonl").write_text('{"s":1}\n{"s":2}\n')
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    run_args(repo, "lineage")
    assert count(repo) == before + 3 and last(repo) == (LSAID, [f"{LIN}/2026-12-28.jsonl", f"{LIN}/server.jsonl"])


def test_only_the_two_lineage_name_shapes_are_committed(tmp_path):
    repo = lineage_repo(tmp_path)
    (repo / "secret.txt").write_text("keep\n")
    for name in (".build.tmp", "notes.md", "2026-12-27.jsonl.bak", "2026-1-2.jsonl", "sub/2026-12-27.jsonl", "../2026-12-27.jsonl", "../a b/2026-12-27.jsonl",
                 "../a\nb/2026-12-27.jsonl", "../.x/server.jsonl"):
        (repo / LIN / name).parent.mkdir(parents=True, exist_ok=True)
        (repo / LIN / name).write_text("x\n")
    (repo / LIN / "2026-12-26.jsonl").symlink_to(repo / "secret.txt")
    run_args(repo, "lineage")
    assert last(repo) == (LSAID, [f"{LIN}/2026-12-27.jsonl", f"{LIN}/server.jsonl"]) and staged(repo)[0] == ["other.txt"]


def test_edited_lineage_file_is_left_to_a_person_and_the_rest_commit(tmp_path):
    repo = lineage_repo(tmp_path)
    run_args(repo, "lineage")
    (repo / LIN / "2026-12-27.jsonl").write_text('{"d":0}\n')
    (repo / LIN / "server.jsonl").write_text('{"s":1}\n{"s":2}\n')
    git(repo, "add", f"{LIN}/server.jsonl")
    (repo / LIN / "server.jsonl").write_text('{"s":1}\n{"s":2}\n{"s":3}\n')
    (repo / LIN / "2026-12-28.jsonl").write_text('{"d":28}\n')
    run_args(repo, "lineage")
    assert last(repo) == (LSAID, [f"{LIN}/2026-12-28.jsonl"])
    assert f"{LIN}/2026-12-27.jsonl: 삭제·수정 있음" in log_text(repo) and f"{LIN}/server.jsonl: 스테이징분과 워킹 트리가 다름" in log_text(repo)


@pytest.mark.parametrize("state", [".git/index.lock", ".git/rebase-merge", ".git/MERGE_HEAD", "_usage/audit-autocommit.lock"])
def test_lineage_waits_for_other_git_work(tmp_path, state):
    repo = lineage_repo(tmp_path)
    before = count(repo)
    if state.endswith(("index.lock", "HEAD")):
        (repo / state).write_text("")
    else:
        (repo / state).mkdir(parents=True)
    run_args(repo, "lineage")
    assert count(repo) == before and staged(repo) == (["other.txt"], [])


def test_rejected_lineage_commit_leaves_files_and_index_as_they_were(tmp_path):
    repo = lineage_repo(tmp_path)
    before = count(repo)
    runs = repo / "hook-runs"
    install_hook(repo, f"echo x >> '{runs}'\necho '거부 사유 시험' >&2\nexit 1\n")
    run_args(repo, "lineage")
    assert count(repo) == before and runs.read_text().split() == ["x", "x"] and staged(repo) == (["other.txt"], [])
    assert (repo / LIN / "2026-12-27.jsonl").read_text() == '{"d":27}\n' and "_audit/lineage: 커밋 실패(2/2)" in log_text(repo)
    (repo / ".git/hooks/pre-commit").unlink()
    run_args(repo, "lineage")
    assert last(repo)[0] == LSAID and staged(repo)[0] == ["other.txt"]


@pytest.mark.parametrize("reject", [False, True])
def test_file_a_person_took_out_of_the_index_stays_out(tmp_path, reject):
    repo = lineage_repo(tmp_path)
    run_args(repo, "lineage")
    before = count(repo)
    git(repo, "rm", "-q", "--cached", f"{LIN}/2026-12-27.jsonl")
    (repo / LIN / "2026-12-28.jsonl").write_text('{"d":28}\n')
    if reject:
        install_hook(repo, "exit 1\n")
    run_args(repo, "lineage")
    assert git(repo, "diff", "--cached", "--name-status").split("\n")[:2] == [f"D\t{LIN}/2026-12-27.jsonl", "M\tother.txt"]
    assert git(repo, "show", f"HEAD:{LIN}/2026-12-27.jsonl") == (repo / LIN / "2026-12-27.jsonl").read_text() == '{"d":27}\n'
    assert count(repo) == before + (not reject) and (reject or last(repo) == (LSAID, [f"{LIN}/2026-12-28.jsonl"]))


def test_index_that_cannot_be_put_back_is_noted(tmp_path):
    repo = lineage_repo(tmp_path)
    install_hook(repo, "exit 1\n")
    run_args(repo, "lineage")
    assert "색인에서 빼지 못함" not in log_text(repo)
    real, fakes = shutil.which("git"), fake_sleep(tmp_path)[0]
    (tmp_path / "fakebin/git").write_text(f"#!/bin/sh\n[ \"$3\" = reset ] && exit 128\nexec '{real}' \"$@\"\n")
    (tmp_path / "fakebin/git").chmod(0o755)
    subprocess.run(["bash", str(SCRIPT), "lineage"], env=dict(ENV, AUDIT_REPO=str(repo), AUDIT_RETRY_SLEEP="0", **fakes), check=True)
    assert log_text(repo).count("_audit/lineage: 새 파일 이름을 색인에서 빼지 못함(git add -N 이 남음)") == 1


def test_lineage_retry_succeeds_and_a_leftover_name_only_entry_is_committed(tmp_path):
    repo = lineage_repo(tmp_path)
    git(repo, "add", "-N", f"{LIN}/server.jsonl")
    fail_first_hook(repo)
    run_args(repo, "lineage")
    assert last(repo) == (LSAID, [f"{LIN}/2026-12-27.jsonl", f"{LIN}/server.jsonl"]) and "_audit/lineage 커밋(재시도 성공)" in log_text(repo)
    assert git(repo, "show", f"HEAD:{LIN}/server.jsonl") == '{"s":1}\n'


def test_lineage_argument_without_the_folder_commits_the_others(tmp_path):
    repo = make_repo3(tmp_path)
    before = count(repo)
    run_args(repo, "lineage")
    assert count(repo) == before
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    run_args(repo, "lineage")
    assert count(repo) == before + 1


def test_sleep_seconds_default_numeric_and_nonnumeric(tmp_path):
    for env, want in [({}, "5"), ({"AUDIT_RETRY_SLEEP": "2"}, "2"), ({"AUDIT_RETRY_SLEEP": "abc"}, "5"), ({"AUDIT_RETRY_SLEEP": ""}, "5")]:
        sub = tmp_path / f"c{want}{len(env)}{env.get('AUDIT_RETRY_SLEEP', 'u')}"
        sub.mkdir()
        repo = make_repo(sub)
        (repo / "_audit/history.md").write_text("a\nb\nc\n")
        install_hook(repo, "echo '거부 사유 시험' >&2\nexit 1\n")
        fakes, rec = fake_sleep(sub)
        run_env(repo, **env, **fakes)
        assert rec.read_text().split() == [want], env


def test_no_sleep_when_first_attempt_succeeds_or_is_skipped(tmp_path):
    repo = make_repo(tmp_path)
    fakes, rec = fake_sleep(tmp_path)
    (repo / "_audit/history.md").write_text("a\nb\nc\n")
    run_env(repo, **fakes)
    assert count(repo) == 2
    (repo / "_audit/history.md").write_text("a\nB\nc\n")
    run_env(repo, **fakes)
    assert not rec.exists() and count(repo) == 2
