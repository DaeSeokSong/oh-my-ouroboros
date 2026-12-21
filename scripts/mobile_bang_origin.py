"""mobile_bang_origin.py — condition 11 of the `# MOBILE-BANG` branch in bash-write-check.sh (read-only helper).

Role: decide whether the current turn of the main transcript was started by text the human typed and whether that text equals
  the prompt-log line the branch picked. On yes, print the turn-start key (its `uuid`, else `timestamp`) on one line and exit 0.
  Anything else (no, unknown, error, `sys.exit` from an imported module) ends with rc 1 (closed); anything an imported module
  printed before that is discarded by the calling shell, which only reads stdout when rc is 0.
Design: no new judgement of «human text». The transcript lookup and the Grok path come from scripts/external-model-gate.py
  (main_transcript · _entries · load_grok_compat) and the entry judgement from scripts/plan-confirm-gate.py (is_turn_start ·
  human_text, which calls the gate's _is_non_user). Both files are only imported, never changed.
  The turn boundary here is wider than pcg.is_turn_start: every non-meta user text entry also ends the human turn, so an old
  notification or an interrupt notice with no origin field cannot reopen an older «!» (spec G1, «cells not in the table are closed»).
  A human entry carries turnOrigin "human" or no turnOrigin (older form); every other value is refused (spec H1, 2026-12-21).
  Both sides are compared after strip(): human_text strips the transcript side, and the log side keeps leading and trailing spaces
  the human typed (`PROMPT=$(jq -r …)` in prompt-log.sh only drops trailing newlines). This is the one point that differs from
  spec G1 «compare the raw text before stripping»; when both sides come from the same prompt it can only turn a deny into a
  rightful pass.
  Claude transcripts are read backwards from the end in BLOCK-sized pieces, at most LIMIT bytes, up to the size seen at open
  (spec H2: transcripts here reach hundreds of MB). A line after the found turn start that is not a JSON object closes the gate
  (spec H6: skipping it could pick an older human text). Grok records keep the gate's _entries path; their entries carry no
  uuid and no timestamp, so a Grok record always closes (spec H3: no key, no pass).
Usage: python3 -I scripts/mobile_bang_origin.py <expected prompt> < hook-payload.json
Contract: reads the payload (session_id · transcript_path) and the transcript; writes nothing except the key on success.
REF: intent/2026-12-21-mobile-bang-approval.md · .scratch/<session>/spec-mobile-bang.md G1 · H1-H7.
"""
import importlib.util
import json
import os
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True   # WHY: same as plan-confirm-gate.py:157 — no __pycache__ in the harness scripts/ folder
HERE = Path(__file__).resolve().parent
BLOCK = 4 * 1024 * 1024
LIMIT = 128 * 1024 * 1024   # WHY: spec H2 (2026-12-21) — the reading cap; past it the turn start counts as not found
KEY_RX = re.compile(r"[A-Za-z0-9._:+-]{1,128}")


def load(name, file):
    spec = importlib.util.spec_from_file_location(name, HERE / file)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def turn_start(d, pcg, gate):
    return pcg.is_turn_start(d, gate) or (d.get("type") == "user" and not d.get("isMeta") and pcg._texts(pcg._content(d)) is not None)


def lines_backwards(path):
    with open(path, "rb") as fh:
        pos = os.fstat(fh.fileno()).st_size
        carry, read = b"", 0
        while pos > 0:
            if read >= LIMIT:
                raise OverflowError("reading cap")
            n = min(BLOCK, pos)
            pos -= n
            fh.seek(pos)
            parts = (fh.read(n) + carry).split(b"\n")
            read += n
            carry = parts[0]
            yield from reversed(parts[1:])
        yield carry


def last_start_claude(path, pcg, gate):
    for raw in lines_backwards(path):
        if not raw.strip():
            continue
        d = json.loads(raw)
        if not isinstance(d, dict):
            raise TypeError("not an object")
        if not d.get("isSidechain") and turn_start(d, pcg, gate):
            return d
    return None


def last_start_grok(path, compat, pcg, gate):
    start = None
    for d in gate._entries(path, compat):
        if isinstance(d, dict) and not d.get("isSidechain") and turn_start(d, pcg, gate):
            start = d
    return start


def origin_key(expected, inp):
    gate = load("external_model_gate", "external-model-gate.py")
    pcg = load("plan_confirm_gate", "plan-confirm-gate.py")
    compat = gate.load_grok_compat()
    tp = gate.main_transcript(str(inp.get("transcript_path") or ""), str(inp.get("session_id") or ""), compat)
    if tp is None:
        return None
    grok = bool(compat) and compat.is_grok_record(tp)
    start = last_start_grok(tp, compat, pcg, gate) if grok else last_start_claude(tp, pcg, gate)
    # NEVER: no turnOrigin other than "human" counts as a human turn (spec H1). isCompactSummary is also refused inside human_text
    #   by _is_non_user; the check here is a second line of defence.
    if start is None or start.get("turnOrigin") not in (None, "human") or start.get("isCompactSummary"):
        return None
    if not expected.strip() or pcg.human_text(start, gate) != expected.strip():
        return None
    key = start.get("uuid") or start.get("timestamp")
    return key if isinstance(key, str) and KEY_RX.fullmatch(key) else None


def main():
    key = origin_key(sys.argv[1], json.load(sys.stdin))
    if key is None:
        return 1
    print(key)
    return 0


if __name__ == "__main__":
    # NEVER: catch BaseException, not Exception. The imported gates' deny() calls sys.exit(0); letting that through would turn a
    #   refusal into exit 0 (spec H6, the same risk as plan-confirm-gate.py 275-277 security N3 2026-12-07).
    try:
        rc = main()
    except BaseException:  # noqa: BLE001
        rc = 1
    sys.stdout.flush()
    os._exit(rc)
