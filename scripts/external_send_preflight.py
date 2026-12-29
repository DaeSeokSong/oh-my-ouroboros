"""외부 모델(Codex·Grok 등)에 보내기 직전, 그 도구가 **닿을 수 있는 범위**를 검사한다.

■ 왜 만들었나 (2026-08-25 실사고)
    검토용 묶음을 조립해 9개 패턴으로 검사하고 0건을 확인한 뒤 Codex 에 보냈다.
    그런데 Codex 가 실행 폴더 안의 민감 자료를 스스로 찾아 읽었다.

    원인은 하나다. **보낼 것(payload)만 검사하고 닿을 수 있는 것(context)을
    검사하지 않았다.** Codex 처럼 도구를 쥔 에이전트는 지시받은 텍스트만 읽지
    않는다. `--skip-git-repo-check` 는 git 검사를 건너뛸 뿐 탐색을 막지 않는다.

■ 그래서 무엇을 검사하나
    전송할 파일이 아니라 **작업 디렉터리 트리 전체**를 훑는다. 거기 있는 것은
    전부 나갈 수 있다고 본다.

■ 쓰는 법
    python3 external_send_preflight.py <작업디렉터리> [보낼파일 ...] [--syntax-pair <원본폴더> <사본폴더> ...]
    통과하면 exit 0, 하나라도 걸리면 exit 1 이고 무엇이 어디서 걸렸는지 찍는다.
    값은 절대 출력하지 않는다.
    --syntax-pair(반복 가능)는 익명화 사본이 원본과 문법 판정이 같은지 본다(2026-11-26).
    원본은 `bash -n` · compile() 을 통과하는데 사본만 실패하거나, 사본에 파일이 없거나 이름이 바뀌면 차단한다.
    원본과 사본이 같은 폴더이거나 한쪽이 다른 쪽 안에 있으면 사용법 오류로 거부한다.
    판정 함수는 형제 파일 anonymize_bundle.py 의 syntax_check 가 정본이다. 옵션이 없으면 동작은 예전과 같다.

■ 통과했다고 안전이 보장되지는 않는다
    패턴에 없는 형태의 식별자는 못 잡는다. 이 검사는 **아는 위험을 막는 장치**이지
    사람의 판단을 대신하지 않는다.
"""
import importlib.util
import os
import re
import sys

PATTERNS = [
    # WHY: 2026-12-25 skills/pydicom/ 의 DICOM 표준 공개 번호(1.2.840.10008 뿌리, 전송 문법 · 저장 종류)가 걸렸다. 환자 · 영상 한 장의 번호가 아니다.
    #   뿌리 뒤 1~10마디 · 마디당 1~4자리 한도는 그 뿌리를 흉내 낸 긴 번호를 계속 막는다.
    #   끝 조건이 점 여러 개를 건너보는 까닭: `..` 로 붙은 뒤 번호는 앞 조건 (?<![\d.]) 때문에 따로 잡히지 않는다.
    ('DICOM UID', re.compile(rb'(?<![\d.])(?!1\.2\.840\.10008(?:\.\d{1,4}){1,10}(?!\.*\d))\d+(?:\.\d+){5,}'), True),
    ('DB 접속 문자열', re.compile(rb'(mysql|postgres|postgresql|mongodb)://'), True),
    ('개인키', re.compile(rb'-----BEGIN [A-Z ]*PRIVATE KEY-----'), True),
    ('AWS 키', re.compile(rb'AKIA[0-9A-Z]{16}'), True),
    # WHY: 따옴표는 선택이다(2026-09-08 검수: JSON `{"password":"…"}`·무따옴표 `PASSWORD=…` 를 놓쳤다).
    # 값이 `$VAR`·`${VAR}`·`"$VAR"` 면 변수 참조이지 값이 아니므로 제외한다(같은 검수: `--env
    # ACCESS_TOKEN="$ACCESS_TOKEN"` 를 값으로 오인해 bootstrap.sh 가 패킷에서 빠졌다).
    # 문서 예시로 흔한 자리표시자(example·xxx·your_·changeme…)도 제외한다 — 그 접두로 시작하는
    # 진짜 값은 놓치지만, 오탐이 곧 게이트 무력화라 이 쪽을 택했다.
    ('자격증명 대입', re.compile(
        rb'(?i)["\']?(password|passwd|secret|api[_-]?key|access[_-]?token|token)["\']?\s*[=:]\s*'
        rb'(?!["\']?(?:\$|example|xxx|your[_-]?|placeholder|changeme|dummy|redacted|<|\.\.\.))'
        rb'(["\'][^"\'$\s]{6,}["\']|[A-Za-z0-9][A-Za-z0-9_./+=-]{5,}(?=[\s;&|,)\'"}\]]|\Z))'), True),
    ('키 시그니처', re.compile(
        rb'(sk-[A-Za-z0-9]{20,}|ghp_[A-Za-z0-9]{30,}|tvly-[A-Za-z0-9-]{20,})'), True),
    ('환자 식별 필드', re.compile(
        rb'(?i)(sop_?uid|series_?uid|study_?uid|patient_?id|patientname)'), False),
]

SKIP_DIRS = {'.git', '__pycache__', 'node_modules', '.venv', 'venv',
             '.mypy_cache', '.pytest_cache'}
MAX_BYTES = 8 << 20
# WHY: 2026-10-01 감사: 확장자 목록 밖 파일은 내용 검사 없이 통과했고, 8MiB 너머는 말없이 잘렸다. 도구는 그 파일도 읽을 수 있다.
# 그래서 확장자와 무관하게 모두 읽고, 못 훑은 파일(한도 초과·읽기 실패·이진)은 «미검사» 로 세어 차단 판정에 넣는다.


def scan(path):
    try:
        if os.path.getsize(path) > MAX_BYTES:
            return b'', '한도(8MiB) 초과'
        with open(path, 'rb') as fp:
            data = fp.read(MAX_BYTES + 1)
    except OSError:
        return b'', '읽기 실패'
    if b'\0' in data[:8192]:
        return b'', '이진 파일'
    return data, None


def walk(root, unreadable, links):
    for dirpath, dirnames, filenames in os.walk(root, onerror=lambda e: unreadable.append(e.filename)):
        # WHY: 2026-10-01 P6 검수: os.walk 는 폴더 심볼릭 링크를 따라가지 않지만 codex 같은 도구는 따라간다.
        #   링크 너머는 훑지 못한 트리이므로 «미검사» 로 세어 차단한다(SKIP_DIRS 이름의 링크도 같다).
        links.extend(os.path.join(dirpath, d) for d in dirnames if os.path.islink(os.path.join(dirpath, d)))
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for fn in filenames:
            yield os.path.join(dirpath, fn)


def main():
    args, pairs = sys.argv[1:], []
    while '--syntax-pair' in args:
        i = args.index('--syntax-pair')
        pairs.append([os.path.abspath(p) for p in args[i + 1:i + 3]])
        del args[i:i + 3]
    if not args or any(len(p) != 2 for p in pairs):
        sys.exit(f'사용법: python3 {os.path.basename(sys.argv[0])} <작업디렉터리> [보낼파일 ...] [--syntax-pair <원본폴더> <사본폴더> ...]')
    roots = [os.path.abspath(p) for p in args]
    for r in roots + [p for pr in pairs for p in pr]:
        if not os.path.exists(r):
            sys.exit(f'[중단] 없는 경로: {r}')
    for src, out in pairs:
        s, o = os.path.realpath(src), os.path.realpath(out)
        if s == o or o.startswith(s + os.sep) or s.startswith(o + os.sep):
            sys.exit('[중단] --syntax-pair 의 원본과 사본은 서로 다른 폴더여야 하고 한쪽이 다른 쪽 안에 있으면 안 된다')

    print('검사 범위 (여기 있는 것은 전부 나갈 수 있다고 본다)')
    for r in roots:
        print(f'   {r}')
    print()

    unchecked = []
    targets = []
    for r in roots:
        if os.path.isdir(r):
            unreadable, links = [], []
            targets.extend((r, p) for p in walk(r, unreadable, links))
            unchecked.extend((os.path.relpath(u, r), '폴더 읽기 실패') for u in unreadable)
            unchecked.extend((os.path.relpath(u, r), '폴더 심볼릭 링크') for u in links)
        else:
            targets.append((r, r))

    blocked, warned, n = [], [], 0
    for root, p in targets:
        rel = os.path.basename(p) if p == root else os.path.relpath(p, root)
        data, why = scan(p)
        if why:
            unchecked.append((rel, why))
        elif data:
            n += 1
        # NEVER: 이름 대조에 절대 경로를 쓰지 않는다(절대 경로의 홈·임시 폴더 이름은 우리 몫이 아니다)
        for name, pat, is_block in PATTERNS:
            hits = len(pat.findall(data)) if data else 0
            if hits:
                (blocked if is_block else warned).append((name, rel, hits))
            nhits = len(pat.findall(os.fsencode(rel)))
            if nhits:
                (blocked if is_block else warned).append((name + '(이름)', rel, nhits))

    print(f'훑은 파일 {n}개')
    print()

    if warned:
        print('경고 (식별자 열 이름이 보인다 — 값이 아니라 이름이다)')
        for name, rel, c in sorted(warned, key=lambda x: -x[2])[:20]:
            print(f'   {name:<16} {rel[:58]:<58} {c}건')
        print()

    if unchecked:
        print(f'★ 미검사 {len(unchecked)}개 (못 훑은 파일은 안전하다고 볼 수 없어 차단한다)')
        for rel, why in unchecked[:20]:
            print(f'   {why:<12} {rel}')
        if len(unchecked) > 20:
            print(f'   … 외 {len(unchecked) - 20}개')
        print()

    if blocked:
        print(f'★ 차단 {len(blocked)}건')
        for name, rel, c in sorted(blocked, key=lambda x: -x[2]):
            print(f'   {name:<16} {rel[:58]:<58} {c}건')
        print()

    syn_fail = []
    if pairs:
        # WHY: python3 -I 는 스크립트 폴더를 sys.path 에 넣지 않아 형제 파일을 경로로 불러온다(plan 2026-11-26 §3).
        spec = importlib.util.spec_from_file_location(
            'anonymize_bundle', os.path.join(os.path.dirname(os.path.realpath(__file__)), 'anonymize_bundle.py'))
        ab = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(ab)
        for src, out in pairs:
            failures, notes = ab.syntax_check(src, out)
            syn_fail += failures
            print(f'문법 일치 검사 (원본 {src} · 사본 {out}): 실패 {len(failures)}건 · 알림 {len(notes)}건')
            for rel, why in notes + failures:
                print(f'   {why:<20} {rel}')
            print()

    if blocked or unchecked:
        print('판정: 보내지 마라. 이 트리 밖에서 실행하거나 해당 파일을 치워라(미검사 파일은 치우거나 8MiB 이하 텍스트로 줄여라).')
        return 1
    if syn_fail:
        print('판정: 보내지 마라. 익명화 사본이 원본과 문법 판정이 다르다(치환표를 고쳐 사본을 다시 만들어라).')
        return 1

    print('판정: 통과 — 알려진 위험 패턴 없음')
    print('(패턴에 없는 형태는 못 잡는다. 이 검사가 판단을 대신하지 않는다.)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
