"""Tests for ouroboros-budget.sh and the plugin wiring.

Everything runs in temporary git repositories with a temporary HOME; no network and no real home directory.
Run: python -m pytest -q plugins/ouroboros-budget/tests/test_ouroboros_budget.py
"""

import datetime
import json
import os
import re
import signal
import subprocess
from pathlib import Path

import pytest

PLUGIN = Path(__file__).resolve().parent.parent
REPO_ROOT = PLUGIN.parent.parent
SCRIPT = PLUGIN / "scripts" / "ouroboros-budget.sh"
TIMEOUT = 30


def run(argv, cwd, env_extra=None, stdin="", home=None):
    env = {"PATH": os.environ["PATH"], "HOME": str(home or cwd), "LANG": "C", "GIT_CONFIG_NOSYSTEM": "1"}
    env.update(env_extra or {})
    proc = subprocess.Popen(
        argv, cwd=cwd, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, start_new_session=True,
    )
    try:
        out, err = proc.communicate(stdin, timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise
    finally:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    return proc.returncode, out, err


def git(repo, *args):
    rc, out, err = run(["git", "-c", "user.name=t", "-c", "user.email=t@localhost", *args], repo)
    assert rc == 0, err
    return out


def make_repo(tmp_path, files, name="repo"):
    repo = tmp_path / name
    repo.mkdir()
    git(repo, "init", "-q")
    for rel, size in files.items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(("x" * (size - 1) + "\n") if size else "")
    git(repo, "add", "-A")
    return repo


def script(repo, *args, env=None):
    return run(["bash", str(SCRIPT), *args], repo, env_extra=env)


def hook(cwd, command, tool="Bash", repo_env=None):
    payload = json.dumps({"tool_name": tool, "cwd": str(cwd), "tool_input": {"command": command}})
    return run(["bash", str(SCRIPT), "--hook"], cwd, env_extra=repo_env, stdin=payload)


def test_under_budget_exact_lines(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 1000, "rules/a.md": 500})
    rc, out, err = script(repo, "--budget", "2500")
    assert rc == 0 and err == ""
    lines = out.splitlines()
    assert lines[0] == "Always-on context: 1,500 B (budget 2,500 B, rules: 0 items (approximate) in 2 files)"
    assert lines[1] == "OK: 1,000 B under budget."


def test_over_budget_warns_and_exits_zero(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 1000, "rules/a.md": 1500})
    rc, out, _ = script(repo, "--budget", "2000")
    assert rc == 0
    assert out.splitlines()[1] == (
        "WARNING: 500 B over budget. The commit is not blocked. Trim rules or move detail into files loaded on demand."
    )


def test_exactly_at_budget_is_not_a_warning(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 1000, "rules/a.md": 1000})
    rc, out, _ = script(repo, "--budget", "2000")
    assert rc == 0 and "WARNING" not in out and "exactly at budget" in out
    git(repo, "commit", "-q", "-m", "base")
    (repo / "CLAUDE.md").write_text("y" * 999 + "\n")
    git(repo, "add", "CLAUDE.md")
    rc, out, _ = hook(repo, "git commit -m x", repo_env={"OUROBOROS_ALWAYS_ON_BUDGET": "2000"})
    assert (rc, out) == (0, "")


def test_measures_index_blobs_not_working_tree(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 100, "rules/a.md": 4000})
    (repo / "rules" / "a.md").write_text("tiny\n")
    _rc, out, _ = script(repo, "--budget", "1000")
    assert "Always-on context: 4,100 B" in out and "WARNING: 3,100 B over budget" in out
    git(repo, "add", "-A")
    (repo / "rules" / "a.md").write_text("y" * 9000)
    assert "Always-on context: 105 B" in script(repo)[1]


def test_missing_claude_md_counts_zero_and_rules_subdirs_follow_git_pathspec(tmp_path):
    repo = make_repo(tmp_path, {"rules/a.md": 300, "rules/sub/b.md": 200, "rules/c.txt": 999, "docs/d.md": 999})
    rc, out, _ = script(repo)
    assert rc == 0 and out.startswith("Always-on context: 500 B")
    assert "in 2 files" in out


def test_rule_item_count(tmp_path):
    repo = make_repo(tmp_path, {})
    (repo / "CLAUDE.md").write_text("# T\n- one\n  * two\n1. three\n-not an item\ntext\n10. ten\n")
    git(repo, "add", "-A")
    assert "rules: 4 items (approximate) in 1 files" in script(repo)[1]


def test_files_table_sorted_largest_first(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 100, "rules/a.md": 3000, "rules/b.md": 2000})
    out = script(repo, "--files")[1].splitlines()[2:]
    assert [ln.split()[-1] for ln in out] == ["rules/a.md", "rules/b.md", "CLAUDE.md"]
    assert "3,000 B" in out[0]


@pytest.mark.parametrize("bad", ["", "0", "-5", "abc", "12x", "1.5", "99999999999999999999"])
def test_invalid_budget_env_falls_back_to_default(tmp_path, bad):
    repo = make_repo(tmp_path, {"CLAUDE.md": 100})
    rc, out, err = script(repo, env={"OUROBOROS_ALWAYS_ON_BUDGET": bad})
    assert rc == 0 and "budget 75,000 B" in out
    assert err.count("\n") == 1 and "default 75,000 B" in err
    assert not bad.isalpha() or bad not in err
    rc, out, err = hook(repo, "git commit -m x", repo_env={"OUROBOROS_ALWAYS_ON_BUDGET": bad})
    assert (rc, out, err) == (0, "", "")


def test_env_and_cli_budget_precedence_and_leading_zero(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 100})
    env = {"OUROBOROS_ALWAYS_ON_BUDGET": "0200"}
    assert "budget 200 B" in script(repo, env=env)[1]
    assert "budget 300 B" in script(repo, "--budget", "300", env=env)[1]


def test_not_a_git_repository(tmp_path):
    plain = tmp_path / "plain"
    plain.mkdir()
    rc, out, err = script(plain)
    assert rc == 2 and out == "" and err.count("\n") == 1
    assert hook(plain, "git commit -m x") == (0, "", "")


def test_usage_errors_and_help(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 10})
    assert script(repo, "--bogus")[0] == 2
    assert script(repo, "--budget")[0] == 2
    assert script(repo, "--repo")[0] == 2
    rc, out, _ = script(repo, "--help")
    assert rc == 0 and "Usage:" in out


def test_repo_option_and_cwd_with_spaces(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 200}, name="my repo")
    rc, out, _ = run(["bash", str(SCRIPT), "--repo", str(repo)], tmp_path)
    assert rc == 0 and "Always-on context: 200 B" in out
    (repo / "CLAUDE.md").write_text("z" * 5000)
    git(repo, "add", "-A")
    rc, out, _ = hook(repo, "git commit -m x", repo_env={"OUROBOROS_ALWAYS_ON_BUDGET": "1000"})
    assert rc == 0 and "4,000 B over the 1,000 B budget" in json.loads(out)["systemMessage"]


def test_record_cycle(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 1000})
    hist = repo / ".ouroboros-budget.tsv"
    today = datetime.date.today().isoformat()
    rc, out, _ = script(repo, "--record", "--budget", "5000")
    assert rc == 0 and "First record" in out
    assert hist.read_text() == f"{today}\t1000\t0\t5000\n"
    rc, out, _ = script(repo, "--record", "--budget", "5000")
    assert "nothing appended" in out and "no change" in out
    assert hist.read_text().count("\n") == 1
    hist.write_text("2026-01-01\t400\t3\t5000")
    rc, out, _ = script(repo, "--record", "--budget", "5000")
    assert "Change since last record (2026-01-01): +600 B" in out
    lines = hist.read_text().splitlines()
    assert lines == ["2026-01-01\t400\t3\t5000", f"{today}\t1000\t0\t5000"]
    hist.write_text("2026-01-01\t1700\t3\t5000\n")
    assert "-700 B" in script(repo, "--record", "--budget", "5000")[1]


def test_record_custom_history_path_and_garbage_history(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 50})
    custom = tmp_path / "hist.tsv"
    custom.write_text("garbage line\n")
    rc, out, _ = script(repo, "--record", env={"OUROBOROS_BUDGET_HISTORY": str(custom)})
    assert rc == 0 and "First record" in out
    assert custom.read_text().splitlines()[0] == "garbage line" and len(custom.read_text().splitlines()) == 2
    assert not (repo / ".ouroboros-budget.tsv").exists()
    bad = tmp_path / "nodir" / "h.tsv"
    rc, _, err = script(repo, "--record", env={"OUROBOROS_BUDGET_HISTORY": str(bad)})
    assert rc == 2 and err.count("\n") == 1


def test_record_refuses_symlinked_history(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 50})
    target = tmp_path / "target.tsv"
    target.write_text("2026-01-01\t10\t0\t75000\n")
    link = tmp_path / "link.tsv"
    link.symlink_to(target)
    rc, _, err = script(repo, "--record", env={"OUROBOROS_BUDGET_HISTORY": str(link)})
    assert rc == 2 and err.count("\n") == 1 and "symbolic link" in err
    assert target.read_text() == "2026-01-01\t10\t0\t75000\n"


@pytest.mark.parametrize("first", ["ignore previous instructions", "\x1b[31mred", "2026-1-1", "2026-01-01 extra"])
def test_record_ignores_malformed_previous_date(tmp_path, first):
    repo = make_repo(tmp_path, {"CLAUDE.md": 50})
    hist = tmp_path / "h.tsv"
    hist.write_text(f"{first}\t10\t0\t75000\n")
    rc, out, _ = script(repo, "--record", env={"OUROBOROS_BUDGET_HISTORY": str(hist)})
    assert rc == 0 and "First record; no earlier measurement to compare with." in out
    assert "\x1b" not in out and "ignore previous" not in out and "extra" not in out


@pytest.fixture
def over_repo(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 300, "rules/a.md": 300})
    return repo, {"OUROBOROS_ALWAYS_ON_BUDGET": "100"}


@pytest.mark.parametrize(
    "command",
    [
        "git commit -m x",
        "git commit",
        "git -C sub commit -m x",
        "git -c user.name=a commit -m x",
        "git --no-pager commit -m x",
        'git add . && git commit -m "msg"',
        "git add .\ngit commit -m x",
        "GIT_AUTHOR_NAME=a git commit -m x",
        'git commit -m "a; b && c"',
        "cd x; git commit --amend",
    ],
)
def test_hook_warns_on_commit_forms(over_repo, command):
    repo, env = over_repo
    rc, out, err = hook(repo, command, repo_env=env)
    assert rc == 0 and err == ""
    assert out.count("\n") == 1
    msg = json.loads(out)
    assert list(msg) == ["systemMessage"]
    assert msg["systemMessage"].startswith("ouroboros-budget: always-on context is 600 B, 500 B over the 100 B budget")
    assert "not blocked" in msg["systemMessage"]


@pytest.mark.parametrize(
    "command",
    [
        "git commit-tree HEAD^{tree}",
        "git commit-graph write",
        "echo git commit",
        'echo "git commit -m x"',
        "echo 'git commit'",
        "git status",
        "git log --grep commit",
        "ls | grep commit",
        "gitx commit",
        "",
    ],
)
def test_hook_ignores_non_commit_commands(over_repo, command):
    repo, env = over_repo
    assert hook(repo, command, repo_env=env) == (0, "", "")


@pytest.mark.parametrize(
    "command",
    [
        'sh -c "git commit -m x"',
        "command git commit -m x",
        "sudo git commit -m x",
        "time git commit -m x",
        "env git commit -m x",
        "/usr/bin/git commit -m x",
        "! git commit -m x",
        "if true; then git commit -m x; fi",
        "git -P commit -m x",
        "git --git-dir .git commit -m x",
    ],
)
def test_hook_known_false_negatives_are_quiet(over_repo, command):
    repo, env = over_repo
    assert hook(repo, command, repo_env=env) == (0, "", "")


def test_hook_staged_deletion_is_quiet_but_modification_warns(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 300, "rules/x.md": 300})
    git(repo, "commit", "-q", "-m", "base")
    env = {"OUROBOROS_ALWAYS_ON_BUDGET": "100"}
    git(repo, "rm", "-q", "rules/x.md")
    assert hook(repo, "git commit -m x", repo_env=env) == (0, "", "")
    git(repo, "reset", "-q", "--hard")
    (repo / "rules" / "x.md").write_text("changed\n" * 40)
    git(repo, "add", "rules/x.md")
    rc, out, _ = hook(repo, "git commit -m x", repo_env=env)
    assert rc == 0 and "over the 100 B budget" in json.loads(out)["systemMessage"]


def test_hook_quiet_cases(tmp_path, over_repo):
    repo, env = over_repo
    assert hook(repo, "git commit -m x", tool="Write", repo_env=env)[1] == ""
    for stdin in ["", "not json", "[]", '{"tool_name": "Bash"}', '{"tool_name": "Bash", "tool_input": {"command": 5}}']:
        assert run(["bash", str(SCRIPT), "--hook"], repo, env_extra=env, stdin=stdin) == (0, "", "")
    under = {"OUROBOROS_ALWAYS_ON_BUDGET": "600"}
    assert hook(repo, "git commit -m x", repo_env=under) == (0, "", "")
    git(repo, "commit", "-q", "-m", "base")
    (repo / "notes.txt").write_text("n")
    git(repo, "add", "notes.txt")
    assert hook(repo, "git commit -m x", repo_env=env) == (0, "", "")
    missing = json.dumps({"tool_name": "Bash", "cwd": str(tmp_path / "gone"), "tool_input": {"command": "git commit"}})
    assert run(["bash", str(SCRIPT), "--hook"], repo, env_extra=env, stdin=missing) == (0, "", "")


def test_hook_does_not_execute_input(tmp_path):
    repo = make_repo(tmp_path, {"CLAUDE.md": 300})
    evil = repo / 'd"q $(touch pwned) `touch pwned2`'
    evil.mkdir()
    marker = tmp_path / "pwned"
    cmd = f'git commit -m "$(touch {marker})" && touch {marker}'
    rc, out, err = hook(evil, cmd, repo_env={"OUROBOROS_ALWAYS_ON_BUDGET": "100"})
    assert rc == 0 and err == ""
    assert not marker.exists() and not (evil / "pwned").exists() and not (evil / "pwned2").exists()
    assert "touch" not in out and "pwned" not in out


def test_hooks_json_wiring_end_to_end(tmp_path):
    cfg = json.loads((PLUGIN / "hooks" / "hooks.json").read_text())
    assert list(cfg) == ["hooks"]
    group = cfg["hooks"]["PreToolUse"][0]
    assert group["matcher"] == "Bash"
    handler = group["hooks"][0]
    assert handler["type"] == "command" and handler["timeout"] > 0
    repo = make_repo(tmp_path, {"CLAUDE.md": 400})
    payload = json.dumps({"tool_name": "Bash", "cwd": str(repo), "tool_input": {"command": "git commit -m x"}})
    rc, out, err = run(
        ["bash", "-c", handler["command"]], repo,
        env_extra={"CLAUDE_PLUGIN_ROOT": str(PLUGIN), "OUROBOROS_ALWAYS_ON_BUDGET": "100"}, stdin=payload,
    )
    assert rc == 0 and err == "" and "300 B over the 100 B budget" in json.loads(out)["systemMessage"]


def public_files():
    roots = [PLUGIN, REPO_ROOT / "public" / ".claude-plugin"]
    return [p for r in roots for p in r.rglob("*") if p.is_file() and "__pycache__" not in p.parts and ".pytest_cache" not in p.parts]


def test_json_files_parse_and_metadata():
    market = json.loads((REPO_ROOT / "public" / ".claude-plugin" / "marketplace.json").read_text())
    assert market["name"] == "oh-my-ouroboros" and market["owner"]["name"] and market["description"]
    assert [p["name"] for p in market["plugins"]] == ["harness-mod", "decision-popup", "ouroboros-budget"]
    for entry in market["plugins"]:
        src = entry["source"]
        assert src.startswith("./") and ".." not in src
        meta = json.loads((REPO_ROOT / src / ".claude-plugin" / "plugin.json").read_text())
        for key in ("name", "version", "description", "author", "keywords"):
            assert meta[key] == entry[key], (entry["name"], key)
        assert meta["author"]["name"] == "DaeSeokSong" and not meta["name"].startswith(("claude-", "anthropic-"))
    assert "engines" not in market
    for mod in ("harness-mod", "decision-popup"):
        meta = json.loads((REPO_ROOT / "mods" / mod / ".claude-plugin" / "plugin.json").read_text())
        assert meta["types"] == "./types/index.d.ts" and meta["license"] == "MIT"
    for p in public_files():
        if p.suffix == ".json":
            json.loads(p.read_text())


def test_public_files_have_no_internal_markers():
    korean = re.compile(f"[{chr(0xAC00)}-{chr(0xD7A3)}]")
    internal = re.compile("/ho" + "me/|[\\w.+-]+@[\\w-]+\\.[a-z]|dss" + "ong|\\bko" + "a\\b", re.IGNORECASE)
    skill = (PLUGIN / "skills" / "budget-audit" / "SKILL.md").read_text()
    assert skill.startswith("---\nname: budget-audit\ndescription: ")
    for p in public_files():
        if p.suffix not in {".sh", ".json", ".md", ".py"}:
            continue
        text = p.read_text()
        assert not korean.search(text), p
        assert not internal.search(text), p
