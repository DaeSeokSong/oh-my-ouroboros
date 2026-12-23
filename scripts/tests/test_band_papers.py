"""band_papers.py 시험. 설계서 docs/superpowers/specs/2026-12-23-band-paper-list.md 의 FR-4 · 7 · 8 · 9, NFR-1 · 3 · 4 · 5.

격리: 임시 HOME 에 하네스 홈 · 서버 등록부 · 장기 메모리 폴더를 짓고 HOME 을 바꿔 부른다. 실제 ~/.claude/_usage 와 장기 메모리에는 쓰지 않는다.
실행: uv run --with pytest pytest scripts/tests/test_band_papers.py -q -p no:cacheprovider
"""
import fcntl
import json
import multiprocessing
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pytest

SCRIPTS = Path(__file__).resolve().parents[1]
SCRIPT = str(SCRIPTS / "band_papers.py")
sys.path.insert(0, str(SCRIPTS))
import band_papers as bp
import feedback_family as ff

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"
# WHY: 스크립트의 shebang 은 python3 이고 host1 에서는 3.10.12 다(2026-12-23 실측). os.path.realpath 의 순환 처리가 판마다 달라 시험을 돌리는 파이썬과 함께 본다.
PYS = sorted({sys.executable, *(p for p in ["/usr/bin/python3"] if os.path.exists(p))})


class Box:
    def __init__(self, tmp):
        self.tmp = tmp
        self.home = tmp / "home"
        self.harness = tmp / "harness"
        self.usage = self.harness / "_usage"
        self.file = self.usage / "band-papers.json"
        self.root = tmp / "lt"
        self.papers = self.root / "papers"
        self.hosts = self.harness / "config" / "hosts" / f"{socket.gethostname().split('.')[0]}.json"
        for d in (self.home, self.usage, self.hosts.parent, self.papers / "one", self.papers / "two", self.root / "proj" / "sub" / "papers" / "three", self.root / "notes"):
            d.mkdir(parents=True)
        (self.home / ".claude").symlink_to(self.harness)
        self.hosts.write_text(json.dumps({"paths": {"long_term_root": str(self.root)}}), encoding="utf-8")
        self.one = self.doc("papers/one/review.md")
        self.two = self.doc("papers/two/review.md")

    def doc(self, rel):
        p = self.root / rel
        p.write_text("정리\n", encoding="utf-8")
        return str(p)

    def env(self, sid=A):
        e = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_SESSION_ID"}
        return {**e, "HOME": str(self.home), **({"CLAUDE_CODE_SESSION_ID": sid} if sid is not None else {})}

    py = sys.executable

    def run(self, *args, sid=A):
        r = subprocess.run([self.py, "-I", SCRIPT, *args], check=False, env=self.env(sid), capture_output=True, text=True, timeout=30)
        return r.returncode, r.stdout, r.stderr

    def ok(self, *args, sid=A):
        rc, out, err = self.run(*args, sid=sid)
        assert rc == 0, err
        return out

    def items(self):
        return json.loads(self.file.read_text(encoding="utf-8"))["items"] if self.file.exists() else []

    def rows(self):
        return [(i["kind"], i["title"], i["doc"]) for i in self.items()]

    def status(self):
        return json.loads(self.ok("status", sid=None))["items"]

    def seed(self, n, sid=A):
        old = self.items()
        new = [{"id": f"{len(old) + k:08x}", "sid": sid, "kind": "ref", "title": f"논문 {len(old) + k}", "doc": None, "at": 1} for k in range(n)]
        self.file.write_text(json.dumps({"version": 1, "items": old + new}), encoding="utf-8")


@pytest.fixture
def box(tmp_path):
    return Box(tmp_path.resolve())


def refused(box, rc, *args, sid=A, has=""):
    before = box.file.read_bytes() if box.file.exists() else None
    got, out, err = box.run(*args, sid=sid)
    assert (got, out) == (rc, ""), err
    assert err.startswith("band_papers: ") and has in err
    assert (box.file.read_bytes() if box.file.exists() else None) == before


def test_add_many_keeps_order_and_shape(box):
    out = box.ok("add", "read", "Revisiting Model Stitching", box.one, "ref", "BRECQ", "-", "read", "웹", "https://arxiv.org/abs/2106.07682")
    assert box.rows() == [("read", "Revisiting Model Stitching", box.one), ("ref", "BRECQ", None), ("read", "웹", "https://arxiv.org/abs/2106.07682")]
    assert [set(i) for i in box.items()] == [{"id", "sid", "kind", "title", "doc", "at"}] * 3
    assert {i["sid"] for i in box.items()} == {A}
    assert [line.split("\t")[0] for line in out.splitlines()] == [i["id"] for i in box.items()]


def test_file_mode_is_0600(box):
    box.ok("add", "read", "가", "-")
    assert box.file.stat().st_mode & 0o777 == 0o600


def test_one_bad_value_writes_nothing_and_names_it(box):
    box.ok("add", "ref", "먼저", "-")
    refused(box, 1, "add", "read", "좋은 것", "-", "read", "나쁜 것", "/etc/passwd", "skim", "구분 틀림", "-", has="2번째 «나쁜 것»")
    refused(box, 1, "add", "read", "좋은 것", "-", "skim", "구분 틀림", "-", has="2번째 «구분 틀림»")


@pytest.mark.parametrize("args", [[], ["add"], ["add", "read", "제목"], ["add", "read", "제목", "-", "ref"], ["list", "x"], ["kind", "00000001"], ["remove"],
                                  ["remove", "00000001", "00000002"], ["status", "x"], ["없는 명령"], ["remove", "../x"], ["kind", "00000001", "skim"]])
def test_bad_usage(box, args):
    refused(box, 1, *args)


def test_kind_and_remove_work_without_session_id_and_never_touch_docs(box):
    before = {p: p.read_bytes() for p in box.root.rglob("*.md")}
    box.ok("add", "read", "가", box.one, "ref", "나", box.two)
    a, b = (i["id"] for i in box.items())
    box.ok("kind", a, "ref", sid=None)
    assert box.rows()[0][0] == "ref"
    box.ok("remove", a, sid=None)
    assert [i["id"] for i in box.items()] == [b]
    refused(box, 3, "remove", a, sid=None, has=a)
    refused(box, 3, "kind", a, "read", sid=None, has=a)
    box.ok("remove", b)
    assert box.items() == [] and box.status() == []
    assert {p: p.read_bytes() for p in box.root.rglob("*.md")} == before


@pytest.mark.parametrize("sid", [None, "", "abc", A.upper().replace("1", "A"), A + "\n", "../" + A])
def test_session_id_missing_or_malformed(box, sid):
    refused(box, 1, "add", "read", "가", "-", sid=sid, has="CLAUDE_CODE_SESSION_ID")
    refused(box, 1, "list", sid=sid, has="CLAUDE_CODE_SESSION_ID")
    assert box.run("list", "--all", sid=sid)[0] == 0
    assert box.run("status", sid=sid)[0] == 0


def test_list_is_own_session_unless_all(box):
    box.ok("add", "read", "내 것", box.one)
    box.ok("add", "ref", "남의 것", "-", sid=B)
    assert "내 것" in box.ok("list") and "남의 것" not in box.ok("list")
    both = box.ok("list", "--all", sid=None)
    assert A in both and B in both and "내 것" in both and "남의 것" in both


def test_same_doc_updates_in_place(box):
    box.ok("add", "read", "옛 제목", box.one, "ref", "다른 것", "-")
    first = box.items()[0]
    box.ok("add", "ref", "새 제목", box.one)
    assert box.rows() == [("ref", "새 제목", box.one), ("ref", "다른 것", None)]
    assert (box.items()[0]["id"], box.items()[0]["at"]) == (first["id"], first["at"])


def test_dash_does_not_erase_doc(box):
    box.ok("add", "read", "가", box.one)
    box.ok("add", "ref", "가", "-")
    assert box.rows() == [("ref", "가", box.one)]


def test_doc_given_later_fills_in(box):
    box.ok("add", "read", "가", "-")
    box.ok("add", "read", "가", box.one)
    assert box.rows() == [("read", "가", box.one)]


def test_same_title_with_other_doc_is_another_paper(box):
    box.ok("add", "read", "가", box.one)
    box.ok("add", "read", "가", box.two)
    assert box.rows() == [("read", "가", box.one), ("read", "가", box.two)]
    refused(box, 3, "add", "ref", "가", "-", has="가")


def test_doc_and_title_matching_two_rows_become_one(box):
    box.ok("add", "read", "가", "-", "read", "나", box.one)
    box.ok("add", "ref", "가", box.one)
    assert box.rows() == [("ref", "가", box.one)]


def test_same_paper_twice_in_one_add_keeps_the_last(box):
    box.ok("add", "read", "가", "-", "ref", "가", box.one)
    assert box.rows() == [("ref", "가", box.one)]


def test_same_paper_in_other_session_is_separate(box):
    box.ok("add", "read", "가", box.one)
    box.ok("add", "ref", "가", box.one, sid=B)
    assert [(i["sid"], i["kind"]) for i in box.items()] == [(A, "read"), (B, "ref")]


def test_same_doc_by_another_spelling(box):
    box.ok("add", "read", "가", box.one)
    box.ok("add", "ref", "나", str(box.papers / "two" / ".." / "one" / "review.md"))
    (box.root / "papers" / "alias").symlink_to(box.papers / "one")
    box.ok("add", "ref", "다", str(box.papers / "alias" / "review.md"))
    assert box.rows() == [("ref", "다", box.one)]


def test_doc_in_nested_project_papers(box):
    p = box.doc("proj/sub/papers/three/review.md")
    box.ok("add", "read", "가", p)
    assert box.status()[0]["state"] == "ready"


@pytest.mark.parametrize("doc", ["http://arxiv.org/abs/1", "file:///etc/passwd", "javascript:alert(1)", "https:", "https://", "https:///x", "https://a b", "https://[x", "HTTPS",
                                 "papers/one/review.md", "~/x.md", "", "/etc/passwd", "/", "https://a/" + "x" * 2048, "https://a/\u202ex"])
def test_doc_refused(box, doc):
    refused(box, 1, "add", "read", "가", doc, has="1번째")


def test_doc_refused_inside_long_term_but_wrong_place(box):
    (box.papers / "one" / "notes.txt").write_text("x", encoding="utf-8")
    (box.papers / "dir.md").mkdir()
    box.doc("notes/x.md")
    box.doc("papers.md")
    for rel in ("notes/x.md", "papers.md", "papers/one/notes.txt", "papers/dir.md", "papers/../notes/x.md", "papers/one/../../../lt2/papers/x.md"):
        refused(box, 1, "add", "read", "가", f"{box.root}/{rel}", has="1번째")
    refused(box, 1, "add", "read", "가", f"{box.root}2/papers/x.md", has="1번째")


def test_doc_not_yet_there_needs_an_existing_papers_parent(box):
    later = box.papers / "new" / "deep" / "review.md"
    box.ok("add", "read", "가", str(later))
    assert box.status()[0]["state"] == "pending" and box.status()[0]["doc"] == str(later)
    refused(box, 1, "add", "read", "나", f"{box.root}/noproj/papers/x/review.md", has="1번째")
    refused(box, 1, "add", "read", "나", f"{box.one}/x.md", has="1번째")
    later.parent.mkdir(parents=True)
    later.write_text("정리", encoding="utf-8")
    assert box.status()[0]["state"] == "ready"


def test_doc_symlink_escape_refused(box):
    outside = box.tmp / "outside"
    outside.mkdir()
    (outside / "x.md").write_text("비밀", encoding="utf-8")
    (box.papers / "file.md").symlink_to(outside / "x.md")
    (box.papers / "dirlink").symlink_to(outside)
    for rel in ("file.md", "dirlink/x.md", "dirlink/new.md"):
        refused(box, 1, "add", "read", "가", str(box.papers / rel), has="1번째")


@pytest.mark.parametrize("name", ["a\u202eb", "a\nb", "/".join(["d" * 200] * 11)])
def test_link_to_a_real_path_the_list_cannot_hold(box, name):
    (box.papers / name).mkdir(parents=True)
    (box.papers / name / "x.md").write_text("정리", encoding="utf-8")
    (box.papers / "short").symlink_to(box.papers / name)
    refused(box, 1, "add", "read", "가", str(box.papers / "short" / "x.md"), has="1번째")
    assert box.run("status")[0] == 0


def test_same_doc_after_the_old_place_became_a_link(box):
    box.ok("add", "read", "가", box.one)
    os.unlink(box.one)
    os.symlink(box.two, box.one)
    box.ok("add", "ref", "나", box.two)
    assert box.rows() == [("ref", "나", box.two)]


def test_status_blocks_doc_that_later_points_outside(box):
    box.ok("add", "read", "가", box.one)
    outside = box.tmp / "x.md"
    outside.write_text("비밀", encoding="utf-8")
    os.unlink(box.one)
    os.symlink(outside, box.one)
    got = box.status()[0]
    assert (got["state"], got["doc"]) == ("blocked", None)
    out = box.ok("list")
    assert str(outside) not in out and box.one not in out


def looped(box):
    outside = box.tmp / "x.md"
    outside.write_text("비밀", encoding="utf-8")
    (box.papers / "loop").symlink_to("loop")
    (box.papers / "ping").symlink_to("pong")
    (box.papers / "pong").symlink_to("ping")
    (box.papers / "evil.md").symlink_to(outside)


LOOPS = ["loop/../evil.md", "ping/../evil.md", "loop/../one/review.md", "nope/../loop/../evil.md", "loop/x.md", "loop.md"]


@pytest.mark.parametrize("py", PYS)
@pytest.mark.parametrize("rel", LOOPS)
def test_looping_link_is_refused(box, py, rel):
    looped(box)
    (box.papers / "loop.md").symlink_to("loop.md")
    (box.papers / "a.md").symlink_to(rel)
    box.py = py
    refused(box, 1, "add", "read", "가", f"{box.papers}/{rel}", has="1번째")
    refused(box, 1, "add", "read", "가", f"{box.papers}/a.md", has="1번째")


@pytest.mark.parametrize("py", PYS)
@pytest.mark.parametrize("rel", LOOPS)
def test_doc_that_later_becomes_a_looping_link_is_blocked(box, py, rel):
    box.py = py
    box.ok("add", "read", "가", box.one, "ref", "나", box.two)
    looped(box)
    (box.papers / "loop.md").symlink_to("loop.md")
    os.unlink(box.one)
    os.symlink(f"{box.papers}/{rel}", box.one)
    assert [(i["state"], i["doc"]) for i in box.status()] == [("blocked", None), ("ready", box.two)]
    assert "/" not in box.ok("list").splitlines()[0]


@pytest.mark.parametrize("py", PYS)
def test_long_term_root_through_a_loop_is_not_used(box, py):
    (box.tmp / "loop").symlink_to("loop")
    box.hosts.write_text(json.dumps({"paths": {"long_term_root": f"{box.tmp}/loop/../lt"}}), encoding="utf-8")
    box.py = py
    refused(box, 1, "add", "read", "가", box.one, has="등록부")


def test_resolve_agrees_with_realpath_on_ordinary_paths(box):
    (box.papers / "rel").symlink_to("one")
    (box.papers / "abs").symlink_to(box.papers / "rel")
    (box.papers / "up").symlink_to("../papers/./two")
    (box.papers / "gone").symlink_to("one/not-yet/deep")
    (box.tmp / "alias").symlink_to(box.root)
    for p in (box.one, "/", "//tmp", f"{box.papers}/", f"{box.papers}//one/./review.md", f"{box.papers}/rel/review.md", f"{box.papers}/abs/review.md", f"{box.papers}/abs/../two/review.md",
              f"{box.papers}/up/../one/review.md", f"{box.papers}/gone/x.md", f"{box.papers}/gone/../x.md", f"{box.papers}/nope/../one/review.md", f"{box.one}/x.md", f"{box.one}/../x.md",
              f"{box.tmp}/alias/papers/abs/review.md", "/../../etc/passwd"):
        assert bp.resolve(p) == os.path.realpath(p), p


def test_link_chain_limit_is_the_kernel_limit(box):
    prev = "one/review.md"
    for k in range(1, 42):
        (box.papers / f"c{k}.md").symlink_to(prev)
        prev = f"c{k}.md"
    assert os.path.exists(box.papers / "c40.md") and not os.path.exists(box.papers / "c41.md")
    box.ok("add", "read", "가", str(box.papers / "c40.md"))
    assert box.rows() == [("read", "가", box.one)]
    refused(box, 1, "add", "read", "나", str(box.papers / "c41.md"), has="순환")


def href(path):
    return "file://" + "/".join(quote(s, safe="!*'()") for s in str(path).split("/"))


def test_length_is_measured_on_the_href(box):
    long = "/".join(["가" * 60] * 3)
    fill = 2048 - len(href(box.papers / long / ".md"))
    ok, over = (box.papers / long / ("x" * n + ".md") for n in (fill, fill + 1))
    assert (len(href(ok)), len(href(over))) == (2048, 2049) and len(str(over)) < 1000
    box.ok("add", "read", "가", str(ok))
    refused(box, 1, "add", "read", "나", str(over), has="2048자")
    url = "https://a.example/" + "x" * (2048 - 18)
    box.ok("add", "read", "다", url)
    refused(box, 1, "add", "read", "라", url + "x", has="2048자")


# REF: 같은 표가 mods/harness-mod/tests/papers.test.ts 의 HTTPS_LEN 에 있다. (주소, 띠가 거는 글의 길이)이고 두 쪽이 같은 길이로 판정해야 한다(설계서 NFR-4).
HTTPS_LEN = [("https://a.example/" + "가" * 224, 2034), ("https://a.example/" + "가" * 225, 2043), ("https://a.example/" + "가" * 226, 2052), ("https://a.example/" + "가" * 227, 2061),
             ("https://a.example/" + "😀" * 169, 2046), ("https://a.example/" + "😀" * 170, 2058), ("https://a.example/" + "%EA%B0%80" * 225, 2043), ("https://a.example/" + "%EA%B0%80" * 226, 2052),
             ("https://a.example/?q=" + "가" * 225, 2046), ("https://a.example/?q=" + "가" * 226, 2055), ("https://a.example/가" + "x" * 2021, 2048), ("https://a.example/가" + "x" * 2022, 2049),
             ("https://a.example/#é%zz" + "x" * 2020, 2048), ("https://a.example/#é%zz" + "x" * 2021, 2049)]


@pytest.mark.parametrize(("url", "size"), HTTPS_LEN)
def test_https_length_is_measured_with_only_non_ascii_encoded(box, url, size):
    assert len(quote(url, safe="".join(map(chr, range(33, 127))))) == size
    if size <= 2048:
        box.ok("add", "read", "가", url)
    else:
        refused(box, 1, "add", "read", "가", url, has="2048자")
        box.file.write_text(json.dumps({"version": 1, "items": [{**GOOD, "doc": url}, {**GOOD, "id": "00000002", "doc": box.two}]}), encoding="utf-8")
    assert [(i["state"], i["doc"]) for i in box.status()] == ([("ready", url)] if size <= 2048 else [("blocked", None), ("ready", box.two)])


def test_stored_doc_over_the_limit_blocks_only_itself(box):
    over = f"{box.papers}/" + "/".join(["가" * 60] * 4) + "/x.md"
    box.file.write_text(json.dumps({"version": 1, "items": [{**GOOD, "doc": over}, {**GOOD, "id": "00000002", "doc": box.two}]}), encoding="utf-8")
    assert [(i["state"], i["doc"]) for i in box.status()] == [("blocked", None), ("ready", box.two)]


BAD_URLS = ["https://arxiv.org@evil.example/x", "https://user:s3cret@h.example/", "https://@h.example/", "https://\u0430rxiv.org/abs/1", "https://%D0%B0rxiv.org/", "https://evil.example\\.arxiv.org/",
            "https://a:x/", "https://a:99999/", "https://a:-1/", "https://a:\u0663/", "https://:443/"]


@pytest.mark.parametrize("py", PYS)
@pytest.mark.parametrize("url", BAD_URLS)
def test_misleading_https_address_refused(box, py, url):
    box.py = py
    refused(box, 1, "add", "read", "가", url, has="1번째")


@pytest.mark.parametrize("py", PYS)
def test_misleading_https_address_never_echoed(box, py):
    box.py = py
    assert "s3cret" not in box.run("add", "read", "가", BAD_URLS[1])[2]
    box.file.write_text(json.dumps({"version": 1, "items": [{**GOOD, "id": f"{k:08x}", "doc": u} for k, u in enumerate(BAD_URLS)]}), encoding="utf-8")
    assert {(i["state"], i["doc"]) for i in box.status()} == {("blocked", None)}
    assert "s3cret" not in box.ok("list")


@pytest.mark.parametrize("url", ["https://a.example/a b", "https://a.example/ ", "https://a.example/a\u3000b"])
def test_blank_in_https_address_is_named_as_the_reason(box, url):
    refused(box, 1, "add", "read", "가", url, has="빈칸")


@pytest.mark.parametrize("url", ["https://arxiv.org/abs/2403.12345", "https://arxiv.org:443/abs/1", "https://openreview.net/forum?id=a_B-1&x=@y#sec:2", "https://arxiv.org", "https://ArXiv.org/pdf/1v2.pdf",
                                 "https://ko.wikipedia.org/wiki/가", "https://xn--80a.example/", "https://10.0.0.1:8080/x", "https://[2001:db8::1]:443/x"])
def test_ordinary_https_address_accepted_as_written(box, url):
    box.ok("add", "read", "가", url)
    assert (box.status()[0]["state"], box.status()[0]["doc"]) == ("ready", url)


def test_uppercase_scheme_refused_with_its_reason(box):
    refused(box, 1, "add", "read", "가", "HTTPS://arxiv.org/abs/1", has="소문자 https://")


@pytest.mark.parametrize("rel", ["newproj/papers/one/review.md", "proj/papers/review.md"])
def test_missing_papers_folder_is_named_as_the_reason(box, rel):
    refused(box, 1, "add", "read", "가", f"{box.root}/{rel}", has="papers/ 폴더가 아직 없습니다")
    (box.root / rel).parent.mkdir(parents=True)
    box.ok("add", "read", "가", f"{box.root}/{rel}")


@pytest.mark.parametrize("rel", ["newproj/one/review.md", "newproj/papers/one/review.txt", "papers/one/review.md/papers/x.md", "notes/papers.md"])
def test_other_wrong_places_keep_the_general_reason(box, rel):
    refused(box, 1, "add", "read", "가", f"{box.root}/{rel}", has="폴더 안 .md 가 아닙니다")


@pytest.mark.parametrize("kind", ["없음", "파일"])
def test_missing_long_term_root_is_named_as_the_reason(box, kind):
    box.ok("add", "read", "전에 올린 것", box.one)
    root = box.tmp / "unmounted"
    if kind == "파일":
        root.write_text("", encoding="utf-8")
    box.hosts.write_text(json.dumps({"paths": {"long_term_root": str(root)}}), encoding="utf-8")
    refused(box, 1, "add", "read", "가", f"{root}/papers/one/review.md", has="장기 메모리 폴더가 없습니다")
    assert [(i["state"], i["doc"]) for i in box.status()] == [("blocked", None)]


@pytest.mark.parametrize("py", PYS)
def test_add_from_a_deleted_working_directory(box, py):
    box.ok("add", "read", "웹", "https://arxiv.org/abs/1")
    gone = box.tmp / "gone"
    gone.mkdir()
    cmd = 'cd "$1" && rmdir "$1" && exec "$2" -I "$3" add read 새것 "$4"'
    r = subprocess.run(["bash", "-c", cmd, "sh", str(gone), py, SCRIPT, box.one], check=False, env=box.env(), capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    assert [x[2] for x in box.rows()] == ["https://arxiv.org/abs/1", box.one]


def test_long_term_root_behind_a_symlink(box):
    alias = box.tmp / "alias"
    alias.symlink_to(box.root)
    box.hosts.write_text(json.dumps({"paths": {"long_term_root": str(alias)}}), encoding="utf-8")
    box.ok("add", "read", "가", str(alias / "papers" / "one" / "review.md"))
    assert box.rows() == [("read", "가", box.one)]


@pytest.mark.parametrize("reg", [None, "{", "[]", '{"paths": {}}', '{"paths": {"long_term_root": 1}}', '{"paths": {"long_term_root": "rel"}}', '{"paths": {"long_term_root": "/x\\u0000"}}'])
def test_registry_unreadable(box, reg):
    box.ok("add", "read", "전에 올린 것", box.one)
    if reg is None:
        box.hosts.unlink()
    else:
        box.hosts.write_text(reg, encoding="utf-8")
    refused(box, 1, "add", "read", "가", box.two, has="등록부")
    box.ok("add", "read", "웹", "https://arxiv.org/abs/1", "ref", "없음", "-")
    assert [(i["state"], i["doc"]) for i in box.status()] == [("blocked", None), ("ready", "https://arxiv.org/abs/1"), ("none", None)]


def test_title_is_cleaned(box):
    box.ok("add", "read", "  a\u200bb\n\tc \x1b[31md\u202e  e\ufeff ", "-", "ref", "나" * 300, "-")
    assert [r[1] for r in box.rows()] == ["ab c [31md e", "나" * 200]
    box.ok("add", "ref", "나" * 250, "-")
    assert len(box.rows()) == 2


@pytest.mark.parametrize("title", ["", "  ", "\u200b\u202e", "\n\t"])
def test_empty_title_refused(box, title):
    refused(box, 1, "add", "read", title, "-", has="제목")


def test_invalid_utf8_argument(box):
    r = subprocess.run([sys.executable.encode(), b"-I", SCRIPT.encode(), b"add", b"read", b"a\xff\xfe", b"-"], check=False, env=box.env(), capture_output=True, timeout=30)
    assert r.returncode == 0 and box.rows() == [("read", "a", None)]


def test_bad_ranges_match_feedback_family():
    assert bp.BAD_RANGES == (*ff.BAD_RANGES, (0xD800, 0xDFFF))


def test_session_limit(box):
    box.seed(19)
    refused(box, 3, "add", "read", "가", "-", "read", "나", "-", has="19건")
    box.ok("add", "read", "가", "-")
    refused(box, 3, "add", "read", "나", "-", has="20건")
    box.ok("add", "read", "가", box.one)
    assert len(box.items()) == 20
    box.ok("add", "read", "다른 세션", "-", sid=B)


def test_total_limit(box):
    for k in range(10):
        box.seed(20, sid=f"{k:08x}-0000-4000-8000-000000000000")
    refused(box, 3, "add", "read", "가", "-", has="200건")
    box.ok("remove", box.items()[0]["id"])
    box.ok("add", "read", "가", "-")
    assert len(box.items()) == 200


def test_never_writes_a_file_it_would_refuse_to_read(box):
    long = "https://a.example/" + "x" * 1900
    item = {"id": "00000001", "sid": B, "kind": "read", "title": "나", "doc": "/", "at": 1}
    item["doc"] += "x" * ((1 << 20) - 1000)
    box.file.write_text(json.dumps({"version": 1, "items": [item]}), encoding="utf-8")
    assert box.run("status")[0] == 0
    refused(box, 5, "add", "read", "가", long)
    box.ok("add", "read", "가", "-")


def test_missing_file_and_missing_usage_dir(box):
    assert box.ok("status", sid=None) == '{"ok": true, "items": []}\n'
    assert box.ok("list") == ""
    box.usage.rmdir()
    assert box.ok("status", sid=None) == '{"ok": true, "items": []}\n'
    box.ok("add", "read", "가", "-")
    assert len(box.items()) == 1


GOOD = {"id": "00000001", "sid": A, "kind": "read", "title": "가", "doc": None, "at": 1}


@pytest.mark.parametrize("body,reason", [
    ("", "broken"), ("{", "broken"), ("[]", "broken"), ("\udcff", "broken"), ("[" * 100000, "broken"), ('{"version": 1}', "broken"),
    ({"version": 2, "items": []}, "version"), ({"version": True, "items": []}, "version"), ({"items": []}, "version"),
    ({"version": 1, "items": [{**GOOD, "kind": "x"}]}, "broken"), ({"version": 1, "items": [{**GOOD, "title": "a\u202e"}]}, "broken"),
    ({"version": 1, "items": [GOOD, GOOD]}, "broken"), ({"version": 1, "items": [{**GOOD, "id": 1}]}, "broken"), ({"version": 1, "items": [{**GOOD, "extra": 1}]}, "broken"),
    ('{"version": 1, "items": []}' + " " * (1 << 20), "too-big")])
def test_unreadable_file_is_never_overwritten(box, body, reason):
    data = body if isinstance(body, str) else json.dumps(body)
    box.file.write_bytes(data.encode("utf-8", "surrogateescape"))
    rc, out, _ = box.run("status", sid=None)
    assert (rc, json.loads(out)) == (2, {"ok": False, "reason": reason})
    for args in (["add", "read", "가", "-"], ["kind", "00000001", "ref"], ["remove", "00000001"], ["list"]):
        refused(box, 2, *args, has=reason)


def test_hand_written_doc_is_judged_not_trusted(box):
    docs = ["javascript:alert(1)", "/etc/passwd", "relative.md", "https://ok.example/x"]
    box.file.write_text(json.dumps({"version": 1, "items": [{**GOOD, "id": f"{k:08x}", "doc": d} for k, d in enumerate(docs)]}), encoding="utf-8")
    assert [(i["state"], i["doc"]) for i in box.status()] == [("blocked", None)] * 3 + [("ready", "https://ok.example/x")]


@pytest.mark.parametrize("target", ["file", "dangling", "dir"])
def test_symlinked_list_or_usage_dir_refused(box, target):
    other = box.tmp / "other"
    other.mkdir()
    victim = other / "band-papers.json"
    if target == "dir":
        victim.write_text('{"version": 1, "items": []}', encoding="utf-8")
        box.usage.rmdir()
        box.usage.symlink_to(other)
    else:
        if target == "file":
            victim.write_text('{"version": 1, "items": []}', encoding="utf-8")
        box.file.symlink_to(victim)
    rc, out, _ = box.run("status", sid=None)
    assert (rc, json.loads(out)) == (2, {"ok": False, "reason": "link"})
    rc, _, err = box.run("add", "read", "가", "-")
    assert rc == 2 and "link" in err
    assert [p.name for p in other.iterdir()] == ([] if target == "dangling" else ["band-papers.json"])
    assert target == "dangling" or victim.read_text(encoding="utf-8") == '{"version": 1, "items": []}'


@pytest.mark.parametrize("name,rc", [("band-papers.lock", 4), ("band-papers.json.tmp", 0)])
def test_symlinked_lock_or_tmp_never_followed(box, name, rc):
    victim = box.tmp / "victim"
    victim.write_text("그대로", encoding="utf-8")
    (box.usage / name).symlink_to(victim)
    assert box.run("add", "read", "가", "-")[0] == rc
    assert victim.read_text(encoding="utf-8") == "그대로"
    assert box.file.exists() == (rc == 0) and not box.file.is_symlink()


def test_twenty_writers_at_once_lose_nothing(box):
    ps = [subprocess.Popen([sys.executable, "-I", SCRIPT, "add", "read", f"논문 {k}", "-"], env=box.env(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for k in range(20)]
    results = [(p.communicate(timeout=60), p.returncode) for p in ps]
    assert [r for r in results if r[1]] == []
    assert sorted(i["title"] for i in box.items()) == sorted(f"논문 {k}" for k in range(20))


def test_lock_held_by_another_is_refused_after_three_seconds(box):
    box.ok("add", "read", "가", "-")
    with open(box.usage / "band-papers.lock", "w", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        start = time.monotonic()
        refused(box, 4, "remove", box.items()[0]["id"])
        assert 2.5 < time.monotonic() - start < 10
        assert len(box.status()) == 1
    box.ok("remove", box.items()[0]["id"])


def die_before_replace(home):
    os.environ.update(HOME=str(home), CLAUDE_CODE_SESSION_ID=A)
    os.replace = lambda *a, **k: os.kill(os.getpid(), signal.SIGKILL)
    bp.main(["add", "read", "죽는 쓰기", "-"])


def test_killed_while_writing_keeps_the_old_file(box):
    box.ok("add", "read", "가", "-")
    before = box.file.read_bytes()
    p = multiprocessing.get_context("fork").Process(target=die_before_replace, args=(box.home,))
    p.start()
    p.join(30)
    assert p.exitcode == -signal.SIGKILL
    assert box.file.read_bytes() == before
    box.ok("add", "read", "나", "-")
    assert [r[1] for r in box.rows()] == ["가", "나"]
    assert sorted(x.name for x in box.usage.iterdir()) == ["band-papers.json", "band-papers.lock"]


def test_failed_save_keeps_the_old_file(box, monkeypatch, capsys):
    box.ok("add", "read", "가", "-")
    before = box.file.read_bytes()
    monkeypatch.setenv("HOME", str(box.home))
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", A)

    def full(*a, **k):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(bp.os, "replace", full)
    assert bp.main(["add", "read", "나", "-"]) == 5
    assert "No space left" in capsys.readouterr().err
    assert box.file.read_bytes() == before
