"""public-publish-push.sh 회귀 테스트 (임시 HOME 의 가짜 하네스 저장소 · 임시 bare 가짜 원격 — 실제 하네스 · 공개 미러 · 네트워크는 건드리지 않는다).

실행: uv run --with pytest python -m pytest scripts/tests/test_public_publish_push.py -q
REF: intent/2026-10-23-public-mirror-refresh.md 개정 3
"""
import glob
import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "public-publish-push.sh"
LEAK = "LEAKMARKER_do_not_print"


def sh(*args, cwd, env, stdin=None):
    return subprocess.run(list(args), check=False, cwd=cwd, env=env, capture_output=True, text=True, input=stdin)


@pytest.fixture
def px(tmp_path):
    home = tmp_path / "home"
    h = home / ".claude"
    (h / "config").mkdir(parents=True)
    (h / "docs").mkdir()
    (h / "public").mkdir()
    (h / "config/public-export-rules.txt").write_text("a|docs\nf|FORBIDDENWORD\n")
    (h / "config/public-export-scan.txt").write_text("범주||NOSUCHSCANWORD||\n")
    (h / "docs/ok.md").write_text("깨끗한 문서\n")
    (h / "public/README.md").write_text("공개 README\n")
    # WHY: scripts/public-publish-push.sh 는 ${TMPDIR}/pubpush.* 에 정제본을 만든다. TMPDIR 을 시험 폴더로 돌려 남은 것을 정확히 센다.
    tmpdir = tmp_path / "tmpdir"
    tmpdir.mkdir()
    env = {**os.environ, "HOME": str(home), "TMPDIR": str(tmpdir), "GIT_CONFIG_GLOBAL": os.devnull,
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    env.pop("PUBLIC_MIRROR_ORIGIN_RE", None)
    sh("git", "init", "-q", "-b", "main", cwd=h, env=env)
    private = tmp_path / "remotes/private-harness.git"
    sh("git", "init", "-q", "--bare", "-b", "main", str(private), cwd=tmp_path, env=env)
    sh("git", "remote", "add", "origin", str(private), cwd=h, env=env)
    remote = tmp_path / "remotes/oh-my-ouroboros.git"
    sh("git", "init", "-q", "--bare", "-b", "main", str(remote), cwd=tmp_path, env=env)
    target = tmp_path / "mirror"
    sh("git", "init", "-q", "-b", "main", str(target), cwd=tmp_path, env=env)
    sh("git", "remote", "add", "origin", str(remote), cwd=target, env=env)

    def commit():
        sh("git", "add", "-A", cwd=h, env=env)
        sh("git", "commit", "-q", "-m", "x", cwd=h, env=env)

    def run(*args, extra_env=None, answer="", script=SCRIPT, cwd=None):
        return sh("bash", str(script), *args, cwd=cwd or tmp_path, env={**env, **(extra_env or {})}, stdin=answer)

    def remote_log():
        r = sh("git", "log", "--format=%s", "main", cwd=remote, env=env)
        return r.stdout.split() if r.returncode == 0 else []

    def remote_head():
        return sh("git", "rev-parse", "-q", "--verify", "refs/heads/main", cwd=remote, env=env).stdout.strip()

    commit()
    return type("X", (), {"h": h, "tmp": tmp_path, "target": target, "remote": remote, "private": private,
                          "run": run, "commit": staticmethod(commit), "env": env, "tmpdir": tmpdir,
                          "remote_log": staticmethod(remote_log), "remote_head": staticmethod(remote_head)})


def mirror_untouched(px):
    return sorted(p.name for p in px.target.iterdir()) == [".git"]


def scripts_copy(px, name, **overrides):
    """WHY: scripts/public-publish-push.sh 는 형제 경로로 자식을 부르므로, 사본 폴더에서 일부 파일을 가짜 내용(overrides)으로 바꿔 끼워 돌린다."""
    d = px.tmp / name
    d.mkdir()
    for f in ("public-publish-push.sh", "public-publish-scan-diff.py", "public-export-scan.py", "public-export.sh"):
        (d / f).write_text(overrides.get(f, (SCRIPT.parent / f).read_text()))
    return d / "public-publish-push.sh"


def test_normal_flow_pushes_sync_commit_to_remote(px):
    r = px.run(str(px.target))
    assert r.returncode == 0, r.stdout + r.stderr
    assert px.remote_log() and px.remote_log()[0] == "sync:"
    assert (px.target / "docs/ok.md").exists()
    assert "push 함" in r.stdout and "게이트 통과" in r.stdout and "범주 검사 통과" in r.stdout and "커밋 " in r.stdout
    assert "계속 발행할까요" not in r.stdout


def test_default_target_is_workspace_oh_my_ouroboros(px):
    default = px.tmp / "home/workspace/oh-my-ouroboros"
    default.parent.mkdir(parents=True)
    px.target.rename(default)
    r = px.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert px.remote_log()


def test_gate_block_leaves_mirror_and_remote_untouched_and_hides_line_content(px):
    (px.h / "docs/bad.md").write_text(f"FORBIDDENWORD {LEAK}\n")
    px.commit()
    r = px.run(str(px.target))
    assert r.returncode == 3, r.stdout + r.stderr
    assert mirror_untouched(px) and px.remote_head() == ""
    assert "docs/bad.md" in r.stdout and LEAK not in r.stdout + r.stderr


def seed_scan_hit(px, name="s.md", body=f"SCANWORD {LEAK}\n"):
    (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    (px.h / "docs" / name).write_text(body)
    px.commit()


def test_scan_hit_with_y_shows_summary_without_content_then_publishes_and_pushes(px):
    seed_scan_hit(px)
    r = px.run(str(px.target), answer="y\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "계속 발행할까요? [y/N]" in r.stdout and "새 줄 1" in r.stdout and "docs/s.md:1" in r.stdout
    assert LEAK not in r.stdout + r.stderr and "SCANWORD" not in r.stdout + r.stderr
    assert "사용자 y" in r.stdout and "새 줄 1" in r.stdout.splitlines()[-1] and "push 함" in r.stdout
    assert px.remote_log() and (px.target / "docs/s.md").exists()


def test_uppercase_y_with_spaces_is_accepted(px):
    seed_scan_hit(px)
    assert px.run(str(px.target), answer="  Y \n").returncode == 0 and px.remote_head()


@pytest.mark.parametrize("answer", ["", "\n", "n\n", "N\n", "yes\n", "ㅇ\n", "no y\n"])
def test_scan_hit_without_y_stops_with_1_and_touches_nothing(px, answer):
    seed_scan_hit(px)
    r = px.run(str(px.target), answer=answer)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "미러 폴더는 건드리지 않았습니다" in r.stderr
    assert mirror_untouched(px) and px.remote_head() == "" and LEAK not in r.stdout + r.stderr


def test_scan_config_error_stops_with_2_without_asking_even_if_y_given(px):
    (px.h / "config/public-export-scan.txt").unlink()
    r = px.run(str(px.target), answer="y\n")
    assert r.returncode == 2 and "계속 발행할까요" not in r.stdout
    assert mirror_untouched(px) and px.remote_head() == ""


def test_gate_block_does_not_ask_even_if_y_given(px):
    seed_scan_hit(px)
    (px.h / "docs/bad.md").write_text("FORBIDDENWORD\n")
    px.commit()
    r = px.run(str(px.target), answer="y\n")
    assert r.returncode == 3 and "계속 발행할까요" not in r.stdout
    assert mirror_untouched(px) and px.remote_head() == ""


def test_lines_already_in_mirror_are_not_counted_new_even_when_line_numbers_shift(px):
    seed_scan_hit(px)
    assert px.run(str(px.target), answer="y\n").returncode == 0
    (px.h / "docs/s.md").write_text(f"\n\nSCANWORD {LEAK}\n")
    (px.h / "docs/new.md").write_text("SCANWORD 새 줄\n")
    px.commit()
    r = px.run(str(px.target), answer="n\n")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "발견 2줄 · 공개본에도 있는 줄 1 · 새 줄 1" in r.stdout
    assert "docs/new.md:1" in r.stdout and "docs/s.md" not in r.stdout


def test_long_new_line_list_is_cut_with_remaining_count(px):
    (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    (px.h / "docs/many.md").write_text("".join(f"SCANWORD {i}\n" for i in range(40)))
    px.commit()
    r = px.run(str(px.target), answer="n\n")
    assert r.returncode == 1 and "… 외 10" in r.stdout and "docs/many.md:30" in r.stdout and "docs/many.md:31" not in r.stdout


def run_diff(px, stage, mirror):
    helper = SCRIPT.parent / "public-publish-scan-diff.py"
    return sh("python3", "-I", str(helper), str(stage), str(mirror), cwd=px.tmp, env=px.env)


def test_diff_helper_offsets_same_key_only_as_many_times_as_in_mirror(px):
    stage, mirror = px.tmp / "st", px.tmp / "mi"
    (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    stage.mkdir()
    mirror.mkdir()
    (stage / "a.md").write_text("SCANWORD a\nSCANWORD a\n")
    (mirror / "a.md").write_text("SCANWORD a\n")
    r = run_diff(px, stage, mirror)
    assert r.returncode == 1 and "발견 2줄 · 공개본에도 있는 줄 1 · 새 줄 1" in r.stdout
    assert "공개본에도 있는 줄 0 · 새 줄 2" in run_diff(px, stage, px.tmp / "missing").stdout
    (mirror / "a.md").write_text("")
    assert "새 줄 2" in run_diff(px, stage, mirror).stdout
    (mirror / ".git").mkdir()
    (mirror / ".git/x.txt").write_text("SCANWORD a\n")
    assert "새 줄 2" in run_diff(px, stage, mirror).stdout


@pytest.mark.parametrize("setup", ["pushurl", "insteadof"])
def test_push_only_address_not_mirror_shaped_stops_with_4_and_no_push(px, setup):
    if setup == "pushurl":
        sh("git", "config", "remote.origin.pushurl", "https://example.com/other/repo.git", cwd=px.target, env=px.env)
    else:
        sh("git", "config", "url.https://example.com/x/other-name.insteadOf", str(px.remote), cwd=px.target, env=px.env)
    r = px.run(str(px.target))
    assert r.returncode == 4 and "push 하지 않고" in r.stderr
    assert mirror_untouched(px) and px.remote_head() == ""


def test_push_address_is_checked_again_right_before_push(px):
    real = SCRIPT.parent / "public-export.sh"
    fake = (f'#!/usr/bin/env bash\nbash "{real}" "$@" || exit $?\n'
            '[ "$1" = --publish ] && git -C "$2" config remote.origin.pushurl https://example.com/other/repo.git\nexit 0\n')
    r = px.run(str(px.target), script=scripts_copy(px, "sc-pushurl", **{"public-export.sh": fake}))
    assert r.returncode == 4 and "push 하지 않고" in r.stderr
    assert px.remote_head() == ""


def test_address_in_message_hides_credentials_up_to_last_at_sign_and_query(px):
    sh("git", "remote", "set-url", "origin", "https://user:pa@ss@example.com/x/other?token=SECRETTOK#frag", cwd=px.target, env=px.env)
    r = px.run(str(px.target))
    assert r.returncode == 4
    assert "example.com/x/other" in r.stderr
    for secret in ("user", "pa@ss", "ss@", "SECRETTOK", "frag"):
        assert secret not in r.stderr


def test_relative_target_is_resolved_from_callers_cwd_and_nothing_is_created_in_harness(px):
    sub = px.tmp / "sub"
    sub.mkdir()
    px.target.rename(sub / "m")
    r = px.run("m", cwd=sub)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (sub / "m/docs/ok.md").exists() and px.remote_log()
    assert not (px.h / "m").exists()


def test_empty_or_comment_only_scan_config_stops_with_2_without_asking(px):
    for body in ("", "# 주석뿐\n\n"):
        (px.h / "config/public-export-scan.txt").write_text(body)
        r = px.run(str(px.target), answer="y\n")
        assert r.returncode == 2 and "계속 발행할까요" not in r.stdout and "규칙이 0줄" in r.stderr
        assert mirror_untouched(px) and px.remote_head() == ""


@pytest.mark.parametrize("broken", ["import module_that_does_not_exist_xyz\n", "def (:\n"])
def test_helper_crash_with_exit_1_is_not_treated_as_findings(px, broken):
    seed_scan_hit(px)
    r = px.run(str(px.target), answer="y\n",
               script=scripts_copy(px, "sc-broken", **{"public-publish-scan-diff.py": broken}))
    assert r.returncode == 2 and "계속 발행할까요" not in r.stdout
    assert mirror_untouched(px) and px.remote_head() == ""


@pytest.mark.parametrize("seed", [True, False])
def test_published_mirror_with_unconfirmed_new_scan_line_is_not_pushed(px, seed):
    if seed:
        seed_scan_hit(px)
    else:
        (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    real = SCRIPT.parent / "public-export.sh"
    fake = ('#!/usr/bin/env bash\nif [ "$1" = --publish ]; then\n'
            f'  printf "SCANWORD late {LEAK}\\n" > "$HOME/.claude/docs/late.md"\n'
            '  git -C "$HOME/.claude" add docs/late.md\nfi\n'
            f'exec bash "{real}" "$@"\n')
    r = px.run(str(px.target), answer="y\n", script=scripts_copy(px, "sc-late", **{"public-export.sh": fake}))
    assert r.returncode == 1, r.stdout + r.stderr
    assert "docs/late.md:1" in r.stdout and "새 줄로 다시 보입니다" in r.stderr and "보이지 않으니" not in r.stderr
    assert LEAK not in r.stdout + r.stderr and px.remote_head() == ""
    assert (px.target / "docs/late.md").exists()


def mirror_head(px):
    return sh("git", "rev-parse", "-q", "--verify", "HEAD", cwd=px.target, env=px.env).stdout.strip()


def late_export(px, name, extra=""):
    """WHY: scripts/public-export.sh --publish 직전에 하네스에 걸린 줄 파일을 몰래 더하고(추적 대상), 발행 뒤 extra 셸 조각을 더하는 가짜 사본."""
    real = SCRIPT.parent / "public-export.sh"
    fake = ('#!/usr/bin/env bash\nif [ "$1" = --publish ]; then\n'
            f'  printf "SCANWORD late {LEAK}\\n" > "$HOME/.claude/docs/late.md"\n'
            '  git -C "$HOME/.claude" add docs/late.md\nfi\n'
            f'bash "{real}" "$@" || exit $?\n{extra}exit 0\n')
    return scripts_copy(px, name, **{"public-export.sh": fake})


def prepare_stop_at_recheck(px, first):
    """WHY: first=False 면 scripts/public-publish-push.sh 로 정상 발행 · push 를 한 번 하고 하네스 docs/ok.md 를 바꿔, 이번 발행이 새 커밋 하나를 만들게 한다."""
    (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    if not first:
        assert px.run(str(px.target)).returncode == 0
        (px.h / "docs/ok.md").write_text("바뀐 문서\n")
        px.commit()
    return mirror_head(px), px.remote_head()


@pytest.mark.parametrize("first", [True, False])
def test_recheck_stop_restores_branch_to_pre_publish_commit_and_keeps_files(px, first):
    head0, remote0 = prepare_stop_at_recheck(px, first)
    r = px.run(str(px.target), script=late_export(px, "sc-undo"))
    assert r.returncode == 1 and "발행 커밋" in r.stderr and "되돌렸습니다" in r.stderr
    assert mirror_head(px) == head0 and px.remote_head() == remote0
    if first:
        assert sh("git", "for-each-ref", "refs/heads", cwd=px.target, env=px.env).stdout.strip() == ""
    assert (px.target / "docs/late.md").exists()


@pytest.mark.parametrize("first", [True, False])
def test_recheck_stop_then_removing_the_line_and_rerunning_leaves_it_out_of_remote_history(px, first):
    prepare_stop_at_recheck(px, first)
    assert px.run(str(px.target), script=late_export(px, "sc-undo2")).returncode == 1
    sh("git", "rm", "-q", "-f", "docs/late.md", cwd=px.h, env=px.env)
    r = px.run(str(px.target))
    assert r.returncode == 0, r.stdout + r.stderr
    history = sh("git", "log", "-p", "--all", cwd=px.remote, env=px.env).stdout
    assert px.remote_head() and "SCANWORD late" not in history and LEAK not in history
    assert not (px.target / "docs/late.md").exists()


@pytest.mark.parametrize("mode", ["error", "junk"])
def test_recheck_error_paths_also_leave_no_publish_commit(px, mode):
    (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    real = SCRIPT.parent / "public-publish-scan-diff.py"
    bad = "sys.exit(7)" if mode == "error" else "print('검사 결과: x'); sys.exit(1)"
    fake = (f"import subprocess, sys\nif sys.argv[2].endswith('/stage'):\n    {bad}\n"
            f"sys.exit(subprocess.call([sys.executable, '-I', {str(real)!r}] + sys.argv[1:]))\n")
    r = px.run(str(px.target), script=scripts_copy(px, "sc-recheck-err", **{"public-publish-scan-diff.py": fake}))
    assert r.returncode == 2 and "되돌렸습니다" in r.stderr
    assert mirror_head(px) == "" and px.remote_head() == ""


def test_recheck_stop_does_not_undo_when_more_than_one_new_commit_exists(px):
    prepare_stop_at_recheck(px, True)
    extra = '[ "$1" = --publish ] && git -C "$2" commit -q --allow-empty -m extra-by-someone\n'
    r = px.run(str(px.target), script=late_export(px, "sc-multi", extra))
    assert r.returncode == 1 and "되돌리지 못했습니다" in r.stderr and "확인하지 않은 커밋" in r.stderr
    assert mirror_head(px) and px.remote_head() == ""
    assert sh("git", "rev-list", "--count", "HEAD", cwd=px.target, env=px.env).stdout.strip() == "2"


def test_push_failure_keeps_the_commit_and_next_run_pushes_it(px):
    hook = px.remote / "hooks/pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    r = px.run(str(px.target))
    assert r.returncode == 5 and "push 가 실패했습니다" in r.stderr and "되돌렸습니다" not in r.stderr
    local = mirror_head(px)
    assert local and px.remote_head() == ""
    hook.unlink()
    r2 = px.run(str(px.target))
    assert r2.returncode == 0, r2.stdout + r2.stderr
    assert "커밋 없음" in r2.stdout and "push 함" in r2.stdout and px.remote_head() == local


def stop_at_recheck_then_leave_late_file(px):
    (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    real = SCRIPT.parent / "public-export.sh"
    fake = ('#!/usr/bin/env bash\nif [ "$1" = --publish ]; then\n'
            f'  printf "SCANWORD late {LEAK}\\n" > "$HOME/.claude/docs/late.md"\n'
            '  git -C "$HOME/.claude" add docs/late.md\nfi\n'
            f'exec bash "{real}" "$@"\n')
    r = px.run(str(px.target), answer="y\n", script=scripts_copy(px, "sc-late2", **{"public-export.sh": fake}))
    assert r.returncode == 1 and px.remote_head() == ""


def test_rerun_after_recheck_stop_shows_the_line_as_new_against_remote_and_empty_answer_stops(px):
    stop_at_recheck_then_leave_late_file(px)
    r = px.run(str(px.target), answer="")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "새 줄 1" in r.stdout and "docs/late.md:1" in r.stdout and LEAK not in r.stdout + r.stderr
    assert px.remote_head() == ""


def test_rerun_after_recheck_stop_pushes_only_after_the_user_sees_and_answers_y(px):
    stop_at_recheck_then_leave_late_file(px)
    r = px.run(str(px.target), answer="y\n")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "docs/late.md:1" in r.stdout and "새 줄 1" in r.stdout.splitlines()[-1] and px.remote_head()


@pytest.mark.parametrize("how", ["uncommitted", "local-commit"])
def test_baseline_is_remote_not_mirror_worktree(px, how):
    (px.h / "config/public-export-scan.txt").write_text("범주||SCANWORD||\n")
    assert px.run(str(px.target)).returncode == 0
    (px.h / "docs/dirty.md").write_text(f"SCANWORD dirty {LEAK}\n")
    px.commit()
    (px.target / "docs/dirty.md").write_text(f"SCANWORD dirty {LEAK}\n")
    if how == "local-commit":
        sh("git", "add", "-A", cwd=px.target, env=px.env)
        sh("git", "commit", "-q", "-m", "local-only", cwd=px.target, env=px.env)
    remote_before = px.remote_head()
    r = px.run(str(px.target), answer="n\n")
    assert r.returncode == 1, r.stdout + r.stderr
    assert "새 줄 1" in r.stdout and "docs/dirty.md:1" in r.stdout and LEAK not in r.stdout + r.stderr
    assert px.remote_head() == remote_before


def test_remote_commit_unknown_to_mirror_stops_with_5_and_touches_nothing(px):
    other = px.tmp / "other-init"
    sh("git", "init", "-q", "-b", "main", str(other), cwd=px.tmp, env=px.env)
    sh("git", "remote", "add", "origin", str(px.remote), cwd=other, env=px.env)
    (other / "x.txt").write_text("원격에만 있는 커밋\n")
    sh("git", "add", "-A", cwd=other, env=px.env)
    sh("git", "commit", "-q", "-m", "remote-only", cwd=other, env=px.env)
    sh("git", "push", "-q", "origin", "main", cwd=other, env=px.env)
    remote_before = px.remote_head()
    r = px.run(str(px.target))
    assert r.returncode == 5 and "가져오기" in r.stderr
    assert mirror_untouched(px) and px.remote_head() == remote_before


def test_unreachable_origin_stops_with_5_before_touching_mirror(px):
    gone = px.tmp / "gone/oh-my-ouroboros.git"
    sh("git", "remote", "set-url", "origin", str(gone), cwd=px.target, env=px.env)
    r = px.run(str(px.target))
    assert r.returncode == 5 and "조회하지 못했습니다" in r.stderr
    assert mirror_untouched(px)


def test_remote_changed_between_first_lookup_and_push_stops_with_5_and_no_push(px):
    other = px.tmp / "other-late"
    sh("git", "init", "-q", "-b", "main", str(other), cwd=px.tmp, env=px.env)
    sh("git", "remote", "add", "origin", str(px.remote), cwd=other, env=px.env)
    (other / "x.txt").write_text("중간에 올라간 커밋\n")
    sh("git", "add", "-A", cwd=other, env=px.env)
    sh("git", "commit", "-q", "-m", "late-remote", cwd=other, env=px.env)
    real = SCRIPT.parent / "public-export.sh"
    fake = (f'#!/usr/bin/env bash\nbash "{real}" "$@" || exit $?\n'
            f'[ "$1" = --publish ] && git -C "{other}" push -q origin main\nexit 0\n')
    r = px.run(str(px.target), script=scripts_copy(px, "sc-race", **{"public-export.sh": fake}))
    assert r.returncode == 5 and "바뀌었습니다" in r.stderr
    assert px.remote_log() == ["late-remote"]


@pytest.mark.parametrize("fake_summary", [
    "검사 결과: 발견 1줄 · 공개본에도 있는 줄 0 · 새 줄 1\n검사 결과: 발견 1줄 · 공개본에도 있는 줄 0 · 새 줄 x\n",
    "검사 결과: 발견 x줄 · 공개본에도 있는 줄 0 · 새 줄 y\n",
    "검사 결과: 발견 1줄 · 새 줄\n",
])
def test_unreadable_summary_line_stops_with_2_without_asking(px, fake_summary):
    fake = f"import sys\nprint({fake_summary!r}, end='')\nsys.exit(1)\n"
    r = px.run(str(px.target), answer="y\n", script=scripts_copy(px, "sc-summary", **{"public-publish-scan-diff.py": fake}))
    assert r.returncode == 2 and "계속 발행할까요" not in r.stdout
    assert mirror_untouched(px) and px.remote_head() == ""


def test_remote_origin_mirror_true_stops_with_4(px):
    sh("git", "config", "remote.origin.mirror", "true", cwd=px.target, env=px.env)
    r = px.run(str(px.target))
    assert r.returncode == 4 and "remote.origin.mirror" in r.stderr
    assert mirror_untouched(px) and px.remote_head() == ""


def test_git_dir_in_callers_environment_does_not_redirect_mirror_checks(px):
    r = px.run(str(px.target), extra_env={"GIT_DIR": str(px.private), "GIT_WORK_TREE": str(px.tmp)})
    assert r.returncode == 0, r.stdout + r.stderr
    assert px.remote_head() and sh("git", "for-each-ref", cwd=px.private, env=px.env).stdout.strip() == ""


def test_published_mirror_equal_to_confirmed_stage_passes_recheck(px):
    seed_scan_hit(px)
    r = px.run(str(px.target), answer="y\n")
    assert r.returncode == 0 and "확인한 정제본에 없던 걸린 줄: 없음" in r.stdout


def test_detached_head_stops_with_4_before_touching_mirror(px):
    assert px.run(str(px.target)).returncode == 0
    sh("git", "checkout", "-q", "--detach", cwd=px.target, env=px.env)
    head = sh("git", "rev-parse", "HEAD", cwd=px.target, env=px.env).stdout.strip()
    (px.h / "docs/ok.md").write_text("바뀐 문서\n")
    px.commit()
    r = px.run(str(px.target))
    assert r.returncode == 4 and "detached HEAD" in r.stderr
    assert (px.target / "docs/ok.md").read_text() == "깨끗한 문서\n"
    assert sh("git", "rev-parse", "HEAD", cwd=px.target, env=px.env).stdout.strip() == head


def test_first_publish_into_repo_without_commits_passes_branch_check(px):
    r = px.run(str(px.target))
    assert r.returncode == 0, r.stdout + r.stderr
    assert px.remote_head()


@pytest.mark.parametrize("origin", [None, "https://example.com/other/repo.git"])
def test_origin_missing_or_wrong_does_not_push_and_fails(px, origin):
    sh("git", "remote", "remove", "origin", cwd=px.target, env=px.env)
    if origin:
        sh("git", "remote", "add", "origin", origin, cwd=px.target, env=px.env)
    r = px.run(str(px.target))
    assert r.returncode == 4, r.stdout + r.stderr
    assert "push 하지 않고" in r.stderr and mirror_untouched(px) and px.remote_head() == ""


def test_origin_regex_env_override_allows_other_name(px):
    other = px.tmp / "remotes/other-name.git"
    sh("git", "init", "-q", "--bare", "-b", "main", str(other), cwd=px.tmp, env=px.env)
    sh("git", "remote", "set-url", "origin", str(other), cwd=px.target, env=px.env)
    assert px.run(str(px.target)).returncode == 4
    r = px.run(str(px.target), extra_env={"PUBLIC_MIRROR_ORIGIN_RE": r"other-name\.git$"})
    assert r.returncode == 0, r.stdout + r.stderr
    assert sh("git", "rev-parse", "-q", "--verify", "main", cwd=other, env=px.env).stdout.strip()


def test_second_run_has_nothing_to_push_and_exits_zero(px):
    assert px.run(str(px.target)).returncode == 0
    head = px.remote_head()
    r = px.run(str(px.target))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "올릴 것이 없습니다" in r.stdout and "커밋 없음" in r.stdout
    assert px.remote_head() == head


def test_ahead_commit_left_by_failed_push_is_pushed_on_rerun(px):
    pre = sh("bash", str(SCRIPT.parent / "public-export.sh"), "--publish", str(px.target), cwd=px.tmp, env=px.env)
    assert pre.returncode == 0 and px.remote_head() == ""
    local = sh("git", "rev-parse", "HEAD", cwd=px.target, env=px.env).stdout.strip()
    r = px.run(str(px.target))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "커밋 없음" in r.stdout and "push 함" in r.stdout
    assert px.remote_head() == local


def test_diverged_remote_is_not_force_pushed(px):
    assert px.run(str(px.target)).returncode == 0
    other = px.tmp / "other-clone"
    sh("git", "clone", "-q", str(px.remote), str(other), cwd=px.tmp, env=px.env)
    (other / "extra.txt").write_text("원격에만 있는 커밋\n")
    sh("git", "add", "-A", cwd=other, env=px.env)
    sh("git", "commit", "-q", "-m", "remote-only", cwd=other, env=px.env)
    sh("git", "push", "-q", "origin", "main", cwd=other, env=px.env)
    sh("git", "fetch", "-q", "origin", cwd=px.target, env=px.env)
    remote_before = px.remote_head()
    (px.h / "docs/ok.md").write_text("바뀐 문서\n")
    px.commit()
    r = px.run(str(px.target))
    assert r.returncode == 5 and "갈라져" in r.stderr
    assert px.remote_head() == remote_before


def test_no_staging_dir_left_after_success_and_failure(px):
    assert px.run(str(px.target)).returncode == 0
    (px.h / "docs/bad.md").write_text("FORBIDDENWORD\n")
    px.commit()
    assert px.run(str(px.target)).returncode == 3
    assert glob.glob(str(px.tmpdir / "pubpush.*")) == [] and glob.glob(str(px.tmpdir / "pubexport.*")) == []


def test_interrupt_removes_staging_dir(px):
    # WHY: 게이트 단계에서 멈춰 세우려고 scripts-copy/public-export.sh(sleep 30 가짜)가 형제로 놓인 사본을 돌린다(스크립트가 형제 경로로 자식을 부른다).
    scripts = px.tmp / "scripts-copy"
    scripts.mkdir()
    (scripts / "public-publish-push.sh").write_text(SCRIPT.read_text())
    (scripts / "public-export.sh").write_text("#!/usr/bin/env bash\nsleep 30\n")
    (scripts / "public-export-scan.py").write_text("")
    p = subprocess.Popen(["bash", str(scripts / "public-publish-push.sh"), str(px.target)], cwd=px.tmp, env=px.env,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True)
    for _ in range(50):
        if glob.glob(str(px.tmpdir / "pubpush.*")):
            break
        time.sleep(0.1)
    assert glob.glob(str(px.tmpdir / "pubpush.*"))
    os.killpg(p.pid, signal.SIGINT)
    p.communicate(timeout=20)
    assert p.returncode != 0
    assert glob.glob(str(px.tmpdir / "pubpush.*")) == []


def test_private_harness_remote_never_receives_a_push(px):
    assert px.run(str(px.target)).returncode == 0
    refs = sh("git", "for-each-ref", cwd=px.private, env=px.env).stdout
    assert refs.strip() == ""


def test_target_inside_harness_is_refused(px):
    r = px.run(str(px.h / "docs"))
    assert r.returncode == 2 and px.remote_head() == ""


def test_annotated_tag_is_not_pushed_even_with_follow_tags_config(px):
    # WHY: scripts/public-publish-push.sh 의 --no-follow-tags 를 지우면 이 시험이 실패한다(2026-12-08 실측). 주석 달린 태그 + push.followTags=true 는 그 플래그 없이는 push 에 딸려 올라간다.
    pre = sh("bash", str(SCRIPT.parent / "public-export.sh"), "--publish", str(px.target), cwd=px.tmp, env=px.env)
    assert pre.returncode == 0 and px.remote_head() == ""
    sh("git", "config", "push.followTags", "true", cwd=px.target, env=px.env)
    assert sh("git", "tag", "-a", "v-local", "-m", "local tag", cwd=px.target, env=px.env).returncode == 0
    r = px.run(str(px.target))
    assert r.returncode == 0, r.stdout + r.stderr
    assert px.remote_head() and sh("git", "tag", cwd=px.remote, env=px.env).stdout.strip() == ""
