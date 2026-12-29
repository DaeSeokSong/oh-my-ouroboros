"""ontology_auto_commit.py 시험 (2026-12-28): 임시 저장소와 로컬 bare 상류를 쓴다. 확인마다 그 조건 하나만 어긋난 시험이 있다."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "ontology_auto_commit.py"
BASE_ENV = dict(
    {k: v for k, v in os.environ.items() if not k.startswith("ONTOLOGY_COMMIT_")},
    GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t",
    GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null",
)


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=BASE_ENV, check=True).stdout


def graph(spec):
    if isinstance(spec, str):
        return spec
    return json.dumps({"nodes": [{"id": i} for i in range(spec)]})


def write_hook(path, rc=0, mode=0o755):
    path.write_text(f"#!/usr/bin/env bash\nexit {rc}\n")
    os.chmod(path, mode)


def gate(repo):
    return repo / "scripts/ci-gate-commit.sh"


def make_repo(tmp_path, old=100, new=110):
    up, repo = tmp_path / "up.git", tmp_path / "repo"
    subprocess.run(["git", "init", "-q", "--bare", str(up)], check=True, env=BASE_ENV)
    (repo / "graphify-out").mkdir(parents=True)
    git(repo, "init", "-q")
    (repo / ".gitignore").write_text("graphify-out/.commit-msg\n")
    (repo / "scripts").mkdir()
    write_hook(gate(repo))
    if old is not None:
        (repo / "graphify-out/graph.json").write_text(graph(old))
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "init")
    git(repo, "remote", "add", "origin", str(up))
    git(repo, "push", "-q", "-u", "origin", "HEAD")
    if new is not None:
        (repo / "graphify-out/graph.json").write_text(graph(new) + "\n")
        git(repo, "add", "graphify-out/")
    (repo / "graphify-out/.commit-msg").write_text("chore: test nightly\n")
    (repo / ".git/hooks/pre-commit").symlink_to(gate(repo))
    (tmp_path / "oversight_stub.sh").write_text('#!/usr/bin/env bash\nprintf "%s|" "$@" > "$STUB_LOG"\n')
    return repo


def run(repo, *args, env=None):
    tmp = repo.parent
    env = env if env is not None else dict(
        BASE_ENV, ONTOLOGY_COMMIT_TEST="1", ONTOLOGY_COMMIT_REPO=str(repo),
        ONTOLOGY_COMMIT_OVERSIGHT=str(tmp / "oversight_stub.sh"), STUB_LOG=str(tmp / "stub.log"))
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *args], check=False, capture_output=True, text=True, env=env)


def snapshot(repo):
    return git(repo, "rev-parse", "HEAD"), git(repo, "status", "--porcelain"), git(repo, "diff", "--cached", "--name-status")


def assert_stopped(repo, result, before, what):
    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stdout.splitlines()[-1] == f"AUTO: STOP {what}", result.stdout
    assert snapshot(repo) == before and not (repo.parent / "stub.log").exists()


def assert_committed(repo, result, before):
    assert result.returncode == 0, result.stdout + result.stderr
    assert "AUTO: OK" in result.stdout.splitlines()
    assert git(repo, "rev-parse", "HEAD~1") == before[0]
    assert git(repo, "show", "--name-only", "--format=", "HEAD").split() == ["graphify-out/graph.json"]
    assert (repo.parent / "stub.log").read_text().split("|")[2:4] == ["사용자 상시 허락(2026-12-28 매니저 세션 · 2026-12-29 밤 작업)", "main"]


def test_all_checks_pass_commits_once_and_signs(tmp_path):
    repo = make_repo(tmp_path)
    before = snapshot(repo)
    result = run(repo)
    assert_committed(repo, result, before)
    lines = result.stdout.splitlines()
    assert [ln.split(" · ")[0] for ln in lines[:lines.index("AUTO: OK")]] == ["맞음"] * 4
    assert lines.index("AUTO: OK") < next(i for i, ln in enumerate(lines) if ln.startswith("커밋 완료"))


def test_upstream_ahead_stops(tmp_path):
    repo = make_repo(tmp_path)
    other = tmp_path / "other"
    subprocess.run(["git", "clone", "-q", str(tmp_path / "up.git"), str(other)], check=True, env=BASE_ENV)
    (other / "x.txt").write_text("x\n")
    git(other, "add", "x.txt")
    git(other, "commit", "-q", "-m", "other")
    git(other, "push", "-q", "origin", "HEAD")
    git(repo, "fetch", "-q", "origin")
    before = snapshot(repo)
    result = run(repo)
    assert_stopped(repo, result, before, "원격")
    assert "앞선 커밋 1개" in result.stdout


def test_no_upstream_stops(tmp_path):
    repo = make_repo(tmp_path)
    git(repo, "branch", "--unset-upstream")
    before = snapshot(repo)
    result = run(repo)
    assert_stopped(repo, result, before, "원격")
    assert "알 수 없음: git rev-list 실패" in result.stdout


@pytest.mark.parametrize(("new", "ok"), [(130, True), (131, False), (70, True), (69, False)])
def test_node_count_boundary(tmp_path, new, ok):
    repo = make_repo(tmp_path, old=100, new=new)
    before = snapshot(repo)
    result = run(repo)
    if ok:
        assert_committed(repo, result, before)
    else:
        assert_stopped(repo, result, before, "노드 수")


@pytest.mark.parametrize(("old", "new", "why"), [
    (0, '{"nodes": [], "links": []}', "HEAD 노드 0개"),
    (100, "{broken", "스테이징 graph.json 의 nodes 를 읽지 못함"),
    ("{broken", 100, "HEAD graph.json 의 nodes 를 읽지 못함"),
    (100, "[1, 2]", "스테이징 graph.json 의 nodes 를 읽지 못함"),
    (100, json.dumps({"nodes": {str(i): i for i in range(100)}}), "스테이징 graph.json 의 nodes 가 목록이 아님"),
    (100, '{"links": []}', "스테이징 graph.json 의 nodes 를 읽지 못함"),
    (None, 100, "git cat-file 실패"),
])
def test_unreadable_or_zero_node_count_stops(tmp_path, old, new, why):
    repo = make_repo(tmp_path, old=old, new=new)
    before = snapshot(repo)
    result = run(repo)
    assert_stopped(repo, result, before, "노드 수")
    assert why in result.stdout


@pytest.mark.parametrize(("state", "why"), [
    ("missing", "알 수 없음(FileNotFoundError)"),
    ("dangling_link", "알 수 없음(FileNotFoundError)"),
    ("gate_missing", "알 수 없음(FileNotFoundError)"),
    ("same_content_copy", "scripts/ci-gate-commit.sh 가 아님"),
    ("exit_0_hook", "scripts/ci-gate-commit.sh 가 아님"),
    ("link_to_same_content_copy", "scripts/ci-gate-commit.sh 가 아님"),
    ("not_executable", "실행 불가"),
])
def test_unusable_pre_commit_hook_stops(tmp_path, state, why):
    repo = make_repo(tmp_path)
    hook = repo / ".git/hooks/pre-commit"
    other = tmp_path / "hook_target.sh"
    if state == "not_executable":
        os.chmod(gate(repo), 0o644)
    elif state == "gate_missing":
        hook.unlink()
        write_hook(hook)
        gate(repo).unlink()
    else:
        hook.unlink()
        if state == "dangling_link":
            hook.symlink_to(other)
        elif state == "same_content_copy":
            write_hook(hook)
        elif state == "exit_0_hook":
            hook.write_text("exit 0\n")
            os.chmod(hook, 0o755)
        elif state == "link_to_same_content_copy":
            write_hook(other)
            hook.symlink_to(other)
    before = snapshot(repo)
    result = run(repo)
    assert_stopped(repo, result, before, "비밀값 검사 훅")
    assert why in result.stdout, result.stdout


def test_link_to_executable_hook_passes(tmp_path):
    # REF: 실제 훅은 .git/hooks/pre-commit -> ~/.claude/scripts/ci-gate-commit.sh 이고 ~/.claude 는 저장소로 가는 링크다(2026-12-28 확인).
    repo = make_repo(tmp_path)
    (tmp_path / "home_link").symlink_to(repo, target_is_directory=True)
    hook = repo / ".git/hooks/pre-commit"
    hook.unlink()
    hook.symlink_to(tmp_path / "home_link/scripts/ci-gate-commit.sh")
    before = snapshot(repo)
    result = run(repo)
    assert_committed(repo, result, before)
    assert "커밋 훅이 scripts/ci-gate-commit.sh 임" in result.stdout


def test_failing_hook_leaves_staging_and_passes_exit_code_then_reruns(tmp_path):
    repo = make_repo(tmp_path)
    write_hook(gate(repo), rc=1)
    before = snapshot(repo)
    for _ in range(2):
        result = run(repo)
        assert result.returncode == 1 and "AUTO: OK" in result.stdout, result.stdout
        assert snapshot(repo) == before and not (tmp_path / "stub.log").exists()
    write_hook(gate(repo))
    assert_committed(repo, run(repo), before)
    again = run(repo)
    assert again.returncode == 0 and "커밋할 것 없음" in again.stdout


def test_commit_script_exit_code_is_passed_through(tmp_path):
    repo = make_repo(tmp_path)
    (repo / "graphify-out/.commit-msg").unlink()
    before = snapshot(repo)
    result = run(repo)
    assert result.returncode == 4 and "AUTO: OK" in result.stdout, result.stdout + result.stderr
    assert snapshot(repo) == before


def test_nothing_staged_exits_0_without_calling_the_script(tmp_path):
    repo = make_repo(tmp_path, new=None)
    (repo / "graphify-out/.commit-msg").unlink()
    before = snapshot(repo)
    result = run(repo)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.startswith("커밋할 것 없음") and "AUTO:" not in result.stdout
    assert snapshot(repo) == before


@pytest.mark.parametrize("args", [(), ("--check",)])
def test_changed_but_unstaged_graph_stops(tmp_path, args):
    repo = make_repo(tmp_path, new=None)
    (repo / "graphify-out/graph.json").write_text(graph(101))
    before = snapshot(repo)
    result = run(repo, *args)
    assert_stopped(repo, result, before, "스테이징")
    assert "스테이징 없이 바뀐 파일 1건(밤 작업이 보류했을 수 있음, ontology-refresh.log 끝을 볼 것)" in result.stdout


@pytest.mark.parametrize("state", ["untracked_only", "same_content_new_mtime", "change_outside_graphify_out"])
def test_nothing_staged_and_no_tracked_change_exits_0(tmp_path, state):
    repo = make_repo(tmp_path, new=None)
    if state == "untracked_only":
        (repo / "graphify-out/new.md").write_text("n\n")
    elif state == "same_content_new_mtime":
        os.utime(repo / "graphify-out/graph.json", (1, 1))
    else:
        gate(repo).write_text("#!/usr/bin/env bash\nexit 0\n# changed\n")
    result = run(repo)
    assert result.returncode == 0 and result.stdout.startswith("커밋할 것 없음"), result.stdout + result.stderr


def test_failing_unstaged_lookup_stops(tmp_path):
    repo = make_repo(tmp_path, new=None)
    shim = tmp_path / "bin/git"
    shim.parent.mkdir()
    shim.write_text('#!/usr/bin/env bash\ncase " $* " in *" diff --name-only "*) echo "fatal: shim" >&2; exit 128 ;; esac\n'
                    f'exec {shutil.which("git")} "$@"\n')
    os.chmod(shim, 0o755)
    env = dict(BASE_ENV, ONTOLOGY_COMMIT_TEST="1", ONTOLOGY_COMMIT_REPO=str(repo), PATH=f"{shim.parent}{os.pathsep}{BASE_ENV['PATH']}")
    result = run(repo, env=env)
    assert result.returncode == 1 and result.stdout.splitlines()[-1] == "AUTO: STOP 스테이징", result.stdout + result.stderr
    assert "알 수 없음: git diff 실패(종료 128): fatal: shim" in result.stdout


def test_not_a_repository_stops(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    result = run(plain)
    assert result.returncode == 1 and result.stdout.splitlines()[-1] == "AUTO: STOP 스테이징", result.stdout + result.stderr


def test_check_changes_nothing(tmp_path):
    repo = make_repo(tmp_path)
    before = snapshot(repo)
    result = run(repo, "--check")
    assert result.returncode == 0 and result.stdout.splitlines()[-1] == "AUTO: OK", result.stdout + result.stderr
    assert snapshot(repo) == before and not (tmp_path / "stub.log").exists()


def test_check_reports_every_failed_check(tmp_path):
    repo = make_repo(tmp_path, new=200)
    (repo / ".git/hooks/pre-commit").unlink()
    git(repo, "branch", "--unset-upstream")
    before = snapshot(repo)
    assert_stopped(repo, run(repo, "--check"), before, "원격, 노드 수, 비밀값 검사 훅")


@pytest.mark.parametrize("args", [("--apply",), ("--check", "x"), ("-h",), ("",)])
def test_unknown_argument_exits_2(tmp_path, args):
    repo = make_repo(tmp_path)
    before = snapshot(repo)
    result = run(repo, *args)
    assert result.returncode == 2 and "사용법" in result.stderr
    assert snapshot(repo) == before


@pytest.mark.parametrize("var", ["ONTOLOGY_COMMIT_REPO", "ONTOLOGY_COMMIT_OVERSIGHT"])
def test_env_without_test_marker_exits_2(tmp_path, var):
    repo = make_repo(tmp_path)
    before = snapshot(repo)
    # NEVER: 여기서 --check 를 빼지 않는다. 표지 검사가 깨진 판은 실제 하네스 저장소를 커밋한다.
    result = run(repo, "--check", env=dict(BASE_ENV, **{var: str(repo)}))
    assert result.returncode == 2 and "ONTOLOGY_COMMIT_TEST" in result.stderr, result.stdout
    assert snapshot(repo) == before
