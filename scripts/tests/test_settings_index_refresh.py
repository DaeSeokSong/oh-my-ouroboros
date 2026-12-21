"""settings-index-refresh.sh 시험: 크기만 바뀐 settings.json 의 가짜 M 만 지우고 그 밖은 건너뜀(임시 저장소만 사용).

REF: 2026-12-17 coder 실측, git 2.34.1 은 크기가 달라지면 clean 필터를 돌리지 않고 status 에 M 을 올린다.
"""
import os
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
# WHY: SIR_SCRIPT 는 변이 확인에서 검사를 뺀 사본을 시험하려는 용도(2026-12-17)다.
SCRIPT = Path(os.environ.get("SIR_SCRIPT", HERE.parent / "settings-index-refresh.sh"))
FILTER = HERE.parent / "settings_clean_filter.py"
ENV = dict(
    os.environ,
    GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
    GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
)
BASE = '{\n  "hooks": {\n    "a": "run-a"\n  }\n}\n'
WITH_MODEL = '{\n  "hooks": {\n    "a": "run-a"\n  },\n  "model": "sonnet"\n}\n'
REAL_CHANGE = '{\n  "hooks": {\n    "a": "run-b"\n  },\n  "model": "sonnet"\n}\n'


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=ENV, check=True).stdout


def make_repo(tmp_path, track=True):
    repo = tmp_path / "repo"
    repo.mkdir()
    git(repo, "init", "-q")
    git(repo, "config", "filter.harness-settings.clean", f"{sys.executable} -I {FILTER}")
    git(repo, "config", "filter.harness-settings.required", "false")
    (repo / ".gitattributes").write_text("settings.json filter=harness-settings\n")
    (repo / ".gitignore").write_text("_usage/\n")
    (repo / "settings.json").write_text(BASE)
    git(repo, "add", ".gitattributes", ".gitignore")
    if track:
        git(repo, "add", "settings.json")
    git(repo, "commit", "-q", "-m", "init")
    return repo


def run(repo):
    r = subprocess.run(["bash", str(SCRIPT)], capture_output=True, text=True, env=dict(ENV, SETTINGS_REFRESH_REPO=str(repo)), check=False)
    assert r.returncode == 0 and r.stdout == "" and r.stderr == ""


def status(repo):
    return git(repo, "status", "--porcelain")


def size_changed(repo):
    (repo / "settings.json").write_text(WITH_MODEL)
    assert status(repo).strip() == "M settings.json"


def test_size_change_is_cleared_with_nothing_staged(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    run(repo)
    assert status(repo) == "" and git(repo, "diff", "--cached") == ""
    assert not (repo / "_usage/settings-refresh.lock").exists()
    assert "settings.json stat 갱신" in (repo / "_usage/maintenance.log").read_text()


def test_idempotent_second_call(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    run(repo)
    run(repo)
    assert status(repo) == "" and git(repo, "diff", "--cached") == ""
    assert (repo / "_usage/maintenance.log").read_text().count("stat 갱신") == 1


def test_real_change_stays_modified_and_unstaged(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "settings.json").write_text(REAL_CHANGE)
    run(repo)
    assert status(repo).strip() == "M settings.json"
    assert git(repo, "diff", "--cached") == ""


def test_staged_difference_is_left_alone(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "settings.json").write_text(REAL_CHANGE)
    git(repo, "add", "settings.json")
    cached = git(repo, "diff", "--cached")
    (repo / "settings.json").write_text(BASE)
    run(repo)
    assert git(repo, "diff", "--cached") == cached and "run-b" in cached


def test_staged_equal_to_worktree_is_not_touched(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "settings.json").write_text(REAL_CHANGE)
    git(repo, "add", "settings.json")
    cached = git(repo, "diff", "--cached")
    run(repo)
    assert git(repo, "diff", "--cached") == cached and "run-b" in cached
    assert not (repo / "_usage/maintenance.log").exists()


def test_index_lock_skips(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    (repo / ".git/index.lock").write_text("")
    run(repo)
    assert status(repo).strip() == "M settings.json"


def test_rebase_marker_skips(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    (repo / ".git/rebase-merge").mkdir()
    run(repo)
    assert status(repo).strip() == "M settings.json"


def test_merge_head_skips(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    (repo / ".git/MERGE_HEAD").write_text(git(repo, "rev-parse", "HEAD"))
    run(repo)
    assert status(repo).strip() == "M settings.json"


def test_untracked_settings_does_nothing(tmp_path):
    repo = make_repo(tmp_path, track=False)
    run(repo)
    assert status(repo).strip() == "?? settings.json"
    assert git(repo, "diff", "--cached") == ""


def test_not_a_git_repo_exits_zero(tmp_path):
    folder = tmp_path / "plain"
    folder.mkdir()
    (folder / "settings.json").write_text(BASE)
    run(folder)
    assert not (folder / "_usage").exists()


def test_fresh_lock_dir_skips_and_is_kept(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    (repo / "_usage/settings-refresh.lock").mkdir(parents=True)
    run(repo)
    assert status(repo).strip() == "M settings.json"
    assert (repo / "_usage/settings-refresh.lock").exists()


def test_stale_lock_dir_is_cleaned_then_refresh_runs(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    lock = repo / "_usage/settings-refresh.lock"
    lock.mkdir(parents=True)
    old = time.time() - 3600
    os.utime(lock, (old, old))
    run(repo)
    assert status(repo) == "" and not lock.exists()


def test_other_file_staged_is_not_touched(tmp_path):
    repo = make_repo(tmp_path)
    size_changed(repo)
    (repo / "other.txt").write_text("x\n")
    git(repo, "add", "other.txt")
    run(repo)
    assert git(repo, "diff", "--cached", "--name-only").split() == ["other.txt"]
    assert status(repo).split() == ["A", "other.txt"]
