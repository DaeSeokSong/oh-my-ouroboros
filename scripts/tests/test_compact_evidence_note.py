"""요약(compaction) 직후 알림 훅 계약 시험 (intent/2026-12-15-spec-checklist-and-coder-checks.md 개정 22 · 24).

`settings.json` 의 `SessionStart` 가운데 matcher 가 `compact` 인 항목이 고정 글 한 줄을 내는지 본다. settings.json 은 읽기만 한다.
명령은 `scripts/hook_deny_wrap_install.py` 가 감싼 꼴이어도 안쪽 명령을 꺼내 검사한다.
실행: uv run --with pytest pytest scripts/tests/test_compact_evidence_note.py -q -p no:cacheprovider
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SETTINGS = ROOT / "settings.json"
sys.path.insert(0, str(ROOT / "scripts"))
import hook_deny_wrap_install as inst

NOTE = ("📌 요약 직후: 요약문에 남은 숫자 · 범위 · «모두» · 원인 · 다음 계획은 근거가 아니다. 그런 문장을 쓰기 전에 "
        "원자료의 그 줄을 다시 연다(열 수 없으면 «미확인» 으로 적는다). 요약 뒤에 새로 만든 표나 연 목록도 일부일 수 있다. "
        "범위 · 개수 · «모두 · 뿐 · 없음» 은 추리기 전 줄 전체에서 확인하고 쓴다. 까닭: rules-lazy/context-management.md § 자동 compact")


def session_start_entries():
    return json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]["SessionStart"]


def compact_hook():
    entries = [e for e in session_start_entries() if e.get("matcher") == "compact"]
    assert len(entries) == 1
    assert len(entries[0]["hooks"]) == 1
    return entries[0]["hooks"][0]


def inner_command(command):
    return inst.unwrap(command) or command


@pytest.fixture(params=["as_registered", "wrapped"])
def command(request):
    registered = compact_hook()["command"]
    if request.param == "wrapped":
        plain = inner_command(registered)
        registered = inst.wrap("inline", plain, log=True)
        assert registered != plain
    return registered


def test_settings_is_valid_json():
    assert isinstance(json.loads(SETTINGS.read_text(encoding="utf-8")), dict)


def test_exactly_one_compact_entry_with_one_short_command_hook():
    hook = compact_hook()
    assert hook["type"] == "command"
    assert 0 < hook["timeout"] <= 5


def test_command_prints_one_evidence_line(command):
    p = subprocess.run(["bash", "-c", inner_command(command)], capture_output=True, text=True, encoding="utf-8",
                       stdin=subprocess.DEVNULL, check=False, timeout=5)
    assert (p.returncode, p.stderr, p.stdout) == (0, "", NOTE + "\n")


def test_note_stays_out_of_other_session_starts():
    others = [h.get("command", "") for e in session_start_entries() if e.get("matcher") != "compact" for h in e["hooks"]]
    assert others
    assert not [c for c in others if "요약문에 남은" in c]


def test_command_is_fixed_text(command):
    inner = inner_command(command)
    assert "$" not in inner and "`" not in inner
