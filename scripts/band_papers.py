#!/usr/bin/env -S python3 -I
"""상태 띠의 세션별 논문 목록(정독 · 참고)을 읽고 쓰는 기록용 명령.

설계: docs/superpowers/specs/2026-12-23-band-paper-list.md · docs/superpowers/plans/2026-12-23-band-paper-list.md 3절.
쓰는 곳: ~/.claude/_usage/ 의 band-papers.json(목록, 0600) · band-papers.lock(잠금) · band-papers.json.tmp(바꿔 넣기) 셋뿐이다.
  _usage 폴더가 없으면 add · kind · remove 가 만든다. 정리 문서는 있는지와 실제 경로만 보고 열지도 쓰지도 지우지도 않는다. _usage 폴더나 목록 파일이 심볼릭 링크면 읽지도 쓰지도 않는다.
사용법: ~/.claude/scripts/band_papers.py <명령>
  add <read|ref> <제목> <문서|-> [셋씩 되풀이]  이 세션(환경 변수 CLAUDE_CODE_SESSION_ID)의 목록에 올린다. 하나라도 틀리면 하나도 쓰지 않는다
  list [--all]                                 이 세션(--all 은 모든 세션)의 목록
  kind <id> <read|ref>                         구분을 바꾼다
  remove <id>                                  목록에서만 뺀다
  status                                       띠가 읽는 JSON 한 줄
같은 논문(같은 세션 안): 문서가 같거나, 둘 중 하나라도 문서가 없고 제목이 같다. 다시 올리면 구분 · 제목 · (새로 준) 문서만 바뀌고 id · 자리는 그대로다.
  문서는 한 줄과, 제목은 문서 없는 다른 줄과 같으면 앞줄 하나로 합친다. 문서 없이 준 제목이 문서가 다른 여러 줄과 같으면 어느 것인지 몰라 거부한다.
문서: https:// 주소, 또는 서버 등록부(~/.claude/config/hosts/<호스트>.json)의 paths.long_term_root 아래 papers/ 폴더 안 .md 의 절대 경로.
  실제 경로로 판정하고 실제 경로를 저장한다. 순환 링크가 낀 경로는 거부한다. 아직 없는 파일은 있는 가장 가까운 부모가 그런 papers/ 안이면 받는다.
  https 주소는 소문자 https:// 로 시작하고 사용자 이름 · 비밀번호가 없으며 호스트가 ASCII 여야 한다. 길이 상한 DOC_MAX 는 https 는 ASCII 밖의 글자만 부호화한 글, 경로는 부호화한 file:// 주소로 잰다(저장하는 값은 부호화하지 않는다).
제목: 줄바꿈 · 탭은 빈칸으로, 그 밖의 제어 · 폭 없는 · 방향 글자는 지우고 TITLE_MAX 자에서 자른다.
목록 파일: {"version": 1, "items": [{"id": 16진 8자, "sid": 세션 id, "kind": "read"|"ref", "title": 글, "doc": 실제 경로|https 주소|null, "at": 처음 올린 UTC 초}]}
status: {"ok": true, "items": [{"id", "sid", "kind", "title", "state", "doc"}]}(올린 차례) 또는 {"ok": false, "reason": "link"|"too-big"|"version"|"broken"|"unreadable"}(종료 코드 2).
  link 는 목록 파일이 심볼릭 링크이거나 _usage 가 심볼릭 링크 · 폴더 아닌 것일 때다. 목록 파일이 없으면 빈 목록이다.
  state 는 부를 때마다 다시 판정한다: ready(문서 있음 · https) · pending(아직 없음) · blocked(허용하는 자리가 아님) · none(문서 없음). doc 은 ready · pending 만 값이 있고 나머지는 null 이다.
종료 코드: 0 성공 · 1 사용법 · 값 오류 · 2 목록 파일을 읽을 수 없음(고치지 않음) · 3 거부(없는 id · 상한 · 어느 논문인지 모름) · 4 잠금 실패 · 5 저장 실패
"""
import errno
import fcntl
import json
import os
import re
import secrets
import socket
import stat
import string
import sys
import time
from urllib.parse import quote, urlsplit

NAME, LOCK, TMP = "band-papers.json", "band-papers.lock", "band-papers.json.tmp"
SID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
ID = re.compile(r"[0-9a-f]{8}")
KINDS = {"read": "정독", "ref": "참고"}
STATES = {"ready": "", "pending": "정리 전", "blocked": "문서가 허용하는 자리가 아님", "none": "문서 없음"}
# WHY: scripts/feedback_family.py 의 BAD_RANGES 와 같은 표에 홀로 선 대리 문자(U+D800~DFFF, UTF-8 로 못 씀)를 더했다. 시험 test_bad_ranges_match_feedback_family 가 대조한다.
BAD_RANGES = ((0x00, 0x1F), (0x7F, 0x9F), (0x2028, 0x202E), (0x2066, 0x2069), (0x200B, 0x200F), (0x2060, 0x2064), (0xFEFF, 0xFEFF), (0x061C, 0x061C),
              (0x00AD, 0x00AD), (0x206A, 0x206F), (0xFE00, 0xFE0F), (0xE0000, 0xE007F), (0x3164, 0x3164), (0xD800, 0xDFFF))
BAD = re.compile("[" + "".join(f"\\U{a:08x}-\\U{b:08x}" for a, b in BAD_RANGES) + "]")
TITLE_MAX = 200
# WHY: 엔진의 Link 는 href 를 2048자까지만 받는다(claude-code 2.1.354 타입 정의 LinkProps.href). ASCII 밖의 글자는 부호화한 길이로, ASCII 인쇄 글자는 그대로 센다(2026-12-23 실측). 로컬 경로는 file:// 로 바꾸고 부호화한 글로 잰다(설계서 NFR-4).
DOC_MAX = 2048
# REF: man 7 path_resolution. 리눅스는 한 경로를 푸는 동안 심볼릭 링크를 40번까지만 따라가고 넘으면 ELOOP 다.
LINK_MAX = 40
# WHY: 사용자 이름 · 비밀번호(@), ASCII 가 아니거나 퍼센트 · 역슬래시로 숨긴 호스트, 숫자 아닌 포트를 한 번에 거른다(설계서 NFR-4). 포트가 65535 를 넘으면 urlsplit 결과의 .port 가 ValueError 를 낸다.
NETLOC = re.compile(r"(?:[A-Za-z0-9._-]+|\[[0-9A-Fa-f:.]+\])(?::[0-9]*)?")
SESSION_MAX, TOTAL_MAX = 20, 200
MAX_BYTES = 1 << 20
LOCK_WAIT = 3.0


def clean(s):
    return " ".join(BAD.sub("", " ".join(s.split())).split())[:TITLE_MAX].rstrip()


# WHY: os.path.realpath 는 순환 링크를 만나면 나머지를 풀지 않은 채 돌려줘 폴더 밖을 가리키는 링크가 papers/ 안으로 판정됐다
#   (2026-12-23 검수, python 3.10.12 · 3.12.12 에서 papers/loop/../evil.md). 순환이거나 LINK_MAX 번을 넘으면 None 이고 그 밖의 절대 경로는 realpath 와 같은 값이다.
def resolve(path):
    done, todo, hops = "/", path.split("/")[::-1], 0
    while todo:
        name = todo.pop()
        if name in ("", "."):
            continue
        if name == "..":
            done = os.path.dirname(done)
            continue
        step = os.path.join(done, name)
        try:
            link = os.readlink(step)
        except OSError:
            done = step
            continue
        hops += 1
        if hops > LINK_MAX:
            return None
        if link.startswith("/"):
            done = "/"
        todo += link.split("/")[::-1]
    return done


def long_term_root():
    path = os.path.expanduser(f"~/.claude/config/hosts/{socket.gethostname().split('.')[0]}.json")
    try:
        with open(path, encoding="utf-8") as f:
            v = json.load(f)["paths"]["long_term_root"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    return resolve(v) if isinstance(v, str) and v.startswith("/") and not BAD.search(v) else None


def judge(doc, root):
    if doc is None:
        return "none", None, ""
    if len(doc) > DOC_MAX or BAD.search(doc):
        return "blocked", None, f"문서가 {DOC_MAX}자를 넘거나 쓸 수 없는 글자가 있습니다"
    if doc.startswith("https://"):
        # NEVER: 거부 문구에 주소를 싣지 않는다. 비밀번호가 든 주소가 화면과 기록에 남는다(설계서 NFR-4).
        try:
            u = urlsplit(doc)
            if "@" in u.netloc:
                return "blocked", None, "사용자 이름이나 비밀번호가 든 주소는 받지 않습니다"
            fine = NETLOC.fullmatch(u.netloc) and (u.port or 0) >= 0 and not re.search(r"\s", doc)
        except ValueError:
            fine = False
        if not fine:
            return "blocked", None, "https 주소의 꼴이 틀렸습니다(빈칸 없음, 호스트는 ASCII, 포트는 0~65535)"
        # REF: 띠가 거는 글(mods/harness-mod/hooks/band/view.js 의 linkHref)과 같은 길이로 잰다. 두 시험의 HTTPS_LEN 표가 대조한다.
        if len(quote(doc, safe=string.printable)) > DOC_MAX:
            return "blocked", None, f"https 주소의 ASCII 밖의 글자를 부호화한 길이가 {DOC_MAX}자를 넘습니다"
        return "ready", doc, ""
    if not doc.startswith("/"):
        return "blocked", None, "문서는 절대 경로나 소문자 https:// 로 시작하는 주소여야 합니다"
    if root is None:
        return "blocked", None, "서버 등록부의 paths.long_term_root 를 읽지 못해 경로를 판정할 수 없습니다"
    if not os.path.isdir(root):
        return "blocked", None, "서버 등록부의 paths.long_term_root 가 가리키는 장기 메모리 폴더가 없습니다"
    real = resolve(doc)
    if real is None:
        return "blocked", None, f"문서 경로의 심볼릭 링크가 순환하거나 {LINK_MAX}번을 넘게 이어집니다"
    # WHY: 저장하는 값은 링크를 푼 real 이라 글자 검사를 다시 한다. 안 하면 valid_item 이 «깨짐» 으로 읽을 목록을 쓴다
    #   (scripts/tests/test_band_papers.py 의 test_link_to_a_real_path_the_list_cannot_hold). quote 의 safe 는 JS encodeURIComponent 가 남기는 글자와 «/» 다.
    if BAD.search(real) or len("file://" + quote(real, safe="/!*'()")) > DOC_MAX:
        return "blocked", None, f"문서의 실제 경로에 쓸 수 없는 글자가 있거나 file:// 주소로 바꾼 길이가 {DOC_MAX}자를 넘습니다"
    near = os.path.dirname(real)
    while not os.path.lexists(near):
        near = os.path.dirname(near)
    named = (near + "/").startswith(root + "/") and os.path.isdir(near) and real.endswith(".md") and "papers" in os.path.dirname(real)[len(root):].split("/")
    if not named or (os.path.lexists(real) and not os.path.isfile(real)):
        return "blocked", None, "문서가 장기 메모리의 papers/ 폴더 안 .md 가 아닙니다"
    if "papers" not in near[len(root):].split("/"):
        return "blocked", None, "그 경로의 papers/ 폴더가 아직 없습니다. 폴더를 만든 뒤 다시 올리십시오"
    return "ready" if os.path.isfile(real) else "pending", real, ""


def valid_item(i):
    return (isinstance(i, dict) and set(i) == {"id", "sid", "kind", "title", "doc", "at"} and all(isinstance(i[k], str) for k in ("id", "sid", "kind", "title"))
            and ID.fullmatch(i["id"]) is not None and SID.fullmatch(i["sid"]) is not None and i["kind"] in KINDS and i["title"] != "" and clean(i["title"]) == i["title"]
            and (i["doc"] is None or (isinstance(i["doc"], str) and not BAD.search(i["doc"]))) and type(i["at"]) is int)


# NEVER: _usage · 목록 · 잠금 · 바꿔 넣기 파일을 O_NOFOLLOW 없이 열지 않는다. 계획 확정 없이 도는 명령이 링크를 따라 다른 파일을 바꿀 수 있다(계획 3절 제약 1).
def open_dir():
    return os.open(os.path.expanduser("~/.claude/_usage"), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)


def why_not(e):
    # REF: man 2 open. 심볼릭 링크를 O_NOFOLLOW 로 열면 ELOOP, O_DIRECTORY 를 함께 주면 ENOTDIR 다.
    return "link" if e.errno in (errno.ELOOP, errno.ENOTDIR) else "unreadable"


def load(dfd):
    try:
        fd = os.open(NAME, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=dfd)
    except FileNotFoundError:
        return [], ""
    except OSError as e:
        return None, why_not(e)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            return None, "broken"
        with os.fdopen(fd, "rb", closefd=False) as f:
            data = f.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            return None, "too-big"
        obj = json.loads(data)
    except OSError:
        return None, "unreadable"
    except (ValueError, RecursionError):
        return None, "broken"
    finally:
        os.close(fd)
    if not isinstance(obj, dict):
        return None, "broken"
    if type(obj.get("version")) is not int or obj["version"] != 1:
        return None, "version"
    items = obj.get("items")
    if not isinstance(items, list):
        return None, "broken"
    if not all(valid_item(i) for i in items) or len({i["id"] for i in items}) != len(items):
        return None, "broken"
    return items, ""


def read_items():
    try:
        dfd = open_dir()
    except FileNotFoundError:
        return [], ""
    except OSError as e:
        return None, why_not(e)
    try:
        return load(dfd)
    finally:
        os.close(dfd)


def fail(rc, msg):
    print(f"band_papers: {msg}", file=sys.stderr)
    return rc


def unreadable(reason):
    return fail(2, f"목록 파일을 쓸 수 없어 건드리지 않았습니다({reason}): ~/.claude/_usage/{NAME}")


def save(dfd, items):
    data = (json.dumps({"version": 1, "items": items}, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(data) > MAX_BYTES:
        raise OSError(errno.EFBIG, f"목록이 {MAX_BYTES} 바이트를 넘습니다")
    try:
        os.unlink(TMP, dir_fd=dfd)
    except FileNotFoundError:
        pass
    fd = os.open(TMP, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
    with os.fdopen(fd, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(TMP, NAME, src_dir_fd=dfd, dst_dir_fd=dfd)


def lock(dfd):
    try:
        fd = os.open(LOCK, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
    except OSError:
        return None
    end = time.monotonic() + LOCK_WAIT
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError:
            if time.monotonic() >= end:
                os.close(fd)
                return None
            time.sleep(0.02)


def change(fn):
    try:
        os.mkdir(os.path.expanduser("~/.claude/_usage"), 0o755)
    except OSError:
        pass
    try:
        dfd = open_dir()
    except OSError as e:
        return unreadable(why_not(e))
    lfd = None
    try:
        lfd = lock(dfd)
        if lfd is None:
            return fail(4, f"잠금 파일을 열지 못했거나 {LOCK_WAIT:.0f}초 안에 잠금을 얻지 못해 아무것도 쓰지 않았습니다")
        items, reason = load(dfd)
        if items is None:
            return unreadable(reason)
        rc, out = fn(items)
        if rc:
            return fail(rc, out)
        try:
            save(dfd, items)
        except OSError as e:
            return fail(5, f"저장하지 못했습니다. 목록은 그대로입니다({e.strerror or e})")
        print(out)
        return 0
    finally:
        if lfd is not None:
            os.close(lfd)
        os.close(dfd)


def session_id():
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if SID.fullmatch(sid):
        return sid
    fail(1, "환경 변수 CLAUDE_CODE_SESSION_ID 가 없거나 세션 id 꼴이 아니라 어느 세션인지 알 수 없습니다")
    return None


def same(item, title, doc):
    if item["doc"] is None or doc is None:
        return item["title"] == title
    # WHY: 저장한 뒤에 그 자리가 papers/ 안의 다른 문서로 가는 링크로 바뀌었을 수 있어 비교할 때 실제 경로를 다시 푼다(설계서 FR-9).
    return item["doc"] == doc or (item["doc"].startswith("/") and resolve(item["doc"]) == doc)


def cmd_add(args):
    if not args or len(args) % 3:
        return None
    sid = session_id()
    if sid is None:
        return 1
    root, new, errors = long_term_root(), [], []
    for n, (kind, raw, doc) in enumerate(zip(args[::3], args[1::3], args[2::3]), 1):
        title = clean(raw)
        _, target, why = judge(None if doc == "-" else doc, root)
        if kind not in KINDS:
            why = "구분은 read 나 ref 입니다"
        elif not title:
            why = "제목이 비었습니다"
        if why:
            errors.append(f"{n}번째 «{title[:60]}»: {why}")
        else:
            new.append((kind, title, target))
    if errors:
        return fail(1, "아무것도 쓰지 않았습니다. " + " / ".join(errors))

    def go(items):
        mine, total, lines, added = sum(i["sid"] == sid for i in items), len(items), [], 0
        for kind, title, doc in new:
            hits = [i for i in items if i["sid"] == sid and same(i, title, doc)]
            if len(hits) > 1 and doc is None:
                return 3, f"아무것도 쓰지 않았습니다. 제목이 «{title[:60]}» 인 논문이 {len(hits)}줄이라 어느 것인지 알 수 없습니다. 문서를 함께 주십시오"
            if hits:
                item = hits[0]
                item.update(kind=kind, title=title, doc=doc or item["doc"])
                # WHY: 문서는 A 줄과, 제목은 문서 없는 B 줄과 같으면 셋은 한 논문이다. 앞줄 하나로 합쳐 같은 논문이 두 줄로 남지 않게 한다(설계서 FR-9).
                items[:] = [i for i in items if i not in hits[1:]]
            else:
                item = {"id": secrets.token_hex(4), "sid": sid, "kind": kind, "title": title, "doc": doc, "at": int(time.time())}
                items.append(item)
                added += 1
            lines.append(f"{item['id']}\t{'바꿈' if hits else '올림'}\t{KINDS[kind]}\t{title}")
        if added and sum(i["sid"] == sid for i in items) > SESSION_MAX:
            return 3, f"아무것도 쓰지 않았습니다. 이 세션은 지금 {mine}건이고 세션마다 {SESSION_MAX}건까지입니다"
        if added and len(items) > TOTAL_MAX:
            return 3, f"아무것도 쓰지 않았습니다. 모든 세션을 합쳐 지금 {total}건이고 {TOTAL_MAX}건까지입니다"
        return 0, "\n".join(lines)
    return change(go)


def by_id(name, edit):
    def run(args):
        if len(args) != name[1]:
            return None
        if not ID.fullmatch(args[0]):
            return fail(1, "id 는 16진 8자입니다")
        if name[1] == 2 and args[1] not in KINDS:
            return fail(1, "구분은 read 나 ref 입니다")

        def go(items):
            hit = next((i for i in items if i["id"] == args[0]), None)
            if hit is None:
                return 3, f"목록에 없는 id 입니다: {args[0]}"
            edit(items, hit, *args[1:])
            return 0, f"{hit['id']}\t{name[0]}\t{KINDS[hit['kind']]}\t{hit['title']}"
        return change(go)
    return run


def cmd_list(args):
    if args not in ([], ["--all"]):
        return None
    sid = None if args else session_id()
    if not args and sid is None:
        return 1
    items, reason = read_items()
    if items is None:
        return unreadable(reason)
    root = long_term_root()
    for i in items:
        if args or i["sid"] == sid:
            state, target, _ = judge(i["doc"], root)
            print("\t".join([*([i["sid"]] if args else []), i["id"], KINDS[i["kind"]], i["title"], STATES[state], target or ""]).rstrip("\t"))
    return 0


def cmd_status(args):
    if args:
        return None
    items, reason = read_items()
    if items is None:
        print(json.dumps({"ok": False, "reason": reason}))
        return 2
    root, out = long_term_root(), []
    for i in items:
        state, target, _ = judge(i["doc"], root)
        out.append({"id": i["id"], "sid": i["sid"], "kind": i["kind"], "title": i["title"], "state": state, "doc": target})
    print(json.dumps({"ok": True, "items": out}, ensure_ascii=False))
    return 0


COMMANDS = {"add": cmd_add, "list": cmd_list, "status": cmd_status,
            "kind": by_id(("구분 바꿈", 2), lambda items, hit, kind: hit.update(kind=kind)),
            "remove": by_id(("목록에서 뺌", 1), lambda items, hit: items.remove(hit))}


def main(argv):
    fn = COMMANDS.get(argv[0]) if argv else None
    rc = fn(argv[1:]) if fn else None
    if rc is None:
        return fail(1, "사용법: add <read|ref> <제목> <문서|-> [셋씩 되풀이] | list [--all] | kind <id> <read|ref> | remove <id> | status")
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
