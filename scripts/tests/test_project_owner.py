"""project_owner.py 와 그것을 쓰는 두 훅(scope-gate.sh · git_guard_ext.py)의 시험.

실행: uv run -q --offline --no-project --with pytest python -m pytest scripts/tests/test_project_owner.py -q -p no:cacheprovider
격리: 임시 HOME 아래의 표 · 세션 파일 · 저장소만 쓴다. 실제 ~/.claude 는 읽지 않는다.
세션: A 는 PA, B 는 PB, [Harness] Manager 는 임시 하네스 폴더를 맡고, D 는 폴더 없는 줄만 있고, N 은 표에 없다.
git 통과 사례는 표를 치웠을 때의 훅 출력과 글자까지 같은지로 보고(표가 없으면 고치기 전과 같은 판정이다), Write 통과 사례는 출력이 비었는지로 본다.
REF: intent/2026-12-28-other-project-write-guard.md
"""
import importlib.util
import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
MGR = "[Harness] Manager"
NAMES = {"A": "[Proj] A", "B": "[Proj] B", "D": "[Data] D", "N": "새 세션", "M": MGR}
ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], check=True, capture_output=True, env=ENV)


def make_repo(folder):
    folder.mkdir(parents=True, exist_ok=True)
    git(folder, "init", "-q")
    git(folder, "commit", "-q", "--allow-empty", "-m", "init")
    return folder


def write_session(home, fname, **fields):
    stat = Path(f"/proc/{os.getpid()}/stat").read_text()
    base = {"pid": os.getpid(), "sessionId": "", "cwd": "/x", "startedAt": 1, "procStart": stat.rsplit(") ", 1)[1].split()[19],
            "version": "2.1.0", "kind": "interactive", "name": "", "nameSource": "user", "status": "busy", "updatedAt": 2}
    (home / ".claude/sessions" / f"{fname}.json").write_text(json.dumps({**base, **fields}, ensure_ascii=False), encoding="utf-8")


def make_home(folder, table):
    for d in ("sessions", "config", "scope", "jobs", "scripts"):
        (folder / ".claude" / d).mkdir(parents=True)
    make_repo(folder / ".claude")
    for key, name in NAMES.items():
        write_session(folder, key, sessionId=f"sid-{key}", name=name)
    (folder / ".claude/sessions/A.key").write_text("not json")
    if table is not None:
        (folder / ".claude/config/session-projects.txt").write_text(table, encoding="utf-8")
    return folder


@pytest.fixture(scope="module")
def w(tmp_path_factory):
    root = tmp_path_factory.mktemp("owner")
    pa, pb, other, free = (make_repo(root / n) for n in ("PA", "PB", "PB-other", "free"))
    home = root / "home"
    make_home(home, f"# 세션 | 폴더\n\n{NAMES['A']} | {pa}\n{NAMES['B']} | {pb}\n{NAMES['D']}\n{MGR} | {home}/.claude\n")
    for d in (pa / "sub", pb / "sub", root / "plain"):
        d.mkdir()
    wt = {"a_out": (pa, root / "wt-a"), "b_out": (pb, root / "wt-b"), "a_in_b": (pa, pb / "wt-a"), "b_in_a": (pb, pa / "wt-b"),
          "a_in_h": (pa, home / ".claude/jobs/wt-a")}
    for key, (repo, place) in wt.items():
        git(repo, "worktree", "add", "-q", "-b", key, str(place))
    (root / "link").symlink_to(pb)
    (pb / "to-a").symlink_to(pa / "sub")
    (home / "b-link").symlink_to(pb)
    (home / ".claude/scripts/pb-link").symlink_to(pb)
    return SimpleNamespace(root=root, home=home, pa=pa, pb=pb, other=other, free=free, link=root / "link", h=home / ".claude",
                           table=home / ".claude/config/session-projects.txt", **{k: p for k, (_, p) in wt.items()})


def hook(argv, home, payload, timeout=60):
    env = dict(ENV, HOME=str(home), SCOPE_ALLOW_FILE="/nonexistent", SCOPE_ALLOW_LOCAL_FILE="/nonexistent")
    r = subprocess.run([str(a) for a in argv], input=json.dumps(payload), check=False, capture_output=True, text=True, env=env, timeout=timeout)
    return r.returncode, r.stdout, r.stderr


def without_table(w, call):
    """WHY: the verdict before this change equals the verdict with no table (2026-12-28 intent, 기준 3), so it is the reference."""
    hidden = w.table.with_suffix(".off")
    w.table.rename(hidden)
    try:
        return call()
    finally:
        hidden.rename(w.table)


def scope(w, who, target, cwd, scripts=SCRIPTS, **extra):
    payload = {"session_id": f"sid-{who}", "cwd": str(cwd), "tool_name": "Write", "tool_input": {"file_path": str(target)}, **extra}
    return hook(["bash", scripts / "scope-gate.sh"], w.home, payload)


def bash_payload(who, cmd, cwd, **extra):
    return {"session_id": f"sid-{who}", "cwd": str(cwd), "tool_name": "Bash", "tool_input": {"command": cmd}, **extra}


def ext(w, who, cmd, cwd, scripts=SCRIPTS, args=(), **extra):
    return hook(["python3", "-I", scripts / "git_guard_ext.py", *args], w.home, bash_payload(who, cmd, cwd, **extra))


def chain(w, who, cmd, cwd, scripts=SCRIPTS, **extra):
    return hook(["bash", scripts / "git-guardrails.sh"], w.home, bash_payload(who, cmd, cwd, **extra))


def assert_owned(result, owner):
    rc, out, err = result
    assert rc == 0, err
    data = json.loads(out)
    text = data.get("reason") or data["hookSpecificOutput"]["permissionDecisionReason"]
    assert data.get("decision") == "block" or data["hookSpecificOutput"]["permissionDecision"] == "deny"
    ending = ["읽기는 됩니다"] if "reason" in data else ["읽기는 됨", "고침) — 사용자 직접 실행 원칙"]
    for part in (f"«{owner}»", *ending, "메시지로 알리거나", "보고에 적어 사용자에게", "하네스 매니저", "config/session-projects.txt"):
        assert part in text, text
    assert "\n" not in text


SCOPE_DENY = [
    ("A→PB, cwd=PB", "A", "{pb}/x.py", "{pb}", "B"),
    ("A→PB 하위 새 폴더", "A", "{pb}/new/deep/x.py", "{pb}", "B"),
    ("A→PB worktree", "A", "{b_out}/x.py", "{b_out}", "B"),
    ("A→PA 안에 놓인 PB worktree", "A", "{b_in_a}/x.py", "{b_in_a}", "B"),
    ("D→PA", "D", "{pa}/x.py", "{pa}", "A"),
    ("A→링크를 거친 PB", "A", "{link}/x.py", "{link}", "B"),
    ("A→하네스 jobs, cwd=하네스", "A", "{h}/jobs/j1/x.py", "{h}", "M"),
    ("매니저→PB", "M", "{pb}/x.py", "{pb}", "B"),
    ("매니저→하네스 안 링크를 거친 PB", "M", "{h}/scripts/pb-link/x.py", "{h}", "B"),
]
SCOPE_PASS = [
    ("A→PA", "A", "{pa}/x.py", "{pa}"),
    ("B→PB", "B", "{pb}/x.py", "{pb}"),
    ("A→PA worktree", "A", "{a_out}/x.py", "{a_out}"),
    ("A→PB 안에 놓인 PA worktree", "A", "{a_in_b}/x.py", "{a_in_b}"),
    ("A→하네스 안에 놓인 PA worktree", "A", "{a_in_h}/x.py", "{a_in_h}"),
    ("N→PA", "N", "{pa}/x.py", "{pa}"),
    ("N→PB", "N", "{pb}/x.py", "{pb}"),
    ("A→표에 없는 저장소", "A", "{free}/x.py", "{free}"),
    ("A→PB-other", "A", "{other}/x.py", "{other}"),
    ("A→저장소 아닌 폴더", "A", "{root}/plain/x.py", "{pa}"),
    ("매니저→하네스", "M", "{h}/scripts/x.sh", "{h}"),
    ("매니저→하네스 jobs", "M", "{h}/jobs/x.py", "{h}"),
    *[(f"A→공용 {rel}", "A", "{h}/" + rel, "{pa}") for rel in
      ("projects/-x/memory/MEMORY.md", "knowledge/p/n.md", "doc-formats/p/f.md", ".scratch/j/x.py", "_evolve/quiz/q.md", "scope/sid-A.json")],
]


@pytest.mark.parametrize("extra", [{}, {"agent_id": "a1", "agent_type": "coder"}], ids=["main", "subagent"])
@pytest.mark.parametrize("case", SCOPE_DENY, ids=lambda c: c[0])
def test_scope_gate_blocks_foreign_project(w, case, extra):
    _, who, target, cwd, owner = case
    target, cwd = target.format(**vars(w)), cwd.format(**vars(w))
    assert_owned(scope(w, who, target, cwd, **extra), NAMES[owner])
    assert without_table(w, lambda: scope(w, who, target, cwd, **extra))[:2] == (0, "")


@pytest.mark.parametrize("extra", [{}, {"agent_id": "a1", "agent_type": "coder"}], ids=["main", "subagent"])
@pytest.mark.parametrize("case", SCOPE_PASS, ids=lambda c: c[0])
def test_scope_gate_keeps_passing(w, case, extra):
    _, who, target, cwd = case
    assert scope(w, who, target.format(**vars(w)), cwd.format(**vars(w)), **extra)[:2] == (0, "")


def test_scope_gate_keeps_old_block_text(w):
    for who, target, cwd, word in (("A", w.pb / "x.py", w.pa, "프로젝트 경계"), ("A", w.h / "scripts/x.sh", w.h, "매니저 전용"),
                                   ("M", w.h / "sessions/x.json", w.h, "세션 등록 파일"), ("A", w.pb / "x.py", w.root, "저장소 밖")):
        now = scope(w, who, target, cwd)
        assert word in now[1] + now[2]
        assert now == without_table(w, lambda a=(who, target, cwd): scope(w, *a))


def test_scope_gate_with_registered_scope(w):
    reg = w.h / "scope/sid-A.json"
    reg.write_text(json.dumps({"scope": [{"path": str(w.pa / "x.py")}, {"path": str(w.pb / "x.py")}]}))
    try:
        assert_owned(scope(w, "A", w.pb / "x.py", w.pb), NAMES["B"])
        assert scope(w, "A", w.pa / "x.py", w.pa)[:2] == (0, "")
        for target, cwd in ((w.pb / "y.py", w.pb), (w.pa / "y.py", w.pa)):
            assert "is not in the registered scope" in scope(w, "A", target, cwd)[1]
    finally:
        reg.unlink()


def test_scope_gate_without_scope_folder(w):
    (w.h / "scope").rename(w.h / "scope-off")
    try:
        assert_owned(scope(w, "A", w.pb / "x.py", w.pb), NAMES["B"])
        assert scope(w, "A", w.pa / "x.py", w.pa)[:2] == (0, "")
    finally:
        (w.h / "scope-off").rename(w.h / "scope")


COMMIT_DENY = [
    ("git commit", "{pb}"),
    ("git commit -m x -- a.txt", "{pb}/sub"),
    ("git -C {pb} commit", "{pa}"),
    ("git -C {pb} -c user.name=x commit", "{pa}"),
    ("git --no-pager -C {pb} commit -q -F m", "{pa}"),
    ('git -C "{pb}" commit', "{pa}"),
    ("git -C {root} -C PB commit", "{pa}"),
    ("git -C ../PB commit", "{pa}"),
    ("git -C {link} commit", "{pa}"),
    ("/usr/bin/git -C {pb} commit", "{pa}"),
    ("GIT_AUTHOR_DATE=x git commit", "{pb}"),
    ("cd {pb} && git commit", "{pa}"),
    ('cd "{pb}" && git commit', "{pa}"),
    ("cd ../PB && git commit", "{pa}"),
    ("cd {pb}; git add a && git commit -F m", "{pa}"),
    ("cd {pb}\ngit add a\ngit commit -F m", "{pa}"),
    ("cd {pb} &&\n  git commit -F m", "{pa}"),
    ("cd {pb} && git commit -F m 2>&1 | tail -3", "{pa}"),
    ("cd {pb} && ls || git commit", "{pa}"),
    ("cd {pb} && if test -d x; then\ngit commit\nfi", "{pa}"),
    ("cd {pb} && (git add a; git commit)", "{pa}"),
    ("cd ~/b-link && git commit", "{pa}"),
    ("# note\ngit commit", "{pb}"),
    ("cd {pb}\n# note\ngit commit", "{pa}"),
    ("# commit\ngit -C {pb} commit -m x", "{pa}"),
    ("# commit\ngit add -- a && git commit -q -F m.txt -- a", "{pb}"),
    ("cd {pb} && git add a\n# now commit\ngit commit -m x", "{pa}"),
    ("git add -- a  # stage\ngit commit -m x", "{pb}"),
    ('echo "### status"; git commit -m x', "{pb}"),
    ("# don't\ncd {pb}\n# can't\ngit commit -m x", "{pa}"),
    ("cd {pb} && git log a#b && git commit -m x", "{pa}"),
    ('cd {pb} && git commit -m "$(date)"', "{pa}"),
    ("cd {pb} && git commit -m x\r\n", "{pa}"),
    ("cd {pb} && git commit -m x |& tail -1", "{pa}"),
    ("cd {pb} && git commit -m x &>log", "{pa}"),
    ("echo a\\\\ #b; cd {pa}\ngit commit -m x", "{pb}"),
    ("for i in 1; do\ngit commit\ndone", "{pb}"),
    ("git commit", "{b_out}"),
    ("git commit", "{b_in_a}"),
    ("git -C {b_out} commit", "{pa}"),
    ("cd {b_out} && git commit", "{pa}"),
    ("git status\ngit commit -m x", "{pb}"),
    ("\n cd {pb} && git commit", "{pa}"),
    ("cd {pb} && git commit -m 'fix\n\n#123'", "{pa}"),
    ('git commit -m "fix\n# 123\n  # more" -- a.txt', "{pb}"),
    ("git -C {pa} commit -m a && git -C {pb} commit -m b", "{pa}"),
    ("git -C {pb} commit -m b && git -C {pa} commit -m a", "{pa}"),
    ("git -C {pb} commit -m b; for i in 1; do ls; done", "{pa}"),
    ("git commit -m '#12 fix' && ls", "{pb}"),
    ("git commit -F - <<< x", "{pb}"),
    ("echo m | git commit -F -", "{pb}"),
    ("cd sub && git commit", "{pb}"),
    ("cd {pb}/sub/.. && git commit", "{pa}"),
    ('git log -m "cd ..; x"; git commit', "{pb}"),
]
COMMIT_PASS = [
    ("git commit", "{pa}"),
    ("git -C {pa} commit", "{pa}"),
    ("git -C {pa} commit", "{pb}"),
    ("git commit", "{a_out}"),
    ("git commit", "{a_in_b}"),
    ("git commit", "{free}"),
    ("git commit", "{other}"),
    ("cd {pa} && git commit", "{pb}"),
    ("cd {pb} && git log; cd {pa} && git commit", "{pa}"),
    ("cd {pb} && git log; cd {pa} && git commit", "{pb}"),
    ("(cd {pb} && git log); git commit", "{pa}"),
    ("cd {pb} && git log\ngit -C {pa} commit", "{pa}"),
    ('cd "$X" && git commit', "{pa}"),
    ('cd "$X" && git commit', "{pb}"),
    ('git -C "$X" commit', "{pa}"),
    ("git --git-dir={pb}/.git commit", "{pa}"),
    ("git -C {pb} add a", "{pa}"),
    ("git add a", "{pb}"),
    ("git -C {pb} switch main", "{pa}"),
    ("git -C {pb} checkout -b new", "{pa}"),
    ("git -C {pb} branch new", "{pa}"),
    ("git -C {pb} tag v1", "{pa}"),
    ("git -C {pb} merge main", "{pa}"),
    ("git -C {pb} cherry-pick abc", "{pa}"),
    ("git -C {pb} commit-tree abc", "{pa}"),
    ("git -C {pb} log --grep commit", "{pa}"),
    ("git -C {pb} log -1 -- commit", "{pa}"),
    ("git diff; git show HEAD; git log; git status", "{pb}"),
    ("git -C {pb} commit --dry-run", "{pa}"),
    ("git commit --help", "{pb}"),
    ("echo git -C {pb} commit", "{pa}"),
    ('git -C {pa} commit -m "cd {pb} && git commit"', "{pa}"),
    ('git commit -m "cd {pb} && git commit"', "{pa}"),
    ("# cd {pb} && git commit\ngit commit -m x", "{pa}"),
    ("ls # git -C {pb} commit; git -C {pb} commit", "{pa}"),
    ("ls # x; git commit", "{pb}"),
    ("echo $(date) git commit", "{pb}"),
    ("a=(git commit)", "{pb}"),
    ("cd {pb} | git commit", "{pa}"),
    ("ls | cd {pb}; git commit", "{pa}"),
    ("cd {pb} & git commit", "{pa}"),
    ("cd {pb} && git log & git commit", "{pa}"),
    ("cd {pb} && sleep 1 &\n>log echo hi\ngit commit -m x", "{pa}"),
    ("cd {pb} && sleep 1 &</dev/null\ngit commit -m x", "{pa}"),
    ("test -d x && cd {pb}; git commit", "{pa}"),
    ("cd {pb} || git commit", "{pa}"),
    ("cd {pb} || exit 1; git commit", "{pa}"),
    ("(cd {pa} && git commit)", "{pb}"),
    ("cd {pa} 2>/dev/null; git commit", "{pb}"),
    ("diff <(ls) git commit", "{pb}"),
    ("cd {pb} ';'\ngit commit", "{pa}"),
    ("git --help commit", "{pb}"),
    ("ls || cd {pb}; git commit", "{pa}"),
    ("if test -d x; then\ncd {pb}\nfi\ngit commit", "{pa}"),
    ("builtin cd {pa}; git commit", "{pb}"),
    ("pushd {pa}; git commit", "{pb}"),
    ("popd; git commit", "{pb}"),
    ("eval 'cd {pa}'; git commit", "{pb}"),
    (". ./env.sh; git commit", "{pb}"),
    ("cd {pb}/missing; git commit", "{pa}"),
    ("cd -; git commit", "{pb}"),
    ("cd; git commit", "{pb}"),
    ("cd {root}/P[B] && git commit", "{pa}"),
    ("CDPATH={root}; cd sub && git commit", "{pb}"),
    ("`ls; cd {pb}; ls`; git commit", "{pa}"),
    ("env -C {pa} git commit", "{pb}"),
    ("bash -c 'cd {pb} && git commit'", "{pa}"),
    ("echo 'a\n# b'\ncd {pa}\necho 'c\n# d'\ngit commit -F m", "{pb}"),
    ("echo 'a\n# b'; cd {pa}; echo 'c\nd'\ngit commit -F m", "{pb}"),
    ("echo 'a\n# b'\necho '\ngit -C {pb} commit -m x\n'\necho 'c\n# d'\ngit commit -F m", "{pa}"),
    *[(f"echo a{x}#b; cd {{pa}}\ngit commit -m x", "{pb}") for x in ("\\ ", "\\;", "\\(", "\\&", "\u3000", "\u00a0", "\f")],
    ("cd {pb}\r\ngit commit -m x", "{pa}"),
    ("git commit -m '#12 fix' --dry-run", "{pb}"),
    ('cd "$X" && git -C {pb} commit', "{pa}"),
    ('echo "$(echo "it\'s")"; cd {pa}; echo "$(echo "it\'s")"; git commit -F m', "{pb}"),
    ("echo $'don\\'t'; cd {pa}; echo 'it'\\''s'; git commit -F m", "{pb}"),
    ('git commit -m "$(printf "%s" "fix; git -C {pb} commit -m x")"', "{pa}"),
    ('echo "${x:-"it\'s"}"; cd {pa}; echo "${x:-"it\'s"}"; git commit -F m', "{pb}"),
    ('cd "$(printf "%s" "x; git -C {pb} commit -m x")"; git commit -m x', "{pa}"),
    ('cd "${x:-"y; git -C {pb} commit -m x"}"; git commit -m x', "{pa}"),
    ("# don't\ncd {pa}\n# can't\ngit commit", "{pb}"),
    ("git log # don't\ncd {pa}\n# can't\ngit commit", "{pb}"),
    ("git -C {pb}/to-a/.. commit", "{pa}"),
    ("ls || cd {pb} && git commit", "{pa}"),
    ("x=`ls; cd {pb}; ls`; git commit", "{pa}"),
    ("noglob cd {pa}; git commit", "{pb}"),
    ("sudo git -C {pa} commit; time cd {pa}; git commit", "{pb}"),
    ("test -d x && cd {pb} && (ls)\ngit commit", "{pa}"),
    ("x=`ls; cd {pb}; echo a`; git commit", "{pa}"),
    ("cd {pa} && cd {pb}; git commit", "{pa}"),
    ("cd {pb} && cd {pa} && git commit", "{pb}"),
    ("sudo -u x git -C {pb} commit", "{pa}"),
    ("ssh host git commit", "{pb}"),
]


def fill(w, case):
    names = {k: str(v) for k, v in vars(w).items()}
    out = []
    for text in case:
        for k, v in names.items():
            text = text.replace("{" + k + "}", v)
        out.append(text)
    return out


@pytest.mark.parametrize("case", COMMIT_DENY, ids=lambda c: f"{c[0]} @{c[1]}")
def test_commit_blocked_in_foreign_project(w, case):
    cmd, cwd = fill(w, case)
    assert_owned(ext(w, "A", cmd, cwd), NAMES["B"])
    assert ext(w, "N", cmd, cwd) == (0, "", "")
    assert ext(w, "A", cmd, cwd, args=("--approved",)) == (0, "", "")
    assert without_table(w, lambda: ext(w, "A", cmd, cwd)) == (0, "", "")


@pytest.mark.parametrize("case", COMMIT_PASS, ids=lambda c: f"{c[0]} @{c[1]}")
def test_commit_and_other_git_verdict_unchanged(w, case):
    cmd, cwd = fill(w, case)
    assert ext(w, "A", cmd, cwd) == without_table(w, lambda: ext(w, "A", cmd, cwd))


def test_text_that_does_not_run_gives_no_folder(w):
    spec = importlib.util.spec_from_file_location("git_guard_ext", SCRIPTS / "git_guard_ext.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pa, foreign = str(w.pa), f"git -C {w.pb} commit"
    for cmd in (f"# {foreign}", f"  # x; {foreign}\nls", f"ls # x; {foreign}",
                f'cd "$(printf "%s" "x; {foreign}")"; git commit', f'cd "${{x:-"y; {foreign}"}}"; git commit', f'echo "$(echo "it\'s")"; cd {pa}; echo "$(echo "it\'s")"; {foreign}',
                f"echo `date`; {foreign}", f"echo '; {foreign}'", f'echo "\n{foreign}\n"', f"a=({foreign})", f"echo $(ls) {foreign}", f"echo {foreign}"):
        assert mod.commit_folders(cmd, pa) == [], cmd
    assert mod.commit_folders(f"git commit -F - <<< x; {foreign}", pa) == [pa, str(w.pb)]
    assert mod.commit_folders("echo it\\'s # don't\ngit commit -m x", pa) == [pa]


def test_heredoc_with_git_never_reaches_rule_13(w):
    """WHY: commit_folders reads a heredoc body as commands, rule 8 of scripts/git_guard_ext.py has to deny it first, approved or not."""
    for head in ("cat <<'EOF'", "cat <<-EOF > f", "cat <<EOF | cat", "x=$(cat <<EOF", "git commit -F - <<EOF"):
        for args in ((), ("--approved",)):
            assert "heredoc(<<) 을 함께 쓰지 않습니다" in ext(w, "A", f"{head}\ngit -C {w.pb} commit\nEOF", w.pa, args=args)[1], head


def test_relative_cd_with_cdpath_in_environment_is_not_followed(w, monkeypatch):
    assert_owned(ext(w, "A", "cd sub && git commit", w.pb), NAMES["B"])
    monkeypatch.setitem(ENV, "CDPATH", str(w.pa))
    assert ext(w, "A", "cd sub && git commit", w.pb) == (0, "", "")


def test_block_text_offers_the_approval_marker(w):
    assert "첫 줄 '# APPROVED'로 재실행" in ext(w, "A", "git commit", w.pb)[1]


def test_commit_through_whole_git_hook(w):
    assert_owned(chain(w, "A", "git commit -m x", w.pb), NAMES["B"])
    assert_owned(chain(w, "A", f"git -C {w.pb} commit -m x", w.pa), NAMES["B"])
    assert_owned(chain(w, "A", f"cd {w.pb} && git commit -m x", w.pa, agent_id="a1", agent_type="gitops"), NAMES["B"])
    assert_owned(chain(w, "D", "git commit -m x", w.pa), NAMES["A"])
    assert_owned(chain(w, "A", "git commit -m x", w.h), MGR)
    for who, cmd, cwd in (("A", "git commit -m x", w.pa), ("N", "git commit -m x", w.pb), ("M", "git commit -m x", w.h),
                          ("A", f"# APPROVED «커밋해 주세요»\ngit -C {w.pb} commit -m x", w.pa)):
        assert chain(w, who, cmd, cwd) == (0, "", "")


def test_hook_input_without_session_id_passes(w):
    for sid in ({}, {"session_id": ""}, {"session_id": 3}, {"session_id": None}):
        p = {**bash_payload("A", "git commit -m x", w.pb), "session_id": "", **sid}
        assert hook(["python3", "-I", SCRIPTS / "git_guard_ext.py"], w.home, p) == (0, "", "")
    p = {"cwd": str(w.pb), "tool_input": {"file_path": f"{w.pb}/x.py"}}
    now = hook(["bash", SCRIPTS / "scope-gate.sh"], w.home, p)
    assert now == without_table(w, lambda: hook(["bash", SCRIPTS / "scope-gate.sh"], w.home, p))
    assert "session_id 가 없어" in now[2]


def test_git_check_running_out_of_time_passes(w, tmp_path, monkeypatch):
    """WHY: git_guard_ext.py exits 124 (deny) at its 6 s limit, the new rule must turn that into a pass. A `timeout` that hangs reaches the limit."""
    stub = tmp_path / "timeout"
    stub.write_text("#!/bin/sh\nexec sleep 9\n")
    stub.chmod(0o755)
    monkeypatch.setitem(ENV, "PATH", f"{tmp_path}:{ENV['PATH']}")
    assert ext(w, "A", "git commit -m x", w.pb) == (0, "", "")


def test_older_git_denials_keep_their_text(w):
    sub = {"agent_id": "a1", "agent_type": "coder"}
    for cmd, extra, word in (("git commit -m x", sub, "서브 에이전트는 커밋하지 않습니다"), ("git commit -n -m x", {}, "--no-verify"),
                             ("git commit -m x && git push", {}, "git push"), ("git commit $X", {}, "셸 확장"),
                             (f"git --git-dir={w.pb}/.git commit", {}, "저장소 위치 지정"), ('git -C "$X" commit', {}, "전역 옵션의 셸 확장")):
        now = chain(w, "A", cmd, w.pb, **extra)
        assert word in now[1]
        assert now == without_table(w, lambda a=(cmd, extra): chain(w, "A", a[0], w.pb, **a[1]))


@pytest.fixture
def judge(tmp_path, monkeypatch):
    spec = importlib.util.spec_from_file_location("project_owner", SCRIPTS / "project_owner.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    x, y = tmp_path / "x", tmp_path / "x/y"
    y.mkdir(parents=True)
    make_home(tmp_path / "home", None)
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    table = tmp_path / "home/.claude/config/session-projects.txt"

    def ask(path, text=None, sid="sid-A"):
        if text is not None:
            table.write_bytes(text if isinstance(text, bytes) else text.encode())
        return mod.foreign_owner(sid, str(path))

    return SimpleNamespace(ask=ask, x=x, y=y, home=tmp_path / "home", table=table)


A, B, D = NAMES["A"], NAMES["B"], NAMES["D"]


def test_table_unreadable_or_empty_passes(judge):
    j = judge
    assert j.ask(j.x) is None
    good = f"{A}\n{B} | {j.x}\n"
    assert j.ask(j.x / "f", good) == B
    for text in ("", "\n\n", f"# {A}\n# {B} | {j.x}\n", f"{A}\n#{B} | {j.x}\n", good.encode() + b"\xff\xfe\n", f"{A}\n{B} | {j.x}\0\n", f"{A}\n | {j.x}\n", f"{B} | {j.x}\n"):
        assert j.ask(j.x / "f", text) is None, text
    j.table.unlink()
    j.table.mkdir()
    assert j.ask(j.x / "f") is None


def test_table_cells(judge, monkeypatch):
    j = judge
    monkeypatch.chdir(j.home.parent)
    assert j.ask(j.x, f"  {A}  \n  {B}  |  {j.x}/  | \n") == B
    assert j.ask(j.x, f"{A}\r\n{B} | {j.x}\r\n") == B
    assert j.ask(j.x, f"{A}\n{B} | x | ./x | ~/x\n") is None
    assert j.ask(j.x, f"{A}\n{B} | {j.home}/missing | {j.x}\n") == B
    assert j.ask(j.home / "missing/f", f"{A}\n{B} | {j.home}/missing\n") == B
    assert j.ask(j.x, f"{A} | {j.home}\n{B}\n{A} | {j.x}\n") is None
    assert j.ask(j.y, f"{A}\n{B} | /\n") == B
    assert j.ask(f"{j.x}-other", f"{A}\n{B} | {j.x}\n") is None
    link = j.home / "link"
    link.symlink_to(j.x)
    assert j.ask(j.x / "f", f"{A}\n{B} | {link}\n") == B
    assert j.ask(link / "f", f"{A}\n{B} | {j.x}\n") == B


def test_nested_and_shared_folders(judge):
    j = judge
    nested = f"{A} | {j.x}\n{B} | {j.y}\n"
    assert (j.ask(j.x / "f", nested), j.ask(j.y / "f"), j.ask(j.y)) == (None, B, B)
    assert (j.ask(j.x / "f", sid="sid-B"), j.ask(j.y / "f", sid="sid-B")) == (A, None)
    shared = f"{A} | {j.x}\n{B} | {j.x}\n{D}\n"
    assert (j.ask(j.x, shared), j.ask(j.x, sid="sid-B"), j.ask(j.x, sid="sid-D")) == (None, None, f"{A} · {B}")


def test_unknown_session_name_passes(judge):
    j = judge
    folder = j.home / ".claude/sessions"
    assert j.ask(j.x, f"{A}\n\n | \n{B} | {j.x}\n") == B
    for sid in ("", "sid-unknown", "sid-N"):
        assert j.ask(j.x, sid=sid) is None
    assert j.ask("x/f") is None
    write_session(j.home, "A2", sessionId="sid-A", name=A)
    assert j.ask(j.x) == B
    (folder / "broken.json").write_text('{"sessionId": "sid-A", "na')
    (folder / "deep.json").write_text("[" * 60000)
    (folder / "list.json").write_text("[1]")
    os.mkfifo(folder / "pipe.json")
    (folder / "dir.json").mkdir()
    assert j.ask(j.x) == B
    for bad in ({"name": B}, {"name": None}, {"name": 3}, {"name": [A]}):
        write_session(j.home, "A2", sessionId="sid-A", **bad)
        assert j.ask(j.x) is None, bad
    (folder / "A2.json").unlink()
    for bad in ({"name": 3}, {"name": [A]}, {"name": None}, {"name": ""}):
        write_session(j.home, "A", sessionId="sid-A", **bad)
        assert j.ask(j.x) is None, bad
    (folder / "A.json").write_text(json.dumps({"sessionId": "sid-A"}))
    assert j.ask(j.x) is None
    write_session(j.home, "A", sessionId="sid-A", name=A, filler="x" * 70000)
    assert j.ask(j.x) is None
    write_session(j.home, "A", sessionId="sid-A", name=A, filler="x" * 60000)
    assert j.ask(j.x) == B
    (folder / "A.json").write_text("{")
    assert j.ask(j.x) is None
    folder.rename(j.home / "sessions-off")
    assert j.ask(j.x) is None


def test_table_change_applies_to_next_call(judge):
    j = judge
    assert [j.ask(j.x, f"{A}\n{B} | {j.x}\n"), j.ask(j.x), j.ask(j.x, f"{A} | {j.x}\n{B}\n")] == [B, B, None]


def test_worktree_forms(judge):
    j = judge
    main, sub = make_repo(j.home.parent / "main"), make_repo(j.home.parent / "subsrc")
    wt = j.x / "wt"
    git(main, "worktree", "add", "-q", "-b", "t", str(wt))
    (wt / "deep").mkdir()
    table = f"{A} | {main}\n{B} | {j.x}\n"
    assert (j.ask(wt / "deep/new.py", table), j.ask(j.x / "f")) == (None, B)
    assert j.ask(wt / "deep/new.py", sid="sid-B") == A
    shutil.copytree(wt, j.x / "copy")
    assert j.ask(j.x / "copy/f") is None
    (j.x / "dead").mkdir()
    (j.x / "dead/.git").write_text("gitdir: /nonexistent/.git/worktrees/dead\n")
    (j.x / "shell/.git").mkdir(parents=True)
    assert (j.ask(j.x / "dead/f"), j.ask(j.x / "shell/f")) == (B, B)
    git(main, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(sub), "worktrees/s")
    assert (j.ask(main / "worktrees/s/f"), j.ask(main / "worktrees/s/f", sid="sid-B")) == (None, A)


@pytest.mark.parametrize("body", [None, "import sys\nprint('x')\nsys.exit(1)\n", "raise SystemError\n", "import time\ntime.sleep(30)\n", "while True: pass\n"],
                         ids=["missing", "exit1", "crash", "sleep", "spin"])
def test_failing_judge_keeps_old_verdict(w, tmp_path, body):
    for name in ("scope-gate.sh", "git-guardrails.sh", "git_guard_ext.py"):
        shutil.copy(SCRIPTS / name, tmp_path / name)
    shutil.copy(SCRIPTS / "project_owner.py", tmp_path / "project_owner.py")
    assert_owned(scope(w, "A", w.pb / "x.py", w.pb, tmp_path), NAMES["B"])
    assert_owned(chain(w, "A", "git commit -m x", w.pb, tmp_path), NAMES["B"])
    (tmp_path / "project_owner.py").unlink()
    if body is not None:
        (tmp_path / "project_owner.py").write_text(body)
    t0 = time.monotonic()
    assert scope(w, "A", w.pb / "x.py", w.pb, tmp_path)[:2] == (0, "")
    assert chain(w, "A", "git commit -m x", w.pb, tmp_path) == (0, "", "")
    assert time.monotonic() - t0 < 15
    assert "프로젝트 경계" in scope(w, "A", w.pb / "x.py", w.pa, tmp_path)[1]
    assert "git push" in chain(w, "A", "git push", w.pb, tmp_path)[1]
    left = subprocess.run(["ps", "-eo", "args="], capture_output=True, text=True, check=True).stdout
    assert f"{tmp_path}/project_owner.py" not in left
