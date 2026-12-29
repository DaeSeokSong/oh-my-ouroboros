"""하네스 연동 계획기: Codex · Gemini 세션에 전달할 변경 목록 · 프롬프트를 만들고 회신을 읽기 전용으로 대조한다.

역할: plan(프롬프트 생성) · verify(회신 대조) · record(연동 지점 기록) · status(최신성) · set-remote · confirm-private.
설계 근거: docs/superpowers/plans/2026-12-20-harness-sync.md 3~6 · 12 · 13절, intent/2026-12-18-harness-sync-skill.md 개정 1.
계약:
  - 경로를 바꾸는 환경변수 길은 없다. 시험은 --repo · --home 인자로 임시 폴더를 가리킨다.
  - 하네스 세션은 ~/.codex · ~/.gemini · ~/workspace/.codex 에 쓰지 않는다. 그 폴더는 lstat · 허용한 파일 읽기 · git 읽기 전용 호출만 한다.
  - 회신 · 대상 저장소의 .git/config 는 신뢰하지 않는 데이터다. 회신 값은 parse_reply 의 형식 검사를 통과한 repo_commit · log_path 만 git 인자로 쓰고, 열 파일 경로는 만들지 않는다.
  - 상태 파일은 <repo>/config/harness-sync-state.json 이고 record · set-remote · confirm-private 만 원자적으로 쓴다. 커밋하지 않는다.
  - 종료 코드: 0 정상 · 1 주의 또는 거부(프롬프트 없음 · 검증 FAIL · 기록 거부) · 2 사용 · 설정 · 입력 오류.
사용: python3 scripts/harness_sync_plan.py {plan|verify|record|status|set-remote|confirm-private} [--repo R] [--home H] ...
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import fcntl
import fnmatch
import hashlib
import importlib.util
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import time
from pathlib import Path

KST = dt.timezone(dt.timedelta(hours=9))
SELF_DIR = Path(__file__).resolve().parent
STATE_REL = "config/harness-sync-state.json"
SKILL_REL = "skills/harness-sync"
WHITELIST = ("CLAUDE.md", "AGENTS.md", "rules/", "rules-lazy/", "skills/", "agents/", "commands/", "config/propagate-paths.txt")
SELF_EXCLUDE = SKILL_REL + "/"
DENY_LIST = (".credentials*", "auth.json", ".env*", "**/memory/**", "projects/", "history*", "sessions/", "_audit/", "_usage/",
             "intent/", "knowledge/", "long-term/", "short-term/", "config/hosts/", "config/env-config*", ".scratch/")
DENY_ROOT_DIRS = ("projects/", "_audit/", "_usage/", "intent/", "knowledge/", "long-term/", "short-term/", "config/hosts/", ".scratch/")
DENY_COMPONENT_GLOBS = (".credentials*", "auth.json", ".env*", "history*")
# WHY: 열지 않을 파일(12절 · 4.2 읽기 전용 경계). 이름만 보고 판정하며 이 상수 밖의 파일만 연다.
NEVER_OPEN_NAMES = ("auth.json", "oauth_creds.json", "config.toml")
NEVER_OPEN_GLOBS = ("history*", "*.sqlite*")
NEVER_OPEN_DIRS = ("sessions", "brain")
RUNTIME_SAMPLES = ("auth.json", "history.jsonl", "sessions/x.jsonl", "logs_1.sqlite", "x.sqlite-wal", "memories/x", "log/x")
RUNTIME_DIRS = ("sessions", "memories", "log", "brain")
RUNTIME_GLOBS = (".credentials*", "auth.json", "oauth_creds.json", "config.toml", "history*", "*.sqlite*",
                 ".env*", "google_accounts.json", "mcp-oauth-tokens*")
CONFIRM_LINE = "확인: Codex · Gemini 개인 계정의 학습(모델 개선) 설정을 확인했습니까? 확인하기 전에는 아래 프롬프트를 전달하지 마십시오."
MAX_GEMINI_BYTES = 24000
MAX_SUMMARY_BYTES = 20000
HEX = re.compile(r"[0-9a-f]{9,40}")
KINDS = ("exclude", "behavior", "record", "unlisted")
REPLY_KEYS = ("target", "source_hash", "repo_commit", "files_changed", "summary_files", "log_path", "status")
REMOTE_RX = (
    re.compile(r"https://[A-Za-z0-9][A-Za-z0-9.-]*(?::\d{1,5})?/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+?(?:\.git)?/?"),
    re.compile(r"ssh://git@[A-Za-z0-9][A-Za-z0-9.-]*(?::\d{1,5})?/[A-Za-z0-9._-]+/[A-Za-z0-9._-]+?(?:\.git)?"),
    re.compile(r"git@[A-Za-z0-9][A-Za-z0-9.-]*:[A-Za-z0-9._-]+/[A-Za-z0-9._-]+?(?:\.git)?"),
)
# WHY: 2026-12-20 security S-B1: 대상 저장소 설정은 git 자신의 파서(config --list)가 읽은 키를 이 허용 목록으로만 판정한다. 목록 밖은 모두 FAIL.
GIT_CONFIG_ALLOW = (
    re.compile(r"core\.(filemode|bare|logallrefupdates|ignorecase|precomposeunicode)"),
    re.compile(r"remote\..+\.(url|fetch|pushurl)"),
    re.compile(r"branch\..+\.(remote|merge)"),
    re.compile(r"user\.(name|email)"),
)
# WHY: 2026-12-21 사용자 확인: Gemini 쪽 저장소는 sha256 개체 형식이라 repositoryformatversion=1 과 extensions.objectformat 이 붙는다. 값이 이 집합과 정확히 같을 때만 허용한다.
GIT_CONFIG_VALUES = {
    "core.repositoryformatversion": frozenset({"0", "1"}),
    "extensions.objectformat": frozenset({"sha256", "sha1"}),
}
HEX_ANY = re.compile(r"[0-9a-f]{9,64}")
LOCK_WAIT_SEC = 10


class Stop(Exception):
    def __init__(self, msg: str, rc: int = 2):
        super().__init__(msg)
        self.rc = rc


def now() -> dt.datetime:
    return dt.datetime.now(KST).replace(microsecond=0)


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_forbidden_open(path: str) -> bool:
    parts = path.replace("\\", "/").split("/")
    base = parts[-1]
    return (base in NEVER_OPEN_NAMES or any(fnmatch.fnmatchcase(base, g) for g in NEVER_OPEN_GLOBS)
            or any(p in NEVER_OPEN_DIRS for p in parts))


def is_denied(rel: str) -> bool:
    parts = rel.split("/")
    return (any(fnmatch.fnmatchcase(p, g) for p in parts for g in DENY_COMPONENT_GLOBS)
            or "memory" in parts[:-1]
            or any(rel.startswith(d) for d in DENY_ROOT_DIRS)
            or fnmatch.fnmatchcase(rel, "config/env-config*")
            or is_forbidden_open(rel))


def is_weird(rel: str) -> bool:
    return any(ord(c) < 32 or ord(c) == 127 for c in rel) or "`" in rel or "{{" in rel or rel.startswith("-") or rel != rel.strip()


def in_whitelist(rel: str) -> bool:
    return any(rel.startswith(w) if w.endswith("/") else rel == w for w in WHITELIST)


def safe_read(path: Path, limit: int = 1 << 20) -> bytes:
    if is_forbidden_open(str(path)):
        raise Stop(f"열지 않을 파일입니다: {path.name}")
    with open(path, "rb") as fp:
        return fp.read(limit)


def expand(home: Path, p: str) -> Path:
    if p == "~" or p.startswith("~/"):
        p = str(home) + p[1:]
    if not os.path.isabs(p) or "\0" in p:
        raise Stop(f"절대 경로가 아닙니다: {p}")
    return Path(os.path.normpath(p))


def git(repo: Path, *args: str, inp: bytes | None = None) -> tuple[int, bytes]:
    # WHY: 2026-12-20 B4: 대상 저장소 설정(fsmonitor · hooksPath · filter)이 하네스 권한으로 실행되지 않게 모든 호출에 같은 방어를 건다.
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/"), "LC_ALL": "C",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    cmd = ["git", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.attributesFile=/dev/null",
           "-c", "core.excludesFile=/dev/null", "-c", "core.quotePath=false", "--no-optional-locks", "-C", str(repo), *args]
    try:
        r = subprocess.run(cmd, input=inp, capture_output=True, env=env, check=False, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise Stop(f"git 실행 실패: {type(e).__name__}") from e
    return r.returncode, r.stdout


def git_names(out: bytes) -> list[str]:
    return [t.decode("utf-8", "surrogateescape") for t in out.split(b"\0") if t]


def esc(s: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", lambda m: f"\\x{ord(m.group()):02x}", s.encode("utf-8", "replace").decode("utf-8"))


def nm(s: str) -> str:
    return esc(s)[:200]


def config_problems(repo: Path) -> list[str]:
    gd = repo / ".git"
    try:
        st = os.lstat(gd)
    except OSError:
        return ["git 저장소가 아님"]
    if not stat.S_ISDIR(st.st_mode):
        return [".git 이 실제 폴더가 아님"]
    cfg = gd / "config"
    try:
        cst = os.lstat(cfg)
    except OSError:
        return [".git/config 가 없음"]
    if not stat.S_ISREG(cst.st_mode):
        return [".git/config 가 일반 파일이 아님(링크 포함)"]
    if os.path.lexists(gd / "config.worktree"):
        return [".git/config.worktree 가 있음"]
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/"), "LC_ALL": "C",
           "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}
    try:
        r = subprocess.run(["git", "--no-optional-locks", "-C", str(repo), "config", "--list", "-z", "--show-origin", "--includes"],
                           capture_output=True, env=env, check=False, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return ["git config 실행 실패"]
    toks = r.stdout.split(b"\0")
    if toks and toks[-1] == b"":
        toks.pop()
    if r.returncode != 0 or len(toks) % 2:
        return ["git config 읽기 실패"]
    want = os.path.normpath(cfg)
    out = []
    for origin, kv in zip(toks[::2], toks[1::2], strict=True):
        o = origin.decode("utf-8", "replace")
        key, has_val, val = kv.partition(b"\n")
        key = key.decode("utf-8", "replace")
        val = val.decode("utf-8", "replace")
        if not (o.startswith("file:") and os.path.normpath(os.path.join(repo, o[5:])) == want):
            out.append(f"출처 {nm(o)} 의 키 {nm(key)}")
        elif key in GIT_CONFIG_VALUES:
            if not (has_val and val in GIT_CONFIG_VALUES[key]):
                out.append(f"허용 값이 아닌 키 {nm(key)}")
        elif not any(rx.fullmatch(key) for rx in GIT_CONFIG_ALLOW):
            out.append(f"허용 목록 밖 키 {nm(key)}")
    # WHY: 2026-12-21 repositoryformatversion=2 처럼 git 이 저장소로 인정하지 않으면 config --list 가 빈 목록을 돌려줘 통과로 보인다. 형식 키가 .git/config 에서 읽혔는지 확인한다.
    if not any(k == b"core.repositoryformatversion" for k in (kv.partition(b"\n")[0] for kv in toks[1::2])):
        out.append("저장소 형식 키 core.repositoryformatversion 을 읽지 못함")
    return sorted(set(out))


def _hex(v):
    return v is None or (isinstance(v, str) and HEX.fullmatch(v) is not None)


def _iso(v):
    if v is None:
        return True
    try:
        return isinstance(v, str) and dt.datetime.fromisoformat(v).tzinfo is not None
    except ValueError:
        return False


def _text(v):
    return v is None or (isinstance(v, str) and 0 < len(v) <= 300 and "\n" not in v)


def _fp(v):
    return v is None or (isinstance(v, str) and re.fullmatch(r"(dry|file):[0-9a-f]{64}", v) is not None)


def _allow(v):
    return v is None or (isinstance(v, list) and len(v) <= 5000 and all(
        isinstance(x, str) and 0 < len(x) <= 200 and not x.startswith("/") and ".." not in x.split("/")
        and not any(ord(c) < 32 for c in x) for x in v))


def valid_remote(s) -> bool:
    if not isinstance(s, str) or len(s) > 200 or s.startswith("-") or not any(rx.fullmatch(s) for rx in REMOTE_RX):
        return False
    tail = re.split(r"[/:]", re.sub(r"\.git/?$|/$", "", s))[-2:]
    return all(t not in (".", "..") for t in tail)


_STATE_KEYS = {
    "codex": {"synced_hash": _hex, "synced_at": _iso, "repo_commit": _hex, "remote_expected": lambda v: v is None or valid_remote(v),
              "private_confirmed_at": _iso, "codex_tracked_allow": _allow},
    "gemini": {"synced_hash": _hex, "synced_at": _iso, "changelog_top": _text, "notify_fingerprint": _fp,
               "canary_sent": lambda v: isinstance(v, bool)},
}


def validate_state(s) -> None:
    if not isinstance(s, dict) or set(s) != {"schema", "paths", "targets"} or s["schema"] != 1:
        raise Stop("상태 파일 형식 오류(schema)")
    p = s["paths"]
    if not isinstance(p, dict) or set(p) != {"codex_home", "codex_repo", "gemini_plugin"} or not all(isinstance(v, str) for v in p.values()):
        raise Stop("상태 파일 형식 오류(paths)")
    t = s["targets"]
    if not isinstance(t, dict) or set(t) != set(_STATE_KEYS):
        raise Stop("상태 파일 형식 오류(targets)")
    for name, keys in _STATE_KEYS.items():
        if not isinstance(t[name], dict) or set(t[name]) != set(keys):
            raise Stop(f"상태 파일 형식 오류(targets.{name} 키)")
        for k, ok in keys.items():
            if not ok(t[name][k]):
                raise Stop(f"상태 파일 형식 오류(targets.{name}.{k})")


def load_state(repo: Path) -> dict:
    try:
        s = json.loads(safe_read(repo / STATE_REL, 2_000_000).decode("utf-8"))
    except (OSError, ValueError, Stop) as e:
        raise Stop(f"상태 파일을 읽지 못함({STATE_REL}): {type(e).__name__}. git 으로 복구하십시오") from e
    validate_state(s)
    return s


def write_state(repo: Path, s: dict) -> None:
    validate_state(s)
    path = repo / STATE_REL
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        mode = 0o644
    tmp = path.with_name(f"{path.name}.tmp{os.getpid()}")
    try:
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    except OSError as e:
        raise Stop(f"상태 파일 임시 파일을 만들지 못함: {type(e).__name__}") from e
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fp:
            fp.write(json.dumps(s, indent=2, ensure_ascii=False) + "\n")
            fp.flush()
            os.fsync(fp.fileno())
        os.replace(tmp, path)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


@contextlib.contextmanager
def state_lock(repo: Path):
    # WHY: 2026-12-20 reviewer 2: record codex · record gemini · set-remote 가 겹치면 읽기-고치기-쓰기가 서로의 갱신을 덮는다.
    try:
        fd = os.open(repo / (STATE_REL + ".lock"), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError as e:
        raise Stop(f"상태 파일 잠금을 열지 못함: {type(e).__name__}") from e
    try:
        deadline = time.monotonic() + LOCK_WAIT_SEC
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError as e:
                if time.monotonic() >= deadline:
                    raise Stop("상태 파일 잠금을 잡지 못함(다른 기록이 진행 중)") from e
                time.sleep(0.05)
        yield
    finally:
        os.close(fd)


def ignore_exempt(tok: str) -> bool:
    # WHY: H1b 2026-12-21, `.gitignore` 가 재생성 산출물로 적은 세 꼴만 «무시» 갈래에서 뺀다(성분 단위 비교, 부분 문자열 아님).
    if not tok.startswith("!! "):
        return False
    path = tok[3:]
    parts = path.rstrip("/").split("/")
    return "__pycache__" in parts or (not path.endswith("/") and parts[-1].endswith(".pyc")) or parts[:2] == ["skills", "synced"]


def repo_dirty(repo: Path) -> list[str]:
    rc, out = git(repo, "status", "--porcelain=v1", "-z", "--untracked-files=all", "--ignored=matching", "--", *WHITELIST)
    if rc != 0:
        raise Stop("git status 실패")
    toks, bad, i = git_names(out), [], 0
    while i < len(toks):
        if not ignore_exempt(toks[i]):
            bad.append(toks[i][:200])
        i += 2 if set(toks[i][:2]) & set("RC") else 1
    rc, out = git(repo, "ls-files", "-s", "-z", "--", *WHITELIST)
    if rc != 0:
        raise Stop("git ls-files 실패")
    for t in git_names(out):
        mode, name = t.split(" ", 1)[0], t.split("\t", 1)[-1]
        if mode in ("120000", "160000"):
            bad.append(f"{'링크' if mode == '120000' else '서브모듈'} {name}")
    for w in WHITELIST:
        p = repo / w.rstrip("/")
        if os.path.islink(p):
            bad.append(f"링크 {w}")
        elif p.is_dir():
            for dp, dns, fns in os.walk(p):
                bad += [f"링크 {os.path.relpath(os.path.join(dp, n), repo)}" for n in dns + fns if os.path.islink(os.path.join(dp, n))]
    return sorted(set(bad))


def classify(repo: Path, paths: list[str]) -> dict[str, str]:
    script = repo / "scripts/propagate-queue.sh"
    if not paths:
        return {}
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": os.environ.get("HOME", "/"), "LC_ALL": "C"}
    try:
        r = subprocess.run(["bash", str(script), "classify"], input="\n".join(paths) + "\n", capture_output=True, text=True,
                           env=env, check=False, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        raise Stop(f"classify 실행 실패: {type(e).__name__}") from e
    if r.returncode != 0:
        raise Stop("classify 가 실패함(분류 목록을 읽지 못함)")
    rows = [ln.rsplit("\t", 1) for ln in r.stdout.splitlines()]
    if [x[0] for x in rows] != paths or any(len(x) != 2 or x[1] not in KINDS for x in rows):
        raise Stop("classify 출력이 명세와 다름")
    return {p: k for p, k in rows}


def diff_entries(repo: Path, base: str, head: str) -> list[tuple[str, str]]:
    rc, out = git(repo, "diff", "--name-status", "-M", "-z", "--no-ext-diff", "--no-textconv", base, head)
    if rc != 0:
        raise Stop("git diff 실패")
    toks, res, i = git_names(out), [], 0
    while i < len(toks):
        s = toks[i][:1]
        if s in "RC" and i + 2 < len(toks):
            res += [("D", toks[i + 1]), ("A", toks[i + 2])] if s == "R" else [("A", toks[i + 2])]
            i += 3
        elif s in "AMDT" and i + 1 < len(toks):
            res.append(("M" if s == "T" else s, toks[i + 1]))
            i += 2
        else:
            raise Stop("git diff 출력이 명세와 다름")
    return res


def resolve_commit(repo: Path, h: str | None) -> str | None:
    if not h:
        return None
    rc, out = git(repo, "rev-parse", "--verify", "--quiet", f"{h}^{{commit}}")
    return out.decode().strip() if rc == 0 and out.strip() else None


def is_ancestor(repo: Path, a: str, b: str) -> bool:
    return git(repo, "merge-base", "--is-ancestor", a, b)[0] == 0


def compute_changes(repo: Path, base: str | None, head: str) -> dict:
    res = {"mode": "full", "base": base, "read": [], "name_only": [], "deleted": [], "denied": [], "denied_outside": 0,
           "self_excluded": 0, "weird": 0, "no_change": False}
    full_base = resolve_commit(repo, base)
    if (base and full_base is None) or (full_base and not is_ancestor(repo, full_base, head)):
        res["mode"] = "lost"
    elif full_base:
        res["mode"] = "diff"
    entries: list[tuple[str, str]]
    if res["mode"] == "diff":
        res["no_change"] = full_base == head
        entries = diff_entries(repo, full_base, head)
    else:
        rc, out = git(repo, "ls-files", "-z", "--", *WHITELIST)
        if rc != 0:
            raise Stop("git ls-files 실패")
        entries = [("A", p) for p in git_names(out)]
    keep = []
    for st, p in entries:
        if is_weird(p):
            res["weird"] += 1
        elif p.startswith(SELF_EXCLUDE):
            res["self_excluded"] += 1
        else:
            keep.append((st, p))
    if res["mode"] == "diff":
        kinds = classify(repo, sorted({p for _, p in keep}))
        keep = [(s, p) for s, p in keep if kinds[p] == "behavior"]
    for st, p in sorted(set(keep), key=lambda x: x[1]):
        wl = in_whitelist(p)
        if is_denied(p):
            if wl:
                res["denied"].append(p)
            else:
                res["denied_outside"] += 1
        elif not wl:
            res["name_only"].append((st, p))
        elif st == "D":
            res["deleted"].append(p)
        else:
            res["read"].append((st, p))
    return res


def codex_phase(chome: Path, crepo: Path) -> str:
    try:
        st = os.lstat(chome)
    except OSError:
        return "missing"
    if stat.S_ISLNK(st.st_mode):
        return "linked" if crepo.is_dir() and os.path.realpath(chome) == os.path.realpath(crepo) else "wrong"
    return "pre-link" if stat.S_ISDIR(st.st_mode) else "wrong"


PHASE_TEXT = {"pre-link": "링크 전", "linked": "링크 뒤", "missing": "~/.codex 없음", "wrong": "엉뚱한 링크"}


def freshness(name: str, tst: dict, ch: dict, phase: str | None, head: str) -> str:
    n_all = len(ch["read"]) + len(ch["name_only"]) + len(ch["deleted"])
    head_txt = f"{name}: "
    if ch["mode"] == "full":
        return head_txt + f"연동 지점 없음{' · ' + PHASE_TEXT[phase] if phase else ''} · 화이트리스트 {len(ch['read'])}개"
    if ch["mode"] == "lost":
        return head_txt + f"기준 {tst['synced_hash'][:9]} 가 기록에 없음(lost){' · ' + PHASE_TEXT[phase] if phase else ''} · 화이트리스트 {len(ch['read'])}개"
    at = dt.datetime.fromisoformat(tst["synced_at"]) if tst["synced_at"] else None
    when = f"마지막 {at.date()}({max((now().date() - at.date()).days, 0)}일 전)" if at else "마지막 시각 없음"
    return head_txt + f"{when} · 기준 {tst['synced_hash'][:9]} · 이후 변경 {n_all}개{' · ' + PHASE_TEXT[phase] if phase else ''}"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise Stop(f"검사기를 불러오지 못함: {path.name}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def preflight_findings(items: list[tuple[Path, str]], approved: frozenset[str] = frozenset()) -> list[str]:
    mod = load_module("external_send_preflight", SELF_DIR / "external_send_preflight.py")
    out = []
    for p, rel in items:
        if is_forbidden_open(rel):
            out.append(f"금지 이름(열지 않음) · {nm(rel)}")
            continue
        # WHY: 2026-12-25 scan-allow.txt 로 승인한 내용은 대상 쪽 폴더 구조가 달라도 내용 검사를 통과한다(이름 검사는 한다). 승인분에는 이진(.json.gz)도 있어 scan 보다 먼저 본다.
        passed = False
        if approved:
            # WHY: 2026-12-25 safe_read 는 상위 폴더 이름이 brain · sessions 이면 Stop 을 낸다. 확인 전체를 멈추지 않고 보통 검사로 간다.
            with contextlib.suppress(OSError, Stop):
                passed = sha256(safe_read(p, 100_000_000)) in approved
        data, why = (b"", None) if passed else mod.scan(str(p))
        if why:
            out.append(f"미검사({why}) · {nm(rel)}")
            continue
        out += [f"{name} · {nm(rel)}" for name, pat, is_block in mod.PATTERNS if is_block and (pat.search(data) or pat.search(os.fsencode(rel)))]
    return out


def tracked_findings(repo: Path, tracked: list[str], approved: frozenset[str]) -> list[str]:
    # WHY: 2026-12-25 추적 항목이 링크이거나 상위 폴더가 링크면 저장소 밖 파일을 열 수 있어 열지 않고 막는다.
    #   하위 저장소(폴더) · 디스크에 없는 항목 · FIFO 도 열지 않고 막는다(FIFO 는 열면 멈춘다).
    #   로그인 · 세션 · 기록 파일 이름(runtime_shape)은 추적돼 있어도 열지 않는다(skills/harness-sync/SKILL.md 경계). 이 판정이 먼저다.
    root = os.path.realpath(repo)
    files, bad = [], []
    for r in tracked:
        p = repo / r
        if runtime_shape(r):
            bad.append(f"금지 이름(열지 않음) · {nm(r)}")
        elif os.path.realpath(p) != os.path.join(root, r):
            bad.append(f"링크 · {nm(r)}")
        elif not p.is_file():
            bad.append(f"미검사(일반 파일 아님) · {nm(r)}")
        else:
            files.append((p, r))
    return preflight_findings(files, approved) + bad


def walk_files(root: Path) -> tuple[list[tuple[Path, str]], list[str]]:
    files, links = [], []
    for dp, dns, fns in os.walk(root):
        for n in dns + fns:
            if n == ".git" and not os.path.islink(Path(dp) / n):
                continue
            full = Path(dp) / n
            rel = str(full.relative_to(root))
            if os.path.islink(full):
                links.append(rel)
            elif n in fns:
                files.append((full, rel))
        dns[:] = [d for d in dns if d != ".git"]
    return files, links


def load_scan_allow(repo: Path) -> dict[str, str]:
    p = repo / SKILL_REL / "scan-allow.txt"
    allow: dict[str, str] = {}
    for ln in (safe_read(p).decode("utf-8").splitlines() if p.exists() else []):
        if not ln.strip() or ln.startswith("#"):
            continue
        m = re.fullmatch(r"([^\t]+)\t([0-9a-f]{64})", ln)
        if not m:
            raise Stop("scan-allow.txt 의 줄은 «경로<TAB>sha256» 꼴이어야 합니다")
        allow[m.group(1)] = m.group(2)
    return allow


def scan_send_set(repo: Path, rels: list[str]) -> list[str]:
    allow = load_scan_allow(repo)
    rels = [r for r in rels if not (r in allow and sha256(safe_read(repo / r, 100_000_000)) == allow[r])]
    found = preflight_findings([(repo / r, r) for r in rels])
    cfg = repo / "config/public-export-scan.txt"
    if not cfg.is_file():
        raise Stop("범주 검사 설정(config/public-export-scan.txt)이 없습니다")
    pes = load_module("public_export_scan", SELF_DIR / "public-export-scan.py")
    try:
        rules = pes.load(cfg)
    except (OSError, ValueError) as e:
        raise Stop(f"범주 검사 설정 오류: {type(e).__name__}") from e
    with tempfile.TemporaryDirectory() as td:
        root = Path(td)
        for r in rels:
            (root / r).parent.mkdir(parents=True, exist_ok=True)
            (root / r).symlink_to(repo / r)
        for cat, groups in pes.scan(root, rules).items():
            found += [f"범주 {cat} · {nm(rel)}{':' + str(i) if i else ''}" for _, hits in groups for rel, i, _ in hits]
    return found


def notify_fingerprint(repo: Path) -> str | None:
    script = repo / "scripts/claude-notify.sh"
    if not script.is_file():
        return None
    outs = []
    for args, payload in ((["fp", "작업 완료"], {"hook_event_name": "Stop", "last_assistant_message": "result: fp"}),
                          (["fp", "권한 승인 필요"], {"hook_event_name": "Notification"})):
        with tempfile.TemporaryDirectory() as td:
            env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": td, "CLAUDE_HOME": td, "CLAUDE_NOTIFY_DRYRUN": "1"}
            try:
                r = subprocess.run(["bash", str(script), *args], input=json.dumps(payload), capture_output=True, text=True,
                                   env=env, check=False, timeout=30, cwd=td)
            except (OSError, subprocess.SubprocessError):
                outs = []
                break
            if r.returncode != 0 or not r.stdout.startswith("NOTIFY\t"):
                outs = []
                break
            outs.append(r.stdout)
    if outs:
        return "dry:" + sha256("\x00".join(outs).encode())
    return "file:" + sha256(safe_read(script, 4_000_000))


def load_sections(path: Path) -> dict[str, str]:
    secs: dict[str, str] = {}
    cur, buf = None, []
    for line in safe_read(path, 200_000).decode("utf-8").splitlines():
        if line.startswith("@@ "):
            if cur is not None:
                secs[cur] = "\n".join(buf).strip("\n")
            cur, buf = line[3:].strip(), []
        elif cur is not None:
            buf.append(line)
    if cur is not None:
        secs[cur] = "\n".join(buf).strip("\n")
    if "main" not in secs:
        raise Stop(f"틀에 main 절이 없음: {path.name}")
    return secs


def fill(text: str, values: dict[str, str]) -> str:
    def sub(m):
        if m.group(1) not in values:
            raise Stop(f"틀의 자리표시 {m.group(1)} 에 값이 없음")
        return values[m.group(1)]
    return re.sub(r"\{\{([A-Z_]+)\}\}", sub, text)


def bullets(items: list[str]) -> str:
    return "\n".join(f"- `{x}`" for x in items) if items else "- (없음)"


def render_prompt(repo: Path, target: str, head: str, run_name: str, ch: dict, warnings: str, sections: dict[str, str], remote_url: str) -> str:
    secs = load_sections(repo / SKILL_REL / "templates" / f"{target}.tmpl")
    mode_line = {"full": "처음 연동(연동 지점 없음). 아래 화이트리스트 파일 전체가 대상입니다",
                 "lost": "경고: 지난 연동 지점이 기록에 없어 전체를 다시 맞춥니다",
                 "diff": "변경 없음(연동 지점이 기준 커밋과 같거나 동작 변경이 없음). 점검만 하십시오" if not (
                     ch["read"] or ch["name_only"] or ch["deleted"]) else "지난 연동 지점 뒤 바뀐 파일만 대상입니다"}[ch["mode"]]
    values = {
        "HEAD": head, "LIVE_ROOT": str(repo), "RUN_NAME": run_name, "MODE_LINE": mode_line,
        "WHITELIST": bullets(list(WHITELIST)), "DENYLIST": bullets(list(DENY_LIST)),
        "READ_COUNT": str(len(ch["read"])), "READ_LIST": bullets([f"{s} {p}" for s, p in ch["read"]]),
        "DELETE_COUNT": str(len(ch["deleted"])), "DELETE_LIST": bullets(ch["deleted"]),
        "NAME_ONLY_COUNT": str(len(ch["name_only"])), "NAME_ONLY_LIST": bullets([f"{s} {p}" for s, p in ch["name_only"]]),
        "DENIED_COUNT": str(len(ch["denied"]) + ch["denied_outside"]),
        "DENIED_LIST": bullets(ch["denied"]) + (f"\n- (화이트리스트 밖 {ch['denied_outside']}개는 이름을 생략)" if ch["denied_outside"] else ""),
        "WARNINGS": warnings, "REMOTE_URL": remote_url,
        "PHASE_SECTION": "", "NOTIFY_SECTION": "", "CANARY_SECTION": "", "REMOTE_LINE": "",
        "REPLY_BLOCK": "\n".join(["```", "HARNESS-SYNC-REPLY v1", f"target: {target}", f"source_hash: {head}", "repo_commit: <값>",
                                   "files_changed: <값>", "summary_files: <값>", "log_path: <값>", "status: <값>", "```"]),
    }
    # WHY: skills/harness-sync/templates/codex.tmpl 의 pre-link 절이 {{REMOTE_LINE}} 을 쓰므로 REMOTE_LINE 을 PHASE_SECTION 보다 먼저 채운다.
    for key in ("REMOTE_LINE", "PHASE_SECTION", "NOTIFY_SECTION", "CANARY_SECTION"):
        name = sections.get(key)
        if name:
            if name not in secs:
                raise Stop(f"틀에 {name} 절이 없음")
            values[key] = fill(secs[name], values)
    return fill(secs["main"], values).rstrip() + "\n"


def session_id8() -> str | None:
    sid = os.environ.get("CLAUDE_CODE_SESSION_ID", "")[:8]
    return sid if re.fullmatch(r"[0-9a-f]{8}", sid) else None


def guard_not_target(home: Path, st: dict, path: Path) -> None:
    guard = [expand(home, st["paths"][k]) for k in ("codex_home", "codex_repo")] + [home / ".gemini", home / ".codex"]
    real = os.path.realpath(path)
    for g in guard:
        rg = os.path.realpath(g)
        if real == rg or real.startswith(rg + os.sep):
            raise Stop("연동 대상 폴더 안에는 저장하지 않습니다")


def make_run_dir(repo: Path, home: Path, st: dict, out_dir: str | None, run_name: str) -> Path:
    if out_dir:
        path = Path(out_dir)
        if not path.is_absolute():
            raise Stop("--out-dir 은 절대 경로여야 합니다")
    else:
        sid = session_id8()
        if sid is None:
            raise Stop("세션 id(CLAUDE_CODE_SESSION_ID)를 알 수 없어 저장 폴더를 정하지 못함")
        try:
            root = safe_read(repo / "config/scratch-root", 4096).decode("utf-8").splitlines()[0].strip()
        except (OSError, IndexError, Stop) as e:
            raise Stop("config/scratch-root 를 읽지 못함") from e
        if not os.path.isabs(root):
            raise Stop("config/scratch-root 가 절대 경로가 아님")
        path = Path(root) / "harness" / sid / "harness-sync" / run_name
    guard_not_target(home, st, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.mkdir(path, 0o700)
    except FileExistsError as e:
        raise Stop(f"저장 폴더가 이미 있습니다: {path}") from e
    os.chmod(path, 0o700)
    return path


def write_private(path: Path, text: str) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fp:
        fp.write(text)


def head_of(repo: Path) -> str:
    rc, out = git(repo, "rev-parse", "HEAD")
    h = out.decode().strip()
    if rc != 0 or not re.fullmatch(r"[0-9a-f]{40}", h):
        raise Stop("하네스 저장소 HEAD 를 읽지 못함")
    return h


def targets_of(arg: str) -> list[str]:
    return ["codex", "gemini"] if arg == "all" else [arg]


def cmd_status(a) -> int:
    repo, home = Path(a.repo), Path(a.home)
    st = load_state(repo)
    head = head_of(repo)
    for t in targets_of(a.target):
        phase = codex_phase(expand(home, st["paths"]["codex_home"]), expand(home, st["paths"]["codex_repo"])) if t == "codex" else None
        print(freshness(t.capitalize(), st["targets"][t], compute_changes(repo, st["targets"][t]["synced_hash"], head), phase, head))
    return 0


def cmd_plan(a) -> int:
    repo, home = Path(a.repo), Path(a.home)
    st = load_state(repo)
    dirty = repo_dirty(repo)
    if dirty:
        print("화이트리스트 안에 미커밋 수정 · 미추적 · 무시 파일 · 링크가 있어 프롬프트를 만들지 않습니다. 정리하거나 커밋한 뒤 다시 실행하십시오.")
        print("\n".join(f"  {d}" for d in dirty[:50]) + (f"\n  … 외 {len(dirty) - 50}개" if len(dirty) > 50 else ""))
        return 1
    head = head_of(repo)
    when = now()
    run_name = when.strftime("%Y%m%d-%H%M")
    plans: dict[str, dict] = {}
    notes, rc = [], 0
    fp = notify_fingerprint(repo) if "gemini" in targets_of(a.target) else None
    for t in targets_of(a.target):
        tst = st["targets"][t]
        ch = compute_changes(repo, tst["synced_hash"], head)
        secs: dict[str, str] = {}
        warns = []
        trc = 1 if ch["mode"] == "lost" else 0
        if ch["mode"] == "lost":
            warns.append("경고: 지난 연동 지점이 기록에 없습니다. 전체를 다시 맞춥니다.")
        phase = None
        if t == "codex":
            phase = codex_phase(expand(home, st["paths"]["codex_home"]), expand(home, st["paths"]["codex_repo"]))
            if phase in ("wrong", "missing"):
                notes.append(f"Codex: {PHASE_TEXT[phase]}라 프롬프트를 만들지 않습니다. ~/.codex 상태를 사용자가 확인하십시오.")
                rc = max(rc, 1)
                continue
            secs["PHASE_SECTION"] = phase
            if phase == "pre-link":
                trc = 1
                warns.append("경고: 링크 전 단계입니다. 아래 조건을 갖추기 전에는 ~/.codex 를 바꾸지 않습니다.")
                secs["REMOTE_LINE"] = "remote-set" if tst["remote_expected"] else "remote-wait"
        notify_changed = False
        if t == "gemini":
            notify_changed = tst["notify_fingerprint"] is not None and fp is not None and tst["notify_fingerprint"] != fp
            if notify_changed:
                secs["NOTIFY_SECTION"] = "notify"
                warns.append("경고: 알림 계약이 바뀌었습니다.")
            if not tst["canary_sent"]:
                secs["CANARY_SECTION"] = "canary"
        plans[t] = {"ch": ch, "secs": secs, "warns": "\n".join(warns), "phase": phase, "notify_changed": notify_changed, "rc": trc,
                    "canary": "CANARY_SECTION" in secs}
    send = sorted({p for v in plans.values() for _, p in v["ch"]["read"]})
    found = scan_send_set(repo, send) if send else []
    if found:
        print("보낼 파일에서 비밀값 · 범주 검사에 걸려 프롬프트를 만들지 않습니다(값은 찍지 않음). 오탐이면 사용자 승인 뒤 scan-allow.txt 에 경로를 적습니다.")
        print("\n".join(f"  {f}" for f in found[:60]) + (f"\n  … 외 {len(found) - 60}개" if len(found) > 60 else ""))
        return 2
    rendered = {t: render_prompt(repo, t, head, run_name, v["ch"], v["warns"], v["secs"], st["targets"][t].get("remote_expected") or "")
                for t, v in plans.items()}
    if rendered:
        mod = load_module("external_send_preflight", SELF_DIR / "external_send_preflight.py")
        for t, text in rendered.items():
            if any(is_block and pat.search(text.encode()) for _, pat, is_block in mod.PATTERNS):
                print(f"{t} 프롬프트에 비밀값 꼴이 있어 중단합니다(값은 찍지 않음).")
                return 2
    if not rendered:
        print("\n".join(notes))
        return rc
    run_dir = make_run_dir(repo, home, st, a.out_dir, run_name)
    plan_json = {"schema": 1, "head": head, "created_at": when.isoformat(), "run_name": run_name, "session": session_id8(), "notify_fingerprint": fp, "confirm_line": CONFIRM_LINE,
                 "targets": {t: {"mode": v["ch"]["mode"], "base": v["ch"]["base"], "phase": v["phase"], "prompt": f"{t}.prompt.md",
                                 "read": [f"{s} {p}" for s, p in v["ch"]["read"]], "name_only": [f"{s} {p}" for s, p in v["ch"]["name_only"]],
                                 "deleted": v["ch"]["deleted"], "denied": v["ch"]["denied"], "denied_outside": v["ch"]["denied_outside"],
                                 "self_excluded": v["ch"]["self_excluded"], "weird": v["ch"]["weird"], "notify_changed": v["notify_changed"],
                                 "canary_included": v["canary"]} for t, v in plans.items()}}
    print(CONFIRM_LINE)
    print(f"기준 커밋: {head[:9]} · 저장 폴더: {run_dir}")
    for t, v in plans.items():
        print(freshness(t.capitalize(), st["targets"][t], v["ch"], v["phase"], head))
        write_private(run_dir / f"{t}.prompt.md", rendered[t])
        rc = max(rc, v["rc"])
    write_private(run_dir / "plan.json", json.dumps(plan_json, indent=2, ensure_ascii=False) + "\n")
    for n in notes:
        print(n)
    for t, text in rendered.items():
        print(f"\n===== {t} 프롬프트 ({run_dir / (t + '.prompt.md')}) =====\n{text}")
    return rc


def parse_reply(text: str, target: str, head: str) -> dict[str, str]:
    lines = text.splitlines()
    blocks, i = [], 0
    while i < len(lines):
        if re.fullmatch(r"```[A-Za-z0-9_-]*", lines[i].rstrip()) and i + 1 < len(lines) and lines[i + 1].strip() == "HARNESS-SYNC-REPLY v1":
            j = i + 2
            while j < len(lines) and lines[j].rstrip() != "```":
                j += 1
            if j >= len(lines):
                raise Stop("회신 블록의 닫는 펜스가 없습니다")
            blocks.append(lines[i + 2:j])
            i = j + 1
        else:
            i += 1
    if len(blocks) != 1:
        raise Stop(f"회신 블록이 {len(blocks)}개입니다(정확히 1개여야 함)")
    if len(blocks[0]) > 20:
        raise Stop("회신 블록이 너무 깁니다")
    kv: dict[str, str] = {}
    for ln in blocks[0]:
        if not ln.strip():
            continue
        m = re.fullmatch(r"([a-z_]+): ?(.*)", ln.rstrip())
        if not m or m.group(1) not in REPLY_KEYS or m.group(1) in kv:
            raise Stop("회신 블록에 알 수 없는 줄 · 중복 키가 있습니다")
        kv[m.group(1)] = m.group(2).strip()
    if set(kv) != set(REPLY_KEYS):
        raise Stop("회신 블록의 키가 부족합니다")
    if kv["target"] != target:
        raise Stop("회신 target 이 --target 과 다릅니다")
    if not HEX.fullmatch(kv["source_hash"]) or not head.startswith(kv["source_hash"]):
        raise Stop("회신 source_hash 가 plan 기준 커밋과 다릅니다")
    if kv["repo_commit"] != "-" and not (HEX_ANY if target == "gemini" else HEX).fullmatch(kv["repo_commit"]):
        raise Stop("회신 repo_commit 형식 오류")
    if not all(re.fullmatch(r"[0-9]{1,6}", kv[k]) for k in ("files_changed", "summary_files")):
        raise Stop("회신 files_changed · summary_files 는 숫자여야 합니다")
    lp = kv["log_path"]
    if lp != "-" and (not re.fullmatch(r"[A-Za-z0-9._][A-Za-z0-9._/+-]{0,199}", lp) or any(c in ("", "..") for c in lp.split("/"))):
        raise Stop("회신 log_path 는 앞이 - · / 가 아닌 상대 경로여야 하고 .. 를 쓸 수 없습니다")
    if kv["status"] not in ("done", "partial", "blocked"):
        raise Stop("회신 status 값 오류")
    return kv


def item(items: list[dict], iid: str, ok: bool | None, detail: str) -> None:
    items.append({"id": iid, "result": "INFO" if ok is None else ("PASS" if ok else "FAIL"), "detail": esc(detail)})


def norm_url(u: str) -> str:
    return re.sub(r"\.git/?$|/$", "", u.strip()).lower()


def mask_url(u: str) -> str:
    return re.sub(r"(?<=//)[^/@\s]+(?=@)", lambda m: m.group(0) if m.group(0) == "git" else "***", u)[:200]


def forbidden_remotes(repo: Path) -> list[str]:
    p = repo / SKILL_REL / "forbidden-remotes.txt"
    if not p.is_file():
        raise Stop("skills/harness-sync/forbidden-remotes.txt 가 없어 옛 저장소 대조를 못 합니다(fail-closed)")
    return [ln.strip().lower() for ln in safe_read(p).decode("utf-8").splitlines() if ln.strip() and not ln.startswith("#")]


def match_allow(path: str, allow: list[str]) -> bool:
    return any(path.startswith(a) if a.endswith("/") else path == a for a in allow)


def runtime_shape(path: str) -> bool:
    parts = path.split("/")
    return any(p in RUNTIME_DIRS for p in parts) or any(fnmatch.fnmatchcase(p, g) for p in parts for g in RUNTIME_GLOBS)


def summary_hash_ok(repo: Path, head: str, top: bytes) -> bool:
    for tok in re.findall(rb"[0-9a-f]{9,40}", top)[:8]:
        t = tok.decode()
        if head.startswith(t):
            return True
        full = resolve_commit(repo, t)
        if full and is_ancestor(repo, full, head):
            return True
    return False


def source_skill_names(repo: Path) -> set[str]:
    return {p.split("/")[1] for _, p in compute_changes(repo, None, head_of(repo))["read"] if p.startswith("skills/") and p.count("/") >= 2}


def verify_codex(repo: Path, home: Path, st: dict, reply: dict, items: list[dict]) -> dict:
    tst = st["targets"]["codex"]
    chome, crepo = expand(home, st["paths"]["codex_home"]), expand(home, st["paths"]["codex_repo"])
    phase = codex_phase(chome, crepo)
    item(items, "C4", True if phase == "linked" else (None if phase == "pre-link" else False), f"단계: {PHASE_TEXT[phase]}")
    gate = repo / "scripts/external-model-gate.py"
    try:
        gate_ok = re.search(r"(?m)^REQUIRE_ISOLATED_CODEX_HOME\s*=\s*True\b", safe_read(gate, 2_000_000).decode("utf-8", "replace")) is not None
    except (OSError, Stop):
        gate_ok = False
    item(items, "C5", gate_ok, "external-model-gate.py 의 REQUIRE_ISOLATED_CODEX_HOME 이 True" if gate_ok else "REQUIRE_ISOLATED_CODEX_HOME 이 True 가 아님")
    probs = config_problems(crepo)
    item(items, "B4", not probs, "저장소 설정이 허용 목록 안" if not probs else "저장소 설정이 허용 목록 밖입니다(그 저장소에서 이 키 · 출처를 지우십시오): " + ", ".join(probs[:10]))
    out: dict = {"repo_commit": None}
    listed: list[str] | None = None
    if probs:
        for iid in ("C1", "C2", "C3", "C7"):
            item(items, iid, False, "B4 때문에 git 을 돌리지 않음")
    else:
        samples = list(RUNTIME_SAMPLES) + ([reply["log_path"]] if reply["log_path"] != "-" else [])
        bad = [s for s in samples if git(crepo, "check-ignore", "-q", "--no-index", "--", s)[0] != 0]
        item(items, "C1", not bad, "런타임 표본이 모두 무시됨" if not bad else f"무시되지 않는 표본 {len(bad)}개: " + ", ".join(nm(x) for x in bad))
        rc, ls = git(crepo, "ls-files", "-z")
        tracked = git_names(ls)
        listed = tracked if rc == 0 else None
        allow = tst["codex_tracked_allow"]
        if rc != 0:
            item(items, "C2", False, "git ls-files 실패")
        elif allow is None:
            item(items, "C2", False, "허용 목록 미설정(codex_tracked_allow 가 null)")
        else:
            extra = [p for p in tracked if not match_allow(p, allow)]
            shaped = [p for p in tracked if runtime_shape(p)]
            item(items, "C2", not extra and not shaped,
                 "추적 파일이 모두 허용 목록 안" if not (extra or shaped) else f"허용 밖 {len(extra)}개 · 런타임 꼴 {len(shaped)}개: " + ", ".join(nm(x) for x in (extra + shaped)[:10]))
        expected = tst["remote_expected"]
        rc, names = git(crepo, "remote")
        remotes = names.decode("utf-8", "replace").split()
        urls: dict[str, list[str]] = {}
        for r in remotes:
            urls[r] = []
            for extra_flag in ([], ["--push"]):
                _, o = git(crepo, "remote", "get-url", "--all", *extra_flag, r)
                urls[r] += o.decode("utf-8", "replace").split()
        flat = [(r, u) for r, us in urls.items() for u in us]
        old = forbidden_remotes(repo)
        why = []
        if expected is None:
            why.append("remote_expected 미설정")
        if "origin" not in urls:
            why.append("origin 없음")
        if st["targets"]["codex"]["private_confirmed_at"] is None:
            why.append("private 확인 기록 없음")
        why += [f"{r} 가 기대 주소와 다름: {mask_url(u)}" for r, u in flat if expected is None or norm_url(u) != norm_url(expected)]
        why += [f"{r} 가 금지 원격" for r, u in flat if any(o in norm_url(u) for o in old)]
        item(items, "C3", not why, "원격이 기대 주소 하나뿐이고 private 확인됨" if not why else "; ".join(why[:6]))
        rc, so = git(crepo, "status", "--porcelain")
        rcm = reply["repo_commit"]
        full = resolve_commit(crepo, rcm) if rcm != "-" else None
        item(items, "C7", rc == 0 and not so.strip() and full is not None,
             "저장소 깨끗하고 회신 커밋이 있음" if rc == 0 and not so.strip() and full else "저장소가 깨끗하지 않거나 회신 repo_commit 이 없음")
        out["repo_commit"] = full
    agents = crepo / "AGENTS.md"
    skills_dir = crepo / "skills"
    names, shaped = [], []
    if skills_dir.is_dir() and not os.path.islink(skills_dir):
        names = sorted(e.name for e in os.scandir(skills_dir))
        shaped = [n for n in names if is_denied(f"skills/{n}")]
    src = source_skill_names(repo)
    has_agents = agents.is_file() and not os.path.islink(agents)
    item(items, "C6", has_agents and not shaped,
         f"AGENTS.md {'있음(' + str(agents.stat().st_size) + '바이트)' if has_agents else '없음'} · 스킬 {len(names)}개 · 원천과 다른 이름 {len(set(names) ^ set(src))}개" + (f" · 거부 꼴 {[nm(x) for x in shaped]}" if shaped else ""))
    approved = frozenset(load_scan_allow(repo).values())
    # WHY: 2026-12-25 push 되는 것은 추적 파일이다. 추적되지 않는 내장 스킬(skills/.system/)은 빼고, hooks/ · harness/ 처럼 어느 폴더든 추적분은 본다.
    if listed is not None:
        pf = tracked_findings(crepo, listed, approved)
        clean = "추적 파일에 비밀값 꼴 없음"
    else:
        targets = [(agents, "AGENTS.md")] if has_agents else []
        links: list[str] = []
        for sub in ("skills", "rules"):
            d = crepo / sub
            if d.is_dir() and not os.path.islink(d):
                fs, ls_ = walk_files(d)
                targets += [(p, f"{sub}/{r}") for p, r in fs]
                links += [f"{sub}/{x}" for x in ls_]
        pf = preflight_findings(targets, approved) + [f"링크 · {nm(x)}" for x in links]
        clean = "AGENTS.md · skills · rules 에 비밀값 꼴 없음"
    item(items, "C8", not pf, clean if not pf else f"차단 {len(pf)}건: " + "; ".join(pf[:8]))
    return out


def parse_changelog_top(text: str, tz: dt.tzinfo, year: int) -> tuple[str, dt.datetime] | None:
    for ln in text.splitlines()[:40]:
        m = re.search(r"(?:(\d{4})-)?(\d{2})-(\d{2})[ T](\d{2}):(\d{2})", ln)
        if m:
            try:
                return ln, dt.datetime(int(m.group(1) or year), int(m.group(2)), int(m.group(3)), int(m.group(4)), int(m.group(5)), tzinfo=tz)
            except ValueError:
                return None
    return None


def skill_names(obj) -> set[str]:
    if isinstance(obj, dict):
        if "skills" in obj:
            return skill_names(obj["skills"])
        return {str(k) for k in obj}
    if isinstance(obj, list):
        return {x if isinstance(x, str) else str(x.get("name", "")) for x in obj if isinstance(x, (str, dict))} - {""}
    return set()


def verify_gemini(repo: Path, home: Path, st: dict, plan: dict, reply: dict, items: list[dict]) -> dict:
    plug = expand(home, st["paths"]["gemini_plugin"])
    out: dict = {"changelog_top": None}
    head = plan["head"]
    if not plug.is_dir() or os.path.islink(plug):
        item(items, "G0", False, "플러그인 폴더가 없거나 링크임")
        return out
    rules = plug / "rules"
    if not rules.is_dir() or os.path.islink(rules):
        item(items, "G1", False, "rules/ 폴더가 없음")
    else:
        fs, lk = walk_files(rules)
        bad = []
        for p, r in fs:
            size = os.lstat(p).st_size
            if is_forbidden_open(r) or size > MAX_GEMINI_BYTES:
                bad.append(f"{nm(r)} 금지 이름(열지 않음)" if is_forbidden_open(r) else f"{nm(r)} {size}바이트 초과")
                continue
            top4k = safe_read(p, 4096)
            if "요약본".encode() in top4k and (size > MAX_SUMMARY_BYTES or not summary_hash_ok(repo, head, top4k)):
                bad.append(f"{nm(r)} 요약본 기준 위반")
        item(items, "G1", not bad and not lk, "rules/ 파일이 모두 24,000 바이트 이하" if not (bad or lk) else "; ".join(bad[:8] + [f"링크 {nm(x)}" for x in lk[:4]]))
    created = dt.datetime.fromisoformat(plan["created_at"])
    cl = plug / "CHANGELOG.md"
    top = None
    if cl.is_file() and not os.path.islink(cl):
        top = parse_changelog_top(safe_read(cl, 500_000).decode("utf-8", "replace"), created.tzinfo or KST, created.year)
    ok2 = top is not None and top[1] > created and plan["run_name"] in top[0]
    item(items, "G2", ok2, "CHANGELOG 맨 위 줄이 plan 뒤 시각이고 실행 이름을 담음" if ok2 else "CHANGELOG 맨 위 줄이 plan 뒤 시각이 아니거나 실행 이름이 없음")
    out["changelog_top"] = top[0].strip()[:200] if top and ok2 else None
    sk = home / ".gemini/config/skills.json"
    try:
        if os.path.islink(sk):
            raise Stop("skills.json 이 링크")
        names = skill_names(json.loads(safe_read(sk, 1_000_000).decode("utf-8")))
        shaped = sorted(n for n in names if is_denied(f"skills/{n}"))
        src = source_skill_names(repo)
        item(items, "G3", not shaped, f"스킬 {len(names)}개 · 원천과 다른 이름 {len(names ^ src)}개" + (f" · 거부 꼴 {[nm(x) for x in shaped]}" if shaped else ""))
    except (OSError, ValueError, Stop):
        item(items, "G3", False, "skills.json 을 읽지 못함")
    # WHY: 2026-12-25 Gemini 저장소는 플러그인 폴더가 아니라 ~/.gemini 뿌리에 있었다. 플러그인을 품지 않은 저장소는 push 해도 플러그인이 실리지 않아 후보가 아니다.
    #   .git 링크(대상 없는 것 포함)도 «있음» 으로 보고 config_problems 가 막는다.
    dot = home / ".gemini"
    store = next((d for d in ([plug, dot] if plug.is_relative_to(dot) else [plug]) if os.path.lexists(d / ".git")), None)
    probs = config_problems(store) if store else []
    tracked: list[str] | None = None
    if store and not probs:
        rc, ls = git(store, "ls-files", "-z")
        tracked = git_names(ls) if rc == 0 else None
    fs, lk = walk_files(plug)
    denied = [r for _, r in fs if is_denied(r)]
    approved = frozenset(load_scan_allow(repo).values())
    # WHY: 2026-12-25 push 되는 것은 저장소의 추적 파일 전부다(플러그인 밖의 GEMINI.md · config/skills.json 포함). 목록을 못 얻으면 플러그인 폴더를 본다.
    if denied:
        pf = []
    elif tracked is not None:
        pf = tracked_findings(store, tracked, approved)
    else:
        pf = preflight_findings([(p, r) for p, r in fs if not is_denied(r)], approved)
    item(items, "G4", not (denied or lk or pf), "거부 꼴 · 링크 · 비밀값 꼴 없음" if not (denied or lk or pf) else
         f"거부 꼴 {len(denied)}개 · 링크 {len(lk)}개 · 차단 {len(pf)}건: " + "; ".join(([nm(x) for x in denied] + pf)[:6]))
    notify = next((c for c in (plug / "hooks/agy-notify.sh", home / ".gemini/hooks/agy-notify.sh") if c.is_file() and not os.path.islink(c)), None)
    shape_ok = notify is not None and 'bash "$NOTIFY_SH" "$PROJECT"' in safe_read(notify, 500_000).decode("utf-8", "replace")
    changed = plan["targets"]["gemini"].get("notify_changed", False)
    item(items, "G5", shape_ok and (not changed or reply["status"] == "done"),
         "알림 훅 호출 꼴이 맞음" + (" · 계약 변경 알림 완료" if changed else "") if shape_ok and (not changed or reply["status"] == "done") else "알림 훅 호출 꼴이 없거나 계약 변경 알림이 끝나지 않음")
    if store is None:
        item(items, "G6", None, "저장소 없음")
    elif probs:
        item(items, "G6", False, "저장소 설정이 허용 목록 밖입니다(그 저장소에서 지우십시오): " + ", ".join(probs[:10]))
    else:
        rc, so = git(store, "status", "--porcelain")
        why = [] if rc == 0 and not so.strip() else ["저장소가 깨끗하지 않음"]
        if tracked is None:
            why.append("git ls-files 실패")
        else:
            if shaped := [p for p in tracked if runtime_shape(p)]:
                why.append(f"런타임 꼴 추적 {len(shaped)}개: " + ", ".join(nm(x) for x in shaped[:10]))
            # WHY: 2026-12-25 뿌리 저장소가 플러그인 폴더를 무시하면 깨끗해 보여도 push 에 실리지 않는다.
            prefix = plug.relative_to(store).as_posix() + "/"
            if not any(store == plug or p.startswith(prefix) for p in tracked):
                why.append("플러그인 폴더 아래 추적 파일이 없음")
        rcm = reply["repo_commit"]
        if rcm == "-" or resolve_commit(store, rcm) is None:
            why.append("회신 repo_commit 이 그 저장소에 없음")
        item(items, "G6", not why, "; ".join(why) or "저장소가 깨끗하고 회신 커밋이 있음")
    return out


def read_json_file(path: Path, what: str) -> tuple[dict, bytes]:
    if os.path.islink(path) or not path.is_file():
        raise Stop(f"{what} 파일이 없습니다: {path.name}")
    try:
        raw = safe_read(path, 5_000_000)
        data = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError) as e:
        raise Stop(f"{what} 파일을 읽지 못함: {type(e).__name__}") from e
    if not isinstance(data, dict):
        raise Stop(f"{what} 형식 오류")
    return data, raw


def load_plan(run_dir: Path) -> tuple[dict, bytes]:
    plan, raw = read_json_file(run_dir / "plan.json", "plan.json")
    if not re.fullmatch(r"[0-9a-f]{40}", str(plan.get("head", ""))) or not isinstance(plan.get("targets"), dict) \
            or not isinstance(plan.get("run_name"), str) or not plan.get("created_at") or not _iso(plan["created_at"]):
        raise Stop("plan.json 형식 오류")
    if plan.get("session") is not None and not (isinstance(plan["session"], str) and re.fullmatch(r"[0-9a-f]{8}", plan["session"])):
        raise Stop("plan.json 형식 오류(session)")
    if plan.get("session") is not None and plan["session"] != session_id8():
        raise Stop("다른 세션이 만든 plan 폴더에는 쓰지 않습니다. 이 세션에서 plan 을 다시 만드십시오", rc=1)
    return plan, raw


def cmd_verify(a) -> int:
    repo, home, run_dir = Path(a.repo), Path(a.home), Path(a.run_dir)
    st = load_state(repo)
    guard_not_target(home, st, run_dir)
    plan, raw = load_plan(run_dir)
    t = a.target
    if not isinstance(plan["targets"].get(t), dict):
        raise Stop(f"plan 에 {t} 프롬프트가 없습니다")
    reply_path = Path(a.reply)
    if not reply_path.is_file():
        raise Stop("회신 파일이 없습니다")
    rbytes = safe_read(reply_path, 1 << 20)
    reply = parse_reply(rbytes.decode("utf-8", "replace"), t, plan["head"])
    items: list[dict] = []
    item(items, "R1", reply["status"] == "done", f"회신 status = {reply['status']}")
    extra = verify_codex(repo, home, st, reply, items) if t == "codex" else verify_gemini(repo, home, st, plan, reply, items)
    result = "FAIL" if any(i["result"] == "FAIL" for i in items) else "PASS"
    doc = {"schema": 1, "target": t, "result": result, "plan_head": plan["head"], "plan_sha256": sha256(raw), "reply_sha256": sha256(rbytes),
           "created_at": now().isoformat(), "items": items, "extra": extra}
    out = run_dir / f"verify-{t}.json"
    if out.exists() or os.path.islink(out):
        out.unlink()
    write_private(out, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
    for i in items:
        print(f"{i['result']:<4} {i['id']:<3} {i['detail']}")
    print(f"결과: {result} · {out}")
    return 0 if result == "PASS" else 1


def locked(fn):
    def run(a) -> int:
        with state_lock(Path(a.repo)):
            return fn(a)
    return run


@locked
def cmd_record(a) -> int:
    repo, home, run_dir = Path(a.repo), Path(a.home), Path(a.run_dir)
    st = load_state(repo)
    guard_not_target(home, st, run_dir)
    plan, raw = load_plan(run_dir)
    t = a.target
    vpath = run_dir / f"verify-{t}.json"
    if not vpath.is_file() or os.path.islink(vpath):
        print("거부: verify 결과가 없습니다. verify 가 PASS 여야 기록합니다.")
        return 1
    vr, _ = read_json_file(vpath, f"verify-{t}.json")
    vx = vr.get("extra") if isinstance(vr.get("extra"), dict) else {}
    pt = plan["targets"].get(t)
    if vr.get("result") != "PASS" or vr.get("target") != t or vr.get("plan_head") != plan["head"] or vr.get("plan_sha256") != sha256(raw) \
            or not isinstance(pt, dict):
        print("거부: verify 결과가 PASS 가 아니거나 plan 과 맞지 않습니다.")
        return 1
    head = plan["head"]
    if resolve_commit(repo, head) != head:
        print("거부: plan 기준 커밋이 저장소에 없습니다.")
        return 1
    tst = st["targets"][t]
    warn = []
    cur = tst["synced_hash"]
    base = resolve_commit(repo, cur)
    if (cur and base is None) or (base and not is_ancestor(repo, base, head)):
        # WHY: 2026-12-20 reviewer R-B1: lost plan A 뒤 lost plan B 를 기록한 다음 A 를 기록하면 더 새 지점이 옛 지점으로 되돌아간다.
        #   lost 덮어쓰기는 plan 을 만든 때의 지점(base)이 지금 상태의 지점과 같을 때만 한다.
        if pt.get("mode") != "lost" or pt.get("base") != cur:
            print("거부: 이 run-dir 은 현재 연동 지점보다 오래되었거나 plan 뒤 지점이 바뀌었습니다. plan 을 다시 만드십시오.")
            return 1
        warn.append("지난 연동 지점이 기록에 없거나 기준 커밋의 조상이 아니어서 새 해시로 덮습니다.")
    if t == "codex":
        phase = codex_phase(expand(home, st["paths"]["codex_home"]), expand(home, st["paths"]["codex_repo"]))
        if phase in ("wrong", "missing"):
            print(f"거부: ~/.codex 가 {PHASE_TEXT[phase]} 상태입니다.")
            return 1
        tst["repo_commit"] = vx.get("repo_commit")
        if tst["repo_commit"] is not None and not _hex(tst["repo_commit"]):
            print("거부: verify 의 repo_commit 형식 오류.")
            return 1
    else:
        top = vx.get("changelog_top")
        tst["changelog_top"] = top if _text(top) else None
        tst["notify_fingerprint"] = plan.get("notify_fingerprint")
        tst["canary_sent"] = bool(tst["canary_sent"] or pt.get("canary_included"))
    tst["synced_hash"] = head
    tst["synced_at"] = now().isoformat()
    write_state(repo, st)
    for w in warn:
        print(f"경고: {w}")
    print(f"기록: {t} 연동 지점 = {head[:9]} ({STATE_REL})")
    print("커밋 승인 필요: 상태 파일은 아직 커밋하지 않았습니다. 사용자 승인 뒤에만 커밋하십시오.")
    return 0


@locked
def cmd_set_remote(a) -> int:
    repo = Path(a.repo)
    st = load_state(repo)
    if not valid_remote(a.url):
        raise Stop("주소 형식 오류: https://호스트/소유자/저장소 또는 ssh 꼴만 받고 사용자 정보(user:token@)는 받지 않습니다")
    if any(o in norm_url(a.url) for o in forbidden_remotes(repo)):
        raise Stop("금지된 옛 저장소 주소입니다")
    c = st["targets"]["codex"]
    c["remote_expected"], c["private_confirmed_at"] = a.url, None
    write_state(repo, st)
    print("기록: codex.remote_expected 를 바꿨고 private 확인 기록을 지웠습니다. 사용자가 직접 실행: curl -s -o /dev/null -w '%{http_code}\\n' https://api.github.com/repos/<소유자>/<저장소>")
    print("결과가 404 이면: confirm-private 404")
    return 0


@locked
def cmd_confirm_private(a) -> int:
    repo = Path(a.repo)
    st = load_state(repo)
    if not re.fullmatch(r"[0-9]{3}", a.code):
        raise Stop("HTTP 코드는 세 자리 숫자여야 합니다")
    if a.code != "404":
        print(f"거부: {a.code} 는 인증 없이 보일 수 있다는 뜻입니다. 404 만 private 확인으로 받습니다.")
        return 1
    if st["targets"]["codex"]["remote_expected"] is None:
        print("거부: remote_expected 가 없습니다. set-remote 를 먼저 하십시오.")
        return 1
    st["targets"]["codex"]["private_confirmed_at"] = now().isoformat()
    write_state(repo, st)
    print("기록: codex.private_confirmed_at")
    return 0


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--repo", default=str(Path.home() / ".claude"))
    common.add_argument("--home", default=str(Path.home()))
    ap = argparse.ArgumentParser(prog="harness_sync_plan.py", description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan", parents=[common])
    p.add_argument("--target", choices=("codex", "gemini", "all"), required=True)
    p.add_argument("--out-dir")
    p.set_defaults(fn=cmd_plan)
    p = sub.add_parser("status", parents=[common])
    p.add_argument("--target", choices=("codex", "gemini", "all"), default="all")
    p.set_defaults(fn=cmd_status)
    for name, fn in (("verify", cmd_verify), ("record", cmd_record)):
        p = sub.add_parser(name, parents=[common])
        p.add_argument("--target", choices=("codex", "gemini"), required=True)
        p.add_argument("--run-dir", required=True)
        if name == "verify":
            p.add_argument("--reply", required=True)
        p.set_defaults(fn=fn)
    p = sub.add_parser("set-remote", parents=[common])
    p.add_argument("url")
    p.set_defaults(fn=cmd_set_remote)
    p = sub.add_parser("confirm-private", parents=[common])
    p.add_argument("code")
    p.set_defaults(fn=cmd_confirm_private)
    return ap


def main(argv: list[str] | None = None) -> int:
    try:
        a = build_parser().parse_args(argv)
    except SystemExit as e:
        return 2 if e.code else 0
    for k in ("repo", "home", "run_dir", "reply", "out_dir"):
        if getattr(a, k, None):
            setattr(a, k, os.path.abspath(getattr(a, k)))
    try:
        return a.fn(a)
    except Stop as e:
        print(f"오류: {e}", file=sys.stderr)
        return e.rc


if __name__ == "__main__":
    sys.exit(main())
