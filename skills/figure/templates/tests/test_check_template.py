"""check_template.py 의 흐름 그림 칸 판정(--filled) 시험.

의뢰서 intent/2026-11-19-plan-html-skeleton-and-grok-overwrite.md 개정 6 가-23:
  옵션 없이는 견본 자체가 통과하고, --filled 는 흐름 그림 칸(flow: { img, alt, cap })의 경로나 설명 글이 비면 실패한다.
채운 사본은 pytest 의 tmp_path 에만 만든다(작업 트리에 남기지 않는다).
실행: python3 -m pytest -q skills/figure/templates/tests/test_check_template.py
"""

import importlib.util
import re
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent
CHECKER = HERE.parent / "check_template.py"
SKELETON = HERE.parent / "training-plan-skeleton.html"
spec = importlib.util.spec_from_file_location("check_template", CHECKER)
ct = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ct)

FULL = '{ img: "img/flow.png", alt: "단계 1 에서 단계 2 로 가는 흐름", cap: "단계 1 을 넘으면 단계 2 를 연다" }'


def plan(flow: str) -> str:
    return "<!-- 머리 -->\n<script>\nconst PLAN = {\n  meta: {},\n  flow: " + flow + ",\n  stages: [],\n};\n</script>\n"


def run(path: Path, *opts: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", str(CHECKER), *opts, str(path)], capture_output=True, text=True, check=False, timeout=120)


@pytest.mark.parametrize(
    ("flow", "ok", "words"),
    [
        (FULL, True, ["OK   흐름 그림 칸"]),
        ("{ img: 'img/flow.png', alt: '흐름', cap: '한 줄' }", True, ["OK"]),
        ('{ img: "img/f.png", alt: "닫는 } 괄호가 든 설명", cap: "x" }', True, ["OK"]),
        ('{\n    img: "img/f.png",\n    alt: "여러 줄",\n    cap: "꼴",\n  }', True, ["OK"]),
        ('{ img: null, alt: "a", cap: "c" }', False, ["FAIL 흐름 그림 칸", "img 이 비어"]),
        ('{ img: "", alt: "a", cap: "c" }', False, ["img 이 비어"]),
        ('{ img: "img/f.png", cap: "c" }', False, ["alt 이 비어"]),
        ('{ img: "img/f.png", alt: "a", cap: "   " }', False, ["cap 이 비어"]),
        ("{ img: null, alt: null, cap: null }", False, ["img · alt · cap 이 비어"]),
        ('[\n    "[단계 1] --> [단계 2]",\n  ].join("\\n")', False, ["꼴이 아닙니다"]),
        ('"[단계 1] --> [단계 2]"', False, ["꼴이 아닙니다"]),
    ],
)
def test_check_flow_cases(capsys, flow, ok, words):
    assert ct.check_flow(plan(flow)) is ok
    out = capsys.readouterr().out
    for w in words:
        assert w in out, out


def test_check_flow_reports_line_number(capsys):
    assert ct.check_flow(plan('{ img: null, alt: "a", cap: "c" }')) is False
    assert "(줄 번호 5)" in capsys.readouterr().out


def test_check_flow_missing_and_json_script_ignored(capsys):
    text = '<script type="application/json" id="x">{"flow": {"img": "a"}}</script>\n<script>const PLAN = { stages: [] };</script>'
    assert ct.check_flow(text) is False
    assert "flow 칸이 없습니다" in capsys.readouterr().out


def test_skeleton_passes_without_option():
    res = run(SKELETON)
    assert res.returncode == 0, res.stdout
    assert res.stdout.strip().splitlines()[-1] == "PASS"
    assert "흐름 그림 칸" not in res.stdout


def filled_copy(tmp_path: Path, flow: str) -> Path:
    text = SKELETON.read_text(encoding="utf-8")
    head = ct.HEAD_RE.match(text)
    body = text[head.end():]
    body, n = re.subn(r"(// 채움\[F04\]\n)[\s\S]*?(\n  // 채움\[F05\])", lambda m: m.group(1) + "  flow: " + flow + "," + m.group(2), body)
    assert n == 1
    body = body.replace("<여기에 http(s) 주소를 적는다>", "https://example.org/ref")
    body = re.sub(r'("?img"?\s*:\s*)null', r'\1"img/x.png"', body)
    body = ct.PLACEHOLDER_RE.sub("채움값", body)
    out = tmp_path / "plan.html"
    out.write_text(text[: head.end()] + body, encoding="utf-8")
    return out


def test_filled_copy_passes_when_flow_is_full(tmp_path):
    res = run(filled_copy(tmp_path, FULL), "--filled")
    assert "OK   흐름 그림 칸" in res.stdout, res.stdout
    assert res.returncode == 0, res.stdout


@pytest.mark.parametrize(
    ("flow", "word"),
    [
        ('{ img: "", alt: "흐름", cap: "한 줄" }', "img 이 비어"),
        ('{ img: "img/flow.png", alt: "", cap: "한 줄" }', "alt 이 비어"),
        ('{ img: "img/flow.png", alt: "흐름", cap: "" }', "cap 이 비어"),
        ('[\n    "[단계 1] --> [단계 2]",\n  ].join("\\n")', "꼴이 아닙니다"),
    ],
)
def test_filled_copy_fails_when_flow_is_empty(tmp_path, flow, word):
    res = run(filled_copy(tmp_path, flow), "--filled")
    assert res.returncode == 1, res.stdout
    fails = [ln for ln in res.stdout.splitlines() if ln.startswith("FAIL ")]
    assert fails and all(ln.startswith("FAIL 흐름 그림 칸") for ln in fails), res.stdout
    assert word in res.stdout
