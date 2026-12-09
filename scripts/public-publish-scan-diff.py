"""공개 전 범주 검사 요약 + 공개본 대비 새 줄 비교(읽기 전용, intent/2026-10-23-public-mirror-refresh.md 개정 3).

`scripts/public-publish-push.sh` 가 부른다. 검사 로직은 `public-export-scan.py` 의 load · scan 을 그대로 가져다 쓴다(복제 없음).
정제본 폴더와 기준 폴더(원격에 올라가 있는 내용을 푼 폴더, 발행본 재검사에서는 사람이 확인한 정제본)에 같은 검사를 돌려,
범주별 줄 수 · 공개본에도 있는 줄 수 · 새 줄 수와 새 줄의 `파일:줄` 만 보인다.

NEVER: 줄 내용(문맥) · 정규식을 찍지 않는다. 낱말이 비공개 설정에 있고, 줄 내용은 어느 범주든 다시 노출하지 않는다.
WHY: «같은 줄» 은 줄 번호가 밀려도 같게 보도록 (범주, 정규식, 파일, 맞은 문맥) 키로 세고, 같은 키가 여러 번이면 개수만큼만 상쇄한다.
     기준 폴더 검사가 실패하거나 폴더가 비어 있으면 전부 새 줄이다(막는 쪽이 실패 모드).

종료 코드: 0 걸린 줄 없음, 1 걸린 줄 있음, 2 설정 · 정규식 · 폴더 오류.
사용: python3 -I scripts/public-publish-scan-diff.py <정제본 폴더> <기준 폴더> [--config <설정 파일>] [--max N]
"""
import argparse
import collections
import importlib.util
import pathlib
import sys

SCAN = pathlib.Path(__file__).resolve().parent / "public-export-scan.py"


def load_scan_module():
    spec = importlib.util.spec_from_file_location("public_export_scan", SCAN)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def keys_of(found):
    out = []
    for cat, groups in found.items():
        for pat, hits in groups:
            out.extend((cat, pat, rel, i, ctx) for rel, i, ctx in hits)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("stage")
    ap.add_argument("mirror")
    ap.add_argument("--config", default=str(pathlib.Path.home() / ".claude/config/public-export-scan.txt"))
    ap.add_argument("--max", type=int, default=30)
    a = ap.parse_args(argv)
    scan_mod = load_scan_module()
    stage = pathlib.Path(a.stage)
    if not stage.is_dir():
        print(f"정제본 폴더가 없습니다: {stage}", file=sys.stderr)
        return 2
    try:
        rules = scan_mod.load(pathlib.Path(a.config))
    except (OSError, ValueError) as e:
        print(f"설정 오류: {e}", file=sys.stderr)
        return 2
    if not rules:
        # WHY: 규칙이 0줄(빈 파일 · 주석뿐)이면 아무것도 검사하지 못하고 «발견 0줄» 로 통과해 버린다(2026-12-08 검수). 설정 오류로 막는다.
        print(f"설정 오류: {a.config} 에 검사 규칙이 0줄입니다", file=sys.stderr)
        return 2
    found = scan_mod.scan(stage, rules)
    mirror = pathlib.Path(a.mirror)
    old = collections.Counter()
    try:
        if mirror.is_dir():
            old.update((c, p, r, x) for c, p, r, _, x in keys_of(scan_mod.scan(mirror, rules)))
    except OSError:
        old.clear()
    total = old_hits = 0
    new_lines = []
    for cat in dict.fromkeys(c for c, _, _ in rules):
        n = new = 0
        for pat, hits in found.get(cat, []):
            for rel, i, ctx in hits:
                n += 1
                k = (cat, pat, rel, ctx)
                if old[k] > 0:
                    old[k] -= 1
                else:
                    new += 1
                    new_lines.append((cat, rel, i))
        total += n
        old_hits += n - new
        print(f"## {cat}: {n}줄 (공개본에도 있음 {n - new} · 새 줄 {new})")
    shown = list(dict.fromkeys(new_lines))
    if shown:
        print("새 줄(파일:줄, 내용은 보이지 않습니다):")
        for cat, rel, i in shown[: a.max]:
            print(f"  [{cat}] {rel} (경로 이름)" if i == 0 else f"  [{cat}] {rel}:{i}")
        if len(shown) > a.max:
            print(f"  … 외 {len(shown) - a.max}")
    print(f"검사 결과: 발견 {total}줄 · 공개본에도 있는 줄 {old_hits} · 새 줄 {total - old_hits}")
    return 0 if total == 0 else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        # WHY: 처리 못 한 예외는 파이썬 기본 종료 코드가 1(걸린 줄 있음)과 같아져 y/N 질문으로 번지므로 2 로 막는다.
        print(f"범주 검사 요약 실패: {type(e).__name__}", file=sys.stderr)
        sys.exit(2)
