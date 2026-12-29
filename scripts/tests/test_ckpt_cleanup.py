"""skills/ckpt-cleanup/ckpt_cleanup.py 의 삭제 스크립트 따옴표 회귀 시험(임시 폴더만 쓰고 wandb 는 가짜).

실행: uv run --with pytest python -m pytest scripts/tests/test_ckpt_cleanup.py -q
"""
import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent.parent / "skills" / "ckpt-cleanup" / "ckpt_cleanup.py"
spec = importlib.util.spec_from_file_location("ckpt_cleanup", SCRIPT)
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)

# WHY: 셸이 큰따옴표 안에서 푸는 글자($ 와 백틱)와 따옴표 · 공백 · 개행을 2026-12-25 감사 의뢰서의 목록대로 넣는다.
HOSTILE = [
    "cmd$(touch pwned_dollar)",
    "tick`touch pwned_tick`",
    "var$HOME",
    'dq"x',
    "sq'x",
    "sp ace",
    "nl\ntouch pwned_newline",
    "cr\r\x1b\u2028x",
    "한글 판",
    "keep$UNSET_VAR_FOR_TEST",
]


def build(tmp_path, monkeypatch, *flags):
    root = tmp_path / "out"
    delete = []
    for i, name in enumerate(HOSTILE):
        run_dir = root / name
        run_dir.mkdir(parents=True)
        ckpt = run_dir / f"w{i} $(touch pwned_file) `x` '\"\n.ckpt"
        ckpt.write_bytes(b"x")
        (run_dir / "train.log").write_text("log")
        delete.append((run_dir, ckpt))
    # WHY: 2026-12-25 감사: 큰따옴표 판은 «keep$UNSET_VAR_FOR_TEST» 를 «keep» 으로 풀어 이 KEEP 판의 같은 이름 파일을 지운다.
    keep = root / "keep"
    keep.mkdir()
    twin = keep / delete[-1][1].name
    twin.write_bytes(b"k")
    runs = [{"id": str(i), "name": d.name, "state": "crashed", "tags": []} for i, (d, _) in enumerate(delete)]
    runs.append({"id": "k", "name": "keep", "state": "finished", "tags": ["keep"]})
    monkeypatch.setattr(cc, "fetch_wandb_runs", lambda entity, project: runs)
    monkeypatch.setattr(cc, "match_run", lambda name, wandb_runs: next(r for r in wandb_runs if r["name"] == name))
    plan_dir = tmp_path / "plan"
    monkeypatch.setattr(sys, "argv", ["ckpt_cleanup.py", "--root", str(root), "--wandb-entity", "e",
                                      "--wandb-project", "p", "--emit-plan", "--out-dir", str(plan_dir), *flags])
    cc.main()
    (script,) = plan_dir.glob("purge_ckpts_*.sh")
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    return script, delete, twin, cwd


def rm_args(script, cwd):
    """WHY: rm 을 함수로 바꿔 bash 가 실제로 읽은 인자를 NUL 로 구분해 받는다(2026-12-25 성공 기준 2: 글자까지 같음)."""
    out = subprocess.run(["bash", "-c", 'rm() { printf "%s\\0" "$@"; }; source "$1"', "_", str(script)],
                         cwd=cwd, capture_output=True, check=True, timeout=30).stdout
    return out.decode("utf-8").split("\0")[:-1]


@pytest.mark.parametrize("flags", [(), ("--purge-run-dir",)])
def test_shell_reads_exactly_the_original_paths(tmp_path, monkeypatch, flags):
    script, delete, _, cwd = build(tmp_path, monkeypatch, *flags)
    flag = "-rf" if flags else "-f"
    want = sorted(str(d if flags else f) for d, f in delete)
    got = rm_args(script, cwd)
    assert got[0::2] == [flag] * len(delete)
    assert sorted(got[1::2]) == want
    assert list(cwd.iterdir()) == []


def test_running_the_script_removes_only_the_targets(tmp_path, monkeypatch):
    script, delete, twin, cwd = build(tmp_path, monkeypatch)
    subprocess.run(["bash", str(script)], cwd=cwd, check=True, capture_output=True, timeout=30)
    assert [f for _, f in delete if f.exists()] == []
    assert all((d / "train.log").exists() for d, _ in delete)
    assert twin.read_bytes() == b"k"
    assert list(cwd.iterdir()) == []


def test_running_the_purge_run_dir_script_removes_only_the_run_dirs(tmp_path, monkeypatch):
    script, delete, twin, cwd = build(tmp_path, monkeypatch, "--purge-run-dir")
    subprocess.run(["bash", str(script)], cwd=cwd, check=True, capture_output=True, timeout=30)
    assert [d for d, _ in delete if d.exists()] == []
    assert twin.read_bytes() == b"k"
    assert list(cwd.iterdir()) == []


def purge_run_dirs(tmp_path, monkeypatch, capsys, ckpts):
    """WHY: {run 디렉토리(뿌리 기준, '.' 은 뿌리): tier} 를 만들고 --purge-run-dir 계획을 낸다(2026-12-25 지시: 품은 폴더는 파일 단위)."""
    root = tmp_path / "out"
    runs = []
    for rel, tier in ckpts.items():
        run_dir = root / rel
        ckpt_dir = run_dir / "checkpoints" if rel == "." else run_dir
        ckpt_dir.mkdir(parents=True, exist_ok=True)
        (ckpt_dir / "m.ckpt").write_bytes(b"x")
        (run_dir / "note.log").write_text("log")
        state, tags = {"DELETE": ("crashed", []), "KEEP": ("finished", ["keep"]),
                       "HOLD": ("finished", ["ambiguous"])}[tier]
        runs.append({"id": rel, "name": run_dir.name, "state": state, "tags": tags})
    (root / "notes.txt").write_text("root file")
    monkeypatch.setattr(cc, "fetch_wandb_runs", lambda entity, project: runs)
    monkeypatch.setattr(cc, "match_run", lambda name, wandb_runs: next(r for r in wandb_runs if r["name"] == name))
    plan_dir = tmp_path / "plan"
    monkeypatch.setattr(sys, "argv", ["ckpt_cleanup.py", "--root", str(root), "--wandb-entity", "e",
                                      "--wandb-project", "p", "--emit-plan", "--out-dir", str(plan_dir),
                                      "--purge-run-dir"])
    cc.main()
    (script,) = plan_dir.glob("purge_ckpts_*.sh")
    args = rm_args(script, tmp_path)
    calls = sorted((flag, str(Path(p).relative_to(root))) for flag, p in zip(args[0::2], args[1::2], strict=True))
    subprocess.run(["bash", str(script)], cwd=tmp_path, check=True, capture_output=True, timeout=30)
    return root, calls, script.read_text(encoding="utf-8"), capsys.readouterr().out


def test_checkpoints_directly_under_root_never_removes_the_root(tmp_path, monkeypatch, capsys):
    root, calls, text, out = purge_run_dirs(tmp_path, monkeypatch, capsys, {".": "DELETE"})
    assert calls == [("-f", "checkpoints/m.ckpt")]
    assert (root / "notes.txt").exists() and (root / "note.log").exists()
    assert not (root / "checkpoints/m.ckpt").exists()
    assert "# out — state:crashed, 1B, 파일 단위(스캔 뿌리)\n" in text
    assert "--purge-run-dir: 1건은 폴더째 대신 파일 단위로" in out


@pytest.mark.parametrize("inner", ["KEEP", "HOLD", "DELETE"])
@pytest.mark.parametrize("child", ["parent/child", "parent/mid/child"], ids=["direct", "deeper"])
def test_run_dir_holding_another_run_is_removed_file_by_file(tmp_path, monkeypatch, capsys, inner, child):
    root, calls, text, out = purge_run_dirs(tmp_path, monkeypatch, capsys, {"parent": "DELETE", child: inner})
    want = [("-f", "parent/m.ckpt")] + ([("-rf", child)] if inner == "DELETE" else [])
    assert calls == sorted(want)
    assert (root / "parent/note.log").exists() and not (root / "parent/m.ckpt").exists()
    assert (root / child / "m.ckpt").exists() == (inner != "DELETE")
    assert (root / "notes.txt").exists()
    assert "# parent — state:crashed, 1B, 파일 단위(다른 실행 폴더를 품음)\n" in text
    assert "--purge-run-dir: 1건은 폴더째 대신 파일 단위로" in out


def test_name_prefix_neighbour_and_plain_run_are_still_removed_whole(tmp_path, monkeypatch, capsys):
    root, calls, text, out = purge_run_dirs(tmp_path, monkeypatch, capsys,
                                            {"run1": "DELETE", "run10": "KEEP", "solo": "DELETE"})
    assert calls == [("-rf", "run1"), ("-rf", "solo")]
    assert not (root / "run1").exists() and not (root / "solo").exists()
    assert (root / "run10/m.ckpt").exists() and (root / "notes.txt").exists()
    assert "파일 단위" not in text + out
    assert out.rstrip("\n").splitlines()[-1].startswith("실행은 검토 후 사용자 직접: bash ")


def test_interrupted_write_keeps_the_old_script_and_leaves_no_temp(tmp_path, monkeypatch, capsys):
    plan_dir = tmp_path / "plan"
    plan_dir.mkdir()
    old = plan_dir / "purge_ckpts_20261225_000000.sh"
    old.write_text("old script\n")
    monkeypatch.setattr(cc.time, "strftime", lambda fmt: "20261225_000000")
    real = Path.write_text

    def cut(self, data, *args, **kwargs):
        if "purge_ckpts_" not in self.name:
            return real(self, data, *args, **kwargs)
        real(self, data[: len(data) // 2])
        raise OSError("disk full")

    monkeypatch.setattr(Path, "write_text", cut)
    with pytest.raises(OSError, match="disk full"):
        purge_run_dirs(tmp_path, monkeypatch, capsys, {"run1": "DELETE"})
    assert old.read_text() == "old script\n"
    assert sorted(p.name for p in plan_dir.iterdir()) == ["ckpt_cleanup_plan_20261225_000000.json", old.name]


def test_comment_line_stays_on_one_line(tmp_path, monkeypatch):
    script, _, _, _ = build(tmp_path, monkeypatch)
    text = script.read_bytes().decode("utf-8")
    assert "# nl\\ntouch pwned_newline — state:crashed, 1B\n" in text
    assert "# cr\\r\\x1b\\u2028x — state:crashed, 1B\n" in text
    assert "# 한글 판 — state:crashed, 1B\n" in text
