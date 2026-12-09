# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""paper_fetch.py — 논문 PDF 한 개를 장기 메모리 papers/ 아래에 저장 (paper-read Step 2 전용)

왜 파일인가 (2026-11-30, intent/2026-11-30-paper-read-operational-defects.md 문제 3):
`curl -o` 는 bash-write-check.sh 가 막고 서버에 playwright 가 없어 논문 저장이 매번 사용자 승인에서 멈췄다.
«사용자가 직접 준 URL 인가» 를 main 의 자기 판단이 아니라 사용자 프롬프트 기록과 기계로 대조하려고
저장 경로 · 주소 · 출처 검사와 받기를 한 파일에 묶었다. 경로 · 주소는 전부 argv 로 받는다.
표준 라이브러리만 쓴다(위 스크립트 머리는 `uv run` 이 cwd 의 프로젝트 환경을 쓰지 않게 하려는 것).
격리 모드(-I)가 아니면 -I 를 붙여 자기 자신을 다시 실행한다(PYTHONPATH 등으로 표준 모듈을 가리는 길을 막는다).

사용:
  PAPER_MEMORY_ROOT="{MEMORY_ROOT}" uv run ~/.claude/scripts/paper_fetch.py --url URL \
      --dst "{MEMORY_ROOT}/papers/{논문명}/{논문명}.pdf" [--approved-quote "사용자 승인 발화 그대로"]

저장 루트: 서버 등록부 <이 스크립트의 실제 경로>/../config/hosts/<socket.gethostname()>.json 의 paths.long_term_root 가 정본이다.
  PAPER_MEMORY_ROOT 는 호출 꼴 호환으로만 받고 realpath 가 등록부 값의 realpath 와 같을 때만 통과한다
  (등록부 파일 · 키가 없거나 값이 다르면 종료 코드 4).

두 갈래 (프롬프트 로그 = passwd 홈의 .claude/_evolve/prompts.jsonl 최근 400줄의 prompt 값, prompt-log.sh 가 앞 2000자만 보관):
  direct   사용자가 프롬프트에 직접 준 URL. 400줄 가운데 ts 가 지금부터 24시간 안인 줄만 본다(ts 없거나 못 읽으면 세지 않음).
           그 URL 이 글자 그대로 있어야 한다(바로 뒤에 URL 문자가 이어지면 일치로 보지 않는다. 문장 끝 `.` · `)` 등은 허용).
           arXiv 만 같은 논문 번호면 같은 것으로 본다(2026-11-30 팝업 R4):
           프롬프트에 arxiv.org/abs|pdf|html/<번호> 가 있고 받는 주소가 https://arxiv.org/pdf/<번호>[vN][.pdf] 꼴.
           번호 뒤에 숫자가 더 이어지면 다른 번호다. 프롬프트에 판(vN)이 없으면 어떤 판이든, 있으면 같은 판이나 판 없는 주소만.
  approved 링크 점검 뒤 사용자가 승인한 경우. --approved-quote 가 bash-write-check.sh 승인 인용 검사와 같은 기준
           (공백 정리 · 20자 이상이면 앞 40자 · 8자 이상 · 한글 2자 연속 또는 영문 3자 낱말 · 경로 조각 모양 아님)을 채우고
           400줄 전체(시각 제한 없음, 훅과 같음)에 부분 문자열로 있어야 한다.
  둘 다 아니면 받지 않는다(종료 코드 5). 로그가 없거나 읽지 못하면 두 갈래 모두 실패다.

저장 · 받기 규칙: --dst 의 realpath 가 등록부 루트/papers/ 아래 · 이름 `.pdf` · 부모 폴더가 이미 있음 ·
  부모나 대상이 심볼릭 링크 아님 · 덮어쓰기 없음. 주소는 https 만(사용자 정보 · IP · localhost · 443 밖 포트 · 제어 문자 ·
  공백 · 비 ASCII 거부). 연결 전에 getaddrinfo 로 푼 주소가 모두 공인(is_global)일 때만 진행하고 확인한 그 주소로 연결한다
  (인증서 검증 · SNI 는 원래 호스트 이름). 넘겨 보내기는 직접 처리해 5번까지, 매번 주소 · 이름 풀이 검사를 다시 하고
  처음 호스트나 그 하위 호스트로만. 100MiB 초과면 끊고, Content-Length 가 ASCII 숫자가 아니거나 받은 바이트 수와 다르면(잘림)
  실패다. 시간은 소켓 한 번 기다림 30초이고 본문 읽기는 소켓 기다림을 남은 시간으로 줄여 600초 한도에서 끊는다. 스크립트로
  실행되면 시작부터 600초 뒤 SIGALRM 감시가 이름 풀이 · TLS · 머리 읽기까지 포함해 끊는다(이름 풀이 C 호출 안에서는 그 호출이
  돌아온 뒤에 끊길 수 있다). 시험처럼 모듈로 부르면 감시는 걸리지 않는다.
  같은 폴더의 점 이름 임시 파일에 받고 첫 5바이트가 `%PDF-` 일 때만 제 이름으로 하드링크한다(권한 0644).
  파이썬 예외(SIGINT 의 KeyboardInterrupt 포함) · SIGTERM · SIGALRM 으로 끝나면 finally 가 임시 파일을 지운다. 처리기가 없는
  다른 신호(SIGKILL · SIGHUP · SIGQUIT 등)로 죽으면 점 이름 임시 파일 `.paper_fetch.*.part` 가 남을 수 있다.
  받은 파일은 실행 · 파싱하지 않는다.

한계:
  security 링크 점검(plan § E)은 이 스크립트 밖의 절차(규칙)이고 스크립트는 그것을 확인하지 못한다.
  approved 갈래는 «사용자가 그 말을 했다» 만 확인하고 «그 말이 이 URL 의 승인이다» 는 확인하지 못하므로 사용자 승인을 받은 뒤에만 쓴다.
  Bash 를 가진 서브에이전트가 이 스크립트를 부르는 것을 막는 기계 장치는 없다(main 한정은 규칙).
  프롬프트 로그는 서버의 모든 세션이 함께 쓰고 cwd 로 거르지 않는다(훅과 같음).
  하네스 홈에 쓸 수 있는 세션은 프롬프트 로그와 등록부를 고칠 수 있다(스크립트 밖 문제).

종료 코드:
  | 코드 | 뜻 |
  |---|---|
  | 0 | 성공 (stdout 한 줄: [paper_fetch] mode=<direct|approved> url=… bytes=… sha256=… [quote_sha256=<16자>] → 저장 경로) |
  | 2 | 인자 오류 |
  | 4 | 저장 위치 거부 (등록부 없음 · 루트 불일치 · papers/ 밖 · .pdf 아님 · 부모 없음 · 심볼릭 링크 · 이미 있음 · 금지 루트) |
  | 5 | 직접 준 URL 아님 (링크 점검 뒤 승인 필요) |
  | 6 | 주소 거부 · 내부 주소로 풀림 · 넘겨 보내기 거부 |
  | 7 | 받기 실패 · 이름 풀이 실패 · PDF 아님 · 크기 초과 · 시간 초과 |

REF: docs/superpowers/plans/2026-11-30-paper-read-operational-defects.md § D · § E
"""
import os
import sys

# NEVER: 이 검사보다 앞에 다른 import 를 두지 않는다(PYTHONPATH 로 가린 모듈이 -I 재실행 전에 실행된다).
if __name__ == "__main__" and not sys.flags.isolated:
    os.execv(sys.executable, [sys.executable, "-I", os.path.realpath(__file__), *sys.argv[1:]])

import argparse
import contextlib
import hashlib
import http.client
import ipaddress
import json
import pwd
import re
import secrets
import signal
import socket
import ssl
import time
import unicodedata
from datetime import UTC, datetime
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 100 * 1024 * 1024
MAX_REDIRECTS = 5
TIMEOUT = 30
DEADLINE = 600
LOG_TAIL = 400
DIRECT_WINDOW = 24 * 3600
CHUNK = 64 * 1024
REDIRECTS = (301, 302, 303, 307, 308)
# REF: scripts/prompt-log.sh 의 `date -u +%Y-%m-%dT%H:%M:%SZ`
TS_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
# WHY: HOME 은 명령 앞 `HOME=… uv run …` 으로 바뀌어 가짜 로그를 물릴 수 있어 passwd 의 홈을 쓴다(2026-11-30 설계).
#   훅의 APPROVED_PROMPT_LOG 는 훅 프로세스 환경이라 모델이 못 바꾸지만 이 스크립트의 환경은 모델이 쓴 명령이 정하므로
#   같은 환경 변수 연결점을 두지 않는다. 시험은 이 모듈 상수를 바꿔 끼운다.
_HOME = pwd.getpwuid(os.getuid()).pw_dir
PROMPT_LOG = os.path.join(_HOME, ".claude/_evolve/prompts.jsonl")
# WHY: PAPER_MEMORY_ROOT 를 그대로 믿으면 다른 저장소의 papers/ 에도 저장된다(2026-11-30 security 검수 F1). 등록부가 정본이다.
REGISTRY_DIR = os.path.join(os.path.dirname(os.path.realpath(__file__)), "..", "config", "hosts")
# REF: scripts/pdf_to_md.py::_check_dst 의 금지 루트와 같다(~/grok-exchange/papers/ 에 두면 다음 grok 이 읽는다).
BANNED_ROOTS = (
    os.path.join(_HOME, "grok-exchange"), "/tmp", "/var/tmp", "/dev/shm", "/run",
    os.path.join(_HOME, ".claude"),
)
HOST_RE = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])?")
ARXIV_ID = r"(?:\d{4}\.\d{4,5}|[a-z-]+(?:\.[A-Z]{2})?/\d{7})"
ARXIV_FETCH_RE = re.compile(rf"https://arxiv\.org/pdf/(?P<id>{ARXIV_ID})(?:v(?P<v>\d+))?(?:\.pdf)?")
URL_CHAR = r"[A-Za-z0-9\-._~:/?#\[\]@!$&'()*+,;=%]"
EMBED_V4_NETS = (ipaddress.ip_network("64:ff9b::/96"), ipaddress.ip_network("::/96"))


def _clean(s):
    # WHY: UTF-8 로케일의 stdout 은 strict 라 argv 의 잘못된 바이트(surrogateescape, 범주 Cs)를 찍으면 UnicodeEncodeError 가 난다(2026-11-30 3회차 점검).
    return "".join("?" if unicodedata.category(c) in ("Cc", "Cf", "Cs") else c for c in str(s))


def _die(msg, code):
    print(f"paper_fetch: {_clean(msg)}", file=sys.stderr)
    sys.exit(code)


def check_url(url):
    if not url.isascii() or "\\" in url or any(c <= " " or c == "\x7f" for c in url):
        _die(f"주소에 제어 문자 · 공백 · 비 ASCII · 역슬래시가 있음: {url}", 6)
    if not url.startswith("https://"):
        _die(f"https 주소만 받음: {url}", 6)
    try:
        p = urlsplit(url)
        host = p.hostname or ""
        port = p.port
    except ValueError:
        _die(f"주소를 해석하지 못함(대괄호 · 포트 표기): {url}", 6)
    if "@" in p.netloc:
        _die(f"사용자 정보(user@)가 든 주소: {url}", 6)
    if port not in (None, 443) or p.netloc.lower() not in (host, f"{host}:443"):
        _die(f"표준 밖 포트이거나 호스트 표기가 이상함: {url}", 6)
    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        _die(f"IP 주소 호스트: {url}", 6)
    if host == "localhost" or host.endswith(".localhost") or len(host) > 253 or not HOST_RE.fullmatch(host):
        _die(f"호스트 이름이 아님(localhost · 숫자 꼴 · 한 단어 이름 포함): {url}", 6)
    return host


def is_public(addrs):
    ips = [ipaddress.ip_address(a.split("%")[0]) for a in addrs]
    # WHY: is_global 은 NAT64 64:ff9b::/96 · IPv4-compatible ::/96 을 참으로 본다(3.12 실측 64:ff9b::7f00:1 → True, 2026-11-30 qa 검수 4).
    embeds = [ip for ip in ips if ip.version == 6 and any(ip in n for n in EMBED_V4_NETS)]
    return bool(ips) and not embeds and all((getattr(ip, "ipv4_mapped", None) or ip).is_global for ip in ips)


def resolve(host):
    return [ai[4][0] for ai in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]


def registry_root():
    host = socket.gethostname()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", host):
        return None
    try:
        with open(os.path.join(REGISTRY_DIR, f"{host}.json"), encoding="utf-8") as f:
            v = json.load(f)["paths"]["long_term_root"]
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return None
    if isinstance(v, str) and v.startswith("~/"):
        v = os.path.join(_HOME, v[2:])
    # NEVER: NUL 이 든 값을 realpath 에 넘기지 않는다(ValueError embedded null byte 로 traceback 이 난다)
    return v if isinstance(v, str) and os.path.isabs(v) and "\0" not in v else None


def check_dst(dst):
    root = os.environ.get("PAPER_MEMORY_ROOT", "")
    if not root:
        _die("PAPER_MEMORY_ROOT 환경변수({MEMORY_ROOT}) 필요", 4)
    reg = registry_root()
    if reg is None:
        _die(f"서버 등록부의 paths.long_term_root 를 읽지 못함: {REGISTRY_DIR}/{socket.gethostname()}.json", 4)
    root_real = os.path.realpath(root)
    if root_real != os.path.realpath(reg):
        _die(f"PAPER_MEMORY_ROOT({root_real})가 등록부 long_term_root({os.path.realpath(reg)})와 다름", 4)
    papers = root_real + "/papers/"
    real = os.path.realpath(dst)
    for banned in BANNED_ROOTS:
        b = os.path.realpath(banned) + "/"  # NEVER: 접두를 디렉터리 경계 없이 대조하지 않는다(`/tmp` 가 `/tmpfoo` 를 잡는다)
        if (root_real + "/").startswith(b) or (real + "/").startswith(b):
            _die(f"DST/루트가 금지 디렉터리 아래: {real}", 4)
    name = os.path.basename(dst)
    parent = os.path.dirname(os.path.abspath(dst))
    if not name.endswith(".pdf") or name.startswith("."):
        _die(f"DST 이름은 점으로 시작하지 않는 .pdf 여야 함: {dst}", 4)
    if os.path.islink(dst) or os.path.islink(parent):
        _die(f"DST 나 부모 폴더가 심볼릭 링크: {dst}", 4)
    if not real.startswith(papers):
        _die(f"DST 는 {papers} 아래여야 함: {dst}", 4)
    if not os.path.isdir(parent):
        _die(f"부모 폴더가 없음(만들지 않음): {parent}", 4)
    if os.path.lexists(real):
        _die(f"이미 있는 파일(덮어쓰지 않음): {real}", 4)
    return real, papers


def read_prompts():
    try:
        with open(PROMPT_LOG, "rb") as f:
            lines = f.read().decode("utf-8", "replace").split("\n")
    except OSError:
        return None
    if lines and not lines[-1]:
        lines.pop()
    out = []
    for line in lines[-LOG_TAIL:]:
        try:
            row = json.loads(line)
            p, ts = row.get("prompt"), row.get("ts")
        except (ValueError, AttributeError, RecursionError):
            continue
        try:
            when = datetime.strptime(ts, TS_FORMAT).replace(tzinfo=UTC).timestamp()
        except (TypeError, ValueError):
            when = None
        if isinstance(p, str):
            out.append((when, p))
    return out


def is_direct(url, prompts):
    now = time.time()
    recent = [p for when, p in prompts if when is not None and 0 <= now - when <= DIRECT_WINDOW]
    m = ARXIV_FETCH_RE.fullmatch(url)
    if m:
        pat = re.compile(rf"(?<![A-Za-z0-9-])(?i:arxiv\.org)/(?:abs|pdf|html)/{re.escape(m['id'])}(?:v(\d+))?(?!\d)")
        if any(pm[1] is None or m["v"] is None or pm[1] == m["v"] for p in recent for pm in pat.finditer(p)):
            return True
    # WHY: 부분 문자열만 보면 사용자가 준 https://a.org/x.pdf.exe 의 앞부분이나 a.com 주소의 앞부분 a.co 도 통과한다(2026-11-30 설계).
    lit = re.compile(re.escape(url) + rf"(?:(?!{URL_CHAR})|(?=[.,;:!?)\]']+(?!{URL_CHAR})))")
    return any(lit.search(p) for p in recent)


def approved_quote(quote, prompts):
    # REF: scripts/bash-write-check.sh «인용 실재 검사 (2026-09-14)» · «말맛 검사» 와 같은 기준
    q = re.sub(r"\s+", " ", quote.strip())
    if len(q) >= 20:
        q = q[:40]
    if len(q) < 8:
        print("paper_fetch: 승인 인용이 8자 미만", file=sys.stderr)
        return None
    wordy = re.search("[가-힣]{2,}", q) or re.search("[A-Za-z]{3,}", q)
    if not wordy or re.fullmatch(r"[A-Za-z0-9/._~-]*/[A-Za-z0-9/._~-]*", q):
        print("paper_fetch: 승인 인용이 발화가 아님(경로 · 기호 · 숫자 조각)", file=sys.stderr)
        return None
    if not any(q in p for _, p in prompts):
        print("paper_fetch: 승인 인용이 프롬프트 로그에 없음", file=sys.stderr)
        return None
    return q


@contextlib.contextmanager
def _open(url, ip, timeout):
    p = urlsplit(url)
    conn = http.client.HTTPSConnection(p.hostname, 443, timeout=timeout, context=ssl.create_default_context())
    # WHY: 검사한 주소와 실제 연결 주소가 갈리지 않게(DNS rebinding) TCP 만 확인한 ip 로 잇는다. TLS 는 HTTPSConnection.connect 가
    #   server_hostname=원래 호스트로 감싸 인증서 · SNI 검증이 그대로다(REF: https://github.com/python/cpython/blob/3.12/Lib/http/client.py).
    conn._create_connection = lambda addr, *a, **k: socket.create_connection((ip, addr[1]), *a, **k)
    try:
        conn.request("GET", (p.path or "/") + (f"?{p.query}" if p.query else ""),
                     headers={"User-Agent": "paper_fetch/1", "Accept": "application/pdf, */*"})
        sock = conn.sock  # NEVER: getresponse 뒤에 conn.sock 을 읽지 않는다(Connection: close 면 None 이 된다)
        r = conn.getresponse()
        try:
            r.settimeout = sock.settimeout
            yield r
        finally:
            r.close()
    finally:
        conn.close()


def _remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        _die(f"전체 시간 {DEADLINE}초 초과", 7)
    return min(TIMEOUT, left)


def _public_ip(url):
    host = urlsplit(url).hostname
    addrs = resolve(host)
    try:
        public = is_public(addrs)
    except ValueError:
        public = False
    if not public:
        _die(f"호스트가 공인 아닌 주소로 풀림({', '.join(addrs) or '없음'}): {host}", 6)
    return addrs[0]


def download(url, out):
    first = urlsplit(url).hostname
    deadline = time.monotonic() + DEADLINE
    for hop in range(MAX_REDIRECTS + 1):
        ip = _public_ip(url)
        with _open(url, ip, _remaining(deadline)) as r:
            if r.status in REDIRECTS:
                loc = r.getheader("Location") or ""
                if hop == MAX_REDIRECTS or not loc:
                    _die(f"넘겨 보내기 {MAX_REDIRECTS}번 초과이거나 Location 없음: {url}", 6)
                try:
                    nxt = urljoin(url, loc)
                except ValueError:
                    _die(f"넘겨 보내는 주소를 해석하지 못함: {loc}", 6)
                host = check_url(nxt)
                if host != first and not host.endswith("." + first):
                    _die(f"처음 호스트({first}) 밖으로 넘겨 보냄: {nxt}", 6)
                url = nxt
                continue
            if r.status != 200:
                _die(f"HTTP {r.status}: {url}", 7)
            length = r.getheader("Content-Length")
            # WHY: 4300자리를 넘는 숫자는 int() 가 ValueError 를 낸다(2026-11-30 qa 재현 '9'*5000). 19자리면 int64 안이다.
            if length is not None and not re.fullmatch(r"[0-9]{1,19}", length):
                _die(f"Content-Length 가 1~19자리 ASCII 숫자가 아님: {length[:40]}", 7)
            declared = None if length is None else int(length)
            if declared is not None and declared > MAX_BYTES:
                _die(f"크기 상한 {MAX_BYTES}B 초과(Content-Length {length})", 7)
            h, n, head = hashlib.sha256(), 0, b""
            while True:
                # WHY: read(64KiB) 는 다 찰 때까지 막혀 1바이트씩 흘리는 서버가 전체 한도 검사에 닿지 않는다(2026-11-30 security 검수 3).
                r.settimeout(_remaining(deadline))
                chunk = r.read1(CHUNK)
                if not chunk:
                    break
                n += len(chunk)
                if n > MAX_BYTES:
                    _die(f"크기 상한 {MAX_BYTES}B 초과", 7)
                if len(head) < 5:
                    head += chunk[: 5 - len(head)]
                h.update(chunk)
                out.write(chunk)
            # WHY: Content-Length 보다 짧게 닫혀도 read1 은 예외 없이 b"" 를 돌려준다(2026-11-30 qa 재현 «total 8 declared 1000»).
            if declared is not None and n != declared:
                _die(f"본문이 잘림(받은 {n}B, Content-Length {declared}B)", 7)
            return h.hexdigest(), n, head


def save(url, real, papers):
    name = os.path.basename(real)
    dfd = os.open(os.path.dirname(real), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    tmp = None
    try:
        # WHY: 검사와 쓰기 사이에 부모가 링크로 바뀌어도 열린 폴더 기준으로 다시 본다(2026-11-12 G07 «링크까지 푼 최종 경로»).
        if not (os.readlink(f"/proc/self/fd/{dfd}") + "/").startswith(papers):
            _die(f"열린 부모 폴더가 {papers} 밖: {real}", 4)
        part = f".paper_fetch.{secrets.token_hex(8)}.part"
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=dfd)
        tmp = part  # NEVER: O_EXCL 로 만들기 전에 tmp 를 정하지 않는다(이름이 겹치면 남의 파일을 지운다)
        with open(fd, "wb") as out:
            try:
                digest, n, head = download(url, out)
            except (OSError, http.client.HTTPException) as e:
                _die(f"받기 실패: {e}", 7)
            if head != b"%PDF-":
                _die(f"PDF 아님(첫 5바이트 {head!r})", 7)
            out.flush()
            os.fchmod(fd, 0o644)
        signal.alarm(0)  # NEVER: 감시를 끄기 전에 링크 · 임시 파일 지우기를 하지 않는다(SIGALRM 이 finally 정리 도중에 끼면 임시 파일이 남는다)
        try:
            os.link(tmp, name, src_dir_fd=dfd, dst_dir_fd=dfd, follow_symlinks=False)
        except FileExistsError:
            _die(f"이미 있는 파일(덮어쓰지 않음): {real}", 4)
        except OSError as e:
            _die(f"제 이름으로 바꾸지 못함: {e}", 7)
        return digest, n
    finally:
        signal.alarm(0)
        if tmp:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(tmp, dir_fd=dfd)
        os.close(dfd)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="paper_fetch.py", allow_abbrev=False,
                                 description="논문 PDF 를 등록부 long_term_root/papers/ 아래에 저장")
    ap.add_argument("--url", required=True)
    ap.add_argument("--dst", required=True)
    ap.add_argument("--approved-quote")
    a = ap.parse_args(argv)
    check_url(a.url)
    real, papers = check_dst(a.dst)
    prompts = read_prompts()
    mode, quote = None, None
    if prompts is None:
        print(f"paper_fetch: 프롬프트 로그를 읽지 못함: {PROMPT_LOG}", file=sys.stderr)
    elif is_direct(a.url, prompts):
        mode = "direct"
    elif a.approved_quote is not None:
        quote = approved_quote(a.approved_quote, prompts)
        mode = "approved" if quote else None
    if mode is None:
        _die("직접 준 URL 아님: 링크 점검 뒤 승인 필요", 5)
    try:
        digest, n = save(a.url, real, papers)
    except OSError as e:
        _die(f"저장 폴더를 열거나 임시 파일을 만들지 못함: {e}", 7)
    trace = f" quote_sha256={hashlib.sha256(quote.encode('utf-8', 'surrogatepass')).hexdigest()[:16]}" if quote else ""
    print(f"[paper_fetch] mode={mode} url={_clean(a.url)} bytes={n} sha256={digest}{trace} → {_clean(real)}")


if __name__ == "__main__":
    # WHY: 기본 SIGTERM 은 finally 를 건너뛰어 임시 파일이 남는다(docs/superpowers/plans/2026-11-30-paper-read-operational-defects.md § D «받기»).
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(7))
    # WHY: 소켓 시간 제한은 recv 한 번 단위라 TLS 핸드셰이크 · 머리 · chunked 크기 줄 읽기가 전체 한도를 넘길 수 있다(2026-11-30 qa 검수 3).
    signal.signal(signal.SIGALRM, lambda *_: _die(f"전체 시간 {DEADLINE}초 초과(감시)", 7))
    signal.alarm(DEADLINE)
    main()
