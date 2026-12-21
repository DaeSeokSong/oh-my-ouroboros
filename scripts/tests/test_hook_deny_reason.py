"""Tests for the reason column of hook-deny.tsv (docs/superpowers/plans/2026-12-14-bash-deny-reason-column.md).

Covers: every deny message of bash-write-check.sh maps to the intent table (intent/2026-12-13-bash-deny-reason-column.md
revision 1, plus the 2026-12-15 subagent-marker message and the 2026-12-21 `# MOBILE-BANG` messages), other hooks get «-», unreadable reasons get «other», hostile reason text never reaches the record, passes add no
row, the wrapper's output and record (first six columns) match the start-commit wrapper byte for byte, old-header files and
rotation, and the read-only table script hook_deny_reason_table.py.
Isolation: every run uses a temp HOME; the real ~/.claude/_audit · _usage · _cache are never read or written. No test-only
switch exists in the wrapper. No network.

Run: uv run --no-project --with pytest python -m pytest scripts/tests/test_hook_deny_reason.py -q -p no:cacheprovider
"""
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import pytest

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent
REPO = SCRIPTS.parent
WRAP = SCRIPTS / "hook-deny-wrap.sh"
BWC = SCRIPTS / "bash-write-check.sh"
SPAWN = SCRIPTS / "spawn-tree.sh"
TABLE = SCRIPTS / "hook_deny_reason_table.py"
# REF: start commit of this change (2026-12-14). The wrapper at this commit is the byte-identity baseline.
BASE = "8b1d0acf25a88aca330bdf7b613a13b188da9821"
BWC_NAME = "bash-write-check"
LEAK = "LEAKMARK_7c1e"
HEADER6 = "time\tsession\tcaller\thook\ttool\tstreak"
HEADER7 = HEADER6 + "\treason"
MAX = 2097152
MARK = "[반복 차단]"
# REF: intent/2026-12-13-bash-deny-reason-column.md revision 1 table, counted per category over the 36 deny messages,
# plus the subagent-marker message (approved, docs/superpowers/plans/2026-12-15-subagent-approved-marker.md) = 37,
# plus the 18 `# MOBILE-BANG` messages (approved, intent/2026-12-21-mobile-bang-approval.md, spec G1-G5 revision) = 55.
INTENT_COUNTS = {"redirect": 3, "file-op": 6, "in-place": 2, "interp-inline": 2, "pipe-shell": 1, "indirect": 5,
                 "download": 4, "env-change": 6, "approved": 23, "audit-ledger": 2, "other": 1}
# WHY: second reference independent of the wrapper's pair table (2026-12-14 review: count-only checks missed a tee ↔ tar
# swap). Keys are the head of each bash-write-check.sh message after «[쓰기 차단] »; each must match exactly one message.
# REF: intent/2026-12-13-bash-deny-reason-column.md revision 1 table, plus «서브에이전트의 승인 표시» from
# docs/superpowers/plans/2026-12-15-subagent-approved-marker.md constraint 3, plus the `# MOBILE-BANG` messages
# (intent/2026-12-21-mobile-bang-approval.md, category approved).
EXPECTED = {
    "파일 쓰기 리다이렉션": "redirect",
    "파일 쓰기 (tee)": "redirect",
    "awk print 리다이렉션": "redirect",
    "파일 조작 명령": "file-op",
    "tar 추출": "file-op",
    "아카이브 생성": "file-op",
    "파일 생성 도구": "file-op",
    "원격 파일 복사": "file-op",
    "find 쓰기 액션": "file-op",
    "파일 내 수정 (sed -i)": "in-place",
    "파일 내 수정 (perl/ruby -i": "in-place",
    "인라인 인터프리터 코드 내 파일 쓰기": "interp-inline",
    "인터프리터 코드가 인자로 치환": "interp-inline",
    "파이프-투-셸/인터프리터": "pipe-shell",
    "명령 위치 변수·치환 간접 실행": "indirect",
    "명령 위치 변수 간접 실행": "indirect",
    "명령 위치 토큰에 셸 전개 문자": "indirect",
    "실행 컨텍스트 내부 명령 위치 토큰에 셸 전개 문자": "indirect",
    "eval 간접 실행": "indirect",
    "파일 다운로드·저장 (curl -o/-O/--output/-c/-D)": "download",
    "파일 다운로드·저장 (curl -o/-O/--output/-c/-D — 따옴표": "download",
    "파일 다운로드·저장 (curl -w": "download",
    "파일 다운로드 저장 (wget": "download",
    "권한/소유권 변경": "env-change",
    "패키지 설치": "env-change",
    "패키지·환경 변경 (설치·제거·동기화)": "env-change",
    "패키지·환경 변경 (uv pip)": "env-change",
    "패키지·환경 변경 (python -m pip)": "env-change",
    "환경 상태 변경": "env-change",
    "# APPROVED 는 리터럴 경로의 단순 셸 명령에만 허용": "approved",
    "APPROVED 인용이 너무 짧음": "approved",
    "APPROVED 인용이 승인 발화가 아님": "approved",
    "APPROVED 인용이 사용자 프롬프트 로그에 없음": "approved",
    "서브에이전트의 승인 표시": "approved",
    "# MOBILE-BANG 표지 꼴이 틀림": "approved",
    "# MOBILE-BANG 서브에이전트의 표지": "approved",
    "# MOBILE-BANG 세션 id 를 읽지 못함": "approved",
    "# MOBILE-BANG 모바일 파일의 경로": "approved",
    "# MOBILE-BANG 모바일 모드가 켜져 있지 않음": "approved",
    "# MOBILE-BANG 프롬프트 로그의 경로": "approved",
    "# MOBILE-BANG 프롬프트 로그에 이 세션의 글이 없음": "approved",
    "# MOBILE-BANG 글이 로그에 원문 그대로 남지 않음": "approved",
    "# MOBILE-BANG 로그의 글에 제어 문자": "approved",
    "# MOBILE-BANG 글에 보이지 않는 서식 문자": "approved",
    "# MOBILE-BANG 명령에 NUL": "approved",
    "# MOBILE-BANG 현재 턴을 시작한": "approved",
    "# MOBILE-BANG 이 세션의 가장 최근 글": "approved",
    "# MOBILE-BANG «!» 뒤가 비어 있음": "approved",
    "# MOBILE-BANG 명령이 글과 다름": "approved",
    "# MOBILE-BANG 감사 원장 경로": "approved",
    "# MOBILE-BANG 이미 쓴 글": "approved",
    "# MOBILE-BANG 사용 기록을 남기지 못함": "approved",
    "감사 원장": "audit-ledger",
    "감사 로그 기록기 직접 호출": "audit-ledger",
    "jq 부재": "other",
}

EMIT = "cat >/dev/null; [ -f \"$1\" ] && cat -- \"$1\"; [ -f \"$2\" ] && cat -- \"$2\" >&2; exit \"$3\"\n"


def deny_json(reason, key="permissionDecisionReason"):
    return json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny", key: reason}},
                      ensure_ascii=False) + "\n"


def hook_messages():
    src = BWC.read_text(encoding="utf-8")

    def unq(s):
        return re.sub(r"\\(.)", r"\1", s)

    fixed, template = [], None
    for s in re.findall(r'--arg r "((?:[^"\\]|\\.)*)"', src):
        if "$REASON" in s:
            template = unq(s)
        else:
            fixed.append(unq(s))
    fixed += re.findall(r'"permissionDecisionReason":"([^"]*)"', src)
    reasons = [unq(s).replace("${CTX}", "") for s in re.findall(r'\bREASON="((?:[^"\\]|\\.)+)"', src)]
    assert template and template.count("$REASON") == 1
    return fixed + [template.replace("$REASON", r) for r in reasons]


def wrapper_cats():
    m = re.search(r'^REASON_CATS=" ([a-z -]+) "$', WRAP.read_text(encoding="utf-8"), re.MULTILINE)
    assert m, "REASON_CATS line not found in hook-deny-wrap.sh"
    return m.group(1).split()


def spawn_tree_cats():
    line = next(ln for ln in SPAWN.read_text(encoding="utf-8").splitlines() if ln.lstrip().startswith("hookdeny)"))
    m = re.search(r"\\t\(((?:[a-z-]+\|)+-)\)\)\?\)\$'", line)
    assert m, line
    return m.group(1).split("|")


def no_jq_path(tmp):
    b = tmp / "nojq-bin"
    b.mkdir(exist_ok=True)
    for t in ("bash", "sh", "cat", "mktemp", "rm", "flock", "stat", "tail", "find", "mv", "chmod", "mkdir", "head", "python3"):
        p = shutil.which(t)
        if p and not (b / t).exists():
            (b / t).symlink_to(p)
    return str(b)


@pytest.fixture
def env(tmp_path):
    emit = tmp_path / "emit.sh"
    emit.write_text("#!/usr/bin/env bash\n" + EMIT, encoding="utf-8")
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    base = {**os.environ, "HOME": str(home)}

    class E:
        tmp = tmp_path
        h = home
        tsv = home / ".claude/_audit/hook-deny.tsv"
        base_env = base
        n = 0

        @staticmethod
        def payload(sid="sess1234abcd", agent=None):
            d = {"session_id": sid, **({"agent_id": agent, "agent_type": "coder"} if agent else {}),
                 "hook_event_name": "PreToolUse", "tool_name": "Bash",
                 "tool_input": {"command": f"echo {LEAK} > /tmp/x"}, "tool_use_id": "toolu_1"}
            return json.dumps(d, ensure_ascii=False).encode()

        @staticmethod
        def files(out=None, err=None):
            E.n += 1
            o, e = tmp_path / f"o{E.n}", tmp_path / f"e{E.n}"
            if out is not None:
                o.write_bytes(out.encode() if isinstance(out, str) else out)
            if err is not None:
                e.write_bytes(err.encode() if isinstance(err, str) else err)
            return [str(o), str(e)]

        @staticmethod
        def emit(out=None, err=None, rc=0, hook=BWC_NAME, wrap=WRAP, home_=None, env=None, data=None, log_only=False):
            argv = ["bash", str(emit), *E.files(out, err), str(rc)]
            pre = ["--log-only", hook, "--"] if log_only else [hook, "--"]
            e = env or ({**E.base_env, "HOME": str(home_)} if home_ else E.base_env)
            return subprocess.run(["bash", str(wrap), *pre, *argv], input=data or E.payload(), capture_output=True,
                                  env=e, timeout=60, check=False)

        @staticmethod
        def rows(path=None):
            p = path or E.tsv
            return [ln.split("\t") for ln in p.read_text(encoding="utf-8").splitlines()] if p.exists() else []

    return E


@pytest.fixture(scope="module")
def base_wrap(tmp_path_factory):
    assert shutil.which("git"), "git is needed to read the start-commit wrapper"
    if subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", f"{BASE}^{{commit}}"], capture_output=True,
                      check=False).returncode != 0:
        pytest.skip(f"start commit {BASE[:10]} is not in this repository (shallow clone?); byte-identity check skipped")
    r = subprocess.run(["git", "-C", str(REPO), "show", f"{BASE}:scripts/hook-deny-wrap.sh"], capture_output=True, check=False)
    assert r.returncode == 0, r.stderr.decode()
    p = tmp_path_factory.mktemp("base") / "hook-deny-wrap.sh"
    p.write_bytes(r.stdout)
    return p


def test_extracts_all_55_messages():
    msgs = hook_messages()
    assert len(msgs) == 55, msgs
    assert all(m.startswith("[쓰기 차단] ") for m in msgs)
    assert sum("jq 부재" in m for m in msgs) == 1


def run_all_messages(env):
    msgs = hook_messages()
    for m in msgs:
        r = env.emit(deny_json(m))
        assert r.returncode == 0 and json.loads(r.stdout)["hookSpecificOutput"]["permissionDecision"] == "deny"
    rows = env.rows()
    assert rows[0] == HEADER7.split("\t") and len(rows) == len(msgs) + 1
    assert all(len(r) == 7 for r in rows)
    return [(m, r[6]) for m, r in zip(msgs, rows[1:], strict=True)]


# REF: docs/superpowers/plans/2026-12-14-bash-deny-reason-column.md constraint 10. Only the jq-absent message is «other»;
# a new hook message without a pair fails here.
def test_pair_table_covers_every_hook_message(env):
    pairs = run_all_messages(env)
    unpaired = [m for m, c in pairs if c == "other" and "jq 부재" not in m]
    assert not unpaired, unpaired
    assert [c for m, c in pairs if "jq 부재" in m] == ["other"]


def test_categories_match_intent_table(env):
    pairs = run_all_messages(env)
    assert Counter(c for _, c in pairs) == Counter(INTENT_COUNTS)
    assert {c for _, c in pairs} == set(wrapper_cats())


def expected_key(msg):
    body = msg.removeprefix("[쓰기 차단] ")
    keys = [k for k in EXPECTED if body.startswith(k)]
    assert len(keys) == 1, (msg, keys)
    return keys[0]


def test_expected_keys_match_hook_messages_one_to_one():
    keys = [expected_key(m) for m in hook_messages()]
    assert sorted(keys) == sorted(EXPECTED), set(EXPECTED) ^ set(keys)
    assert Counter(EXPECTED.values()) == Counter(INTENT_COUNTS)


def test_each_message_gets_its_intent_category(env):
    wrong = [(m[:40], c, EXPECTED[expected_key(m)]) for m, c in run_all_messages(env) if c != EXPECTED[expected_key(m)]]
    assert not wrong, wrong


def test_category_lists_agree():
    cats = wrapper_cats()
    assert sorted(cats) == sorted(INTENT_COUNTS)
    assert sorted(spawn_tree_cats()) == sorted([*cats, "-"])


@pytest.mark.parametrize("cmd,cat", [
    ("echo hi > out.txt", "redirect"),
    ("rm -rf build", "file-op"),
    ("sed -i s/a/b/ f.txt", "in-place"),
    ("curl -o page.html http://example.invalid/", "download"),
    ("chmod 600 f.txt", "env-change"),
])
def test_real_hook_through_wrapper(env, cmd, cat):
    data = json.dumps({"session_id": "realsess0000", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                       "tool_input": {"command": cmd}}).encode()
    e = {**env.base_env, "APPROVED_PROMPT_LOG": str(env.tmp / "no-prompts.jsonl")}
    e.pop("BWC_INNER", None)
    raw = subprocess.run(["bash", str(BWC)], input=data, capture_output=True, env=e, timeout=60, check=False)
    w = subprocess.run(["bash", str(WRAP), BWC_NAME, "--", "bash", str(BWC)], input=data, capture_output=True, env=e,
                       timeout=60, check=False)
    assert (w.returncode, w.stdout, w.stderr) == (raw.returncode, raw.stdout, raw.stderr)
    assert b'"deny"' in raw.stdout
    rows = env.rows()
    assert len(rows) == 2 and rows[1][6] == cat
    assert cmd.split()[1] not in env.tsv.read_text(encoding="utf-8")


@pytest.mark.parametrize("out,err,rc", [
    (deny_json("[쓰기 차단] 파일 쓰기 리다이렉션"), None, 0),
    (None, "[쓰기 차단] 파일 쓰기 리다이렉션\n", 2),
    ('{"decision": "block", "reason": "[쓰기 차단] 파일 쓰기 리다이렉션"}', None, 0),
])
def test_other_hooks_get_dash(env, out, err, rc):
    env.emit(out, err, rc, hook="testhook")
    env.emit(out, err, rc, hook="plan-confirm-gate")
    rows = env.rows()
    assert [r[6] for r in rows[1:]] == ["-", "-"] and all(len(r) == 7 for r in rows)


@pytest.mark.parametrize("name,out,err,rc", [
    ("exit2_only", None, "[쓰기 차단] 파일 쓰기 리다이렉션 (> 또는 >>)\n", 2),
    ("exit2_non_json_stdout", "[쓰기 차단] 파일 쓰기 리다이렉션 deny\n", "x\n", 2),
    ("old_block_form", '{"decision": "block", "reason": "[쓰기 차단] 파일 쓰기 리다이렉션"}', None, 0),
    ("empty_reason", deny_json(""), None, 0),
    ("missing_reason", deny_json("[쓰기 차단] 파일 쓰기 리다이렉션", key="other"), None, 0),
    ("number_reason", deny_json(7), None, 0),
    ("null_reason", deny_json(None), None, 0),
    ("object_reason", deny_json({"r": "[쓰기 차단] 파일 쓰기 리다이렉션"}), None, 0),
    ("no_prefix", deny_json("파일 쓰기 리다이렉션"), None, 0),
    ("prefix_without_space", deny_json("[쓰기 차단]파일 쓰기 리다이렉션"), None, 0),
    ("prefix_only", deny_json("[쓰기 차단] "), None, 0),
    ("leading_newline", deny_json("\n[쓰기 차단] 파일 쓰기 리다이렉션"), None, 0),
    ("leading_quote", deny_json('"[쓰기 차단] 파일 쓰기 리다이렉션'), None, 0),
    ("unknown_phrase", deny_json("[쓰기 차단] 새로 생긴 차단 문구"), None, 0),
    ("hook_specific_not_object", '{"hookSpecificOutput": "deny", "decision": "block"}', None, 0),
])
def test_unreadable_reason_is_other(env, name, out, err, rc):
    r = env.emit(out, err, rc)
    assert r.returncode == rc
    rows = env.rows()
    assert len(rows) == 2 and rows[1][6] == "other", name


@pytest.mark.parametrize("fake", ["json", "exit2"])
def test_no_jq_is_other(env, fake):
    e = {**env.base_env, "PATH": no_jq_path(env.tmp)}
    out, err, rc = ((deny_json("[쓰기 차단] 파일 쓰기 리다이렉션"), None, 0) if fake == "json"
                    else (None, "[쓰기 차단] 파일 쓰기 리다이렉션\n", 2))
    for _ in range(3):
        env.emit(out, err, rc, env=e)
    rows = env.rows()
    if fake == "json":
        assert rows == []
    else:
        assert [r[5:] for r in rows[1:]] == [["1", "other"], ["2", "other"], ["3", "other"]]


@pytest.mark.parametrize("reason,cat", [
    (f"[쓰기 차단] 파일 쓰기 리다이렉션\t{LEAK}\n{LEAK}\t\t", "redirect"),
    (f"[쓰기 차단] 파일 조작 명령 '{LEAK}' \"{LEAK}\" `{LEAK}` $({LEAK}) \\ {LEAK}", "file-op"),
    (f"[쓰기 차단] 파일 내 수정 (sed -i)\r\n{LEAK}" + "y" * 300000, "in-place"),
    (f"[쓰기 차단] \t파일 쓰기 리다이렉션 {LEAK}", "other"),
    (LEAK * 50000, "other"),
    (f"[쓰기 차단] {LEAK}\t\n\t", "other"),
])
def test_hostile_reason_never_reaches_record(env, reason, cat):
    r = env.emit(deny_json(reason), f"{LEAK}\tstderr\n", 0)
    assert r.returncode == 0
    text = env.tsv.read_text(encoding="utf-8")
    assert LEAK not in text and "쓰기" not in text and "sed" not in text
    assert text.count("\n") == 2 and all(ln.count("\t") == 6 for ln in text.splitlines())
    assert env.rows()[1][6] == cat


@pytest.mark.parametrize("out,err,rc", [
    (None, None, 0),
    ('{"hookSpecificOutput":{"permissionDecision":"ask","permissionDecisionReason":"[쓰기 차단] 파일 쓰기 리다이렉션"}}\n', None, 0),
    ('{"hookSpecificOutput":{"permissionDecision":"allow","permissionDecisionReason":"[쓰기 차단] deny"}}\n', None, 0),
    (None, "[쓰기 차단] 파일 쓰기 리다이렉션\n", 1),
])
def test_pass_adds_no_row(env, out, err, rc):
    for _ in range(3):
        r = env.emit(out, err, rc)
        assert r.returncode == rc
    assert not env.tsv.exists()


def test_repeated_and_interleaved_calls(env):
    redirect = deny_json("[쓰기 차단] 파일 쓰기 리다이렉션 (> 또는 >>) — 필요하면 터미널에서 직접 실행하세요.")
    outs = [env.emit(redirect) for _ in range(5)]
    for i, r in enumerate(outs, 1):
        reason = json.loads(r.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
        assert (MARK in reason) is (i >= 3)
    env.emit(None)
    env.emit(deny_json("[쓰기 차단] 파일 조작 명령 (rm/mv)"))
    env.emit(redirect, hook="testhook")
    env.emit(None, "[쓰기 차단] 파일 쓰기 리다이렉션\n", 2)
    env.emit(redirect, data=env.payload(agent="agentABCDEF12"))
    rows = env.rows()
    assert [r[2:] for r in rows[1:]] == [
        ["main", BWC_NAME, "Bash", "1", "redirect"], ["main", BWC_NAME, "Bash", "2", "redirect"],
        ["main", BWC_NAME, "Bash", "3", "redirect"], ["main", BWC_NAME, "Bash", "4", "redirect"],
        ["main", BWC_NAME, "Bash", "5", "redirect"], ["main", BWC_NAME, "Bash", "1", "file-op"],
        ["main", "testhook", "Bash", "1", "-"], ["main", BWC_NAME, "Bash", "2", "other"],
        ["agentABC", BWC_NAME, "Bash", "1", "redirect"]]


def test_parallel_bwc_denies(env):
    out = deny_json("[쓰기 차단] eval 간접 실행 — 필요하면 터미널에서 직접 실행하세요.")
    with ThreadPoolExecutor(12) as ex:
        res = list(ex.map(lambda _: env.emit(out), range(12)))
    assert all(r.returncode == 0 for r in res)
    rows = env.rows()
    assert len(rows) == 13 and all(len(r) == 7 for r in rows)
    assert {r[6] for r in rows[1:]} == {"indirect"}
    assert sorted(int(r[5]) for r in rows[1:]) == list(range(1, 13))


def row6(day="2026-12-01", hook=BWC_NAME, tool="Bash"):
    return f"{day}T00:00:00+0900\tsess0000\tmain\t{hook}\t{tool}\t1"


@pytest.mark.parametrize("start", ["missing", "old_header_only", "new_header_only", "old_rows"])
def test_existing_file_kept_and_new_rows_seven(env, start):
    env.tsv.parent.mkdir(parents=True)
    before = {"missing": None, "old_header_only": HEADER6 + "\n", "new_header_only": HEADER7 + "\n",
              "old_rows": HEADER6 + "\n" + row6() + "\n" + row6(hook="x") + "\n"}[start]
    if before is not None:
        env.tsv.write_text(before, encoding="utf-8")
    env.emit(deny_json("[쓰기 차단] 패키지 설치"))
    text = env.tsv.read_text(encoding="utf-8")
    if before is None:
        assert text.startswith(HEADER7 + "\n")
    else:
        assert text.startswith(before)
    last = text.splitlines()[-1].split("\t")
    assert len(last) == 7 and last[6] == "env-change"
    assert text.count("\n") == (1 if before is None else before.count("\n")) + 1


def fill_to(path, size):
    head = HEADER6 + "\n"
    line = row6() + "\n"
    n, rest = divmod(size - len(head), len(line))
    last = row6(tool="Bash" + "x" * rest) + "\n"
    path.write_text(head + line * (n - 1) + last, encoding="utf-8")
    assert path.stat().st_size == size


def test_rotation_boundary(env):
    env.tsv.parent.mkdir(parents=True)
    fill_to(env.tsv, MAX)
    env.emit(deny_json("[쓰기 차단] 파일 다운로드 저장 (wget)"))
    text = env.tsv.read_text(encoding="utf-8")
    assert text.startswith(HEADER6 + "\n") and env.tsv.stat().st_size > MAX
    assert text.splitlines()[-1].split("\t")[6] == "download"
    env.emit(deny_json("[쓰기 차단] 감사 로그 기록기 직접 호출"))
    rows = env.rows()
    assert rows[0] == HEADER7.split("\t") and env.tsv.stat().st_size < MAX
    assert {len(r) for r in rows[1:-2]} == {6}
    assert [r[6] for r in rows[-2:]] == ["download", "audit-ledger"]


FAKE_CASES = {
    "quiet_pass": (None, None, 0),
    "stdout_pass": ('{"hookSpecificOutput":{"additionalContext":"deny and block words"}}\n', None, 0),
    "exit1": (None, "oops\n", 1),
    "exit2": (None, "blocked: 이유\n", 2),
    "exit2_nonl": (None, "no newline", 2),
    "json_deny": (deny_json("[쓰기 차단] 파일 쓰기 리다이렉션 (> 또는 >>) — 터미널"), None, 0),
    "json_deny_unknown": (deny_json("[쓰기 차단] 새 문구"), None, 0),
    "json_deny_tabs": (deny_json(f"[쓰기 차단] 파일 조작 명령\t{LEAK}\n"), None, 0),
    "json_deny_empty": (deny_json(""), None, 0),
    "old_block": ('{"decision": "block", "reason": "옛 꼴"}', None, 0),
    "exit1_json_deny": (deny_json("r"), None, 1),
    "exit2_json": (deny_json("[쓰기 차단] eval 간접 실행"), "stderr 사유\n", 2),
    "ask_json": ('{"hookSpecificOutput":{"permissionDecision":"ask","permissionDecisionReason":"deny"}}\n', None, 0),
    "nan_deny": ('{"hookSpecificOutput":{"permissionDecision":"deny","permissionDecisionReason":"r","x":NaN}}\n', None, 0),
}


def compare_with_base(env, base_wrap, name, hook, e_extra=None, log_only=False):
    out, err, rc = FAKE_CASES[name]
    homes = {}
    for which, wrap in (("base", base_wrap), ("new", WRAP)):
        h = env.tmp / f"home-{which}"
        (h / ".claude").mkdir(parents=True)
        e = {**env.base_env, "HOME": str(h), **(e_extra or {})}
        homes[which] = (h, [env.emit(out, err, rc, hook=hook, wrap=wrap, env=e, log_only=log_only) for _ in range(4)])
    for b, n in zip(homes["base"][1], homes["new"][1], strict=True):
        assert (n.returncode, n.stdout, n.stderr) == (b.returncode, b.stdout, b.stderr)
    tb = env.rows(homes["base"][0] / ".claude/_audit/hook-deny.tsv")
    tn = env.rows(homes["new"][0] / ".claude/_audit/hook-deny.tsv")
    assert len(tb) == len(tn)
    if tb:
        assert tb[0] == HEADER6.split("\t") and tn[0] == HEADER7.split("\t")
        assert [r[1:] for r in tb[1:]] == [r[1:6] for r in tn[1:]]
        assert all(len(r) == 6 for r in tb) and all(len(r) == 7 for r in tn)
    runs = []
    for which in ("base", "new"):
        d = homes[which][0] / ".claude/_usage/hook-runs"
        runs.append([ln.split("\t")[1:8] for f in sorted(d.glob("*.tsv")) for ln in f.read_text().splitlines()])
    assert runs[0] == runs[1] and len(runs[0]) == 4
    return tn


@pytest.mark.parametrize("hook", [BWC_NAME, "testhook"])
@pytest.mark.parametrize("name", sorted(FAKE_CASES))
def test_output_and_record_match_start_commit(env, base_wrap, name, hook):
    tn = compare_with_base(env, base_wrap, name, hook)
    assert LEAK not in "".join("\t".join(r) for r in tn)


@pytest.mark.parametrize("name", ["quiet_pass", "exit2", "json_deny", "exit2_json"])
def test_output_and_record_match_start_commit_without_jq(env, base_wrap, name):
    tn = compare_with_base(env, base_wrap, name, BWC_NAME, {"PATH": no_jq_path(env.tmp)})
    assert all(r[6] == "other" for r in tn[1:])


@pytest.mark.parametrize("name", ["quiet_pass", "exit1", "exit2", "json_deny"])
def test_log_only_matches_start_commit(env, base_wrap, name):
    assert compare_with_base(env, base_wrap, name, BWC_NAME, log_only=True) == []


def snapshot(root):
    return {str(p.relative_to(root)): (p.stat().st_mtime_ns, hashlib.sha256(p.read_bytes()).hexdigest())
            for p in sorted(root.rglob("*")) if p.is_file()}


def table(env, *args, cwd=None):
    return subprocess.run(["python3", "-I", str(TABLE), *args], capture_output=True, text=True, env=env.base_env,
                          cwd=cwd or env.tmp, timeout=60, check=False)


def write_table_fixture(env):
    a = env.h / ".claude/_audit"
    a.mkdir(parents=True)
    rows = [
        HEADER6,
        "2026-11-20T09:00:00+0900\tsessAAAA\tmain\tbash-write-check\tBash\t1\tredirect",
        "2026-12-01T09:00:00+0900\tsessAAAA\tmain\tbash-write-check\tBash\t1",
        "2026-12-02T09:00:00+0900\tsessBBBB\taaaa1111\tbash-write-check\tBash\t1\tredirect",
        "2026-12-03T09:00:00+0900\tsessBBBB\taaaa1111\tbash-write-check\tBash\t2\tredirect",
        "2026-12-03T10:00:00+0900\tsessCCCC\tbbbb2222\tbash-write-check\tBash\t1\tfile-op",
        "2026-12-04T09:00:00+0900\tsessDDDD\tcccc3333\tbash-write-check\tBash\t1\tother",
        "2026-12-02T09:00:00+0900\tsessEEEE\tmain\ttesthook\tBash\t1\t-",
        "2026-12-02T09:00:00+0900\tsessEEEE\tmain\ttesthook\tBash\t1",
        "2026-12-02T09:00:00+0900\tsessFFFF\tmain\tbash-write-check\tBash\t1\tredirect\textra",
        "2026-12-02T09:00:00+0900\tsessFFFF\tmain\tbash-write-check\tBash\t1\tEVIL|x",
        "2026-12-02T09:00:00+0900\tsessFFFF\tmain\tbash-write-check\tBash\t1\t-",
        "garbage line",
        HEADER7,
    ]
    (a / "hook-deny.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    r = env.h / ".claude/_usage/agent-runs"
    r.mkdir(parents=True)
    (r / "2026-12-02.tsv").write_text(
        "2026-12-02T08:00:00+0900\tsessBBBB\tmain\tlaunch\taaaa1111ffff0000\tcoder\tsonnet\t-\t0\n"
        "2026-12-03T11:00:00+0900\tsessCCCC\tmain\tstop\tbbbb2222eeee0000\tqa\tsonnet\t-\t1\t2\t3\t4\t5\tDONE\n",
        encoding="utf-8")
    (r / "2026-12-03.tsv").write_text(
        "2026-12-03T12:00:00+0900\tsessBBBB\tmain\tstop\taaaa1111ffff0000\t-\t-\t-\t0\t0\t0\t0\t-\tnone\n"
        "2026-12-03T12:00:00+0900\tsessBBBB\tmain\tlaunch\t-\tplanner\t-\t-\t0\n", encoding="utf-8")
    (r / "notes.txt").write_text("x\tx\tx\tlaunch\tcccc3333\tplanner\n", encoding="utf-8")


def table_cells(out):
    lines = [ln for ln in out.splitlines() if ln.startswith("| ")]
    head = [c.strip() for c in lines[0].strip("|").split("|")]
    return {c.strip("| ").split(" | ")[0]: dict(zip(head[1:], [x.strip() for x in c.strip("|").split("|")][1:], strict=True))
            for c in lines[1:]}


def test_table_counts_mixed_record(env):
    write_table_fixture(env)
    before = snapshot(env.h)
    r = table(env, "--since", "2026-12-01", "--until", "2026-12-04")
    assert r.returncode == 0, r.stderr
    cells = table_cells(r.stdout)
    assert cells["redirect"] == {"main": "0", "coder": "2", "qa": "0", "미확인": "0", "합계": "2"}
    assert cells["file-op"]["qa"] == "1" and cells["other"]["미확인"] == "1" and cells["미기록"]["main"] == "1"
    assert cells["합계"]["합계"] == "5"
    assert list(cells)[-2] == "미기록"
    assert "다른 훅(기간 안) 2건 · 형식 밖(기간과 무관하게 전체) 4건" in r.stdout
    assert not re.search(r"sess[A-F]{4}|aaaa1111|bbbb2222|cccc3333|EVIL", r.stdout)
    assert snapshot(env.h) == before
    r = table(env, "--until", "2026-12-02")
    cells = table_cells(r.stdout)
    assert cells["redirect"] == {"main": "1", "coder": "1", "합계": "2"} and cells["미기록"]["main"] == "1"


def test_table_paths_as_arguments(env, tmp_path):
    write_table_fixture(env)
    other = tmp_path / "copy.tsv"
    other.write_text(HEADER7 + "\n" + "2026-12-05T00:00:00+0900\ts\tmain\tbash-write-check\tBash\t1\tapproved\n")
    r = table(env, "--log", str(other), "--agent-runs", str(tmp_path / "none"))
    assert r.returncode == 0 and table_cells(r.stdout)["approved"] == {"main": "1", "합계": "1"}


def test_table_unreadable_lines_counted_over_whole_file(env, tmp_path):
    log = tmp_path / "w.tsv"
    log.write_text(HEADER7 + "\n"
                   "2026-11-01T00:00:00+0900\ts\tmain\tbash-write-check\tBash\t1\tredirect\textra\n"
                   "2026-11-01T00:00:00+0900\ts\tmain\tbash-write-check\tBash\t1\t-\n"
                   "not a time\ts\tmain\tbash-write-check\tBash\t1\tredirect\n"
                   "2026-11-01T00:00:00+0900\ts\tmain\ttesthook\tBash\t1\t-\n"
                   "2026-12-05T00:00:00+0900\ts\tmain\ttesthook\tBash\t1\t-\n"
                   "2026-12-05T00:00:00+0900\ts\tmain\tbash-write-check\tBash\t1\tpipe-shell\n", encoding="utf-8")
    r = table(env, "--log", str(log), "--since", "2026-12-01")
    assert r.returncode == 0 and table_cells(r.stdout)["pipe-shell"]["main"] == "1"
    assert "다른 훅(기간 안) 1건 · 형식 밖(기간과 무관하게 전체) 3건" in r.stdout


@pytest.mark.parametrize("content,expect", [(None, 1), (HEADER6 + "\n", 0), (HEADER7 + "\n", 0), ("", 0)])
def test_table_empty_or_missing(env, content, expect):
    if content is not None:
        env.tsv.parent.mkdir(parents=True)
        env.tsv.write_text(content)
    r = table(env)
    assert r.returncode == expect
    assert ("읽지 못했습니다" in r.stdout) if content is None else ("센 줄이 없습니다" in r.stdout)


def test_table_rejects_bad_dates(env):
    r = table(env, "--since", "12/01")
    assert r.returncode == 2
