"""새 MCP 도구 이름과 범용 실행 도구에 대한 게시 관문 시험 (skeleton-gate.sh · korean-style-gate.sh · settings.json matcher).

실행: uv run -q --offline --no-project --with pytest python -m pytest scripts/tests/test_confluence_gate_new_tools.py -q -p no:cacheprovider
시험할 스크립트는 이 파일 옆 scripts 폴더의 것이다. 임시 HOME 에 가짜 세션 기록 · 스탬프를 두며 네트워크와 실제 _audit 를 쓰지 않는다.
REF: intent/2026-12-15-confluence-gate-new-mcp-tool-names.md 개정 1
"""
import hashlib
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
SETTINGS = SCRIPTS.parent / "settings.json"
PRE = "mcp__claude_ai_Atlassian__"
CREATE, UPDATE = PRE + "createConfluenceContent", PRE + "updateConfluenceContent"
BODY = "<h1>관문 시험</h1><p>본문이다.</p>"
MSG = "관문 시험"
SEQ = itertools.count(1)
PASS_NAMES = [
    "createConfluenceComment", "updateConfluenceComment", "updateConfluenceCommentResolution", "addConfluenceReaction",
    "removeConfluenceReaction", "addLabelsToConfluenceContent", "createConfluenceAttachment", "setConfluenceContentStatus",
    "addConfluenceContentPermissions", "removeConfluenceContentPermissions", "replaceConfluenceContentPermissions",
    "setConfluenceContentRestrictionState", "manageConfluenceApproval", "starConfluenceContent", "unstarConfluenceContent",
    "starConfluenceSpace", "unstarConfluenceSpace", "watchConfluenceContent", "unwatchConfluenceContent", "watchConfluenceSpace",
    "unwatchConfluenceSpace", "watchConfluenceLabel", "unwatchConfluenceLabel", "archiveConfluenceContent", "unarchiveConfluenceContent"]


class Env:
    def __init__(self, home):
        self.home = home
        self.log = home / ".claude/projects/p/s1.jsonl"
        self.log.parent.mkdir(parents=True)
        (home / ".claude/scripts").symlink_to(SCRIPTS)
        self.env = {**os.environ, "HOME": str(home)}

    def approve(self, line):
        tuid = f"toolu_new_{next(SEQ)}"
        q = f"아래 게시를 승인하시겠습니까?\n게시 승인 요청 · {line}"
        qs = [{"question": q, "header": "승인", "options": [{"label": "게시 승인"}, {"label": "취소"}]}]
        now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        use = {"type": "assistant", "isSidechain": False, "timestamp": now, "message": {"role": "assistant", "content": [
            {"type": "tool_use", "name": "AskUserQuestion", "id": tuid, "input": {"questions": qs}}]}}
        res = {"type": "user", "isSidechain": False, "timestamp": now, "message": {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": tuid, "content": "ok"}]},
            "toolUseResult": {"questions": qs, "answers": {q: "게시 승인"}, "annotations": {}}}
        with self.log.open("a", encoding="utf-8") as f:
            f.write(json.dumps(use, ensure_ascii=False) + "\n" + json.dumps(res, ensure_ascii=False) + "\n")

    def stamp(self, body):
        d = self.home / ".claude/_audit/skeleton-pass"
        d.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256(body.encode().rstrip(b" \t\r\n")).hexdigest()
        now = time.strftime("%Y-%m-%dT%H:%M:%S+00:00", time.gmtime())
        (d / f"{h}.json").write_text(json.dumps({"format": "test/x", "time": now}), encoding="utf-8")

    def hook(self, tool, tool_input, script="skeleton-gate.sh", path=None, raw=None):
        payload = raw or json.dumps({"tool_name": tool, "tool_input": tool_input})
        env = {**self.env, "PATH": f"{path}:{os.environ['PATH']}"} if path else self.env
        r = subprocess.run([shutil.which("bash"), str(SCRIPTS / script)], input=payload, capture_output=True, text=True, env=env, check=False)
        assert r.returncode == 0, r.stderr
        if not r.stdout.strip():
            return None
        out = json.loads(r.stdout)["hookSpecificOutput"]
        assert out["permissionDecision"] == "deny"
        return out["permissionDecisionReason"]

    def unused(self, *args):
        return subprocess.run([sys.executable, str(SCRIPTS / "confluence_publish_approve.py"), "check", *args],
                              capture_output=True, env=self.env, check=False).returncode == 0

    def broken_jq(self, marker, action):
        d = self.home / f"jq-bin-{next(SEQ)}"
        d.mkdir()
        (d / "jq").write_text(f'#!/bin/bash\ncase "$*" in *"{marker}"*) {action} ;; esac\nexec {shutil.which("jq")} "$@"\n', encoding="utf-8")
        (d / "jq").chmod(0o755)
        return d


@pytest.fixture(scope="module")
def e(tmp_path_factory):
    env = Env(tmp_path_factory.mktemp("home"))
    env.stamp(BODY)
    return env


def body(value=BODY, **kw):
    return {"format": "html", "value": value, **kw}


def created(**kw):
    d = {"cloudId": "c1", "title": f"새 페이지 {next(SEQ)}", "contentType": "page",
         "parent": {"spaceId": "77", "parentContentId": "100"}, "body": body(), **kw}
    return {k: v for k, v in d.items() if v is not ...}


def updated(**kw):
    d = {"cloudId": "c1", "contentId": f"9{next(SEQ):05d}", "versionMessage": MSG, "body": body(), **kw}
    return {k: v for k, v in d.items() if v is not ...}


def line_and_args(tool, ti, title=None):
    if tool == CREATE:
        parent = ti["parent"].get("parentContentId") if isinstance(ti.get("parent"), dict) else None
        name = title or str(ti.get("title", "")).strip() or "x"
        return (f"new · space=77 · parent={parent if isinstance(parent, str) and parent.isdigit() else '없음'} · 제목=«{name}»",
                ["--new", "--space=77", f"--parent={parent if isinstance(parent, str) and parent.isdigit() else ''}", f"--title={name}"])
    line = f"page={ti['contentId']} · 알림=notify · 버전 설명=«{MSG}»"
    args = [f"--page={ti['contentId']}", "--notify=notify", f"--message={MSG}"]
    if title:
        return line + f" · 새 제목=«{title}»", [*args, f"--set-title={title}"]
    return line, args


@pytest.mark.parametrize("kw", [
    {}, {"contentType": "live_doc"}, {"contentType": "blogpost", "parent": {"spaceId": "77"}}, {"parent": {"spaceId": "77"}},
    {"contentWidth": "max"}, {"draft": False, "private": False}, {"body": ...}, {"body": body(BODY + "\n \n")}])
def test_create_normal_input_needs_approval_then_passes_once(e, kw):
    ti = created(**kw)
    assert "게시 승인 기록 없음" in e.hook(CREATE, ti)
    e.approve(line_and_args(CREATE, ti)[0])
    assert e.hook(CREATE, ti, "korean-style-gate.sh") is None
    assert e.hook(CREATE, ti) is None
    assert "이미" in e.hook(CREATE, ti)


@pytest.mark.parametrize("kw, title", [
    ({}, None), ({"title": "새 이름", "body": ...}, "새 이름"), ({"title": "새 이름"}, "새 이름"),
    ({"contentWidth": "wide", "body": ...}, None), ({"snapshotToken": "t0k"}, None),
    ({"minorEdit": False, "draft": False, "dryRun": False}, None)])
def test_update_normal_input_needs_approval_then_passes_once(e, kw, title):
    ti = updated(**kw)
    assert "게시 승인 기록 없음" in e.hook(UPDATE, ti)
    e.approve(line_and_args(UPDATE, ti, title)[0])
    assert e.hook(UPDATE, ti) is None
    assert "이미" in e.hook(UPDATE, ti)


BAD_BODIES = [(BODY, "body(객체가 아님)"), ([BODY], "body(객체가 아님)"), (json.dumps(body()), "body(객체가 아님)"), (None, "body(객체가 아님)"),
              ({"format": "html"}, "body.value"), (body(None), "body.value"), (body(""), "body.value"), (body(" \n"), "body.value"),
              (body(["x"]), "body.value"), (body(BODY + "\0"), "body.value"), (body(context="c"), "body.context"),
              ({"value": BODY}, "body.format"), (body(format="markdown"), "body.format"), (body(format="storage"), "body.format"),
              (body(format="url"), "body.format"), (body(format=False), "body.format")]
BAD_TITLES = [("새 이름\n", "title"), (" 새 이름", "title"), ("새 이름" + chr(0xA0), "title"), ("새" + chr(0x200B) + " 이름", "title"),
              (chr(0x202E) + "이름", "title"), ("이" + chr(0x2028) + "름", "title"), ("", "title"), (None, "title"), (False, "title"), (["x"], "title")]
BAD_CREATE = ([({"body": b}, k) for b, k in BAD_BODIES] + [({"title": t}, k) for t, k in BAD_TITLES] + [
    ({"title": ...}, "title"), ({"cloudId": ...}, "cloudId"), ({"cloudId": ""}, "cloudId"), ({"cloudId": 7}, "cloudId"),
    ({"contentType": ...}, "contentType"), ({"contentWidth": "full"}, "contentWidth"), ({"contentWidth": None}, "contentWidth"),
    ({"contentWidth": False}, "contentWidth"),
    *[({"contentType": t}, "contentType") for t in ("whiteboard", "database", "embed", "smart_link", "folder", "slide", "Page", None)],
    *[({"parent": p}, "parent(객체가 아님)") for p in ("100", ["100"], '{"spaceId":"77"}', None, ...)],
    *[({"parent": {"spaceId": s}}, "parent.spaceId") for s in ("", None, 77, "SP1", "077", "77\n", False)],
    ({"parent": {"parentContentId": "100"}}, "parent.spaceId"),
    *[({"parent": {"spaceId": "77", "parentContentId": p}}, "parent.parentContentId")
      for p in ("", None, 100, "0100", "100\n", False, "https://x.atlassian.net/wiki/x/A")],
    ({"parent": {"spaceId": "77", "parentContentUrl": "https://x"}}, "parent.parentContentUrl"),
    ({"contentType": "blogpost"}, "parent.parentContentId(blogpost"),
    ({"draft": True}, "draft"), ({"draft": "false"}, "draft"), ({"draft": None}, "draft"), ({"private": True}, "private"),
    ({"emoji": "x"}, "emoji"), ({"spaceId": "77"}, "spaceId"), ({"versionMessage": MSG}, "versionMessage")])
BAD_UPDATE = ([({"body": b}, k) for b, k in BAD_BODIES] + [({"title": t}, k) for t, k in BAD_TITLES] + [
    ({"cloudId": ...}, "cloudId"), ({"contentUrl": "https://x"}, "contentUrl"), ({"access_link": "https://x"}, "access_link"),
    ({"edits": []}, "edits"), ({"edits": [{"op": "x"}]}, "edits"), ({"edits": False}, "edits"), ({"ownerId": "u"}, "ownerId"),
    ({"headerImage": {}}, "headerImage"), ({"parentId": "1"}, "parentId"), ({"pageId": "1"}, "pageId"),
    ({"parent": {"spaceId": "77"}}, "parent"), ({"contentFormat": "html"}, "contentFormat"),
    *[({f: v}, f) for f in ("draft", "dryRun", "minorEdit") for v in (True, "false", None, 0)],
    *[({"versionMessage": v}, "versionMessage") for v in (..., "", "  ", None, 3, False, "a\nb")],
    ({"versionMessage": ..., "body": ..., "contentWidth": "wide"}, "versionMessage"),
    ({"snapshotToken": ""}, "snapshotToken"), ({"snapshotToken": None}, "snapshotToken"), ({"contentWidth": "full"}, "contentWidth")])


@pytest.mark.parametrize("tool, kw, key", [(CREATE, *c) for c in BAD_CREATE] + [(UPDATE, *c) for c in BAD_UPDATE])
def test_input_outside_the_allowed_shape_is_denied_by_name_and_keeps_the_approval(e, tool, kw, key):
    ti = created(**kw) if tool == CREATE else updated(**kw)
    title = "새 이름" if "title" in kw and kw["title"] is not ... else None
    line, args = line_and_args(tool, ti, title)
    e.approve(line)
    reason = e.hook(tool, ti)
    assert reason and reason.startswith("[게시 입력 게이트 차단]")
    named = reason.split("\n")[0].split("값: ")[1]
    assert named.startswith(key) and ", " not in re.sub(r"\([^)]*\)", "", named), named
    assert "confluence_patch_page.py" in reason and "받는 칸" in reason
    assert e.unused(*args)


@pytest.mark.parametrize("cid", ["", None, 123, "0123", "123\n", "AbC", "https://x.atlassian.net/wiki/x/A", ...])
def test_update_content_id_must_be_a_plain_number(e, cid):
    assert "값: contentId(" in e.hook(UPDATE, updated(contentId=cid))


def test_every_bad_field_is_named_at_once(e):
    reason = e.hook(UPDATE, updated(edits=[], draft=True, cloudId=...))
    assert all(k in reason.split("\n")[0] for k in ("edits", "draft", "cloudId"))


@pytest.mark.parametrize("tool_input", [None, [], "x", False])
@pytest.mark.parametrize("tool", [CREATE, UPDATE])
def test_tool_input_that_is_not_an_object_is_denied(e, tool, tool_input):
    assert "[게시 입력 게이트 차단]" in e.hook(tool, tool_input)


def test_denial_survives_a_reason_longer_than_an_argument_and_a_broken_jq(e):
    assert "[게시 입력 게이트 차단]" in e.hook(UPDATE, updated(**{"k" * 200000: 1}))
    ti = updated(versionMessage="가" * 42000)
    assert "버전 설명" in e.hook(UPDATE, ti)
    assert "거부 사유를 만들지 못했다" in e.hook(UPDATE, updated(draft=True), path=e.broken_jq("-Rsc", "exit 5"))


@pytest.mark.parametrize("kw", [{"title": "다른 제목"}, {"parent": {"spaceId": "77", "parentContentId": "101"}},
                                {"parent": {"spaceId": "78", "parentContentId": "100"}}, {"parent": {"spaceId": "77"}}])
def test_create_must_match_the_approved_line(e, kw):
    ti = created()
    line, args = line_and_args(CREATE, ti)
    e.approve(line)
    assert "게시 승인 기록 없음" in e.hook(CREATE, {**ti, **kw})
    assert e.unused(*args)


def test_update_must_match_the_approved_line(e):
    ti = updated()
    line, args = line_and_args(UPDATE, ti)
    e.approve(line)
    for other in ({"versionMessage": "다른 설명"}, {"title": "새 이름"}, {"contentId": "777"}):
        assert "게시 승인 기록 없음" in e.hook(UPDATE, {**ti, **other})
    assert e.unused(*args)


def test_quiet_approval_is_sent_to_the_script_with_the_new_tool_name(e):
    ti = updated()
    e.approve(line_and_args(UPDATE, ti)[0].replace("notify", "quiet"))
    reason = e.hook(UPDATE, ti)
    assert "MCP updateConfluenceContent 는 조용한 수정" in reason and "--minor" in reason and ti["contentId"] in reason


@pytest.mark.parametrize("tool", [CREATE, UPDATE])
def test_review_skeleton_and_style_deny_without_consuming(e, tool):
    make = created if tool == CREATE else updated
    dash = f"<h1>관문 시험</h1><p>이 문장은 — 대시가 있다 {tool[-20:]}.</p>"
    secret = "<h1>관문 시험</h1><p>password = FAKEpw12345</p>"
    e.stamp(dash)
    e.stamp(secret)
    ti = make()
    line, args = line_and_args(tool, ti)
    e.approve(line)
    assert "검토 관문" in e.hook(tool, {**ti, "body": body(secret)})
    assert e.unused(*args)
    assert "골격 대조 스탬프 없음" in e.hook(tool, {**ti, "body": body("<h1>관문 시험</h1><p>검토하지 않은 본문이다.</p>")})
    assert e.unused(*args)
    e.hook(tool, {**ti, "body": body(dash)})
    assert e.unused(*args)
    assert "문체 3규칙 위반" in e.hook(tool, {**ti, "body": body(dash)}, "korean-style-gate.sh")
    assert e.hook(tool, ti) is None


@pytest.mark.parametrize("bad", [BODY, [BODY], None, {"format": "html"}, body(None), body(["x"])])
def test_style_gate_denies_a_body_it_cannot_read(e, bad):
    assert "body.value 를 읽지 못했다" in e.hook(UPDATE, updated(body=bad), "korean-style-gate.sh")


def test_style_gate_reads_format_and_ignores_calls_without_body(e):
    assert e.hook(UPDATE, updated(body=...), "korean-style-gate.sh") is None
    md = "# 제목\n\n이 문장은 — 중간에 대시가 있다.\n"
    assert "문체 3규칙 위반" in e.hook(UPDATE, updated(body=body(md, format="markdown")), "korean-style-gate.sh")


@pytest.mark.parametrize("action", ["exit 5", "exit 0"])
@pytest.mark.parametrize("tool, ti, marker", [(UPDATE, updated(), "contentWidth"), (PRE + "executeWrite", {"name": "createJiraIssue"}, "ascii_downcase")])
def test_jq_failure_or_empty_output_is_denied(e, tool, ti, marker, action):
    if tool == UPDATE:
        e.approve(line_and_args(tool, ti)[0])
    assert e.hook(tool, ti, path=e.broken_jq(marker, action))
    assert e.hook(tool, ti) is None


def test_input_too_deep_for_jq_is_denied(e):
    deep = "[" * 9000 + "]" * 9000
    raw = f'{{"tool_name": "{PRE}executeWrite", "tool_input": {{"name": "copyConfluenceContent", "inputs": {deep}}}}}'
    assert "도구 이름을 읽지 못했다" in e.hook("", {}, raw=raw)


@pytest.mark.parametrize("tool", ["executeWrite", "executeDestructive", "execute"])
def test_execute_tools_pass_listed_and_non_confluence_operations(e, tool):
    assert len(PASS_NAMES) == len(set(PASS_NAMES)) == 25
    for name in [*PASS_NAMES, "createJiraIssue", "deleteJiraIssue", "getJiraIssue"]:
        assert e.hook(PRE + tool, {"name": name, "cloudId": "c", "inputs": {}}) is None, name


DENY_NAMES = ["copyConfluenceContent", "moveConfluenceContent", "restoreConfluenceContentVersion", "convertConfluenceContentMode",
              "createConfluencePage", "updateConfluencePage", "createConfluenceContent", "updateConfluenceContent",
              "createConfluenceWhiteboard", "updateConfluenceDatabase", "addConfluenceContentSuggestions", "deleteConfluenceContent",
              "createConfluenceCommentPage", "xcreateConfluenceComment", "createconfluencecomment", "createConfluenceComment\n",
              "COPYCONFLUENCECONTENT", "copyconfluencecontent", "", None, 3, ["createConfluenceComment"], {"a": 1}, False]


@pytest.mark.parametrize("tool", ["executeWrite", "executeDestructive", "execute"])
@pytest.mark.parametrize("name", DENY_NAMES)
def test_execute_tools_deny_other_confluence_operations(e, tool, name):
    reason = e.hook(PRE + tool, {"name": name, "cloudId": "c", "inputs": {}})
    assert reason and "게시 우회 차단" in reason and "updateConfluenceContent" in reason and "confluence_patch_page.py" in reason


def test_execute_without_name_is_denied(e):
    assert "게시 우회 차단" in e.hook(PRE + "executeWrite", {"inputs": {"name": "createConfluenceComment"}})
    assert "게시 우회 차단" in e.hook(PRE + "executeWrite", None)


def test_read_operations_pass_only_in_the_mixed_tool(e):
    for prefix in ("get", "list", "search", "diff", "export", "download", "resolve"):
        ti = {"name": f"{prefix}ConfluenceContent", "inputs": {}}
        assert e.hook(PRE + "execute", ti) is None, prefix
        assert e.hook(PRE + "executeWrite", ti) and e.hook(PRE + "executeDestructive", ti), prefix
    for name in ("copyAndgetConfluenceContent", "searchAndReplaceConfluenceContent", "getOrCreateConfluencePage", "GetConfluenceContent",
                 "getconfluencecontent", "exportToConfluencePage"):
        assert e.hook(PRE + "execute", {"name": name}), name


OLD_UPDATE, OLD_CREATE = PRE + "updateConfluencePage", PRE + "createConfluencePage"
GAP = " " * 120_000


@pytest.mark.parametrize("make, want", [
    (lambda: (UPDATE, updated(versionMessage="가" + GAP * 2)), "승인 검사 도구 오류"),
    (lambda: (OLD_UPDATE, {"pageId": "11", "versionMessage": "가" + GAP * 2, "contentFormat": "html", "body": BODY}), "승인 검사 도구 오류"),
    (lambda: (CREATE, created(title="가" + GAP + "나")), "title("),
    (lambda: (OLD_CREATE, {"spaceId": "77", "title": "가" + GAP + "나", "contentFormat": "html", "body": BODY}), "게시 승인 기록 없음"),
    (lambda: (UPDATE, updated(body=body(BODY + " " * 1_000_000))), None),
    (lambda: (OLD_UPDATE, {"pageId": f"8{next(SEQ):05d}", "versionMessage": MSG, "contentFormat": "html", "body": BODY + " " * 1_000_000}), None)],
    ids=["message-new", "message-old", "title-new", "title-old", "body-new", "body-old"])
def test_long_runs_of_spaces_are_judged_well_inside_the_hook_timeout(e, make, want):
    # WHY: settings.json 의 skeleton-gate.sh 제한은 20초이고 넘으면 훅이 끊겨 통과할 수 있다(고치기 전 제목 가운데 공백 12만 자 90초 넘음, 2026-12-25 실측).
    tool, ti = make()
    if want is None:
        e.approve(f"page={ti.get('contentId') or ti['pageId']} · 알림=notify · 버전 설명=«{MSG}»")
    t0 = time.monotonic()
    r = subprocess.run([shutil.which("bash"), str(SCRIPTS / "skeleton-gate.sh")], input=json.dumps({"tool_name": tool, "tool_input": ti}),
                       capture_output=True, text=True, env=e.env, check=False, timeout=10)
    assert time.monotonic() - t0 < 10
    assert (r.stdout.strip() == "") if want is None else (want in r.stdout and '"deny"' in r.stdout)


@pytest.mark.parametrize("length, ok", [(255, True), (256, False)])
@pytest.mark.parametrize("tool", [CREATE, UPDATE])
def test_title_length_limit(e, tool, length, ok):
    ti = (created if tool == CREATE else updated)(title="가" * length)
    assert e.hook(tool, ti).startswith("★게시 승인 기록 없음" if ok else "[게시 입력 게이트 차단]")


@pytest.mark.parametrize("tail", ["", " ", "\n", " \t\r\n \n", "\v", "\f", " \v ", chr(0x3000), chr(0xA0), "\n" + chr(0x3000) + "\n"])
def test_trailing_trim_matches_the_checker_stamp(e, monkeypatch, tail):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import confluence_skeleton_check as csc
    text = f"<h1>끝 공백 {next(SEQ)}</h1><p>본문이다.</p>"
    monkeypatch.setattr(csc, "STAMP_DIR", str(e.home / ".claude/_audit/skeleton-pass"))
    csc.stamp((text + tail).encode(), "test/x", "test", "f", 0, 0)
    same_hash = not tail.strip(" \t\r\n")
    for value, passes in ((text + tail, True), (text, same_hash)):
        ti = updated(body=body(value))
        e.approve(line_and_args(UPDATE, ti)[0])
        reason = e.hook(UPDATE, ti)
        assert (reason is None) if passes else ("골격 대조 스탬프 없음" in reason), repr(value)


def test_denials_with_a_very_long_reason_survive(e):
    long_word = "<p>이 문장은 — 대시가 있다.</p><p>한글 " + "A" * 200_000 + "는 값이다.</p>"
    for tool, ti in ((UPDATE, updated(body=body(long_word))), (OLD_UPDATE, {"pageId": "11", "contentFormat": "html", "body": long_word})):
        reason = e.hook(tool, ti, "korean-style-gate.sh")
        assert reason and reason.startswith("★한국어 문체 3규칙 위반") and len(reason) > 200_000 and reason.endswith("같은 게이트).")
    e.approve("page=8000001 · 알림=notify · 버전 설명=«긴 형식»")
    reason = e.hook(OLD_UPDATE, {"pageId": "8000001", "versionMessage": "긴 형식", "contentFormat": "x" * 200_000, "body": BODY})
    assert reason and reason.startswith("[골격 게이트 차단] 본문 형식(contentFormat)이 «xxx")
    assert "거부 사유를 만들지 못했다" in e.hook(UPDATE, updated(body=BODY), "korean-style-gate.sh", path=e.broken_jq("-Rsc", "exit 5"))


@pytest.mark.parametrize("tool", ["executeRead", "getConfluenceContent", "searchConfluence", "createJiraIssue"])
def test_other_tools_are_not_judged(e, tool):
    ti = {"name": "copyConfluenceContent", "contentId": "1", "body": "이 문장은 — 대시."}
    assert e.hook(PRE + tool, ti) is None and e.hook(PRE + tool, ti, "korean-style-gate.sh") is None


def test_settings_matcher_covers_every_gated_tool_once():
    blocks = json.loads(SETTINGS.read_text(encoding="utf-8"))["hooks"]["PreToolUse"]
    for script in ("skeleton-gate.sh", "korean-style-gate.sh"):
        mine = [b["matcher"] for b in blocks for h in b["hooks"] if h.get("command", "").endswith("/" + script)]
        assert len(mine) == 1 and "ConfluencePage" in mine[0]
        for name in ("createConfluencePage", "updateConfluencePage", "createConfluenceContent", "updateConfluenceContent",
                     "execute", "executeWrite", "executeDestructive"):
            assert re.search(mine[0], PRE + name), name
        for name in ("executeRead", "getConfluenceContent", "searchConfluence", "discover", "getJiraIssue", "addOrEditJiraIssueComment"):
            assert not re.search(mine[0], PRE + name), name
