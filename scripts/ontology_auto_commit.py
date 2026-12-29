"""ontology_auto_commit.py: commit the staged graphify-out/ changes only when every check holds.

Usage: python3 -I ~/.claude/scripts/ontology_auto_commit.py [--check]
  no argument  run the checks, then call ontology-commit.sh --apply in the same folder
  --check      run this file's checks only and change nothing (the index lock, the message file and changes
               made after staging are checked by ontology-commit.sh)
Checks, in order: staged graphify-out/ changes exist · the last known upstream is not ahead (no fetch) ·
the graph.json node count moved by 30% or less · the pre-commit hook (secret scan) is the same file as
scripts/ci-gate-commit.sh of the target repository and is executable.
With nothing staged, a changed tracked file under graphify-out/ is a stop (the nightly job may have held staging back).
Anything that cannot be determined is a stop. This file never commits, pushes, pulls, fetches or runs graphify itself.
Exit codes: 0 committed, checks passed (--check), or nothing staged and no tracked graphify-out/ file changed
  · 1 a check failed (AUTO: STOP)
  · 2 bad argument, or a test variable set without ONTOLOGY_COMMIT_TEST=1
  · after AUTO: OK without --check, the exit code of ontology-commit.sh.
Test variables: ONTOLOGY_COMMIT_REPO (read only with ONTOLOGY_COMMIT_TEST=1); ONTOLOGY_COMMIT_OVERSIGHT is passed on to the script.
Decision: 2026-12-28 user standing permission (the manager session commits without asking) ·
2026-12-29 the nightly job scripts/ontology-refresh.sh calls this file right after a successful finalize. Rules: rules-lazy/code-graph.md §7.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
COMMIT_SCRIPT = SCRIPT_DIR / "ontology-commit.sh"
REASON = "사용자 상시 허락(2026-12-28 매니저 세션 · 2026-12-29 밤 작업)"
PATHSPEC = "graphify-out/"
GRAPH = "graphify-out/graph.json"
GATE = "scripts/ci-gate-commit.sh"
# WHY: 2026-12-28 user-confirmed limit, the same 30% as the nightly expansion guard in scripts/ontology-pipeline.sh
MAX_CHANGE_PCT = 30
USAGE = "사용법: python3 -I ~/.claude/scripts/ontology_auto_commit.py [--check]"


class Unknown(Exception):
    pass


def git(repo, *args) -> bytes:
    r = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), *args], capture_output=True, check=False)
    if r.returncode != 0:
        why = " ".join(r.stderr.decode("utf-8", "replace").split())[:200]
        raise Unknown(f"git {args[0]} 실패(종료 {r.returncode}): {why}")
    return r.stdout


def check_remote(repo):
    ahead = int(git(repo, "rev-list", "--count", "HEAD..@{upstream}"))
    return ahead == 0, f"마지막으로 아는 원격이 앞선 커밋 {ahead}개"


def node_count(repo, rev: str) -> int:
    name = "HEAD" if rev else "스테이징"
    blob = git(repo, "cat-file", "blob", f"{rev}:{GRAPH}")
    try:
        nodes = json.loads(blob)["nodes"]
    except (ValueError, TypeError, KeyError, RecursionError) as e:
        raise Unknown(f"{name} graph.json 의 nodes 를 읽지 못함({type(e).__name__})") from e
    if not isinstance(nodes, list):
        raise Unknown(f"{name} graph.json 의 nodes 가 목록이 아님")
    return len(nodes)


def check_nodes(repo):
    old, new = node_count(repo, "HEAD"), node_count(repo, "")
    if old == 0:
        return False, f"HEAD 노드 0개(스테이징 {new}개)라 비율을 잴 수 없음"
    ok = abs(new - old) * 100 <= old * MAX_CHANGE_PCT
    return ok, f"노드 {old} → {new} ({(new - old) * 100 / old:+.1f}%, 한도 ±{MAX_CHANGE_PCT}%)"


def check_hook(repo):
    path = os.fsdecode(git(repo, "rev-parse", "--path-format=absolute", "--git-path", "hooks/pre-commit")).rstrip("\n")
    # WHY: an executable hook other than scripts/ci-gate-commit.sh would commit files without the secret scan (2026-12-28 review)
    try:
        same = os.path.samefile(path, Path(repo) / GATE)
    except OSError as e:
        return False, f"커밋 훅이 {GATE} 인지 알 수 없음({type(e).__name__}): {path}"
    if not same:
        return False, f"커밋 훅이 {GATE} 가 아님: {path}"
    if not os.access(path, os.X_OK):
        return False, f"커밋 훅 실행 불가: {path}"
    return True, f"커밋 훅이 {GATE} 임(실행 가능): {path}"


CHECKS = (("원격", check_remote), ("노드 수", check_nodes), ("비밀값 검사 훅", check_hook))


def main(argv: list) -> int:
    if argv not in ([], ["--check"]):
        print(USAGE, file=sys.stderr)
        return 2
    env = os.environ
    repo = SCRIPT_DIR.parent
    if env.get("ONTOLOGY_COMMIT_TEST") == "1":
        repo = env.get("ONTOLOGY_COMMIT_REPO") or repo
    elif env.get("ONTOLOGY_COMMIT_REPO") or env.get("ONTOLOGY_COMMIT_OVERSIGHT"):
        print("ONTOLOGY_COMMIT_REPO / ONTOLOGY_COMMIT_OVERSIGHT 는 ONTOLOGY_COMMIT_TEST=1 일 때만 읽습니다. 변수를 해제하십시오", file=sys.stderr)
        return 2
    try:
        staged = git(repo, "diff", "--cached", "--name-only", "--", PATHSPEC).splitlines()
        changed = [] if staged else git(repo, "diff", "--name-only", "--", PATHSPEC).splitlines()
    except Unknown as e:
        print(f"어긋남 · 스테이징: 알 수 없음: {e}")
        print("AUTO: STOP 스테이징")
        return 1
    if changed:
        print(f"어긋남 · 스테이징: 스테이징 없이 바뀐 파일 {len(changed)}건(밤 작업이 보류했을 수 있음, ontology-refresh.log 끝을 볼 것)")
        print("AUTO: STOP 스테이징")
        return 1
    if not staged:
        print(f"커밋할 것 없음 (스테이징된 {PATHSPEC} 변경 0건)")
        return 0
    print(f"맞음 · 스테이징: {PATHSPEC} 변경 {len(staged)}건")
    failed = []
    for name, check in CHECKS:
        try:
            ok, detail = check(repo)
        except Unknown as e:
            ok, detail = False, f"알 수 없음: {e}"
        print(f"{'맞음' if ok else '어긋남'} · {name}: {detail}")
        if not ok:
            failed.append(name)
    if failed:
        print(f"AUTO: STOP {', '.join(failed)}")
        return 1
    # WHY: the child shares stdout; unflushed check lines land after its output in a pipe (order asserted in scripts/tests/test_ontology_auto_commit.py)
    print("AUTO: OK", flush=True)
    if argv:
        return 0
    return subprocess.run(["bash", str(COMMIT_SCRIPT), "--apply", "--reason", REASON], check=False).returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
