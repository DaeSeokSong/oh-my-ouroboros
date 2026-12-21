"""git clean 필터 harness-settings — settings.json 최상위 "model" · "effortLevel" 두 줄만 비교와 커밋에서 뺀다.

사용: python3 -I scripts/settings_clean_filter.py < 입력 > 출력 (등록: scripts/setup-harness.sh 섹션 3.6, `.gitattributes`).
계약: 입력 글자 그대로 두고 두 키의 한 줄만 지운다(마지막 멤버를 지우면 앞 줄 쉼표 한 글자도 지운다). 지울 수 없거나 결과가 어긋나면 입력을 그대로 통과시킨다.
WHY: 2026-12-17 settings.json 이 /model 변경마다 model 키 생성과 두 줄 위치 이동으로 수정 표시됐다. JSON 재직렬화는 포맷이 달라 바이트가 맞지 않아 줄 단위 처리를 택했다.
NEVER: 필터가 settings.json 을 망가뜨리지 않는다. 결과가 입력에서 두 키만 뺀 JSON 과 다르면 입력을 그대로 내보낸다.
"""
import json
import re
import sys

DROPPED_KEYS = ("model", "effortLevel")
KEY_LINE = re.compile(r'^  "(?:' + "|".join(DROPPED_KEYS) + r')"[ \t]*:[ \t]*\S.*$')
TRAILING_COMMA = re.compile(r",([ \t]*\r?\n?)$")


def clean(text: str) -> str:
    try:
        parsed = json.loads(text)
    except (ValueError, RecursionError):
        return text
    if not isinstance(parsed, dict):
        return text
    kept = []
    removed = False
    for line in text.splitlines(keepends=True):
        if KEY_LINE.match(line.rstrip("\r\n")):
            removed = True
        else:
            kept.append(line)
    if not removed:
        return text
    for i in range(len(kept) - 1):
        if kept[i + 1].rstrip("\r\n") == "}":
            kept[i] = TRAILING_COMMA.sub(r"\1", kept[i])
    out = "".join(kept)
    expected = {k: v for k, v in parsed.items() if k not in DROPPED_KEYS}
    try:
        if json.loads(out) != expected:
            return text
    except (ValueError, RecursionError):
        return text
    return out


def main() -> int:
    raw = sys.stdin.buffer.read()
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        sys.stdout.buffer.write(raw)
        return 0
    sys.stdout.buffer.write(clean(text).encode("utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
