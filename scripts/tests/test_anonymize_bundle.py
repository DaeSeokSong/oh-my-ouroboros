"""anonymize_bundle.py 시험: 경계 문자 보존 · 접두 치환 · 긴 키 우선 · 파일 구조 유지 · 문법 일치 검사 · 원문 남음 재검색 · 이진 파일 차단 · 입력 오류.

실행: uv run --with pytest python -m pytest scripts/tests/test_anonymize_bundle.py -q
격리: 임시 폴더만 쓴다. 외부 호출 없음. 예시 값은 가짜(/home/example · ProjectX)다.
REF: docs/superpowers/plans/2026-11-26-external-bundle-anonymize.md §2 · §6
"""
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parent.parent / "anonymize_bundle.py"
_spec = importlib.util.spec_from_file_location("anonymize_bundle", SCRIPT)
ab = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ab)

MAP = {"literals": {"ProjectX": "PROJ", "Example Hospital": "HOSP"},
       "path_prefixes": {"/home/example": "/ROOT"}}


def anon(text, mapping=MAP):
    rules, pat = ab.build_rules(mapping)
    counts = {}
    return ab.anonymize(text.encode(), rules, pat, counts).decode(), counts


def bash_n(path):
    return subprocess.run(["bash", "-n", str(path)], capture_output=True, check=False).returncode


def run_cli(*args):
    return subprocess.run([sys.executable, "-I", str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, check=False)


@pytest.mark.parametrize("src, want", [
    ('X="${V:-/home/example/a/b.txt}"', 'X="${V:-/ROOT/a/b.txt}"'),
    ("(/home/example/a)", "(/ROOT/a)"),
    ("[/home/example/a]", "[/ROOT/a]"),
    ("cd /home/example/a; ls", "cd /ROOT/a; ls"),
    ("cat /home/example/a| wc", "cat /ROOT/a| wc"),
    ("echo `ls /home/example/a`", "echo `ls /ROOT/a`"),
    ("p='/home/example/a' q=\"/home/example\"", "p='/ROOT/a' q=\"/ROOT\""),
])
def test_boundary_chars_preserved(src, want):
    assert anon(src)[0] == want


def test_prefix_replaced_whatever_follows_and_tail_is_untouched():
    assert anon("/home/examplefoo/x /home/example.bak")[0] == "/ROOTfoo/x /ROOT.bak"
    assert anon("/home/example-old/x /home/example.")[0] == "/ROOT-old/x /ROOT."
    assert anon("/home/example/a b/c")[0] == "/ROOT/a b/c"
    assert anon("end /home/example")[0] == "end /ROOT"
    assert anon("/home/example/a", {"path_prefixes": {"/home/example/": "/ROOT/"}})[0] == "/ROOT/a"


def test_literals_longest_first_and_single_pass():
    out, counts = anon("ProjectX Proj", {"literals": {"Proj": "P", "ProjectX": "Q"}})
    assert out == "Q P"
    assert counts == {"literals[0]": 1, "literals[1]": 1}
    assert anon("ab", {"literals": {"a": "b", "b": "c"}})[0] == "bc"


def test_empty_key_rejected():
    with pytest.raises(ValueError):
        ab.build_rules({"literals": {"": "x"}})


def test_non_string_key_or_value_rejected():
    for bad in ({"literals": {1: "x"}}, {"path_prefixes": {"/home/example": None}}):
        with pytest.raises(TypeError):
            ab.build_rules(bad)


def test_duplicate_key_warns_with_label_only(capsys):
    rules, pat = ab.build_rules({"literals": {"/home/example": "/A"}, "path_prefixes": {"/home/example/": "/B"}})
    err = capsys.readouterr().err
    assert "path_prefixes[0]" in err and "무시" in err and "/home/example" not in err and "/A" not in err
    assert ab.anonymize(b"/home/example/x", rules, pat, {}) == b"/A/x"
    ab.build_rules({"path_prefixes": {"/home/example": "/A", "/home/example/": "/B"}})
    assert "path_prefixes[1]" in capsys.readouterr().err
    ab.build_rules(MAP)
    assert capsys.readouterr().err == ""


def test_old_regex_breaks_bash_but_helper_keeps_result(tmp_path):
    body = 'X="${VAR:-/home/example/data/run}"\necho "$X"\n'
    (tmp_path / "orig.sh").write_text(body)
    (tmp_path / "old.sh").write_text(re.sub(r'/home/example/[^\s"\')]+', "/ROOT/data", body))
    (tmp_path / "new.sh").write_text(anon(body)[0])
    assert bash_n(tmp_path / "orig.sh") == 0
    assert bash_n(tmp_path / "old.sh") != 0
    assert bash_n(tmp_path / "new.sh") == bash_n(tmp_path / "orig.sh")


def make_bundle(root):
    (root / "sub/deep").mkdir(parents=True)
    (root / "empty").mkdir()
    sh = root / "sub/deep/run.sh"
    sh.write_text('D="${DATA:-/home/example/ProjectX/data}"\necho "$D"\n')
    sh.chmod(0o755)
    (root / "train.py").write_text('ROOT = "/home/example/ProjectX"\nprint(ROOT)\n')
    (root / "note.md").write_text("Example Hospital ProjectX\n")
    (root / "img.bin").write_bytes(b"\x00\x01/home/example/ProjectX\x00")


def test_tree_names_structure_binary_and_quiet_output(tmp_path):
    src, out, mp = tmp_path / "src", tmp_path / "out", tmp_path / "map.json"
    src.mkdir()
    make_bundle(src)
    mp.write_text(json.dumps(MAP))
    r = run_cli("--src", src, "--out", out, "--map", mp, "--allow-binary")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "알림 이진 파일은 치환 못 함" in r.stdout and "img.bin" in r.stdout
    assert sorted(x.relative_to(out) for x in out.rglob("*")) == sorted(x.relative_to(src) for x in src.rglob("*"))
    assert (out / "img.bin").read_bytes() == (src / "img.bin").read_bytes()
    assert (out / "sub/deep/run.sh").read_text() == 'D="${DATA:-/ROOT/PROJ/data}"\necho "$D"\n'
    assert (out / "note.md").read_text() == "HOSP PROJ\n"
    assert os.stat(out / "sub/deep/run.sh").st_mode & stat.S_IXUSR
    for value in ("ProjectX", "Example Hospital", "/home/example", "PROJ", "HOSP", "/ROOT"):
        assert value not in r.stdout + r.stderr
    assert "문법 일치: 통과" in r.stdout


def test_cli_refuses_nonempty_out_and_symlink(tmp_path):
    src, out, mp = tmp_path / "src", tmp_path / "out", tmp_path / "map.json"
    src.mkdir()
    out.mkdir()
    (out / "x").write_text("x")
    mp.write_text(json.dumps(MAP))
    (src / "a.txt").write_text("a")
    assert run_cli("--src", src, "--out", out, "--map", mp).returncode == 2
    os.symlink(tmp_path / "map.json", src / "link")
    r = run_cli("--src", src, "--out", tmp_path / "out2", "--map", mp)
    assert r.returncode == 2 and "심볼릭 링크" in r.stderr


def run_tree(tmp_path, files, mapping, *extra):
    src, out, mp = tmp_path / "src", tmp_path / "out", tmp_path / "map.json"
    src.mkdir(parents=True)
    for rel, data in files.items():
        (src / rel).write_bytes(data)
    mp.write_text(json.dumps(mapping))
    return run_cli("--src", src, "--out", out, "--map", mp, *extra), out


@pytest.mark.parametrize("data", [b"\x00\x01/home/example/ProjectX\x00", "ProjectX\n".encode("utf-16")])
def test_binary_file_blocks_unless_allowed(tmp_path, data):
    r, out = run_tree(tmp_path / "a", {"blob.dat": data, "ok.md": b"ProjectX\n"}, MAP)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "실패 이진 파일은 치환 못 함 · 이름이 남을 수 있음(보내지 마라)" in r.stdout and "blob.dat" in r.stdout
    assert (out / "blob.dat").read_bytes() == data and (out / "ok.md").read_text() == "PROJ\n"
    r, out = run_tree(tmp_path / "b", {"blob.dat": data}, MAP, "--allow-binary")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "알림 이진 파일은 치환 못 함" in r.stdout and "blob.dat" in r.stdout
    assert (out / "blob.dat").read_bytes() == data
    assert "ProjectX" not in r.stdout + r.stderr


def test_leftover_original_other_case_blocks(tmp_path):
    r, _ = run_tree(tmp_path, {"a.md": b"ProjectX projectx PROJECTX\n"}, {"literals": {"ProjectX": "PROJ"}})
    assert r.returncode == 1, r.stdout + r.stderr
    assert "원문이 사본에 남음(보내지 마라)" in r.stdout and "literals[0]" in r.stdout and "2건" in r.stdout
    assert "projectx" not in (r.stdout + r.stderr).lower()


def test_value_containing_key_is_not_counted_as_leftover(tmp_path):
    r, out = run_tree(tmp_path, {"a.md": b"Ex\n"}, {"literals": {"Ex": "Example"}})
    assert r.returncode == 0, r.stdout + r.stderr
    assert "원문이 사본에 남음" not in r.stdout and "알림" not in r.stdout
    assert (out / "a.md").read_text() == "Example\n"


def test_overlapping_values_of_two_rules_pass(tmp_path):
    mapping = {"literals": {"ProjectX": "Alpha Beta", "Example Hospital": "Beta Gamma"}}
    r, out = run_tree(tmp_path, {"a.md": b"ProjectX / Example Hospital\n"}, mapping)
    assert r.returncode == 0, r.stdout + r.stderr
    assert (out / "a.md").read_text() == "Alpha Beta / Beta Gamma\n"


@pytest.mark.parametrize("files, mapping, label, n", [
    ({"b.txt": b"ACME and Zed Inc and Acme\n"}, {"literals": {"Acme": "X1", "Zed Inc": "Acme Holdings"}}, "literals[0]", 1),
    ({"c.txt": b"ACME CORP and Acme Corp\n"}, {"literals": {"Acme Corp": "Corp"}}, "literals[0]", 1),
])
def test_value_containing_another_key_does_not_hide_real_leftover(tmp_path, files, mapping, label, n):
    r, _ = run_tree(tmp_path, files, mapping)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "원문이 사본에 남음(보내지 마라)" in r.stdout
    assert re.search(rf"^\s+{re.escape(label)}\s+{n}건$", r.stdout.split("원문이 사본에 남음")[1], re.MULTILINE), r.stdout
    assert "acme" not in (r.stdout + r.stderr).lower() and "holdings" not in (r.stdout + r.stderr).lower()


def test_non_utf8_text_is_not_copied_and_fails(tmp_path):
    data = "예시 ProjectX\n".encode("cp949")
    with pytest.raises(UnicodeDecodeError):
        data.decode("utf-8")
    r, out = run_tree(tmp_path, {"legacy.txt": data, "ok.md": b"ProjectX\n"}, MAP)
    assert r.returncode == 1, r.stdout + r.stderr
    assert "UTF-8 아님: 치환 못 함" in r.stdout and "legacy.txt" in r.stdout
    assert not (out / "legacy.txt").exists() and (out / "ok.md").read_text() == "PROJ\n"


@pytest.mark.parametrize("mapping", [
    [], {"literal": {"ProjectX": "PROJ"}}, {"path_prefix": {"/home/example": "/ROOT"}},
    {"literals": ["ProjectX"]}, {"literals": {"ProjectX": 1}}, {"path_prefixes": "/home/example"},
    {"literals": None},
])
def test_bad_map_exits_2_without_traceback(tmp_path, mapping):
    r, _ = run_tree(tmp_path, {"a.md": b"x\n"}, mapping)
    assert r.returncode == 2 and "[중단]" in r.stderr and "Traceback" not in r.stderr
    assert "ProjectX" not in r.stderr and "/home/example" not in r.stderr


@pytest.mark.parametrize("exc", [RecursionError(), subprocess.TimeoutExpired(["bash"], 30)])
def test_undecidable_judge_is_failure(tmp_path, monkeypatch, exc):
    src, out = pair(tmp_path, {"a.sh": GOOD_SH, "b.py": GOOD_PY}, {"a.sh": GOOD_SH, "b.py": GOOD_PY})

    def boom(path, rel):
        raise exc
    monkeypatch.setattr(ab, "judge", boom)
    failures, notes = ab.syntax_check(src, out)
    assert sorted(failures) == [("a.sh", "판정 불가 · 실패"), ("b.py", "판정 불가 · 실패")] and notes == []


def pair(tmp_path, files_src, files_out):
    src, out = tmp_path / "src", tmp_path / "out"
    for root, files in ((src, files_src), (out, files_out)):
        root.mkdir()
        for rel, text in files.items():
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text)
    return src, out


GOOD_SH = 'X="${V:-/a/b}"\necho "$X"\n'
BAD_SH = 'X="${V:-/a/b"\necho "$X"\n'
GOOD_PY = "x = (1, 2)\n"
BAD_PY = "x = (1, 2\n"


def test_syntax_check_copy_only_failure(tmp_path):
    src, out = pair(tmp_path, {"a.sh": GOOD_SH, "b.py": GOOD_PY}, {"a.sh": BAD_SH, "b.py": BAD_PY})
    failures, notes = ab.syntax_check(src, out)
    assert sorted(rel for rel, _ in failures) == ["a.sh", "b.py"]
    assert all(why.startswith("원본 통과 · 사본 실패") for _, why in failures)
    assert notes == []


def test_syntax_check_missing_and_renamed(tmp_path):
    src, out = pair(tmp_path, {"run.sh": GOOD_SH, "keep.py": GOOD_PY}, {"run_anon.sh": GOOD_SH, "keep.py": GOOD_PY})
    failures, _ = ab.syntax_check(src, out)
    assert ("run.sh", "사본에 없음") in failures
    assert ("run_anon.sh", "사본에만 있음(이름 바뀜 의심)") in failures


def test_syntax_check_original_also_fails_is_note_only(tmp_path):
    src, out = pair(tmp_path, {"a.sh": BAD_SH, "b.py": BAD_PY}, {"a.sh": BAD_SH, "b.py": BAD_PY})
    failures, notes = ab.syntax_check(src, out)
    assert failures == []
    assert sorted(notes) == [("a.sh", "원본도 실패"), ("b.py", "원본도 실패")]


def test_syntax_check_clean_pair_and_py_writes_nothing(tmp_path):
    src, out = pair(tmp_path, {"a.sh": GOOD_SH, "pkg/b.py": GOOD_PY}, {"a.sh": GOOD_SH, "pkg/b.py": GOOD_PY})
    before = sorted(str(p) for p in tmp_path.rglob("*"))
    assert ab.syntax_check(src, out) == ([], [])
    assert sorted(str(p) for p in tmp_path.rglob("*")) == before


def test_check_only_cli(tmp_path):
    src, out = pair(tmp_path, {"a.sh": GOOD_SH}, {"a.sh": BAD_SH})
    r = run_cli("--src", src, "--out", out, "--check-only")
    assert r.returncode == 1 and "원본 통과 · 사본 실패" in r.stdout
    (out / "a.sh").write_text(GOOD_SH)
    assert run_cli("--src", src, "--out", out, "--check-only").returncode == 0
    assert run_cli("--help").returncode == 0
