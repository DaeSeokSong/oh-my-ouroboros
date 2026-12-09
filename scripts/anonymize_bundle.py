"""anonymize_bundle.py: 외부 교차 검증 묶음의 문법 보존 익명화 + 원본 · 사본 문법 일치 검사.

역할: 묶음 원본 폴더를 빈 출력 폴더로 복사하며 내용 속 이름 · 절대 경로 접두만 바꾼다. 파일 이름과 폴더 구조는 그대로다.
설계 근거: intent/2026-11-26-external-bundle-anonymize.md · docs/superpowers/plans/2026-11-26-external-bundle-anonymize.md §2,
  규칙 정본 rules-lazy/untrusted-quarantine.md §6 · rules-lazy/codex-model-gate.md §2.4.
  손으로 짠 정규식 `/home/<사용자>/[^\\s"')]+` 가 `${VAR:-/home/...}"` 의 닫는 `}` 까지 먹어 사본만 `bash -n` 이 실패했다(2026-11-26 전달 사례).
  그래서 경로는 접두 글자만 바꾸고 뒤따르는 글자는 한 바이트도 치환에 넣지 않는다.
사용법:
  python3 -I anonymize_bundle.py --src <묶음 원본 폴더> --out <빈 출력 폴더> --map <치환표.json> [--allow-binary]
  python3 -I anonymize_bundle.py --src <원본> --out <사본> --check-only
계약:
  · 치환표 {"literals": {"원문": "치환"}, "path_prefixes": {"/home/example": "/ROOT"}}. 최상위 키는 이 둘뿐이고 값은 문자열 대 문자열 객체다.
    빈 키는 거부, 접두 끝의 `/` 는 뗀다. 같은 키가 두 번 나오면 뒤에 나온 규칙이 무시된다고 stderr 에 경고한다(값은 찍지 않음).
  · 모든 키를 한 번에 훑는다(바꾼 결과를 다시 바꾸지 않음). 같은 시작 위치에서는 긴 키가 이기고,
    엇갈려 겹치는 키 쌍은 왼쪽에서 먼저 시작하는 쪽이 이긴다. literals 는 글자 그대로 바꾼다.
  · path_prefixes 는 접두가 나오면 바로 뒤에 무엇이 오든 접두 글자만 바꾼다(`/home/example-old/x` → `/ROOT-old/x`).
    뒤따르는 글자는 한 바이트도 치환에 넣지 않고 치환 여부를 가르는 데도 쓰지 않는다.
  · 변환 뒤 사본의 텍스트 파일마다 치환표 원문 키 전부를 대소문자 무시로 다시 찾는다. 남으면 규칙별 건수만 찍고 실패다.
    재검색 본문은 같은 한 번 훑기로 치환한 자리만 구분 바이트(NUL)로 가린 것이라 치환 값 안에 든 키(`{"Ex": "Example"}`)는
    세지 않고, 어떤 규칙도 재검색에서 빠지지 않는다.
  · 이진 파일(앞 8KiB 에 NUL, ASCII 위주 UTF-16 포함)은 바이트 그대로 복사하되 치환 · 재검색을 못 하므로 파일 이름을 찍고 실패다.
    `--allow-binary` 를 주면 같은 목록을 알림으로만 찍고 통과한다(사람이 내용을 확인한 뒤). UTF-8 이 아닌 텍스트 파일은 복사하지 않고 실패로 센다.
    파일 권한 비트를 유지한다. 원본에 심볼릭 링크가 있으면 거부한다.
  · 출력은 규칙별 건수만 찍고 원문 · 치환 값은 찍지 않는다. 외부 호출 없음, 표준 라이브러리만.
  · syntax_check(src, out): 같은 상대 경로의 .sh 는 `bash -n`, .py 는 compile()(파일을 쓰지도 실행하지도 않음)로 판정한다.
    «원본 통과 · 사본 실패» 와 «사본에 없음» · «사본에만 있음(이름 바뀜 의심)» · «판정 불가 · 실패»(시간 초과 · 재귀 한도)는 실패,
    원본도 실패면 알림만 한다. external_send_preflight.py --syntax-pair 가 이 함수를 그대로 쓴다(정본은 여기 한 곳).
  · 종료 코드: 0 통과, 1 문법 일치 실패 · 원문 남음 · UTF-8 아님 · 이진 파일(--allow-binary 없을 때), 2 사용법 · 입력 오류.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys

KINDS = ('literals', 'path_prefixes')


def build_rules(mapping):
    if not isinstance(mapping, dict):
        raise TypeError('치환표 최상위가 객체가 아니다')
    unknown = set(mapping) - set(KINDS)
    if unknown:
        raise ValueError(f'치환표에 모르는 최상위 키 {len(unknown)}개(허용: literals · path_prefixes)')
    rules, seen = [], {}
    for kind in KINDS:
        table = mapping.get(kind, {})
        if not isinstance(table, dict):
            raise TypeError(f'{kind} 값이 객체가 아니다')
        for j, (k, v) in enumerate(table.items()):
            label = f'{kind}[{j}]'
            if not isinstance(k, str) or not isinstance(v, str):
                raise TypeError(f'{label} 의 키나 값이 문자열이 아니다')
            if kind == 'path_prefixes':
                k, v = k.rstrip('/'), v.rstrip('/')
            if not k:
                raise ValueError(f'{label} 의 키가 비었다')
            if k in seen:
                print(f'[경고] {label} 의 키가 {seen[k]} 와 같아 {label} 은 무시된다', file=sys.stderr)
            seen.setdefault(k, label)
            rules.append((label, k.encode(), v.encode(), kind == 'path_prefixes'))
    rules.sort(key=lambda r: -len(r[1]))
    # NEVER: 접두 뒤 글자를 매치에 넣지도, 뒤 글자로 치환 여부를 가르지도 않는다. 넣으면 `}` · `"` · `)` 같은 경계 문자가
    #   먹히고(2026-11-26 사례), 가르면 `/home/example-old` · `/home/example.` 의 이름이 사본에 남는다(2026-11-26 검수).
    pat = re.compile(b'|'.join(b'(' + re.escape(k) + b')' for _, k, _, _ in rules)) if rules else None
    return rules, pat


def anonymize(data, rules, pat, counts):
    if pat is None:
        return data

    def sub(m):
        label, _, v, _ = rules[m.lastindex - 1]
        counts[label] = counts.get(label, 0) + 1
        return v
    return pat.sub(sub, data)


def list_files(root):
    found, links = set(), []
    for dirpath, dirnames, filenames in os.walk(root):
        for name in dirnames + filenames:
            p = os.path.join(dirpath, name)
            if os.path.islink(p):
                links.append(os.path.relpath(p, root))
        found.update(os.path.relpath(os.path.join(dirpath, f), root) for f in filenames)
    return found, links


def anonymize_tree(src, out, rules, pat):
    files, links = list_files(src)
    if links:
        raise ValueError(f'원본에 심볼릭 링크 {len(links)}개: ' + ', '.join(sorted(links)[:5]))
    for dirpath, _, _ in os.walk(src):
        os.makedirs(os.path.join(out, os.path.relpath(dirpath, src)), exist_ok=True)
    keys = [(label, k.decode().casefold()) for label, k, _, _ in rules]
    counts, binary, changed, bad, left = {}, [], 0, [], {}
    for rel in sorted(files):
        s, d = os.path.join(src, rel), os.path.join(out, rel)
        with open(s, 'rb') as fp:
            data = fp.read()
        if b'\0' in data[:8192]:
            shutil.copyfile(s, d)
            binary.append(rel)
        else:
            try:
                data.decode('utf-8')
            except UnicodeDecodeError:
                bad.append((rel, 'UTF-8 아님: 치환 못 함'))
                continue
            new = anonymize(data, rules, pat, counts)
            changed += new != data
            with open(d, 'wb') as fp:
                fp.write(new)
            # WHY: 값에 키가 든 규칙을 재검색에서 통째로 빼면 다른 규칙의 진짜 누출이 숨는다(2026-11-26 검수 재현,
            #   `ACME` 가 exit 0 으로 남음). 사본에서 값을 찾아 지우면 `ACME CORP` 처럼 키가 값을 품은 누출이 숨으므로
            #   같은 한 번 훑기로 치환한 자리만 구분 바이트로 바꾼 본문에서 센다.
            text = (pat.sub(lambda m: b'\0', data) if pat else data).decode().casefold()
            for label, k in keys:
                if k in text:
                    left[label] = left.get(label, 0) + text.count(k)
        shutil.copymode(s, d)
    return counts, len(files), changed, binary, bad, left


def judge(path, rel):
    if rel.endswith('.sh'):
        r = subprocess.run(['bash', '-n', path], capture_output=True, timeout=30, check=False)
        m = re.search(rb'line (\d+)', r.stderr)
        return r.returncode == 0, int(m.group(1)) if m else None
    with open(path, 'rb') as fp:
        data = fp.read()
    try:
        compile(data, path, 'exec', dont_inherit=True)
        return True, None
    except (SyntaxError, ValueError) as e:
        return False, getattr(e, 'lineno', None)


def syntax_check(src_dir, out_dir):
    src_files, _ = list_files(src_dir)
    out_files, _ = list_files(out_dir)
    failures = [(rel, '사본에 없음') for rel in sorted(src_files - out_files)]
    failures += [(rel, '사본에만 있음(이름 바뀜 의심)') for rel in sorted(out_files - src_files)]
    notes = []
    for rel in sorted(src_files & out_files):
        if not rel.endswith(('.sh', '.py')):
            continue
        try:
            s_ok, _ = judge(os.path.join(src_dir, rel), rel)
            d_ok, line = judge(os.path.join(out_dir, rel), rel)
        except (RecursionError, subprocess.TimeoutExpired):
            failures.append((rel, '판정 불가 · 실패'))
            continue
        if s_ok and not d_ok:
            failures.append((rel, '원본 통과 · 사본 실패' + (f'(사본 {line}행)' if line else '')))
        elif not s_ok:
            notes.append((rel, '원본도 실패' if not d_ok else '원본 실패 · 사본 통과'))
    return failures, notes


def main(argv=None):
    ap = argparse.ArgumentParser(description='외부 교차 검증 묶음의 문법 보존 익명화 + 원본 · 사본 문법 일치 검사')
    ap.add_argument('--src', required=True, help='묶음 원본 폴더')
    ap.add_argument('--out', required=True, help='빈 출력 폴더(없으면 만든다), --check-only 면 이미 만든 사본')
    ap.add_argument('--map', help='치환표 JSON {"literals": {...}, "path_prefixes": {...}}')
    ap.add_argument('--check-only', action='store_true', help='치환 없이 원본 · 사본 문법 일치 검사만')
    ap.add_argument('--allow-binary', action='store_true', help='이진 파일이 있어도 알림만 하고 통과(사람이 내용을 확인한 뒤)')
    a = ap.parse_args(argv)
    src, out = os.path.realpath(a.src), os.path.realpath(a.out)
    bad, left, binary = [], {}, []
    if not os.path.isdir(src):
        ap.error('--src 폴더가 없다')
    if not a.check_only:
        if not a.map:
            ap.error('--map 이 필요하다(--check-only 가 아니면)')
        if out == src or out.startswith(src + os.sep):
            ap.error('--out 은 --src 밖이어야 한다')
        if os.path.exists(out) and (not os.path.isdir(out) or os.listdir(out)):
            ap.error('--out 은 없거나 빈 폴더여야 한다')
        try:
            with open(a.map, encoding='utf-8') as fp:
                rules, pat = build_rules(json.load(fp))
            counts, n, changed, binary, bad, left = anonymize_tree(src, out, rules, pat)
        except (OSError, ValueError, TypeError, RecursionError) as e:
            print(f'[중단] {e}', file=sys.stderr)
            return 2
        print(f'복사 {n}개 · 내용 바뀐 파일 {changed}개 · 이진 파일 그대로 복사 {len(binary)}개')
        for label, _, _, _ in sorted(rules):
            print(f'   {label:<20} {counts.get(label, 0)}건')
        if binary:
            print(('알림 ' if a.allow_binary else '실패 ') + '이진 파일은 치환 못 함 · 이름이 남을 수 있음'
                  + ('(--allow-binary: 사람이 확인)' if a.allow_binary else '(보내지 마라)') + f': {len(binary)}개')
            for rel in binary:
                print(f'   {rel}')
        if left:
            print(f'원문이 사본에 남음(보내지 마라): 규칙 {len(left)}개')
            for label in sorted(left):
                print(f'   {label:<20} {left[label]}건')
    elif not os.path.isdir(out):
        ap.error('--out 폴더가 없다')
    failures, notes = syntax_check(src, out)
    for rel, why in notes:
        print(f'알림 {why:<16} {rel}')
    for rel, why in bad + failures:
        print(f'실패 {why:<16} {rel}')
    print('문법 일치: ' + (f'실패 {len(failures)}건(보내지 마라)' if failures else '통과'))
    return 1 if failures or bad or left or (binary and not a.allow_binary) else 0


if __name__ == '__main__':
    sys.exit(main())
