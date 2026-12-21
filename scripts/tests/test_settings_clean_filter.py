"""settings_clean_filter.py 회귀 테스트 — 단위 8갈래 + 임시 git 저장소 통합.

격리: 필터는 임시 저장소의 .git/config 에만 등록한다(실제 저장소 git config 불변).
실행: python3 ~/.claude/scripts/tests/test_settings_clean_filter.py → 실패 0 이면 exit 0
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
FILTER = SCRIPTS / "settings_clean_filter.py"
results = []


def check(name, ok, detail=""):
    results.append((name, ok, detail))


def run_filter(text):
    p = subprocess.run(
        [sys.executable, "-I", str(FILTER)], input=text.encode("utf-8"), capture_output=True, check=True
    )
    return p.stdout.decode("utf-8")


BASE = '{\n  "a": 1,\n  "model": "sonnet",\n  "effortLevel": "high",\n  "b": {\n    "model": "x"\n  }\n}\n'


def unit_tests():
    out = run_filter(BASE)
    check("unit_middle_keys_removed", out == '{\n  "a": 1,\n  "b": {\n    "model": "x"\n  }\n}\n', repr(out))

    text = '{\n  "a": 1,\n  "model": "sonnet"\n}\n'
    out = run_filter(text)
    check("unit_last_member_comma_fixed", out == '{\n  "a": 1\n}\n' and json.loads(out) == {"a": 1}, repr(out))

    text = '{\n  "a": 1,\n  "model": "m",\n  "effortLevel": "high"\n}\n'
    out = run_filter(text)
    check("unit_two_last_members_comma_fixed", out == '{\n  "a": 1\n}\n', repr(out))

    text = '{\n  "a": {\n    "model": "x",\n    "effortLevel": "y"\n  }\n}\n'
    check("unit_nested_same_name_kept", run_filter(text) == text)

    text = '{\n  "a": 1,\n  "model": {\n    "k": 1\n  },\n  "b": 2\n}\n'
    check("unit_multiline_value_passthrough", run_filter(text) == text)
    text = '{\n  "a": 1,\n  "effortLevel": [\n    1\n  ]\n}\n'
    check("unit_multiline_array_passthrough", run_filter(text) == text)

    text = '{\n  "a": 1,\n  "model": "x",\n  nope\n'
    check("unit_not_json_passthrough", run_filter(text) == text)

    no_nl = '{\n  "a": 1,\n  "model": "x",\n  "b": 2\n}'
    check("unit_no_trailing_newline_kept", run_filter(no_nl) == '{\n  "a": 1,\n  "b": 2\n}')
    check("unit_trailing_newline_kept", run_filter(BASE).endswith("}\n"))

    crlf = '{\r\n  "a": 1,\r\n  "model": "x"\r\n}\r\n'
    check("unit_crlf_comma_fixed", run_filter(crlf) == '{\r\n  "a": 1\r\n}\r\n', repr(run_filter(crlf)))

    once = run_filter(BASE)
    check("unit_idempotent", run_filter(once) == once)

    text = '{\n  "a": 1,\n  "b": 2\n}\n'
    check("unit_no_target_unchanged", run_filter(text) == text)
    check("unit_empty_input", run_filter("") == "")
    check("unit_only_target_keys", json.loads(run_filter('{\n  "model": "m",\n  "effortLevel": "h"\n}\n')) == {})


def git(repo, *args):
    env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull}
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True, env=env).stdout


def integration_tests():
    with tempfile.TemporaryDirectory() as tmp:
        repo = Path(tmp)
        git(repo, "init", "-q")
        git(repo, "config", "user.email", "t@example.com")
        git(repo, "config", "user.name", "t")
        git(repo, "config", "filter.harness-settings.clean", f"{sys.executable} -I {FILTER}")
        git(repo, "config", "filter.harness-settings.required", "false")
        (repo / ".gitattributes").write_text("settings.json filter=harness-settings\n")
        f = repo / "settings.json"
        f.write_text(
            '{\n  "hooks": {\n    "a": "run-a"\n  },\n  "effortLevel": "high",\n  "skipDangerousModePermissionPrompt": true,\n'
            '  "teammateMode": "auto"\n}\n'
        )
        git(repo, "add", ".gitattributes", "settings.json")
        git(repo, "commit", "-q", "-m", "base")
        head = git(repo, "show", "HEAD:settings.json")
        check("integ_committed_has_no_effort", '"effortLevel"' not in head and '"model"' not in head, head)

        f.write_text(
            '{\n  "hooks": {\n    "a": "run-a"\n  },\n  "skipDangerousModePermissionPrompt": true,\n'
            '  "teammateMode": "auto",\n  "effortLevel": "high"\n}\n'
        )
        st = git(repo, "status", "--porcelain")
        check("integ_effort_line_move_status_empty", st == "", repr(st))

        f.write_text(
            '{\n  "hooks": {\n    "a": "run-a"\n  },\n  "model": "sonnet",\n  "skipDangerousModePermissionPrompt": true,\n'
            '  "teammateMode": "auto",\n  "effortLevel": "high"\n}\n'
        )
        d = git(repo, "diff")
        check("integ_model_added_diff_empty", d == "", repr(d))
        # NEVER: 파일 크기가 바뀌면 git 2.34 의 status 는 필터를 돌리지 않고 M 으로 표시한다(실측 2026-12-17). 그래서 status 가 아니라 diff · add 로 확인한다.
        git(repo, "add", "settings.json")
        check(
            "integ_model_added_add_leaves_nothing_staged",
            git(repo, "status", "--porcelain") == "" and git(repo, "diff", "--cached") == "",
        )

        f.write_text(
            '{\n  "hooks": {\n    "a": "run-b"\n  },\n  "model": "sonnet",\n  "skipDangerousModePermissionPrompt": true,\n'
            '  "teammateMode": "auto",\n  "effortLevel": "high"\n}\n'
        )
        st = git(repo, "status", "--porcelain")
        d = git(repo, "diff")
        check(
            "integ_real_change_shows",
            st.strip() == "M settings.json" and "run-b" in d and '"model"' not in d and '"effortLevel"' not in d,
            repr(st) + d,
        )

        git(repo, "add", "settings.json")
        git(repo, "commit", "-q", "-m", "hook change")
        head = git(repo, "show", "HEAD:settings.json")
        check(
            "integ_commit_has_no_model_effort_but_real_change",
            '"model"' not in head and '"effortLevel"' not in head and "run-b" in head and "teammateMode" in head,
            head,
        )
        check("integ_committed_is_valid_json", isinstance(json.loads(head), dict))

        f.write_text(
            '{\n  "hooks": {\n    "a": "run-b"\n  },\n  "teammateMode": "auto",\n  "skipDangerousModePermissionPrompt": true\n}\n'
        )
        st = git(repo, "status", "--porcelain")
        check("integ_skip_line_move_is_shown", st.strip() == "M settings.json" and git(repo, "diff") != "", repr(st))


unit_tests()
integration_tests()
failed = [r for r in results if not r[1]]
for name, ok, detail in results:
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else f" :: {detail}"))
print(f"{len(results) - len(failed)}/{len(results)} passed, {len(failed)} failed")
sys.exit(1 if failed else 0)
