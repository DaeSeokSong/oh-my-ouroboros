"""public-export.sh 회귀 테스트 (임시 HOME 의 가짜 하네스 저장소 — 실제 하네스·공개 미러는 건드리지 않는다).

실행: uv run --with pytest python -m pytest scripts/tests/test_public_export.py -q
REF: knowledge/harness/code-history/scripts__tests__test_public_export.py.md
"""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "public-export.sh"


def sh(*args, cwd, env):
    return subprocess.run(list(args), check=False, cwd=cwd, env=env, capture_output=True, text=True)


@pytest.fixture
def ex(tmp_path):
    home = tmp_path / "home"
    h = home / ".claude"
    (h / "config").mkdir(parents=True)
    (h / "docs").mkdir()
    (h / "public").mkdir()
    (h / "config/public-export-rules.txt").write_text("a|docs\nf|FORBIDDENWORD\n")
    (h / "docs/ok.md").write_text("깨끗한 문서\n")
    (h / "public/README.md").write_text("공개 README\n")
    env = {**os.environ, "HOME": str(home), "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    sh("git", "init", "-q", cwd=h, env=env)

    def commit():
        sh("git", "add", "-A", cwd=h, env=env)
        sh("git", "commit", "-q", "-m", "x", cwd=h, env=env)

    def run(*args):
        return sh("bash", str(SCRIPT), *args, cwd=tmp_path, env=env)

    commit()
    return type("X", (), {"h": h, "tmp": tmp_path, "run": run, "commit": staticmethod(commit), "env": env})


def test_publish_refuses_non_mirror_nonempty_target_and_keeps_files(ex):
    target = ex.tmp / "precious"
    target.mkdir()
    (target / "mine.txt").write_text("소중한 파일")
    r = ex.run("--publish", str(target))
    assert r.returncode == 2 and "미러 표식" in r.stderr
    assert (target / "mine.txt").read_text() == "소중한 파일"


def test_publish_ok_into_empty_dir_then_marker_allows_resync(ex):
    target = ex.tmp / "mirror"
    r = ex.run("--publish", str(target))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (target / "docs/ok.md").exists() and (target / ".public-export-mirror").exists()
    (target / "stale.txt").write_text("지워져야 하는 옛 파일")
    assert ex.run("--publish", str(target)).returncode == 0
    assert not (target / "stale.txt").exists()


def test_publish_accepts_mirror_origin_without_marker(ex):
    target = ex.tmp / "mirror2"
    target.mkdir()
    sh("git", "init", "-q", cwd=target, env=ex.env)
    sh("git", "remote", "add", "origin", "https://github.com/x/oh-my-ouroboros.git", cwd=target, env=ex.env)
    (target / "old.txt").write_text("옛 파일")
    assert ex.run("--publish", str(target)).returncode == 0


def test_publish_relative_target_is_resolved_from_callers_cwd_not_harness(ex):
    sub = ex.tmp / "sub"
    sub.mkdir()
    r = sh("bash", str(SCRIPT), "--publish", "m", cwd=sub, env=ex.env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (sub / "m/docs/ok.md").exists() and (sub / "m/.public-export-mirror").exists()
    assert not (ex.h / "m").exists()


def test_publish_refuses_target_inside_harness(ex):
    r = ex.run("--publish", str(ex.h / "docs"))
    assert r.returncode == 2


def test_forbidden_word_in_path_name_blocks(ex):
    (ex.h / "docs/FORBIDDENWORD-notes.md").write_text("본문은 깨끗\n")
    ex.commit()
    r = ex.run()
    assert r.returncode == 3 and "경로 이름" in r.stdout


def test_invalid_utf8_file_is_not_skipped_by_gate(ex):
    (ex.h / "docs/bad.bin").write_bytes(b"\x00\xff\xfe FORBIDDENWORD \xff\n")
    ex.commit()
    assert ex.run().returncode == 3


def test_empty_allowlist_refuses_instead_of_publishing_everything(ex):
    (ex.h / "config/public-export-rules.txt").write_text("f|FORBIDDENWORD\n")
    ex.commit()
    r = ex.run()
    assert r.returncode == 2 and "allowlist" in r.stderr


def test_untracked_public_files_are_not_staged(ex):
    (ex.h / "public/leak.txt").write_text("미추적 잔재\n")
    target = ex.tmp / "mirror3"
    assert ex.run("--publish", str(target)).returncode == 0
    assert (target / "README.md").exists() and not (target / "leak.txt").exists()


def test_stage_out_keeps_sanitized_copy_and_does_not_publish(ex):
    out = ex.tmp / "stage"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "docs/ok.md").read_text() == "깨끗한 문서\n" and (out / "README.md").exists()
    assert not (ex.tmp / "home/workspace/oh-my-ouroboros").exists()


def test_stage_out_keeps_copy_even_when_gate_blocks(ex):
    (ex.h / "docs/bad.md").write_text("FORBIDDENWORD 남음\n")
    ex.commit()
    out = ex.tmp / "stage2"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 3 and "금지 패턴" in r.stdout
    assert (out / "docs/bad.md").exists()


def test_stage_out_refuses_nonempty_dir(ex):
    out = ex.tmp / "busy"
    out.mkdir()
    (out / "x.txt").write_text("x")
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 2 and (out / "x.txt").read_text() == "x"


def test_stage_out_relative_path_is_resolved_from_caller_cwd(ex):
    r = ex.run("--stage-out", "rel-stage")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (ex.tmp / "rel-stage/docs/ok.md").exists()
    assert not (ex.h / "rel-stage").exists()


def test_stage_out_refuses_tracked_place_inside_harness_and_symlink(ex):
    r = ex.run("--stage-out", str(ex.h / "docs-out"))
    assert r.returncode == 2 and not (ex.h / "docs-out").exists()
    assert ex.run("--stage-out", str(ex.h / ".scratch/s1")).returncode == 0
    real = ex.tmp / "real-out"
    real.mkdir()
    link = ex.tmp / "link-out"
    link.symlink_to(real)
    assert ex.run("--stage-out", str(link)).returncode == 2
    assert oct((ex.h / ".scratch/s1").stat().st_mode & 0o777) == "0o700"


def rules(ex, body):
    (ex.h / "config/public-export-rules.txt").write_text("a|docs\na|settings.json\n" + body)
    ex.commit()


def test_d_rule_deletes_lines_only_in_glob_matched_files(ex):
    (ex.h / "docs/a.md").write_text("keep\nINTERNAL line\nkeep2\n")
    (ex.h / "docs/b.txt").write_text("INTERNAL line\n")
    rules(ex, "d|docs/*.md|INTERNAL\n")
    out = ex.tmp / "o1"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "docs/a.md").read_text() == "keep\nkeep2\n"
    assert (out / "docs/b.txt").read_text() == "INTERNAL line\n"
    assert "미적중" not in r.stdout


def test_r_rule_is_limited_to_glob(ex):
    (ex.h / "docs/a.md").write_text("see FOO here\n")
    (ex.h / "docs/b.txt").write_text("see FOO here\n")
    rules(ex, "r|docs/*.md|s/ FOO//\n")
    out = ex.tmp / "o2"
    assert ex.run("--stage-out", str(out)).returncode == 0
    assert (out / "docs/a.md").read_text() == "see here\n"
    assert (out / "docs/b.txt").read_text() == "see FOO here\n"


def test_unmatched_rule_warns_without_blocking_or_echoing_expr(ex):
    rules(ex, "d|docs/*.md|NOSUCHTEXT_SECRET\nr|nomatch/*|s/x/y/\n")
    r = ex.run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "⚠ 미적중 규칙: d|docs/*.md" in r.stdout and "⚠ 미적중 규칙: r|nomatch/*" in r.stdout
    assert "NOSUCHTEXT_SECRET" not in r.stdout + r.stderr


def test_j_rule_removes_hook_and_cleans_empty_groups(ex):
    import json
    (ex.h / "settings.json").write_text(json.dumps({"theme": "x", "hooks": {
        "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "bash ~/a/secret-hook.sh"}]},
                       {"matcher": "Edit", "hooks": [{"type": "command", "command": "bash ~/a/keep.sh"}]}],
        "Stop": [{"hooks": [{"type": "command", "command": "bash ~/a/secret-hook.sh"}]}]}}))
    rules(ex, "j|secret-hook\n")
    out = ex.tmp / "o3"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    data = json.loads((out / "settings.json").read_text())
    assert data["theme"] == "x" and "Stop" not in data["hooks"]
    assert [g["matcher"] for g in data["hooks"]["PreToolUse"]] == ["Edit"]


def test_d_rule_breaking_python_blocks_with_exit_3_but_keeps_stage_copy(ex):
    (ex.h / "docs/m.py").write_text("def f():\n    return 1\n")
    rules(ex, "d|docs/*.py|return 1\n")
    out = ex.tmp / "o4"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 3 and "정제 뒤 문법 깨짐: docs/m.py" in r.stdout
    assert (out / "docs/m.py").exists()


def test_d_rule_ere_may_contain_slash_and_hash(ex):
    (ex.h / "docs/a.md").write_text("keep\npath /internal/x # note\nkeep2\n")
    rules(ex, "d|docs/*|/internal/x # note\n")
    out = ex.tmp / "o5"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "docs/a.md").read_text() == "keep\nkeep2\n"


def settings_text(pairs):
    return "{\n" + ",\n".join(f'  "{k}": {v}' for k, v in pairs) + "\n}\n"


KEPT = [("env", '{\n    "model": "nested-stays"\n  }'), ("worktree", '"head"')]
USER_KEYS = [("model", '"opus"'), ("effortLevel", '"high"')]


@pytest.mark.parametrize("pairs", [
    KEPT + USER_KEYS,
    [KEPT[0], *USER_KEYS, KEPT[1]],
    USER_KEYS + KEPT,
    KEPT + USER_KEYS[:1],
    KEPT + USER_KEYS[1:],
    KEPT,
], ids=["last", "middle", "first", "model-only", "effort-only", "none"])
def test_user_keys_are_dropped_wherever_they_sit(ex, pairs):
    import json
    (ex.h / "settings.json").write_text(settings_text(pairs))
    rules(ex, "")
    out = ex.tmp / "s1"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "settings.json").read_text() == settings_text([p for p in pairs if p not in USER_KEYS])
    assert json.loads((out / "settings.json").read_text())["env"] == {"model": "nested-stays"}
    assert not (out / "settings.json.tmp").exists()
    assert (ex.h / "settings.json").read_text() == settings_text(pairs)


@pytest.mark.parametrize("body", [
    settings_text(KEPT + [("model", '{\n    "name": "x"\n  }')]),
    '{"effortLevel": "high"}\n',
    "\ufeff" + settings_text(KEPT + USER_KEYS),
], ids=["object-value", "one-line-json", "bom"])
def test_key_the_filter_cannot_drop_exits_2_and_leaves_target(ex, body):
    (ex.h / "settings.json").write_text(body)
    rules(ex, "")
    target = ex.tmp / "mirror-s2"
    r = ex.run("--publish", str(target))
    assert r.returncode == 2 and "남았습니다" in r.stderr, r.stdout + r.stderr
    assert not target.exists()


def test_invalid_utf8_value_does_not_hide_the_user_keys(ex):
    (ex.h / "settings.json").write_bytes(b'{\n  "note": "\xff",\n  "model": "x"\n}\n')
    rules(ex, "")
    target = ex.tmp / "mirror-s5"
    r = ex.run("--publish", str(target))
    assert r.returncode == 2 and "남았습니다" in r.stderr, r.stdout + r.stderr
    assert not target.exists()


@pytest.mark.parametrize("body", ['{\n  "model": "opus",\n', '{"model":"opus"}\n{}\n'], ids=["broken", "two-values"])
def test_settings_json_that_is_not_one_json_exits_2_and_leaves_target(ex, body):
    (ex.h / "settings.json").write_text(body)
    rules(ex, "")
    target = ex.tmp / "mirror-s6"
    r = ex.run("--publish", str(target))
    assert r.returncode == 2 and "JSON 하나로 읽지 못해 키가 빠졌는지 확인할 수 없음" in r.stderr, r.stdout + r.stderr
    assert "opus" not in r.stdout + r.stderr
    assert not target.exists()


def test_other_broken_json_is_still_caught_by_the_syntax_gate(ex):
    (ex.h / "docs/bad.json").write_text('{\n  "a": 1,\n')
    ex.commit()
    r = ex.run()
    assert r.returncode == 3 and "정제 뒤 문법 깨짐: docs/bad.json" in r.stdout


def export_copy(ex, filter_body):
    d = ex.tmp / "copy"
    d.mkdir()
    (d / "public-export.sh").write_text(SCRIPT.read_text())
    if filter_body is not None:
        (d / "settings_clean_filter.py").write_text(filter_body)
    return str(d / "public-export.sh")


@pytest.mark.parametrize("filter_body,msg", [(None, "필터가 없습니다"), ("raise SystemExit(1)\n", "실행에 실패")],
                         ids=["missing", "fails"])
def test_missing_or_failing_filter_exits_2(ex, filter_body, msg):
    (ex.h / "settings.json").write_text(settings_text(KEPT))
    rules(ex, "")
    target = ex.tmp / "mirror-s3"
    r = sh("bash", export_copy(ex, filter_body), "--publish", str(target), cwd=ex.tmp, env=ex.env)
    assert r.returncode == 2 and msg in r.stderr, r.stdout + r.stderr
    assert not target.exists()


def test_filter_is_found_when_the_script_is_called_by_relative_path(ex):
    (ex.h / "settings.json").write_text(settings_text(KEPT + USER_KEYS))
    rules(ex, "")
    export_copy(ex, (SCRIPT.parent / "settings_clean_filter.py").read_text())
    r = sh("bash", "copy/public-export.sh", "--stage-out", "s4", cwd=ex.tmp, env=ex.env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (ex.tmp / "s4/settings.json").read_text() == settings_text(KEPT)


def test_real_rules_file_has_no_line_rule_for_the_user_keys():
    real = (SCRIPT.parent.parent / "config/public-export-rules.txt").read_text(encoding="utf-8")
    assert not [ln for ln in real.splitlines() if ln.startswith("d|settings.json|")]


TOKEN_README = (
    "![s](https://img.shields.io/badge/skills-@@SKILLS@@-blue) @@SKILLS@@ skills, @@SKILLS@@ again\n"
    "agents @@AGENTS@@ / lazy @@LAZY_RULES@@ / mods @@MODS@@ / plugins @@PLUGINS@@\n"
)


def put(ex, rel, text="x\n"):
    p = ex.h / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)


def build_counted_harness(ex, readme=TOKEN_README, ko=None):
    # WHY: 센 값은 skills 3 · agents 2 · rules-lazy 4 · mods 2 · plugins 1 이고 나머지는 세면 안 되는 함정 파일이다(깊이 · 확장자 · 공백 이름 · x| 제외).
    for n in ("a", "b", "c"):
        put(ex, f"skills/{n}/SKILL.md")
    put(ex, "skills/nofile/notes.md")
    put(ex, "skills/a/sub/SKILL.md")
    put(ex, "agents/one.md")
    put(ex, "agents/a b.md")
    put(ex, "agents/notes.txt")
    put(ex, "agents/sub/deep.md")
    put(ex, "agents/secret.md")
    put(ex, "agents/.x.md")
    put(ex, "skills/foo/.SKILL.md")
    put(ex, "rules-lazy/.hidden.md")
    for n in ("w", "x", "y", "z"):
        put(ex, f"rules-lazy/{n}.md")
    for n in ("m1", "m2"):
        put(ex, f"mods/{n}/.claude-plugin/plugin.json", "{}\n")
    put(ex, "mods/m3/README.md")
    put(ex, "plugins/p1/.claude-plugin/plugin.json", "{}\n")
    put(ex, "plugins/p2/other.json", "{}\n")
    (ex.h / "public/README.md").write_text(readme)
    if ko is not None:
        (ex.h / "public/README.ko.md").write_text(ko)
    (ex.h / "config/public-export-rules.txt").write_text(
        "a|docs\na|skills\na|agents\na|rules-lazy\na|mods\na|plugins\nx|agents/secret.md\nf|FORBIDDENWORD\n")
    ex.commit()


def test_count_tokens_are_filled_from_staged_file_counts(ex):
    build_counted_harness(ex, ko="한글 @@PLUGINS@@개 · @@SKILLS@@개\n")
    out = ex.tmp / "c1"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "README.md").read_text() == (
        "![s](https://img.shields.io/badge/skills-3-blue) 3 skills, 3 again\n"
        "agents 2 / lazy 4 / mods 2 / plugins 3\n")
    assert (out / "README.ko.md").read_text() == "한글 3개 · 3개\n"
    assert "@@" not in r.stdout + r.stderr


def test_readme_without_tokens_is_byte_identical_and_silent(ex):
    build_counted_harness(ex, readme="배지 없음 @@ 한 쌍 아님\n", ko="그대로 12\n")
    out = ex.tmp / "c2"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "README.md").read_bytes() == "배지 없음 @@ 한 쌍 아님\n".encode()
    assert (out / "README.ko.md").read_bytes() == "그대로 12\n".encode()
    assert "ERROR" not in r.stderr and "표지" not in r.stdout + r.stderr


def test_unknown_marker_exits_2_naming_file_and_marker_only(ex):
    build_counted_harness(ex, readme="a @@SKILLS@@ b @@FOO@@\n")
    out = ex.tmp / "c3"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 2 and "README.md" in r.stderr and "@@FOO@@" in r.stderr
    assert not out.exists()
    assert ex.run().returncode == 2


def test_unknown_marker_with_digit_exits_2_and_known_ones_still_fill(ex):
    build_counted_harness(ex, readme="@@V2@@ @@SKILLS@@\n")
    r = ex.run("--stage-out", str(ex.tmp / "c3b"))
    assert r.returncode == 2 and "@@V2@@" in r.stderr and "@@SKILLS@@" not in r.stderr


def test_unknown_marker_in_korean_readme_also_blocks(ex):
    build_counted_harness(ex, ko="@@BAR_BAZ@@\n")
    r = ex.run("--stage-out", str(ex.tmp / "c4"))
    assert r.returncode == 2 and "README.ko.md" in r.stderr and "@@BAR_BAZ@@" in r.stderr


@pytest.mark.parametrize("tok", ["SKILLS", "AGENTS", "LAZY_RULES", "MODS", "PLUGINS"])
def test_zero_count_marker_exits_2(ex, tok):
    (ex.h / "public/README.md").write_text(f"n=@@{tok}@@\n")
    ex.commit()
    r = ex.run("--stage-out", str(ex.tmp / "c5"))
    assert r.returncode == 2 and f"@@{tok}@@" in r.stderr and "0개" in r.stderr


def test_zero_count_but_unused_marker_is_fine_and_plugins_counts_mods_alone(ex):
    put(ex, "mods/m1/.claude-plugin/plugin.json", "{}\n")
    (ex.h / "public/README.md").write_text("plugins @@PLUGINS@@ mods @@MODS@@\n")
    (ex.h / "config/public-export-rules.txt").write_text("a|docs\na|mods\n")
    ex.commit()
    out = ex.tmp / "c6"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "README.md").read_text() == "plugins 1 mods 1\n"


def test_no_readme_at_all_skips_step_silently(ex):
    sh("git", "rm", "-q", "public/README.md", cwd=ex.h, env=ex.env)
    ex.commit()
    out = ex.tmp / "c7"
    r = ex.run("--stage-out", str(out))
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (out / "README.md").exists() and r.stderr == ""
