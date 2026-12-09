"""paper_fetch.py 시험.

실행: uv run -q --with pytest python -m pytest scripts/tests/test_paper_fetch.py -p no:cacheprovider
격리: 네트워크를 쓰지 않는다. 모듈을 불러 한 번 요청 함수 `_open` 과 이름 풀이 `resolve` 를 가짜로 바꿔 끼우고
  (넘겨 보내기 · 크기 · 시간 · 머리 · 공인 주소 판정은 실제 코드), 프롬프트 로그는 모듈 상수 PROMPT_LOG 를 임시 파일로,
  등록부 루트는 `registry_root` 를 임시 루트로(등록부 파일 시험은 REGISTRY_DIR 을 임시 폴더로), 금지 루트 BANNED_ROOTS 는
  빈 목록으로 바꾼다(pytest 임시 폴더가 /tmp 아래). 장기 메모리 · 실제 프롬프트 로그 · 실제 등록부는 건드리지 않는다.
REF: docs/superpowers/plans/2026-11-30-paper-read-operational-defects.md § D
"""
import contextlib
import importlib.util
import io
import itertools
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

SCRIPTS = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("paper_fetch", SCRIPTS / "paper_fetch.py")
pf = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pf)

PDF = b"%PDF-1.7\n1 0 obj\n<<>>\nendobj\n%%EOF\n"
URL = "https://example.org/p/a.pdf"
ARXIV_PDF = "https://arxiv.org/pdf/2611.30627"
PUBLIC_IP = "93.184.216.34"


class Resp:
    def __init__(self, status=200, body=PDF, headers=None):
        self.status = status
        self._body = io.BytesIO(body)
        self._headers = headers or {}
        self.timeouts = []

    def getheader(self, name, default=None):
        return self._headers.get(name, default)

    def read1(self, n=-1):
        return self._body.read(n)

    def settimeout(self, t):
        self.timeouts.append(t)


class SlowResp(Resp):
    def read1(self, n=-1):
        time.sleep(0.02)
        return b"%PDF-" if not self.timeouts[1:] else b"x"


def redirect(loc):
    return Resp(302, b"", {"Location": loc})


@pytest.fixture
def box(tmp_path, monkeypatch):
    root = tmp_path / "mem"
    (root / "papers/Foo").mkdir(parents=True)
    log = tmp_path / "prompts.jsonl"
    monkeypatch.setenv("PAPER_MEMORY_ROOT", str(root))
    monkeypatch.setattr(pf, "PROMPT_LOG", str(log))
    monkeypatch.setattr(pf, "BANNED_ROOTS", ())
    monkeypatch.setattr(pf, "registry_root", lambda: str(root))
    monkeypatch.setattr(pf, "resolve", lambda host: [PUBLIC_IP])
    return {"root": root, "log": log, "dir": root / "papers/Foo", "dst": root / "papers/Foo/Foo.pdf", "tmp": tmp_path}


def ts_ago(seconds):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - seconds))


def write_log(box, *prompts, before=0, after=0, age=0, no_ts=False):
    def row(p, main):
        r = {"cwd": "/x", "prompt": p}
        if not (main and no_ts):
            r["ts"] = ts_ago(age if main else 0)
        return json.dumps(r, ensure_ascii=False) + "\n"
    rows = [row(f"filler {i}", False) for i in range(before)] + [row(p, True) for p in prompts]
    rows += [row(f"filler tail {i}", False) for i in range(after)]
    box["log"].write_text("".join(rows), encoding="utf-8")


def serve(monkeypatch, table, ips=None):
    calls = []

    @contextlib.contextmanager
    def fake(url, ip, timeout):
        calls.append(url)
        if ips is not None:
            ips.append(ip)
        r = table[url]
        if isinstance(r, Exception):
            raise r
        yield r

    monkeypatch.setattr(pf, "_open", fake)
    return calls


def run(capsys, url, dst, quote=None):
    args = ["--url", url, "--dst", str(dst)] + ([] if quote is None else ["--approved-quote", quote])
    try:
        pf.main(args)
        code = 0
    except SystemExit as e:
        code = e.code
    o = capsys.readouterr()
    return code, o.out, o.err


def leftovers(d):
    return [n for n in os.listdir(d) if n.startswith(".")]


def test_direct_url_passes(box, monkeypatch, capsys):
    write_log(box, f"이 논문 받아줘 {URL} 부탁합니다")
    serve(monkeypatch, {URL: Resp()})
    code, out, err = run(capsys, URL, box["dst"])
    assert code == 0, err
    assert "mode=direct" in out and f"bytes={len(PDF)}" in out and "sha256=" in out
    assert box["dst"].read_bytes() == PDF
    assert oct(box["dst"].stat().st_mode & 0o777) == "0o644"
    assert leftovers(box["dir"]) == []


def test_arxiv_abs_to_pdf_passes(box, monkeypatch, capsys):
    write_log(box, "https://arxiv.org/abs/2611.30627 읽어줘")
    serve(monkeypatch, {ARXIV_PDF: Resp()})
    code, out, err = run(capsys, ARXIV_PDF, box["dst"])
    assert code == 0, err
    assert "mode=direct" in out


def test_arxiv_old_style_id_passes(box, monkeypatch, capsys):
    write_log(box, "arxiv.org/html/hep-th/9711200 도 봐줘")
    url = "https://arxiv.org/pdf/hep-th/9711200.pdf"
    serve(monkeypatch, {url: Resp()})
    assert run(capsys, url, box["dst"])[0] == 0


@pytest.mark.parametrize("prompt_id,fetch_id", [
    ("2611.30627", "2611.3062"),
    ("hep-th/97112001", "hep-th/9711200"),
])
def test_arxiv_longer_id_rejected(box, monkeypatch, capsys, prompt_id, fetch_id):
    write_log(box, f"https://arxiv.org/abs/{prompt_id}")
    calls = serve(monkeypatch, {})
    code, _, err = run(capsys, f"https://arxiv.org/pdf/{fetch_id}", box["dst"])
    assert code == 5 and "직접 준 URL 아님" in err
    assert calls == []


def test_arxiv_lookalike_host_rejected(box, monkeypatch, capsys):
    write_log(box, "https://notarxiv.org/abs/2611.30627")
    serve(monkeypatch, {})
    assert run(capsys, ARXIV_PDF, box["dst"])[0] == 5


@pytest.mark.parametrize("prompt_v,fetch_suffix,ok", [
    ("", "v3", True),
    ("", ".pdf", True),
    ("v2", "v2", True),
    ("v2", "v2.pdf", True),
    ("v2", "", True),
    ("v2", "v3", False),
    ("v1", "v12", False),
])
def test_arxiv_version_rule(box, monkeypatch, capsys, prompt_v, fetch_suffix, ok):
    write_log(box, f"arxiv.org/abs/2611.30627{prompt_v} 정독")
    url = ARXIV_PDF + fetch_suffix
    serve(monkeypatch, {url: Resp()})
    assert run(capsys, url, box["dst"])[0] == (0 if ok else 5)


def test_url_not_in_log_rejected(box, monkeypatch, capsys):
    write_log(box, "https://example.org/p/other.pdf 받아줘")
    calls = serve(monkeypatch, {})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 5 and "직접 준 URL 아님: 링크 점검 뒤 승인 필요" in err
    assert calls == [] and not box["dst"].exists()


def test_url_prefix_of_user_url_rejected(box, monkeypatch, capsys):
    write_log(box, f"{URL}.exe 받아줘")
    serve(monkeypatch, {})
    assert run(capsys, URL, box["dst"])[0] == 5


def test_url_at_sentence_end_passes(box, monkeypatch, capsys):
    write_log(box, f"이 주소입니다 ({URL}).")
    serve(monkeypatch, {URL: Resp()})
    assert run(capsys, URL, box["dst"])[0] == 0


def test_log_line_older_than_400_rejected(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘", after=400)
    serve(monkeypatch, {})
    assert run(capsys, URL, box["dst"])[0] == 5


def test_log_line_within_400_passes(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘", before=50, after=399)
    serve(monkeypatch, {URL: Resp()})
    assert run(capsys, URL, box["dst"])[0] == 0


def test_missing_log_rejected(box, monkeypatch, capsys):
    serve(monkeypatch, {})
    code, _, err = run(capsys, URL, box["dst"], quote="링크 점검 결과 보고 확인했습니다")
    assert code == 5 and "프롬프트 로그를 읽지 못함" in err


APPROVAL = "링크 점검 결과 확인했습니다 이 논문 받아 주세요"


def test_approved_quote_passes(box, monkeypatch, capsys):
    write_log(box, APPROVAL)
    serve(monkeypatch, {URL: Resp()})
    code, out, err = run(capsys, URL, box["dst"], quote=APPROVAL)
    assert code == 0, err
    assert "mode=approved" in out
    assert f"quote_sha256={pf.hashlib.sha256(APPROVAL.encode()).hexdigest()[:16]} " in out


def test_approved_long_quote_uses_first_40_chars(box, monkeypatch, capsys):
    head = "네 그 링크로 받아 주세요 점검 결과에 문제 없다고 하셨으니 저장해 두세요"
    write_log(box, head[:40])
    serve(monkeypatch, {URL: Resp()})
    assert run(capsys, URL, box["dst"], quote=head + " 그리고 덧붙인 말")[0] == 0


def test_short_quote_rejected(box, monkeypatch, capsys):
    write_log(box, "받아주세요")
    serve(monkeypatch, {})
    code, _, err = run(capsys, URL, box["dst"], quote="받아주세요")
    assert code == 5 and "8자 미만" in err


@pytest.mark.parametrize("quote", ["~/papers", "──────────", "12345678 9"])
def test_non_utterance_quote_rejected(box, monkeypatch, capsys, quote):
    write_log(box, f"경로 {quote} 입니다")
    serve(monkeypatch, {})
    code, _, err = run(capsys, URL, box["dst"], quote=quote)
    assert code == 5 and "발화가 아님" in err


def test_quote_not_in_log_rejected(box, monkeypatch, capsys):
    write_log(box, "다른 이야기만 했습니다 정말로요")
    serve(monkeypatch, {})
    code, _, err = run(capsys, URL, box["dst"], quote=APPROVAL)
    assert code == 5 and "로그에 없음" in err


@pytest.fixture
def ok_log(box, monkeypatch):
    write_log(box, f"{URL} 받아줘")
    return serve(monkeypatch, {URL: Resp()})


def test_dst_outside_papers_rejected(box, ok_log, capsys):
    other = box["root"] / "notes"
    other.mkdir()
    assert run(capsys, URL, other / "Foo.pdf")[0] == 4
    assert ok_log == []


def test_dst_not_pdf_rejected(box, ok_log, capsys):
    assert run(capsys, URL, box["dir"] / "Foo.txt")[0] == 4


def test_dst_parent_symlink_rejected(box, ok_log, capsys):
    (box["root"] / "papers/Link").symlink_to(box["dir"])
    assert run(capsys, URL, box["root"] / "papers/Link/Foo.pdf")[0] == 4
    assert not box["dst"].exists()


def test_dst_symlink_rejected(box, ok_log, capsys):
    box["dst"].symlink_to(box["tmp"] / "elsewhere.pdf")
    assert run(capsys, URL, box["dst"])[0] == 4
    assert not (box["tmp"] / "elsewhere.pdf").exists()


def test_dst_parent_missing_rejected(box, ok_log, capsys):
    assert run(capsys, URL, box["root"] / "papers/Bar/Bar.pdf")[0] == 4
    assert not (box["root"] / "papers/Bar").exists()


def test_overwrite_rejected(box, ok_log, capsys):
    box["dst"].write_bytes(b"old")
    assert run(capsys, URL, box["dst"])[0] == 4
    assert box["dst"].read_bytes() == b"old"


def test_banned_root_rejected(box, ok_log, monkeypatch, capsys):
    monkeypatch.setattr(pf, "BANNED_ROOTS", (str(box["tmp"]),))
    assert run(capsys, URL, box["dst"])[0] == 4


@pytest.mark.parametrize("url", [
    "http://example.org/p/a.pdf",
    "https://user@example.org/p/a.pdf",
    "https://user:pw@example.org/p/a.pdf",
    "https://93.184.216.34/p/a.pdf",
    "https://[2606:2800:220:1::1]/p/a.pdf",
    "https://127.1/p/a.pdf",
    "https://localhost/p/a.pdf",
    "https://a.localhost/p/a.pdf",
    "https://example.org:8443/p/a.pdf",
    "https://example.org:/p/a.pdf",
    "https://example.org/p/a b.pdf",
    "https://example.org/p/a\x07.pdf",
    "https://exaмple.org/p/a.pdf",
    "https://example.org\\@evil.org/p/a.pdf",
    "https://intranet/p/a.pdf",
    "https://[x/y",
])
def test_bad_url_rejected(box, monkeypatch, capsys, url):
    write_log(box, f"{url} 받아줘")
    calls = serve(monkeypatch, {})
    assert run(capsys, url, box["dst"])[0] == 6
    assert calls == []


def test_explicit_443_allowed(box, monkeypatch, capsys):
    url = "https://example.org:443/p/a.pdf"
    write_log(box, f"{url} 받아줘")
    serve(monkeypatch, {url: Resp()})
    assert run(capsys, url, box["dst"])[0] == 0


def test_not_pdf_rejected_and_no_temp(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(body=b"<html>not a pdf</html>")})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 7 and "PDF 아님" in err
    assert not box["dst"].exists() and leftovers(box["dir"]) == []


def test_too_large_rejected_and_no_temp(box, monkeypatch, capsys):
    monkeypatch.setattr(pf, "MAX_BYTES", 16)
    monkeypatch.setattr(pf, "CHUNK", 4)
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(body=PDF)})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 7 and "크기 상한" in err
    assert not box["dst"].exists() and leftovers(box["dir"]) == []


def test_content_length_too_large_rejected(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(headers={"Content-Length": str(pf.MAX_BYTES + 1)})})
    assert run(capsys, URL, box["dst"])[0] == 7
    assert leftovers(box["dir"]) == []


def test_truncated_body_rejected_and_no_temp(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(body=b"%PDF-abc", headers={"Content-Length": "1000"})})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 7 and "잘림" in err
    assert not box["dst"].exists() and leftovers(box["dir"]) == []


def test_exact_content_length_passes(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(headers={"Content-Length": str(len(PDF))})})
    assert run(capsys, URL, box["dst"])[0] == 0


@pytest.mark.parametrize("value", ["¹²", "1e3", "-5", " 10"])
def test_non_ascii_digit_content_length_rejected(box, monkeypatch, capsys, value):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(headers={"Content-Length": value})})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 7 and "ASCII 숫자" in err
    assert leftovers(box["dir"]) == []


@pytest.mark.parametrize("value", ["9" * 5000, "1" + "0" * 19])
def test_overlong_content_length_rejected(box, monkeypatch, capsys, value):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(headers={"Content-Length": value})})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 7 and "1~19자리" in err and len(err) < 300
    assert not box["dst"].exists() and leftovers(box["dir"]) == []


def test_network_error_rejected_and_no_temp(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: OSError("connection reset")})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 7 and "받기 실패" in err
    assert leftovers(box["dir"]) == []


def test_http_error_status_rejected(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp(404, b"%PDF-")})
    assert run(capsys, URL, box["dst"])[0] == 7


def test_redirect_to_subdomain_passes(box, monkeypatch, capsys):
    write_log(box, f"{ARXIV_PDF} 받아줘")
    nxt = "https://export.arxiv.org/pdf/2611.30627v1"
    calls = serve(monkeypatch, {ARXIV_PDF: redirect(nxt), nxt: Resp()})
    assert run(capsys, ARXIV_PDF, box["dst"])[0] == 0
    assert calls == [ARXIV_PDF, nxt]


@pytest.mark.parametrize("loc", [
    "https://evil.org/a.pdf",
    "//evil.org/a.pdf",
    "https://example.org.evil.org/a.pdf",
    "http://example.org/a.pdf",
    "https://example.org:8443/a.pdf",
    "//[x/y",
    "",
])
def test_bad_redirect_rejected(box, monkeypatch, capsys, loc):
    write_log(box, f"{URL} 받아줘")
    calls = serve(monkeypatch, {URL: redirect(loc)})
    assert run(capsys, URL, box["dst"])[0] == 6
    assert calls == [URL] and leftovers(box["dir"]) == []


def chain(n):
    urls = [URL] + [f"https://example.org/hop{i}" for i in range(1, n + 1)]
    table = {u: redirect(v) for u, v in itertools.pairwise(urls)}
    table[urls[-1]] = Resp()
    return table


def test_five_redirects_pass(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    calls = serve(monkeypatch, chain(5))
    assert run(capsys, URL, box["dst"])[0] == 0
    assert len(calls) == 6


def test_sixth_redirect_rejected(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    calls = serve(monkeypatch, chain(6))
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 6 and "초과" in err
    assert len(calls) == 6 and not box["dst"].exists()


def test_missing_args_exit_2(box, capsys):
    try:
        pf.main(["--url", URL])
        code = 0
    except SystemExit as e:
        code = e.code
    capsys.readouterr()
    assert code == 2


def test_output_masks_control_chars(box, monkeypatch, capsys):
    d = box["root"] / "papers/Ba\x1br"
    d.mkdir()
    write_log(box, f"{URL} 받아줘")
    serve(monkeypatch, {URL: Resp()})
    code, out, _ = run(capsys, URL, d / "Bar.pdf")
    assert code == 0 and "\x1b" not in out and "Ba?r" in out
    assert "quote_sha256" not in out


def test_registry_root_mismatch_rejected(box, ok_log, monkeypatch, capsys):
    other = box["tmp"] / "other"
    (other / "papers/Foo").mkdir(parents=True)
    monkeypatch.setenv("PAPER_MEMORY_ROOT", str(other))
    code, _, err = run(capsys, URL, other / "papers/Foo/Foo.pdf")
    assert code == 4 and "등록부" in err
    assert ok_log == [] and not (other / "papers/Foo/Foo.pdf").exists()


@pytest.fixture
def real_registry(box, monkeypatch):
    hosts = box["tmp"] / "hosts"
    hosts.mkdir()
    monkeypatch.setattr(pf, "registry_root", REAL_REGISTRY_ROOT)
    monkeypatch.setattr(pf, "REGISTRY_DIR", str(hosts))
    return hosts / f"{socket.gethostname()}.json"


REAL_REGISTRY_ROOT = pf.registry_root


def test_registry_file_missing_rejected(box, ok_log, real_registry, capsys):
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 4 and "등록부" in err


def test_registry_key_missing_rejected(box, ok_log, real_registry, capsys):
    real_registry.write_text(json.dumps({"paths": {"short_term_root": str(box["root"])}}), encoding="utf-8")
    assert run(capsys, URL, box["dst"])[0] == 4


@pytest.mark.parametrize("content", [
    '{"paths": {"long_term_root": "/x\\u0000y"}}',
    "[" * 100000 + "]" * 100000,
    '{"paths": ["long_term_root"]}',
    '"just a string"',
])
def test_registry_malformed_rejected(box, ok_log, real_registry, capsys, content):
    real_registry.write_text(content, encoding="utf-8")
    assert run(capsys, URL, box["dst"])[0] == 4


def test_log_malformed_lines_skipped(box, monkeypatch, capsys):
    good = json.dumps({"ts": ts_ago(0), "prompt": f"{URL} 받아줘"}, ensure_ascii=False)
    junk = ["[" * 100000, "not json", '"string"', '{"ts": 5, "prompt": 7}', '{"ts": "2026-13-99T00:00:00Z"}']
    box["log"].write_text("\n".join([*junk, good]) + "\n", encoding="utf-8")
    serve(monkeypatch, {URL: Resp()})
    assert run(capsys, URL, box["dst"])[0] == 0


def test_resolver_garbage_rejected(box, monkeypatch, capsys):
    monkeypatch.setattr(pf, "resolve", lambda host: ["not-an-ip"])
    write_log(box, f"{URL} 받아줘")
    calls = serve(monkeypatch, {URL: Resp()})
    assert run(capsys, URL, box["dst"])[0] == 6
    assert calls == []


def test_clean_masks_surrogates():
    assert pf._clean("a\udcffb\x1b") == "a?b?"


def test_approved_quote_with_lone_surrogate(box, monkeypatch, capsys):
    quote = "네 이 링크로 받아 주세요 \udcff 확인"
    box["log"].write_text(json.dumps({"ts": ts_ago(0), "prompt": quote}) + "\n", encoding="utf-8")
    serve(monkeypatch, {URL: Resp()})
    code, out, err = run(capsys, URL, box["dst"], quote=quote)
    assert code == 0, err
    assert "quote_sha256=" in out


def test_registry_same_root_passes(box, ok_log, real_registry, capsys):
    real_registry.write_text(json.dumps({"paths": {"long_term_root": str(box["root"])}}), encoding="utf-8")
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 0, err
    assert box["dst"].read_bytes() == PDF


def test_direct_older_than_24h_rejected(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘", age=25 * 3600)
    serve(monkeypatch, {})
    assert run(capsys, URL, box["dst"])[0] == 5


def test_direct_within_24h_passes(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘", age=23 * 3600)
    serve(monkeypatch, {URL: Resp()})
    assert run(capsys, URL, box["dst"])[0] == 0


def test_direct_line_without_ts_rejected(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘", no_ts=True)
    serve(monkeypatch, {})
    assert run(capsys, URL, box["dst"])[0] == 5


def test_approved_quote_older_than_24h_still_passes(box, monkeypatch, capsys):
    write_log(box, APPROVAL, age=3 * 24 * 3600)
    serve(monkeypatch, {URL: Resp()})
    assert run(capsys, URL, box["dst"], quote=APPROVAL)[0] == 0


def test_slow_drip_hits_deadline(box, monkeypatch, capsys):
    monkeypatch.setattr(pf, "DEADLINE", 0.2)
    write_log(box, f"{URL} 받아줘")
    slow = SlowResp()
    serve(monkeypatch, {URL: slow})
    started = time.monotonic()
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 7 and "전체 시간" in err
    assert time.monotonic() - started < 2
    assert slow.timeouts and max(slow.timeouts) <= 0.2
    assert leftovers(box["dir"]) == []


@pytest.mark.parametrize("addrs,ok", [
    (["127.0.0.1"], False),
    (["10.0.0.1"], False),
    (["169.254.169.254"], False),
    (["fe80::1%eth0"], False),
    (["64:ff9b::7f00:1"], False),
    (["64:ff9b::5db8:d822"], False),
    (["::7f00:1"], False),
    (["::5db8:d822"], False),
    (["::ffff:127.0.0.1"], False),
    ([PUBLIC_IP, "192.168.0.1"], False),
    ([], False),
    ([PUBLIC_IP], True),
    (["2606:2800:220:1:248:1893:25c8:1946"], True),
])
def test_is_public(addrs, ok):
    assert pf.is_public(addrs) is ok


def test_host_resolving_to_private_rejected(box, monkeypatch, capsys):
    monkeypatch.setattr(pf, "resolve", lambda host: ["10.1.2.3"])
    write_log(box, f"{URL} 받아줘")
    calls = serve(monkeypatch, {URL: Resp()})
    code, _, err = run(capsys, URL, box["dst"])
    assert code == 6 and "공인 아닌" in err
    assert calls == []


def test_redirect_host_resolving_to_private_rejected(box, monkeypatch, capsys):
    nxt = "https://export.arxiv.org/pdf/2611.30627"
    monkeypatch.setattr(pf, "resolve", lambda host: ["127.0.0.1"] if host.startswith("export.") else [PUBLIC_IP])
    write_log(box, f"{ARXIV_PDF} 받아줘")
    calls = serve(monkeypatch, {ARXIV_PDF: redirect(nxt), nxt: Resp()})
    assert run(capsys, ARXIV_PDF, box["dst"])[0] == 6
    assert calls == [ARXIV_PDF]


def test_connects_to_checked_ip(box, monkeypatch, capsys):
    write_log(box, f"{URL} 받아줘")
    ips = []
    serve(monkeypatch, {URL: Resp()}, ips=ips)
    assert run(capsys, URL, box["dst"])[0] == 0
    assert ips == [PUBLIC_IP]


CONNS = []


class FakeConn:
    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.closed, self.sock = host, False, None
        self.resp = Resp()
        self.resp.closed = False
        self.resp.close = lambda: setattr(self.resp, "closed", True)
        CONNS.append(self)

    def request(self, method, path, headers=None):
        self.sock = Resp()

    def getresponse(self):
        return self.resp

    def close(self):
        self.closed = True


@pytest.mark.parametrize("fail", [False, True])
def test_open_closes_response_and_connection(monkeypatch, fail):
    CONNS.clear()
    monkeypatch.setattr(pf.http.client, "HTTPSConnection", FakeConn)
    with contextlib.suppress(RuntimeError), pf._open(URL, PUBLIC_IP, 5) as r:
        assert r.settimeout is not None
        if fail:
            raise RuntimeError("boom")
    (conn,) = CONNS
    assert conn.resp.closed and conn.closed


def test_reexec_isolated_ignores_pythonpath(tmp_path):
    planted = tmp_path / "planted"
    planted.mkdir()
    (planted / "argparse.py").write_text("raise SystemExit(99)\n", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": str(planted)}
    r = subprocess.run([sys.executable, str(SCRIPTS / "paper_fetch.py"), "--help"], capture_output=True, text=True,
                       env=env, cwd=tmp_path, check=False)
    assert r.returncode == 0, r.stderr
    assert "usage: paper_fetch.py" in r.stdout
