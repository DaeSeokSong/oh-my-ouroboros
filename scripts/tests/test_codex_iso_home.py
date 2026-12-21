"""codex-iso-home.sh 시험(임시 HOME, 실제 ~/.codex · ~/codex-exchange 는 건드리지 않는다).

실행: uv run --with pytest python -m pytest scripts/tests/test_codex_iso_home.py -q
REF: docs/superpowers/plans/2026-12-20-harness-sync.md 7절 · 13절(결정 Z4 · D8 · D2)
"""
import importlib.util
import os
import stat
import subprocess
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
SH = SCRIPTS / "codex-iso-home.sh"
GATE = SCRIPTS / "external-model-gate.py"


@pytest.fixture
def home(tmp_path):
    h = tmp_path / "home"
    (h / ".codex").mkdir(parents=True)
    (h / ".codex/auth.json").write_text('{"v": 1}\n', encoding="utf-8")
    return h


def run(home, *args, path_prefix=None):
    env = {k: v for k, v in os.environ.items() if k != "CODEX_HOME"}
    env["HOME"] = str(home)
    if path_prefix:
        env["PATH"] = f"{path_prefix}:{env['PATH']}"
    return subprocess.run(["bash", str(SH), *args], capture_output=True, text=True, env=env, check=False)


def iso(home):
    return home / "codex-exchange/.home"


def gate_problem(home, path):
    spec = importlib.util.spec_from_file_location("ext_gate_iso", GATE)
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    g.HOME = home
    return g.codex_home_problem(path)


def test_prepare_creates_home_and_link(home):
    r = run(home, "prepare")
    assert r.returncode == 0, r.stderr
    d = iso(home)
    assert r.stdout.strip() == str(d.resolve())
    assert stat.S_IMODE(d.stat().st_mode) == 0o700
    assert (d / "auth.json").is_symlink()
    assert os.path.realpath(d / "auth.json") == os.path.realpath(home / ".codex/auth.json")
    assert sorted(p.name for p in d.iterdir()) == ["auth.json"]
    assert gate_problem(home, r.stdout.strip()) is None


def test_prepare_twice_is_same(home):
    first = run(home, "prepare")
    link = os.readlink(iso(home) / "auth.json")
    second = run(home, "prepare")
    assert second.returncode == 0 and second.stdout == first.stdout
    assert os.readlink(iso(home) / "auth.json") == link


def test_status_reads_only(home):
    r = run(home, "status")
    assert r.returncode == 1 and "없음" in r.stdout
    assert not (home / "codex-exchange").exists()
    run(home, "prepare")
    r = run(home, "status")
    assert r.returncode == 0 and "깨끗함" in r.stdout


def test_status_without_link_does_not_create(home):
    iso(home).mkdir(parents=True, mode=0o700)
    r = run(home, "status")
    assert r.returncode == 1 and "auth.json 링크 없음" in r.stdout
    assert not os.path.lexists(iso(home) / "auth.json")


def test_missing_original_exits_1_and_creates_nothing(home):
    (home / ".codex/auth.json").unlink()
    for mode in ("prepare", "status"):
        r = run(home, mode)
        assert r.returncode == 1 and "원본 로그인 파일이 없음" in r.stderr
    assert not (home / "codex-exchange").exists()


def test_broken_link_after_original_removed(home):
    run(home, "prepare")
    (home / ".codex/auth.json").unlink()
    assert run(home, "prepare").returncode == 1
    assert gate_problem(home, str(iso(home))) is not None


@pytest.mark.parametrize("name, kind", [("AGENTS.md", "file"), ("AGENTS.override.md", "file"), ("config.toml", "file"),
                                        ("hooks.json", "file"), ("hooks", "dir"), ("skills/mine", "dir"),
                                        ("skills/note.md", "file"), ("skills/.system", "link"), ("skills", "file")])
def test_risky_files_exit_1_and_are_kept(home, tmp_path, name, kind):
    run(home, "prepare")
    p = iso(home) / name
    p.parent.mkdir(parents=True, exist_ok=True)
    if kind == "dir":
        p.mkdir()
    elif kind == "link":
        p.symlink_to(tmp_path, target_is_directory=True)
    else:
        p.write_text("x\n", encoding="utf-8")
    for mode in ("prepare", "status"):
        r = run(home, mode)
        assert r.returncode == 1 and "규칙 · 설정 파일" in r.stderr, (mode, r.stderr)
    assert os.path.lexists(p)
    assert gate_problem(home, str(iso(home))) is not None


def test_codex_made_config_toml_after_prepare(home):
    out = run(home, "prepare").stdout.strip()
    (iso(home) / "config.toml").write_text("[notice]\n", encoding="utf-8")
    assert run(home, "prepare").returncode == 1
    assert (iso(home) / "config.toml").exists()
    assert "규칙 · 설정 파일" in gate_problem(home, out)


def test_system_skills_folder_is_allowed(home):
    run(home, "prepare")
    (iso(home) / "skills/.system/imagegen").mkdir(parents=True)
    r = run(home, "prepare")
    assert r.returncode == 0, r.stderr
    assert gate_problem(home, r.stdout.strip()) is None


def test_auth_regular_file_is_kept(home):
    iso(home).mkdir(parents=True, mode=0o700)
    (iso(home) / "auth.json").write_text("copy\n", encoding="utf-8")
    r = run(home, "prepare")
    assert r.returncode == 1 and "일반 파일" in r.stderr
    assert (iso(home) / "auth.json").read_text(encoding="utf-8") == "copy\n"
    assert gate_problem(home, str(iso(home))) is not None


def test_auth_link_to_other_file(home):
    iso(home).mkdir(parents=True, mode=0o700)
    other = home / "other.json"
    other.write_text("{}\n", encoding="utf-8")
    (iso(home) / "auth.json").symlink_to(other)
    r = run(home, "prepare")
    assert r.returncode == 1 and "아닌 곳을 가리킴" in r.stderr


def test_home_symlink_refused(home, tmp_path):
    (home / "codex-exchange").mkdir()
    iso(home).symlink_to(home / ".codex", target_is_directory=True)
    r = run(home, "prepare")
    assert r.returncode == 1 and "심볼릭 링크" in r.stderr


def test_parent_symlink_into_repo_refused(home):
    repo = home / "workspace/.codex"
    repo.mkdir(parents=True)
    (repo / ".home").mkdir()
    (home / "codex-exchange").symlink_to(repo, target_is_directory=True)
    r = run(home, "prepare")
    assert r.returncode == 1


def test_loose_permissions_fixed_by_prepare(home):
    iso(home).mkdir(parents=True)
    iso(home).chmod(0o755)
    (iso(home) / "auth.json").symlink_to(home / ".codex/auth.json")
    r = run(home, "status")
    assert r.returncode == 1 and "0700" in r.stdout
    assert run(home, "prepare").returncode == 0
    assert stat.S_IMODE(iso(home).stat().st_mode) == 0o700


@pytest.mark.parametrize("mode", [0o770, 0o775, 0o707, 0o757])
def test_group_or_other_writable_home_refused_and_kept(home, mode):
    run(home, "prepare")
    iso(home).chmod(mode)
    for m in ("prepare", "status"):
        r = run(home, m)
        assert r.returncode == 1 and "그룹 · 기타 쓰기" in r.stderr, (m, r.stderr)
    assert stat.S_IMODE(iso(home).stat().st_mode) == mode
    iso(home).chmod(0o700)


def test_other_owner_refused(home, tmp_path):
    run(home, "prepare")
    fake = tmp_path / "fakebin"
    fake.mkdir()
    (fake / "id").write_text("#!/bin/sh\necho 99999\n", encoding="utf-8")
    (fake / "id").chmod(0o755)
    for m in ("prepare", "status"):
        r = run(home, m, path_prefix=str(fake))
        assert r.returncode == 1 and "소유자" in r.stderr, (m, r.stderr)


def test_after_codex_dir_becomes_repo_link(home):
    repo = home / "workspace/.codex"
    repo.parent.mkdir(parents=True)
    (home / ".codex").rename(repo)
    (home / ".codex").symlink_to(repo, target_is_directory=True)
    r = run(home, "prepare")
    assert r.returncode == 0, r.stderr
    assert os.readlink(iso(home) / "auth.json") == os.path.realpath(repo / "auth.json")
    assert gate_problem(home, r.stdout.strip()) is None


def test_token_refresh_through_link_updates_original(home):
    run(home, "prepare")
    target = Path(os.path.realpath(iso(home) / "auth.json"))
    target.write_text('{"v": 2}\n', encoding="utf-8")
    assert (home / ".codex/auth.json").read_text(encoding="utf-8") == '{"v": 2}\n'
    assert (iso(home) / "auth.json").is_symlink() and run(home, "status").returncode == 0


@pytest.mark.parametrize("args", [(), ("bogus",), ("prepare", "x")])
def test_usage(home, args):
    assert run(home, *args).returncode == 64
