"""correction-detect.sh 입력 거르기 회귀 테스트 (2026-11-12 신설).

대상: 사람이 쓴 말만 교정 후보(T12)로 보는 거르기.
      훅 알림 · 예약 점검 · system-reminder 는 통째로 빼고, 붙여 넣은 출력은 잘라 내고,
      결정 팝업은 «직접 입력)» 뒤만 보고, «잘못» 하나로만 걸린 본인 실수형은 건너뛴다.
      경우는 candidates_judgment.md(2026-11-12 판정안)의 실제 후보 문구를 줄여 썼다.

격리: 임시 HOME 에 .claude/{_evolve,_usage} 를 짓고 scripts/ 는 실제 폴더로 심볼릭 링크한다
      (test_loop_wiring.py 와 같은 방식, 실제 대장 · 프롬프트 로그 불변).

실행: python3 ~/.claude/scripts/tests/test_correction_detect.py → 실패 0 이면 exit 0
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent
results = []

NOTICE = ("[하네스 변경 알림 · 회신 불요] 하네스 저장소에 새 커밋이 생겼습니다. - abc123 fix: x "
          "반영만 하고 회신하거나 사용자에게 따로 보고하지 마십시오")
SCHEDULED = "[예약 점검 · 0a1b2c3d] sample-project 대기 목록 안전망: 항상 확인하고 다시는 놓치지 마"
REMINDER = "<system-reminder> Scheduled task 1a2b3c4d 앞으로는 매번 실행 </system-reminder>"
POPUP_OPTIONS = ("[결정 팝업 확인] 계획 확정 의뢰서 교정 - S1 «잘못된 막힘» 신호를 어떻게 셀지: 1) 확정: 항상 센다 "
                 "- C1 앞으로는 어디에 둘지: 2) 확정: 훅에 둔다")
POPUP_DIRECT = ("[결정 팝업 확인] effort 묻는 방식 - E1 effort 를 어떻게 물을지: 직접 입력) 앞으로는 각 모델당 effort 정할 수 있게 해 "
                "- E2 잘못된 막힘 처리: 1) 확정: 항상 막음")
PASTED = ("우선 결과부터 봐   <pasted_content id=\"2db0\"> user@host1:~$ sudo bash x.sh "
          "적용하려면 다시 로그인해야 적용됩니다 </pasted_content>")
PASTED_WITH_CORRECTION = "그렇게 하지 마 <pasted_content id=\"a1\"> 항상 다시 로그인해 </pasted_content>"
SELF_1 = "프롬프트 잘못 입력했어"
SELF_2 = "내가 잘못 말했네 그 경로가 맞아"
REAL_1 = "그거 잘못 만들었어"
REAL_2 = "아직도 확인만 해? 너무 오래하는데 잘못된 거 아닌지 확인해"
REAL_3 = "영어 단어면 영어 그대로 써, 음차하지 마"
SELF_3 = "내가 잘못 이해했네"
REAL_4 = "너 잘못 이해했어"
REAL_5 = "잘못 알려 줬잖아 다시 해"
REAL_6 = "다시는 그러지 마"
BOTH_RETRY = "다시 해. 앞으로는 표부터 보여줘"
TWO_CORE = "앞으로는 그렇게 하지 마"
SELF_PLUS_CORE = "내가 잘못 말했네 앞으로는 물어"
SELF_PLUS_ALWAYS = "내가 잘못 말했네 항상 물어"
RETRY_ONLY = ("다시", "처음부터 다시 해", "내가 잘못 말했네 다시 해")


def check(name, ok, detail=""):
    results.append((name, ok, detail))


def make_home(tmp):
    home = Path(tmp)
    claude = home / ".claude"
    for d in ("_evolve", "_usage"):
        (claude / d).mkdir(parents=True, exist_ok=True)
    (claude / "scripts").symlink_to(SCRIPTS)
    return home


def detect(prompts, path_prefix=None):
    path = os.environ["PATH"] if path_prefix is None else f"{path_prefix}{os.pathsep}{os.environ['PATH']}"
    with tempfile.TemporaryDirectory() as tmp:
        home = make_home(tmp)
        ts = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        lines = [json.dumps({"ts": ts, "cwd": "/x", "prompt": p}, ensure_ascii=False) for p in prompts]
        (home / ".claude/_evolve/prompts.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
        r = subprocess.run(["bash", str(SCRIPTS / "correction-detect.sh")], capture_output=True, text=True,
                           env=dict(os.environ, HOME=str(home), PATH=path), cwd=str(SCRIPTS.parent), check=False)
        f = home / ".claude/_evolve/candidates.tsv"
        rows = [ln.split("\t") for ln in f.read_text(encoding="utf-8").splitlines()[1:] if ln] if f.exists() else []
        return rows, r.returncode


def test_machine_prompts_skipped():
    for label, p in (("하네스 변경 알림", NOTICE), ("예약 점검", SCHEDULED), ("system-reminder", REMINDER)):
        rows, rc = detect([p])
        check(f"기계 프롬프트 «{label}» 는 잡지 않음", rows == [] and rc == 0, str(rows))


def test_popup_options_skipped_direct_input_kept():
    rows, _ = detect([POPUP_OPTIONS])
    check("결정 팝업 선택지 문구(«잘못된 막힘» · 항상 · 앞으로는)는 잡지 않음", rows == [], str(rows))
    rows, _ = detect([POPUP_DIRECT])
    check("결정 팝업 직접 입력의 진짜 교정은 잡음(1행)", len(rows) == 1, str(rows))
    if rows:
        check("직접 입력 구간만 요약에 남음(다음 항목 « - E2 » 앞에서 끊김)",
              rows[0][5].startswith("앞으로는 각 모델당 effort") and "잘못된 막힘" not in rows[0][5], rows[0][5])
        check("키워드는 직접 입력 구간에서 뽑힘(kw=앞으로는)", rows[0][6] == "kw=앞으로는", rows[0][6])


FORM_OPTIONS = ("[양식 팝업 확인] 계획 확인\n- 양식 꼴: 계획 확인\n- 누른 버튼: 확정: 고른 계획대로 진행\n- 적은 글: 없음\n"
                "- 진행할 계획: 1) 앞으로는 항상 묻기, 2) 잘못된 막힘 처리\n- 고칠 곳: (없음)")
FORM_DIRECT = ("[양식 팝업 확인] 계획 확인\n- 양식 꼴: 계획 확인\n- 누른 버튼: 고칠 곳 있음\n- 적은 글: 있음(1칸)\n"
               "- 진행할 계획: 1) 항상 묻기\n- 고칠 곳: 직접 입력) 그렇게 하지 마")


def test_form_options_skipped_direct_input_kept():
    # REF: 양식 팝업 답(2026-12-08, intent/2026-12-08-decision-popup-tabs-form-screen.md)은 «직접 입력)» 이 붙은 글 칸 값만 본다
    rows, _ = detect([FORM_OPTIONS])
    check("양식 팝업의 버튼 · 계획 이름 문구는 잡지 않음", rows == [], str(rows))
    rows, _ = detect([FORM_DIRECT])
    check("양식 팝업 글 칸의 직접 입력 교정은 잡음(1행, kw=하지 마)", len(rows) == 1 and rows[0][6] == "kw=하지 마", str(rows))
    if rows:
        check("양식 직접 입력 구간만 요약에 남음", rows[0][5] == "그렇게 하지 마", rows[0][5])


CLEANUP_HEAD = "[결정 팝업 확인] 모바일 모드에서 만든 아티팩트 정리"
CLEANUP_HOSTILE = ("직접 입력) 앞으로는 하지 마", "x 직접 입력)y 항상 다시 해", "괄호 (a) (b) 직접 입력) 그렇게 하지 마", "끝이 직접 입력")


def cleanup_answer(titles, full_width=True, direct=None):
    # WHY: mods/decision-popup/hooks/register.tsx cleanupItems 가 만드는 답 줄 꼴 그대로(제목의 «:» · «)» 전각 치환, 넷째는 자리 표시 «주소 모름»)
    rows = []
    for i, t in enumerate(titles):
        t = t.replace(":", "：").replace(")", "）") if full_width else t
        rows.append(f"- A{i + 1} {t} ({'주소 모름' if i == 3 else f'artifact/r{i}'}): {1 + i % 2}) {'둠' if i % 2 else '지움'}")
    if direct:
        rows.append(f"- A{len(titles) + 1} 제목0 (artifact/id0): 직접 입력) {direct}")
    return "\n".join([CLEANUP_HEAD, *rows])


def test_cleanup_titles_never_read_as_user_text():
    # REF: 2026-12-08 셋째 판 검수 security 차단 R1(intent/2026-12-08-decision-popup-tabs-form-screen.md 4절 제약)
    rows, _ = detect([cleanup_answer(CLEANUP_HOSTILE)])
    check("정리 답: 전각 치환된 제목의 «직접 입력»은 교정 후보가 아님(0행)", rows == [], str(rows))
    rows, _ = detect([cleanup_answer(CLEANUP_HOSTILE, full_width=False)])
    check("대조군: 치환하지 않은 제목은 교정 후보로 잡힘(이 시험이 결함을 잡음)", len(rows) == 1, str(rows))
    rows, _ = detect([cleanup_answer(CLEANUP_HOSTILE, direct="앞으로는 이런 건 묻지 마")])
    check("정리 항목에 사용자가 실제로 직접 입력한 글은 잡음(1행, 그 글만)", len(rows) == 1 and rows[0][5] == "앞으로는 이런 건 묻지 마", str(rows))


def test_pasted_content_cut():
    rows, _ = detect([PASTED])
    check("붙여 넣은 터미널 출력(«다시 로그인해»)은 잡지 않음", rows == [], str(rows))
    rows, _ = detect([PASTED_WITH_CORRECTION])
    check("붙여 넣기 앞의 사용자 교정은 잡음", len(rows) == 1 and rows[0][6] == "kw=하지 마", str(rows))
    if rows:
        check("요약에 붙여 넣은 부분이 없음", "pasted_content" not in rows[0][5] and "로그인" not in rows[0][5], rows[0][5])


def test_self_mistake_skipped():
    for p in (SELF_1, SELF_2, SELF_3):
        rows, _ = detect([p])
        check(f"본인 실수형 «{p[:12]}» 는 잡지 않음", rows == [], str(rows))


def test_real_corrections_kept():
    for p, kw in ((REAL_1, "잘못"), (REAL_2, "잘못"), (REAL_3, "하지 마"), (REAL_4, "잘못"), (REAL_5, "잘못"),
                  (REAL_6, "다시는"), (BOTH_RETRY, "앞으로는"), (TWO_CORE, "앞으로는"), (SELF_PLUS_CORE, "잘못")):
        rows, _ = detect([p])
        check(f"진짜 교정 «{p[:14]}» 는 잡음(kw={kw})", len(rows) == 1 and rows[0][6] == f"kw={kw}", str(rows))


def test_retry_word_alone_skipped():
    for p in RETRY_ONLY:
        rows, rc = detect([p])
        check(f"핵심 낱말 없는 «{p}» 는 잡지 않음", rows == [] and rc == 0, str(rows))
    rows, rc = detect(["", "   "])
    check("빈 글 · 공백 글은 잡지 않고 exit 0", rows == [] and rc == 0, str(rows))


def test_bash_fallback_same_answer():
    # WHY: 가짜 python3 가 실패해 grep 폴백으로 돈다. 요약 절단도 바이트 단위 `cut` 으로 바뀌므로 60바이트 아래 글만 쓴다.
    batch = [REAL_1, REAL_3, BOTH_RETRY, SELF_PLUS_CORE, SELF_PLUS_ALWAYS, SELF_2, "처음부터 다시 해", "내가 잘못 말했네 다시 해"]
    want = [("kw=잘못", REAL_1), ("kw=하지 마", REAL_3), ("kw=앞으로는", BOTH_RETRY), ("kw=잘못", SELF_PLUS_CORE),
            ("kw=잘못", SELF_PLUS_ALWAYS)]
    with tempfile.TemporaryDirectory() as bindir:
        stub = Path(bindir) / "python3"
        stub.write_text('#!/bin/sh\n: > "$(dirname "$0")/called"\nexit 1\n', encoding="utf-8")
        stub.chmod(0o755)
        fallback, rc = detect(batch, path_prefix=bindir)
        check("폴백 시험이 실제로 가짜 python3 를 부름", (Path(bindir) / "called").exists())
    primary, _ = detect(batch)
    for label, rows in (("python3 판정", primary), ("bash 폴백", fallback)):
        got = [(r[6], r[5]) for r in rows]
        check(f"{label}: 교정 다섯 · 비교정 셋의 답이 같음", got == want and rc == 0, str(got))


def test_mixed_batch():
    rows, rc = detect([NOTICE, SCHEDULED, POPUP_OPTIONS, PASTED, SELF_1, REAL_1, REAL_3, POPUP_DIRECT])
    check("섞인 8줄에서 진짜 교정 3건만 잡음", len(rows) == 3 and rc == 0, str([r[5] for r in rows]))


for fn in (test_machine_prompts_skipped, test_popup_options_skipped_direct_input_kept, test_form_options_skipped_direct_input_kept, test_cleanup_titles_never_read_as_user_text, test_pasted_content_cut,
           test_self_mistake_skipped, test_real_corrections_kept, test_retry_word_alone_skipped,
           test_bash_fallback_same_answer, test_mixed_batch):
    fn()

fail = 0
for name, ok, detail in results:
    print(f"{'OK  ' if ok else 'FAIL'} {name}")
    if not ok:
        print(f"       실제: {detail[:300]}")
    fail += 0 if ok else 1
print(f"\n{'ALL PASS' if fail == 0 else f'FAIL {fail}'} ({len(results)} checks)")
sys.exit(1 if fail else 0)
