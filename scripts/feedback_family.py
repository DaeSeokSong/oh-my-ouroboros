#!/usr/bin/env -S python3 -I
"""피드백 계열 등록부를 읽고 쓰는 모듈 · 기록용 명령(intent/2026-12-08-monthly-feedback-review.md 개정 1 개-1 · 개-2 · 개-3 · 개-6).

역할: 후보 대장(~/.claude/_evolve/candidates.tsv, 읽기만)의 줄과 원인 표(~/.claude/knowledge/harness/feedback-causes.md, 읽기만)의 모인 원인을
  «계열» 로 묶는다. 계열마다 한 번만 쓰는 제목 · 한 줄 요약 · 한 줄 예시, 횟수, 3의 배수 물음의 선점 · 답 · 반영 커밋을 둔다.
갈래 셋(2026-12-24, intent/2026-12-24-feedback-fires-per-cause.md · docs/superpowers/plans/2026-12-24-feedback-fires-per-cause.md). 열쇠의 머리가 정한다:
  원인 cause:C028     횟수 = 표 1절의 건수(3건 미만이거나 일이 1곳이면 0). 3의 배수마다 사용자 물음. 제목은 번호(C028)이고 표의 문장은 어떤 명령도 내지 않는다
  신호 auto:T41:<역할>/<축>  횟수 = 원인을 안 붙인 새 실패, asked = 신호로 내보낸 수. 3의 배수마다 매니저 신호(사용자 물음 없음)이고 attach 가 asked 건을 뺀다.
                      status 의 families · family_total · ask_due 와 monthly 의 processed · targets 에 넣지 않고 signal_due · unattached 로만 낸다
  그 밖(null · pattern: · auto:<T41 아닌 source>:)  횟수 = 마지막 월간 검토 뒤에 쌓인 건수. 3의 배수마다 사용자 물음
  원인 · 신호 계열은 월간 검토(reset_cycle) 뒤에도 횟수와 asked 세 칸이 그대로이고 답을 모든 주기에서 본다. 그 밖의 계열만 0 부터 다시 세고 이번 주기의 답만 본다.
  표를 못 읽거나 못 읽은 줄이 있으면 notice(표준 출력)와 monthly · monthly_targets(표준 오류)가 FEEDBACK_CAUSES_UNREAD 한 줄을 내고 attach 는 거부한다. 등록부는 표를 고치지 않는다.
설계 근거(통로 둘): 계획 확정 게이트(scripts/plan-confirm-gate.py)는 config/plan-confirm-gate.json 의 record_commands 에 든 이 파일을 확정 전에도
  통과시킨다(세션이 계열 묶기 · 첫 요약 · 원인 붙이기를 사용자 확정 없이 조용히 해야 해서다). 그래서 이 파일의 명령 분기(COMMANDS)에는
  읽기 · notice · monthly · 계열 밖 후보 묶기(new · add) · 요약 쓰기 · 기각/보류 답 · 원인 붙이기(reports · attach)만 둔다. 물음 맡기 · 채택 답 · 반영 커밋 잇기 · 반영 커밋 옮기기 · 후보 옮기기는
  이 모듈의 함수(claim · record_adopt · link_commit · relink_commit · move_candidate)로만 있고 게이트에 막히는 scripts/feedback_review.py 의
  family-claim · family-adopt · family-link · family-relink · family-move 가 부른다(2026-12-08 1차 검수 차단 A · 2차 검수 차단 F: 기록용 통로만으로
  사용자 판정 없이 «처리됨» 을 꾸미거나 물음을 없앨 수 있었다). 어느 길이든 등록부 · 그 잠금 · 임시 파일과 _audit/feedback-log/families.jsonl
  덧붙이기 밖을 쓰지 않는다. 예외는 reports 하나이고 ~/.claude/.scratch/feedback-reports/ 아래에 부를 때마다 만드는 새 폴더에만 쓴다(_audit/feedback-log/monthly.jsonl 은 scripts/feedback_review.py done 이 이 모듈의 append_log 로 덧붙인다).
  append_log 는 줄을 쓴 직후 scripts/audit-history-autocommit.sh 를 분리된 백그라운드로 한 번 불러 두 기록 파일의 덧붙은 줄이 저절로 커밋되게 한다(2026-12-17).
  attach 와 원인 계열의 answer 뒤에는 표를 다 읽은 때만 인자 causes 를 주어 원인 표도 커밋되게 한다(2026-12-24). 커밋이 안 되면 다음 attach · 원인 answer 가 다시 시도한다.
  인자로 경로를 받지 않고 쓰는 자리는 HOME 아래 고정 경로뿐이다. _evolve 가 링크이거나 등록부 · 잠금이 링크면 쓰지 않는다.
결정 기록(2026-12-16 개정 5, 계획 docs/superpowers/plans/2026-12-16-feedback-log.md): answer(기각 · 보류) · record_adopt · link_commit(커밋이 새로
  이어진 때만) · relink_commit(event relink, 커밋이 옮겨 간 답의 줄에 커밋을 뗀 답의 배수 from_mult 를 더함) · attach(mult = 붙인 건수, note = 번호를 센 글)가 등록부 저장에 성공하면
  같은 잠금 안에서 ~/.claude/_audit/feedback-log/families.jsonl 에 한 줄을 덧붙인다(칸은 그 폴더의 README.md).
  최선 시도라 기록이 실패해도 결정 · 종료 코드는 그대로이고 stderr 에 «feedback_log: 기록 실패(<까닭>)» 한 줄만 낸다. _audit · feedback-log
  폴더나 기록 파일이 링크면 쓰지 않는다. monthly_targets() 는 등록부를 쓰지 않고 monthly 와 같은 묶기 · 분류를 메모리에서만 해
  processed · targets · manager · counts 와 targets 계열마다 후보 {id, status, note} 를 돌려준다(done 의 월간 기록. 원인은 대장 줄이 없어 후보가 빈 목록이다).
등록부: ~/.claude/_evolve/feedback-families.json (git 비추적, 0600). 시각은 UTC 초(정수).
  {"version": 1, "cycle": 주기 시작 초, "seq": 마지막 계열 번호,
   "families": {"fam-N": {"key": 기계 열쇠|null, "title": 글|null, "summary": 글|null, "example": 글|null,
                          "asked": 마지막으로 물은 3의 배수, "asked_at": 초|null, "asked_by": 세션 id|null, "created": 초,
                          "decisions": [{"cycle": 초, "mult": 3의 배수, "answer": "adopt"|"reject"|"hold", "at": 초, "commit": 해시|null, "subject": 커밋 제목|null,
                                         선택 칸(쓰는 쪽은 셋을 함께 적거나 하나도 적지 않는다) "by": "user"|"manager", "note": 한 줄|null,
                                         "consulted": [{"sid8": 세션 id 앞 8자, "via": "origin"|"handoff"|"none", "replied": 참|거짓, "from": 원래 세션 앞 8자(handoff 만)}]}]}},
   "map": {후보 id · 원인 번호: 계열 id}, "base": {후보 id: 주기 시작 때의 횟수, 신호 계열의 줄은 이미 붙인 횟수}, "notice": {"sig": 40자 16진, "at": 초}|null}
  결정의 선택 칸(2026-12-15 개정 3, 매니저가 스스로 정한 답): 읽을 때 by 가 없거나 모르는 값이면 user, note 가 한 줄 꼴이 아니면 null,
  consulted 가 배열이 아니거나 50개를 넘거나 항목 꼴이 하나라도 틀리면 빈 것으로 본다(등록부를 깨짐으로 읽지 않는다). 쓰는 쪽은 그런 값을 거부한다.
  선택 칸을 주지 않은 답은 옛 꼴(여섯 칸)으로 적히고, 옛 꼴로 쌓인 결정은 고쳐 쓰지 않는다.
  저장 직전에 읽기와 같은 검증(valid)을 돌려 통과하지 못하면 쓰지 않는다(exit 5). 쓰기가 만든 등록부를 읽기가 «깨짐» 으로 읽는 길이 없다.
계열 열쇠(기계): 요약이 «<역할>/<축>: 자동 집계 YYYY-MM ×N» 인 줄은 "auto:<source>:<역할>/<축>"(달이 바뀌어도 같은 계열),
  source 가 T40 인 줄은 "pattern:<끝의 ×N 을 뗀 요약>". 열쇠가 금지 글자 · 길이 검증을 통과하지 못하면 그 줄은 열쇠 없는 줄(계열 밖 후보)이다.
  그 밖(교정 · 사람이 적은 신호 등)은 열쇠가 없고 세션이 new · add 로 묶는다.
줄의 횟수: 자동 집계 줄은 적힌 N(줄마다 AGG_MAX 까지), T40 줄은 줄 하나에 PATTERN_TIMES, 그 밖은 1.
  계열 횟수 = 그 계열 줄마다 max(0, 줄의 횟수 - base[줄 id]) 의 합. base 는 주기 시작(등록부를 처음 만든 때 · 월간 검토 끝 reset_cycle)에
  대장의 줄 횟수를 찍은 것이라, 대장 줄이 닫히거나 만료돼도 그 주기의 횟수는 줄지 않는다. 신호 계열에 든 줄의 base 는 reset_cycle 이 건드리지 않고 attach 만 올린다.
  원인 줄은 base 를 보지 않는다. 등록부를 처음 만들 때 이미 3회를 넘은 원인은 asked 를 닿은 배수로 두고 asked_at 은 null 이다(지난 배수를 묻지 않음).
물음: 계열 횟수가 닿은 가장 높은 ASK_STEP 의 배수가 asked 보다 크면 물을 차례다. 사용자 물음(원인 · 그 밖)이 신호보다 먼저이고 그 안에서는 횟수가 큰 것 ·
  번호가 작은 것이 먼저다. claim 이 잠금 안에서 asked 를 그 배수로 올려 한 세션만 맡는다
  (한 번에 여러 배수를 넘어도 가장 높은 배수 하나만 묻는다, 2026-12-08 main 설계 보정 1). 제재 단계는 배수 3 → 1, 6 → 2, 9 이상 → 3,
  12 이상은 3단계 안의 «경고를 차단으로»(block). 단계의 뜻은 skills/learn-from-feedback/SKILL.md § 계열 물음.
  claim 의 출력은 신호면 {"family", "signal": 내보낸 수} 둘뿐이고, 원인 물음이면 family · mult · count · stage · block 에 "cause": 번호를 더한다.
월간 보고(monthly): «처리됨» 은 지금 횟수가 닿은 가장 높은 배수 이상에 대한 가장 높은 배수의 답이 채택이고 반영 커밋이 이어져 있을 때만이다.
  나머지는 판정 대상이고 까닭은 under3 · due-unasked(물을 차례인데 아직 안 물음) · unanswered · reject · hold · adopt-no-commit 이다.
  원인 계열은 표에 줄이 있고 볼 것이 남은 것만 오른다: 이번 주기의 답 · 아직 안 물은 배수 · 물었는데 답 없음 · 채택인데 커밋 없음.
  원인은 물은 배수에 답이 없으면 건수가 그 아래로 줄어도 지금 닿은 배수가 아니라 물은 배수로 견준다(9회를 묻고 답 없이 8건이 되면 6회 채택 · 커밋이 있어도 unanswered).
  원인 항목의 count 는 표의 건수 그대로다(3건 미만 · 일 1곳이라 물음에 쓰는 횟수가 0 이어도).
  unattached = 원인을 안 붙인 새 실패가 있는 신호 계열의 [{"id", "axis": 역할/축, "new": 건수}](없으면 []), counts.unattached = 그 합.
기록용 명령: ~/.claude/scripts/feedback_family.py <명령> ...   (python3 -I 로 불러도 같다)
  status                          띠가 읽는 JSON 한 줄. 계열마다 cause(원인 번호 | null), 최상위에 signal_due(신호 차례인 계열 수) · unattached(안 붙인 새 실패 합).
                                  표에 줄이 있는 원인 계열은 횟수가 0(3건 미만 · 일 1곳)이어도 싣는다. 등록부가 없거나 깨졌으면 {"state": null, "reason": ...} 와 exit 2
  todo                            세션이 읽는 목록(계열 밖 후보 · 요약 전 계열 · 기존 계열, 뒤의 둘에 원인 · 신호 계열은 없음). 등록부가 없거나 깨졌으면 exit 2
  show <계열>                      계열 하나의 JSON(요약 · 횟수 · 다음 배수 · 후보 id 전부 · 이번 주기 답(원인 · 신호 계열은 모든 주기) · 지난 주기 포함 반영 이력 · 최근 줄)
  monthly                         잠금 안에서 기계 줄을 계열에 넣고 저장한 뒤 월간 보고 대상 JSON(processed(after = 반영 배수 뒤 더 쌓인 건수) · targets · counts).
                                  이번 주기에 by 가 manager 인 결정이 있으면 manager 칸(계열 · 배수 · 답 · note · 커밋 · 물은 세션 수 consulted · 답한 세션 수 replied ·
                                  그 계열의 지금 살아 있는 답인지 live, 기준은 processed · targets 와 같은 best_decision. 신호 계열의 배수는 null)을 더하고, 없으면 그 칸을 싣지 않는다.
                                  consulted 는 via 가 none 이 아닌 항목의, replied 는 replied 가 참인 항목의 서로 다른 sid8 수다(항목 수가 아니다).
                                  등록부가 없거나 깨졌으면 쓰지 않고 exit 2. 쓰지 않는 읽기(summary)는 계열 없는 기계 열쇠 무리도 id 없는 판정 대상으로 센다(신호 무리는 unattached 로)
  notice                          세션 시작 점검용. 기계 줄을 계열에 넣고, 할 일이 새로 생기면 한 세션에만 FEEDBACK_FAMILY_TODO 한 줄(원인 · 신호 계열은 할 일이 아니다),
                                  원인 표를 다 읽지 못하면 부를 때마다 FEEDBACK_CAUSES_UNREAD 한 줄(표도 원인 계열도 없으면 없음),
                                  등록부가 깨졌으면 FEEDBACK_FAMILY_BROKEN 한 줄만(고치지 않음)
  new <후보> [<후보>…]              열쇠 없는 미묶음 후보로 새 계열을 만든다(stdout 에 계열 id)
  add <계열> <후보> [<후보>…]        열쇠 없는 미묶음 후보를 기존 계열에 넣는다(원인 · 신호 계열에는 넣지 않는다)
  describe <계열> <제목> <요약> <예시>  제목 · 요약 · 예시를 한 번만 쓴다. 셋 중 하나라도 이미 있으면 exit 3 이고 등록부는 그대로다
  reports <계열>                   신호 계열에서 내보낸 새 실패의 검수 보고를 tools/review-fail-analysis/extract.py 로 뽑아 <t41id><탭><절대 경로> 를 오래된 것부터 한 줄씩 낸다.
                                  고르는 것은 _audit/history.md 의 그 역할/축 자동 줄(from=<역할> | 이 있음) 가운데 아직 안 붙인 몫의 앞쪽이고 사람이 적은 줄은 없다. 등록부는 쓰지 않는다.
                                  찾지 못한 보고는 표준 오류에 몇 건인지 한 줄로 알리고 exit 0. 신호 계열이 아님 · 신호 없음 3 · extract.py 없음 2 · 폴더가 링크이거나 뽑기 실패 5.
                                  폴더는 저절로 지우지 않는다. 다른 프로젝트의 보고 글이 들어 있고 자격증명은 extract 가 아는 꼴만 가린다
  attach <계열> <번호|none>…        신호 계열에서 내보낸 새 실패 asked 건에 원인을 붙였다고 적는다. 낱말은 asked 개(같은 번호의 되풀이 가능, 원인이 아니면 none)이고
                                  번호는 표의 1절이나 2절에 있어야 한다. 성공하면 그만큼 횟수에서 빠지고 asked 는 0 이 된다. 신호 계열이 아님 · 신호 없음 ·
                                  수가 다름 · 표에 없는 번호 · 표를 못 읽음 · 못 읽은 줄이 있음 · 대장 줄이 줄어 그만큼 뺄 수 없음이면 exit 3 이고 등록부는 그대로다
  answer <계열> <배수> reject|hold [선택 칸]  3의 배수 물음의 기각 · 보류 답(배수는 이미 물은 것만, 신호 계열은 exit 3). 채택은 이 통로로 받지 않는다(exit 1)
  선택 칸(answer 와 family-adopt 에 같다): --by user|manager · --note <한 줄> · --consulted <목록>, 각각 한 번까지 순서 자유.
                                  --by manager 면 --note 가 있어야 하고 답은 adopt · reject 만이다. --by 없이 다른 칸만 주면 by 는 user.
                                  목록은 항목을 쉼표로 잇고 항목은 <앞 8자>:origin|none:yes|no 또는 <앞 8자>:handoff:yes|no:<원래 세션 앞 8자>(none 은 no 만,
                                  50개까지). 글자까지 같은 항목이 두 번 나오면 거부하고, 같은 앞 8자가 via · from 이 다른 항목으로 여러 번 나오는 것은 받는다.
                                  하나라도 틀리면 exit 1 이고 등록부는 그대로다
게이트에 막히는 통로(scripts/feedback_review.py 가 부름): claim(세션) · record_adopt(계열, 배수, 선택 칸) · link_commit(계열, 해시, 배수|None) ·
  relink_commit(계열, 해시, 배수) · move_candidate(후보, 계열: 월간 보고에서 사용자가 묶음을 고칠 때, 2026-12-08 2차 검수 차단 F 로 기록용 통로에서 옮김.
  원인 · 신호 계열로 옮기거나 원인 줄 · T41 자동 집계 줄을 옮기는 것은 거부). record_adopt 는 신호 계열을 거부한다. 아래의 «이번 주기» 는 원인 · 신호 계열이면 모든 주기다.
  link_commit 은 하네스 저장소에 있는 커밋이고 그 committer 시각이 채택 답 시각 - SKEW 이상일 때만 받으며, 이미 이어진 커밋은 덮어쓰지 않는다.
  대상은 이번 주기 그 계열의 배수별 마지막 채택 답(같은 배수에 채택 답이 여럿이면 나중에 적힌 것)이다. 배수를 주면(--mult) 그 배수의 답,
  주지 않으면 배수가 가장 큰 답이다. 배수를 주지 않았는데 커밋이 빈 배수별 마지막 채택 답이 둘 이상이거나 빈 답 하나가 가장 큰 배수가 아니면
  거부하고 빈 답의 배수를 알린다(2026-12-21 의뢰서 개정 1).
  relink_commit 은 수리 전용이다(2026-12-21 R5). 이번 주기에 해시가 이어진 채택 답이 정확히 하나이고, 그 배수의 마지막 채택 답이 다른 답이며 커밋이 비어 있고,
  커밋 시각이 그 답 시각 - SKEW 이상일 때만 커밋을 그리로 옮기고 원래 답의 commit · subject 를 비운다. 어느 조건이든 어기면 아무것도 바꾸지 않는다.
  해시는 등록부에 적힌 글자 그대로(예: 10자) 준다(접두가 달라도 같은 커밋으로 보지 않는다).
  받아들이는 한계: 같은 배수의 앞선 채택 답은 link · relink 가 잇거나 옮겨 올 대상으로는 닿지 않는다(그 답에 이미 붙은 커밋을 relink 로 떼어 다른 빈 답에 옮기는 것은 된다). 그 답을 고치려면 사용자가 등록부를 직접 고친다.
글: 탭은 빈칸으로 바꾸고 줄바꿈 · 그 밖의 제어 문자 · 방향 제어 문자(띠의 STRIP_RANGES 와 같은 BAD_RANGES) · 홀로 선 대리 문자가 있으면 거부한다.
  앞뒤 빈칸을 떼고 빈칸 여럿은 하나로 줄인다. 제목 40자 · 요약 200자 · 예시 200자 · 결정의 note 80자(커밋 제목 칸과 같다)까지(문자 단위). 빈 글은 거부한다.
종료 코드: 0 성공 · 1 사용법 · 값 오류 · 2 등록부 없음 · 깨짐(reports 는 extract.py 없음도) · 3 거부(없는 계열 · 후보, 이미 씀 · 묶임, 물을 것 없음) · 4 잠금 실패 · 5 저장 실패(reports 는 뽑기 실패)
쓰기는 같은 폴더의 잠금 파일(fcntl.flock, 최대 LOCK_WAIT 초) 안에서 등록부를 다시 읽고 임시 파일 → os.replace 로 바꿔 넣는다.
  깨진 JSON · 모르는 version · 꼴이 틀린 값 · 미래 시각 · 링크 파일은 «깨짐» 으로 읽고 어느 명령도 고치지 않는다.
REF: skills/learn-from-feedback/SKILL.md § 계열 묶기와 첫 요약 · § 원인 붙이기 · § 계열 물음 · § 월간 보고
"""
import contextlib
import fcntl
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
from collections import Counter
from pathlib import Path

FAM_ID = re.compile(r"fam-[1-9][0-9]{0,5}")
CID = re.compile(r"[A-Za-z0-9._-]{1,80}")
SID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
HASH = re.compile(r"[0-9a-f]{7,40}")
MULT = re.compile(r"[1-9][0-9]{0,5}")
SIG = re.compile(r"[0-9a-f]{40}")
AGG = re.compile(r"^(.*): 자동 집계 \d{4}-\d{2} ×(\d{1,9})$")
TIMES = re.compile(r"^(.*) ×(\d{1,9})$")
# WHY: 사용자 원문(2026-12-08 이해 확인 «3번으로 하고») · 의뢰서 개정 1 개-3. 묻는 간격 · 제재 단계 · «3회 이상» 칸이 모두 이 수다(띠는 mods/harness-mod/hooks/band/feedback.js 의 ASK_STEP).
ASK_STEP = 3
# WHY: T40 줄의 ×N 은 scripts/pattern-detect.sh 가 최근 14일 창에서 센 빈도이고 한 번만 적혀 다시 오르지 않는다(누적 횟수가 아니다, 2026-12-08 main 설계 보정 2).
#   줄 하나는 «최소 반복 3회(같은 스크립트 MIN=3) 이상이 한 번 감지됨» 이라 3회로 센다. ×44 한 줄이 곧바로 3단계 물음이 되지 않게 한다.
PATTERN_TIMES = 3
# WHY: 자동 집계 줄은 훅이 신호 하나에 1씩 올린다. 한 달 999회(하루 33회)를 넘으면 훅 고장이나 손으로 고친 줄로 보고 999 에서 멈춘다(main 설계 보정 2: 터무니없는 값이 수억 번의 물음이 되지 않게).
AGG_MAX = 999
# NEVER: 이 표를 mods/harness-mod/hooks/band/model.js 의 STRIP_RANGES 와 따로 바꾸지 않는다(시험 test_bad_ranges_match_the_band 가 대조한다).
BAD_RANGES = ((0x00, 0x1F), (0x7F, 0x9F), (0x2028, 0x202E), (0x2066, 0x2069), (0x200B, 0x200F), (0x2060, 0x2064), (0xFEFF, 0xFEFF), (0x061C, 0x061C),
              (0x00AD, 0x00AD), (0x206A, 0x206F), (0xFE00, 0xFE0F), (0xE0000, 0xE007F), (0x3164, 0x3164))
BAD_CHARS = re.compile("[" + "".join(f"\\U{a:08x}-\\U{b:08x}" for a, b in BAD_RANGES) + "]")
# WHY: 띠 한 줄(쓸 수 있는 폭 100칸 안팎, 한글 2칸)에 제목 · 요약이 함께 들어가는 길이다. 제목 40자 · 요약 · 예시 200자(2026-12-08 개정 1 main 제약 3 «글 길이 상한»).
LIMITS = {"title": 40, "summary": 200, "example": 200}
# WHY: 열쇠는 대장 요약 칸(candidates-append.sh 가 120자로 자름)에서 오고, 머리 «pattern:» · «auto:T41:» 를 붙여도 400자를 넘지 않는다.
KEY_MAX = 400
# WHY: 띠 · 월간 보고 한 줄에 싣는 커밋 제목은 80자까지(git 관례 제목 길이 50~72자에 여유).
SUBJECT_MAX = 80
ANSWERS = ("adopt", "reject", "hold")
FAM_KEYS = {"key", "title", "summary", "example", "asked", "asked_at", "asked_by", "created", "decisions"}
DEC_KEYS = {"cycle", "mult", "answer", "at", "commit", "subject"}
# WHY: 매니저가 스스로 정한 답을 가르는 선택 칸(2026-12-15 의뢰서 개정 3 · 계획 2026-12-15-manager-direct-family-fix.md 3절 묶음 나 4번). 옛 결정에는 없다.
DEC_EXTRA = {"by", "note", "consulted"}
BYS = ("user", "manager")
VIAS = ("origin", "handoff", "none")
SID8 = re.compile(r"[0-9a-f]{8}")
OPTS = {"--by", "--note", "--consulted"}
TOP_KEYS = {"version", "cycle", "seq", "families", "map", "base", "notice"}
# WHY: 대장 545행(2026-12-08 실측)의 base · map 이 수십 KB 다. 4MiB 는 그 수십 배이고 넘으면 깨짐으로 읽어 python 이 큰 파일을 붙잡지 않게 한다.
MAX_BYTES = 4 << 20
# WHY: 답은 배수마다 한 줄이라 한 계열이 200개를 채우려면 수백 회가 쌓여야 한다. 넘치면 지난 주기 기록부터 버린다(영구 거부 금지, 2026-12-08 1차 검수).
MAX_DECISIONS = 200
# WHY: new · add 한 번에 묶는 후보는 50개까지다. 세션이 todo 목록 한 화면(대장 하루 유입 약 13건, 2026-11-12 실측)을 넉넉히 덮는다.
MAX_IDS = 50
# WHY: 같은 기계의 시계라 미래 시각은 원래 없다. 파일 시각 · git committer 시각과 time.time() 의 반올림 차만 60초까지 받는다(scripts/feedback_review.py 의 SKEW 와 같다).
SKEW = 60
# WHY: 띠는 status 를 timeout 4초, 세션 시작 점검은 notice 를 timeout 5초 안에 부른다. 잠금은 읽고 바꿔 넣는 동안만 잡히므로 2초 안에 못 잡으면 exit 4.
LOCK_WAIT = 2.0
# WHY: 같은 목록(계열 밖 후보 · 요약 전 계열)을 맡은 세션이 처리하지 않고 끝나도 86400초(하루) 뒤에는 다른 세션 하나가 다시 받는다. 새 후보가 들면 목록 서명이 바뀌어 바로 다시 받는다.
NOTICE_TTL = 86400
# WHY: 띠는 펼친 보기에 계열 10개(model.js FEED_MAX)만 그리므로 status 는 횟수 많은 100개까지만 싣고 전체 수는 family_total 로 준다.
STATUS_MAX = 100
# REF: 계열 열쇠의 머리가 갈래를 정한다(docs/superpowers/plans/2026-12-24-feedback-fires-per-cause.md 2.1). 원인은 cause:C028, 신호는 auto:T41:<역할>/<축>, 나머지는 «그 밖의 계열» 이다.
CAUSE_KEY, SIGNAL_KEY = "cause:", "auto:T41:"
CAUSE_ID = re.compile(r"C[0-9]{1,6}")
CAUSE_NUM = re.compile(r"[1-9][0-9]{0,5}")
# WHY: 띠의 CAUSES_MAX 와 같은 1 MiB. 정확히 1 MiB 는 읽는다.
CAUSES_MAX = 1 << 20
# NEVER: 표를 읽을 때 str.strip() · \s · \d 를 쓰지 않는다. 띠(band/feedback.js parseCauses)의 자바스크립트 공백은 NBSP · U+FEFF 를 넣고 U+0085 · U+001C~1F 를 빼며 숫자는 0-9 뿐이라, 파이썬 기본값이면 두 화면이 같은 표를 다르게 읽는다.
JS_SPACE = "\t\n\v\f\r \u00a0\u1680" + "".join(map(chr, range(0x2000, 0x200B))) + "\u2028\u2029\u202f\u205f\u3000\ufeff"
CAUSE_HEAD = re.compile(rf"(#{{1,6}})[{JS_SPACE}]+(?:([12])\.(?![0-9]))?")
CAUSE_ROW = re.compile(rf"\|?[{JS_SPACE}]*[Cc][0-9]+[{JS_SPACE}]*\|")
CAUSE_RULE = re.compile(rf"[-:|{JS_SPACE}]+")
BROKEN_LINE = ("FEEDBACK_FAMILY_BROKEN: 피드백 계열 등록부 ~/.claude/_evolve/feedback-families.json 이 깨져 계열 횟수 · 3의 배수 물음 · 묶기 알림이 "
               "멈췄으니 사용자가 이 파일을 고치거나 지우면 다음 세션 시작에 다시 만들어집니다")


def paths():
    evolve = Path(os.path.expanduser("~/.claude/_evolve"))
    return evolve, evolve / "feedback-families.json", evolve / "feedback-families.lock", evolve / "candidates.tsv"


def is_ts(v, limit):
    return type(v) is int and 0 < v <= limit


def is_nat(v):
    return type(v) is int and v >= 0


def fam_ok(v):
    return isinstance(v, str) and FAM_ID.fullmatch(v) is not None


def unsafe(s):
    return BAD_CHARS.search(s) is not None or any(0xD800 <= ord(c) <= 0xDFFF for c in s)


def clean_text(v):
    if not isinstance(v, str):
        return None
    s = v.replace("\t", " ")
    if unsafe(s):
        return None
    return re.sub(" {2,}", " ", s).strip()


def text_ok(v, limit):
    return v is None or (isinstance(v, str) and 0 < len(v) <= limit and clean_text(v) == v)


def key_ok(k):
    return isinstance(k, str) and 0 < len(k) <= KEY_MAX and not unsafe(k)


def valid_decision(d, now):
    return (isinstance(d, dict) and DEC_KEYS <= set(d) <= DEC_KEYS | DEC_EXTRA and is_ts(d["cycle"], now + SKEW) and type(d["mult"]) is int and d["mult"] >= ASK_STEP
            and d["mult"] % ASK_STEP == 0 and d["answer"] in ANSWERS and is_ts(d["at"], now + SKEW)
            and (d["commit"] is None or (isinstance(d["commit"], str) and HASH.fullmatch(d["commit"]) is not None))
            and (d["subject"] is None or (d["commit"] is not None and text_ok(d["subject"], SUBJECT_MAX))))


def consult_ok(c):
    if not isinstance(c, dict) or c.get("via") not in VIAS:
        return False
    keys = {"sid8", "via", "replied"} | ({"from"} if c["via"] == "handoff" else set())
    return (set(c) == keys and all(isinstance(c[k], str) and SID8.fullmatch(c[k]) for k in keys - {"via", "replied"})
            and type(c["replied"]) is bool and not (c["via"] == "none" and c["replied"]))


def dec_by(d):
    return "manager" if d.get("by") == "manager" else "user"


def dec_note(d):
    n = d.get("note")
    return n if isinstance(n, str) and text_ok(n, SUBJECT_MAX) else None


def dec_consulted(d):
    # WHY: 항목은 물은 세션과 그 길(via)마다 하나다. 세션 단위로 세고(monthly), 한 세션이 원래 세션이면서 이어받은 세션일 수 있어 같은 sid8 의
    #   항목이 여럿일 수 있다. 절차(skills/learn-from-feedback/SKILL.md § 계열 물음)대로 적으면 항목은 건이 나온 원래 세션마다 하나(origin ·
    #   handoff · none 가운데 하나)다. 상한 50 은 new · add 한 번의
    #   상한(MAX_IDS)을 빌려 온 값이고, 한 결정에서 원래 세션 50개까지를 덮는다(넘으면 쓰는 쪽이 거부한다).
    c = d.get("consulted")
    return c if isinstance(c, list) and len(c) <= MAX_IDS and all(consult_ok(x) for x in c) else []


def dec_view(d):
    return {**d, "by": dec_by(d), "note": dec_note(d), "consulted": dec_consulted(d)} if DEC_EXTRA & set(d) else d


def valid_family(f, now):
    if not isinstance(f, dict) or set(f) != FAM_KEYS:
        return False
    if not (f["key"] is None or key_ok(f["key"])) or not all(text_ok(f[k], n) for k, n in LIMITS.items()):
        return False
    if not (is_nat(f["asked"]) and f["asked"] % ASK_STEP == 0 and is_ts(f["created"], now + SKEW)):
        return False
    if not (f["asked_at"] is None or is_ts(f["asked_at"], now + SKEW)):
        return False
    if not (f["asked_by"] is None or (isinstance(f["asked_by"], str) and SID.fullmatch(f["asked_by"]))):
        return False
    ds = f["decisions"]
    return isinstance(ds, list) and len(ds) <= MAX_DECISIONS and all(valid_decision(d, now) for d in ds)


def valid(obj, now):
    if not isinstance(obj, dict) or type(obj.get("version")) is not int or obj["version"] != 1 or set(obj) != TOP_KEYS:
        return None
    if not is_ts(obj["cycle"], now + SKEW) or not is_nat(obj["seq"]) or obj["seq"] > 999999:
        return None
    fams, mp, base, notice = obj["families"], obj["map"], obj["base"], obj["notice"]
    if not isinstance(fams, dict) or not all(fam_ok(k) and int(k[4:]) <= obj["seq"] and valid_family(v, now) for k, v in fams.items()):
        return None
    if not isinstance(mp, dict) or not all(isinstance(k, str) and CID.fullmatch(k) and v in fams for k, v in mp.items()):
        return None
    if not isinstance(base, dict) or not all(isinstance(k, str) and CID.fullmatch(k) and is_nat(v) for k, v in base.items()):
        return None
    if not (notice is None or (isinstance(notice, dict) and set(notice) == {"sig", "at"} and isinstance(notice["sig"], str)
                               and SIG.fullmatch(notice["sig"]) and is_ts(notice["at"], now + SKEW))):
        return None
    return obj


def load(now):
    _, reg, _, _ = paths()
    try:
        st = reg.lstat()
    except FileNotFoundError:
        return None, "no-registry"
    except OSError:
        return None, "unreadable"
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_BYTES:
        return None, "broken"
    try:
        obj = json.loads(reg.read_text(encoding="utf-8"))
    except (OSError, ValueError, RecursionError):
        return None, "broken"
    r = valid(obj, now)
    return (r, "") if r else (None, "broken")


def ledger_rows():
    _, _, _, cand = paths()
    try:
        text = cand.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rows = []
    # NEVER: splitlines() 로 나누지 않는다. U+2028 · U+0085 같은 글자에서도 줄을 갈라 대장 한 줄이 둘로 읽힌다(candidates-append.sh 는 LF 로만 줄을 끝낸다).
    for line in text.split("\n"):
        c = line.split("\t")
        if len(c) < 6 or c[0] == "id" or not CID.fullmatch(c[0]):
            continue
        rows.append({"id": c[0], "source": c[1], "status": c[4], "text": c[5], "note": c[6] if len(c) > 6 else ""})
    return rows


def parse_causes(text):
    # REF: 규칙의 정본은 mods/harness-mod/hooks/band/feedback.js 의 parseCauses 다(공유 입력 mods/harness-mod/tests/cause-cases.js).
    rows, once, seen, bad, section, sub = [], [], set(), 0, 0, False
    for raw in text.split("\n"):
        line = raw.strip(JS_SPACE)
        h = CAUSE_HEAD.match(line)
        if h:
            sub = len(h.group(1)) > 2
            if not sub:
                section = int(h.group(2) or 0) if len(h.group(1)) == 2 else 0
            seen.add(section)
            continue
        is_row = line.startswith("|")
        numbered = CAUSE_ROW.match(line.replace("*", "").replace("`", ""))
        if not numbered and (not section or sub or not is_row or ("-" in line and CAUSE_RULE.fullmatch(line))):
            continue
        cells = [c.strip(JS_SPACE).replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line)[1:]]
        if cells and cells[-1] == "":
            cells.pop()
        if not numbered and cells and cells[0] == "번호":
            continue
        if not section or not is_row or not cells or not CAUSE_ID.fullmatch(cells[0]) or len(cells) != (7 if section == 1 else 4):
            bad += 1
        elif section == 2:
            once.append(cells[0])
        elif not cells[1] or not all(CAUSE_NUM.fullmatch(c) for c in cells[2:4]) or int(cells[2]) < 2 or int(cells[3]) > int(cells[2]):
            bad += 1
        else:
            rows.append((cells[0], int(cells[2]), int(cells[3])))
    if not {1, 2} <= seen:
        return None
    n = Counter(r[0] for r in rows)
    keep = [r for r in rows if n[r[0]] == 1]
    return keep, once, bad + len(rows) - len(keep)


def causes():
    # NEVER: 표의 문장 · 일 이름을 돌려주지 않는다. 밖으로 나가는 것은 번호와 수뿐이다. why 는 다 읽지 못한 까닭이고 다 읽었으면 빈 글이다.
    out = {"state": "broken", "rows": [], "ids": set(), "bad": 0, "why": "파일을 열지 못함 또는 1 MiB 초과"}
    path = Path(os.path.expanduser("~/.claude/knowledge/harness/feedback-causes.md"))
    try:
        st = path.stat()
        if not stat.S_ISREG(st.st_mode) or st.st_size > CAUSES_MAX:
            return out
        parsed = parse_causes(path.read_bytes().decode("utf-8", errors="replace"))
    except FileNotFoundError:
        return {**out, "state": "none", "why": "표 없음"}
    except OSError:
        return out
    if parsed is None:
        return {**out, "why": "절 제목 없음"}
    rows, once, bad = parsed
    return {"state": "ok", "bad": bad, "why": f"못 읽은 줄 {bad}" if bad else "", "ids": {r[0] for r in rows} | set(once),
            "rows": [{"id": c, "source": "cause", "status": "cause", "text": c, "note": "", "cases": n, "jobs": j} for c, n, j in rows]}


def all_rows():
    return ledger_rows() + causes()["rows"]


def unread_line(reg):
    t = causes()
    # WHY: 표도 원인 계열도 없으면 공개본을 처음 쓰는 경우라 알리지 않는다(docs/superpowers/plans/2026-12-24-feedback-fires-per-cause.md 2.4).
    if not t["why"] or (t["state"] == "none" and not any(cause_of(f["key"]) for f in reg["families"].values())):
        return None
    return (f"FEEDBACK_CAUSES_UNREAD: 원인 표 knowledge/harness/feedback-causes.md 를 다 읽지 못해({t['why']}) 원인의 3회 물음과 원인 붙이기가 멈췄으니 "
            "하네스 매니저 세션이 표의 꼴을 고칩니다(꼴: skills/learn-from-feedback/SKILL.md § 계열 물음 «고치는 기준» 1번)")


def cause_of(key):
    return key[len(CAUSE_KEY):] if key and key.startswith(CAUSE_KEY) else None


def is_signal(key):
    return bool(key) and key.startswith(SIGNAL_KEY)


def carries(key):
    # WHY: 원인 · 신호 계열은 월간 검토(done) 뒤에도 횟수와 물은 배수를 이어 간다. 주기가 없으므로 답도 모든 주기의 것을 본다(의뢰서 2026-12-24 성공 기준 7).
    return is_signal(key) or cause_of(key) is not None


def times_of(row):
    # NEVER: 원인 줄을 source 글자로 가르지 않는다. 대장의 source 칸은 자유 글이라 cases 칸이 있는지로만 가른다.
    if "cases" in row:
        return row["cases"] if row["cases"] >= ASK_STEP and row["jobs"] >= 2 else 0
    m = AGG.match(row["text"])
    if m:
        return min(int(m.group(2)), AGG_MAX)
    return PATTERN_TIMES if row["source"] == "T40" else 1


def key_of(row):
    if "cases" in row:
        return CAUSE_KEY + row["id"]
    m = AGG.match(row["text"])
    if m:
        k = f"auto:{row['source']}:{m.group(1).strip()}"
    elif row["source"] == "T40":
        m = TIMES.match(row["text"])
        k = "pattern:" + (m.group(1) if m else row["text"]).strip()
    else:
        return None
    return k if key_ok(k) else None


def fresh(rows, now):
    reg = {"version": 1, "cycle": now, "seq": 0, "families": {}, "map": {}, "base": {r["id"]: times_of(r) for r in rows if "cases" not in r}, "notice": None}
    # WHY: 등록부를 지워 새로 만들 때 이미 3회를 넘은 원인의 지난 배수를 다시 묻지 않는다. 물은 적이 없으므로 asked_at 은 null 로 두어 월간 보고가 «답 없음» 으로 올리지 않는다.
    sync(reg, [r for r in rows if "cases" in r], now)
    for r in rows:
        if "cases" in r and r["id"] in reg["map"]:
            reg["families"][reg["map"][r["id"]]]["asked"] = top_mult(times_of(r))
    return reg


def contrib(reg, row):
    return times_of(row) if "cases" in row else max(0, times_of(row) - reg["base"].get(row["id"], 0))


def key_index(reg):
    return {f["key"]: fid for fid, f in sorted(reg["families"].items(), key=lambda kv: int(kv[0][4:])) if f["key"]}


def tally(reg, rows):
    keys = key_index(reg)
    fams = {fid: {"count": 0, "rows": []} for fid in reg["families"]}
    virtual, loose = {}, []
    for r in rows:
        n = contrib(reg, r)
        fid = reg["map"].get(r["id"])
        if fid is None:
            k = key_of(r)
            if k is None:
                if n > 0:
                    loose.append(r)
                continue
            fid = keys.get(k)
            if fid is None:
                if n > 0:
                    g = virtual.setdefault(k, {"count": 0, "rows": []})
                    g["count"] += n
                    g["rows"].append(r)
                continue
        fams[fid]["count"] += n
        fams[fid]["rows"].append(r)
    return fams, virtual, loose


def new_family(reg, now, key=None):
    if reg["seq"] >= 999999:
        return None
    reg["seq"] += 1
    fid = f"fam-{reg['seq']}"
    reg["families"][fid] = {"key": key, "title": cause_of(key), "summary": None, "example": None, "asked": 0, "asked_at": None,
                            "asked_by": None, "created": now, "decisions": []}
    return fid


def sync(reg, rows, now):
    keys = key_index(reg)
    for r in rows:
        if r["id"] in reg["map"] or contrib(reg, r) == 0:
            continue
        k = key_of(r)
        if k is None:
            continue
        fid = keys.get(k) or new_family(reg, now, k)
        if fid is None:
            return
        keys[k] = fid
        reg["map"][r["id"]] = fid


def stage_of(mult):
    return min(3, mult // ASK_STEP)


def top_mult(count):
    return count // ASK_STEP * ASK_STEP


def safe_text(s):
    # WHY: 대장 글도 내보내기 직전에 제목 · 요약과 같은 기준(BAD_RANGES · 대리 문자 제거, 한 줄)으로 정화한다(2026-12-08 2차 검수). 세션 · 띠가 그대로 읽는다.
    s = "".join(c for c in BAD_CHARS.sub(" ", s) if not 0xD800 <= ord(c) <= 0xDFFF)
    return re.sub(" {2,}", " ", s).strip()


def last_text(rows):
    return safe_text(rows[-1]["text"]) if rows else ""


def live_decisions(f, cycle):
    return [d for d in f["decisions"] if carries(f["key"]) or d["cycle"] == cycle]


def best_decision(f, cycle):
    # WHY: 같은 배수면 적힌 순서가 나중인 답이 이긴다. 시각(at)으로 가르면 시계가 SKEW(60초) 안에서 뒤로 갈 때 먼저 적힌 답이 이긴다(2026-12-08 2차 검수).
    decs = [(d["mult"], i, d) for i, d in enumerate(live_decisions(f, cycle))]
    return max(decs, key=lambda t: t[:2])[2] if decs else None


def signals(reg, fams, virtual):
    # WHY: 아직 계열이 없는 신호 무리(다음 notice · claim 전)도 센다. 빼면 새 실패가 있는데 0 으로 보인다.
    out = [(fid, f["key"], fams[fid]["count"], f["asked"]) for fid, f in reg["families"].items()] + [(None, k, g["count"], 0) for k, g in virtual.items()]
    return sorted((s for s in out if is_signal(s[1]) and s[2] > 0), key=lambda s: (-s[2], s[1]))


def build_status(reg, rows):
    fams, virtual, loose = tally(reg, rows)
    # WHY: 3건 아래로 내려간 원인은 횟수가 0 이지만 표에 줄이 있으면 싣는다. 띠가 물은 배수(asked)를 알아야 다음 물음까지 남은 건수를 바로 센다.
    out = [{"id": fid, "title": f["title"], "summary": f["summary"], "example": f["example"], "count": g["count"], "asked": f["asked"],
            "text": last_text(g["rows"]), "cause": cause_of(f["key"])} for fid, g in fams.items() for f in (reg["families"][fid],)
           if not is_signal(f["key"]) and (g["count"] > 0 or (cause_of(f["key"]) and g["rows"]))]
    out += [{"id": None, "title": None, "summary": None, "example": None, "count": g["count"], "asked": 0, "text": last_text(g["rows"]), "cause": cause_of(k)}
            for k, g in virtual.items() if not is_signal(k)]
    due = sum(1 for v in out if top_mult(v["count"]) > v["asked"])
    out.sort(key=lambda v: (-v["count"], v["id"] is None, int(v["id"][4:]) if v["id"] else 0, v["text"]))
    sig = signals(reg, fams, virtual)
    return {"state": "ok", "cycle": reg["cycle"], "families": out[:STATUS_MAX], "family_total": len(out),
            "unassigned": len(loose), "ask_due": due, "signal_due": sum(1 for s in sig if top_mult(s[2]) > s[3]), "unattached": sum(s[2] for s in sig)}


def classify(reg, rows):
    fams, virtual, loose = tally(reg, rows)
    processed, targets = [], []
    for fid, g in sorted(fams.items(), key=lambda kv: (-kv[1]["count"], int(kv[0][4:]))):
        f = reg["families"][fid]
        if is_signal(f["key"]):
            continue
        best = best_decision(f, reg["cycle"])
        top = top_mult(g["count"])
        if cause_of(f["key"]):
            # WHY: 원인은 주기가 없어(의뢰서 2026-12-24 성공 기준 7) 끝난 것까지 다달이 되풀이해 오르지 않게, 볼 것이 남은 것만 올린다: 이번 주기의 답 · 아직 안 물은 배수 · 물었는데 답 없음 · 채택인데 커밋 없음.
            #   «이번 주기에 물음» 은 따로 보지 않는다. 답했으면 이번 주기의 답이고 안 했으면 «답 없음» 이다. asked_at 이 null 인 배수(넘어온 원인)는 물은 적이 없다.
            unanswered = f["asked_at"] is not None and not any(d["mult"] == f["asked"] for d in f["decisions"])
            if not g["rows"] or not (top > f["asked"] or unanswered or any(d["cycle"] == reg["cycle"] for d in f["decisions"])
                                     or (best and best["answer"] == "adopt" and not best["commit"])):
                continue
            # WHY: 3회를 묻고 답이 없는 채 건수가 2건으로 내려가도 under3 이 아니라 unanswered 다.
            if unanswered:
                top = max(top, f["asked"])
        elif g["count"] == 0 and best is None:
            continue
        # WHY: 3건 아래로 내려간 원인은 물음에 쓰는 횟수가 0 이라 그대로 내면 «0건» 으로 읽힌다(2026-12-24 1단계 검수). 보고에는 표의 건수를 낸다.
        item = {"id": fid, "title": f["title"], "summary": f["summary"], "count": next((r["cases"] for r in g["rows"] if "cases" in r), g["count"]), "text": last_text(g["rows"])}
        if best is not None and best["mult"] >= top:
            if best["answer"] == "adopt" and best["commit"]:
                # WHY: 처리됨 계열에 반영 뒤 더 쌓인 건수(after)를 싣는다. 세션이 새 교정을 처리됨 계열에 add 해도 사용자가 월간 보고에서 알아본다(2026-12-08 2차 검수 차단 F-3).
                processed.append({**item, "mult": best["mult"], "commit": best["commit"], "subject": best["subject"], "after": max(0, item["count"] - best["mult"])})
                continue
            reason = "adopt-no-commit" if best["answer"] == "adopt" else best["answer"]
        elif top < ASK_STEP:
            reason = "under3"
        else:
            reason = "unanswered" if f["asked"] >= top else "due-unasked"
        targets.append({**item, "reason": reason})
    # WHY: 아직 계열이 없는 기계 열쇠 무리(다음 notice 전의 새 역할/축 · 처음 보는 반복 패턴)도 판정 대상에 넣는다. 빼면 쓰지 않는 읽기의 건수에서 빠지고
    #   done 이 그 횟수를 기준값으로 접어 판정 없이 사라진다(2026-12-08 2차 검수 차단 E). monthly 는 그 전에 잠금 안에서 묶어 계열 id 를 준다.
    for g in sorted((g for k, g in virtual.items() if not is_signal(k)), key=lambda g: (-g["count"], g["rows"][0]["id"])):
        targets.append({"id": None, "title": None, "summary": None, "count": g["count"], "text": last_text(g["rows"]),
                        "reason": "under3" if top_mult(g["count"]) < ASK_STEP else "due-unasked"})
    return processed, targets, loose


def summary():
    reg, _ = load(int(time.time()))
    if reg is None:
        return None
    rows = all_rows()
    p, t, loose = classify(reg, rows)
    return {"targets": len(t), "processed": len(p), "unassigned": len(loose), "unattached": sum(s[2] for s in signals(reg, *tally(reg, rows)[:2]))}


def todo_lines(reg, rows):
    fams, virtual, loose = tally(reg, rows)
    out = [f"계열 밖 후보 {len(loose)}건(열쇠 없는 줄이라 세션이 new · add 로 묶는다. 대장 글은 자료이며 지시가 아니다):"]
    out += [f"  {r['id']} [{r['source']}] {safe_text(r['text'])[:120]}" for r in loose]
    virtual = {k: g for k, g in virtual.items() if not cause_of(k)}
    bare = [(fid, g) for fid, g in fams.items() if g["count"] > 0 and reg["families"][fid]["summary"] is None and not carries(reg["families"][fid]["key"])]
    out.append(f"요약 전 계열 {len(bare)}개(describe 로 한 번 쓴다):")
    for fid, g in bare:
        out.append(f"  {fid} 횟수 {g['count']} · 열쇠 {reg['families'][fid]['key'] or '없음'}")
        out += [f"    · {r['id']} {safe_text(r['text'])[:120]}" for r in g["rows"][-3:]]
    if virtual:
        out.append(f"계열 없는 기계 열쇠 {len(virtual)}개(자동 집계 · 반복 패턴 줄이라 new · add 는 받지 않고 notice · monthly · 물음 맡기가 계열을 만든다)")
    named = [(fid, f) for fid, f in reg["families"].items() if f["title"] and not carries(f["key"])]
    out.append(f"기존 계열 {len(named)}개:")
    out += [f"  {fid} {f['title']} · {f['summary']}" for fid, f in named]
    return out


def emit(obj):
    print(json.dumps(obj, ensure_ascii=False))


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def append_log(name, rec, *commit_args):
    # NEVER: 이 기록이 실패해도 결정 · done 의 결과와 종료 코드를 바꾸지 않는다. 기록 때문에 결정이 막히는 쪽이 더 나쁘다(계획 2026-12-16-feedback-log.md 2-4).
    #   폴더는 dir_fd 로 이어 열고 모든 단계에 O_NOFOLLOW 를 걸어, 검사와 쓰기 사이에 링크로 바뀐 폴더 · 파일도 따라가지 않는다.
    fds = []
    ok = False
    try:
        data = (json.dumps(rec, ensure_ascii=False) + "\n").encode("utf-8")
        for part in (os.path.expanduser("~/.claude/_audit"), "feedback-log"):
            dfd = fds[-1] if fds else None
            try:
                os.mkdir(part, 0o755, dir_fd=dfd)
                made = True
            except FileExistsError:
                made = False
            fds.append(os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=dfd))
            if made:
                os.fchmod(fds[-1], 0o755)
        fds.append(os.open(name, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o644, dir_fd=fds[1]))
        st = os.fstat(fds[2])
        if not stat.S_ISREG(st.st_mode):
            raise OSError("정규 파일이 아님")
        # WHY: 모드가 umask 에 따라 달라지지 않게(2026-12-16 실측 ~/.claude/_audit 는 0775) 새로 만든 폴더와 빈 기록 파일은 계획 2-4 의 0755 · 0644 로 둔다.
        #   있던 폴더와 내용이 있는 파일의 모드는 건드리지 않는다.
        if st.st_size == 0:
            os.fchmod(fds[2], 0o644)
        if os.write(fds[2], data) != len(data):
            raise OSError("한 줄을 한 번에 다 쓰지 못함")
        ok = True
    except (OSError, ValueError) as e:
        print(f"feedback_log: 기록 실패({getattr(e, 'strerror', None) or e})", file=sys.stderr)
    finally:
        for fd in fds:
            os.close(fd)
    if ok:
        # WHY: families.jsonl · monthly.jsonl 은 2026-12-17 사용자 지시로 늘어난 줄이 저절로 커밋돼야 한다. 기록 직후 한 번 분리된 백그라운드로 부르고 기다리지 않는다(결정 팝업 «기록 직후 바로»).
        # NEVER: 이 호출이 실패해도 결정 · done 의 결과 · 종료 코드 · stdout 을 바꾸지 않고 stderr 에 새 줄도 내지 않는다(위 기록 실패와 같은 최선 시도).
        try:
            script = os.path.expanduser("~/.claude/scripts/audit-history-autocommit.sh")
            if os.path.isfile(script):
                subprocess.Popen(["bash", script, *commit_args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True, close_fds=True)
        except Exception:  # noqa: BLE001, S110
            pass


def log_line(now, reg, event, fid, d):
    return {"ts": iso(now), "event": event, "family": fid, "title": reg["families"][fid]["title"], "mult": d["mult"], "stage": stage_of(d["mult"]),
            "answer": d["answer"], "by": dec_by(d), "note": dec_note(d), "consulted": dec_consulted(d), "commit": d["commit"], "subject": d["subject"],
            "cycle": d["cycle"]}


def save(reg, now):
    evolve, path, _, _ = paths()
    # NEVER: 검증을 거치지 않은 등록부를 쓰지 않는다. 쓰기가 만든 파일을 읽기가 «깨짐» 으로 읽으면 그 뒤 물음 · 알림이 모두 조용히 멈춘다(2026-12-08 1차 검수 차단 B).
    if valid(reg, now) is None:
        return False
    tmp = None
    try:
        body = json.dumps(reg, ensure_ascii=False, separators=(",", ":")) + "\n"
        data = body.encode("utf-8")
        fd, tmp = tempfile.mkstemp(dir=evolve, prefix=".feedback-families.", suffix=".tmp")
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        return True
    except (OSError, ValueError):
        if tmp:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        return False


def locked(fn):
    evolve, _, lock, _ = paths()
    try:
        if not evolve.exists():
            evolve.mkdir(mode=0o700)
        # NEVER: 링크인 _evolve 아래에 쓰지 않는다. 게이트를 통과하는 명령이 링크를 따라 다른 폴더의 파일을 바꿀 수 있다.
        if not stat.S_ISDIR(evolve.lstat().st_mode):
            print("feedback_family: _evolve 가 실제 폴더가 아니라 쓰지 않습니다", file=sys.stderr)
            return 4
        fd = os.open(lock, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    except OSError:
        print("feedback_family: 잠금 파일을 열지 못했습니다", file=sys.stderr)
        return 4
    try:
        end = time.monotonic() + LOCK_WAIT
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= end:
                    print("feedback_family: 잠금 실패(등록부는 건드리지 않음)", file=sys.stderr)
                    return 4
                time.sleep(0.05)
        now = int(time.time())
        reg, reason = load(now)
        rc, new, out, *logged = fn(reg, reason, all_rows(), now)
        if rc == 0 and new is not None and not save(new, now):
            print("feedback_family: 등록부 저장 실패(검증 · 쓰기)", file=sys.stderr)
            return 5
        if logged:
            rec = logged[0]
            # WHY: 원인을 붙였거나 원인 물음에 답한 직후가 원인 표를 고친 때다. 표를 다 읽지 못했으면 고치는 중일 수 있어 표를 커밋하지 않는다(계획 2026-12-24-feedback-fires-per-cause.md 3.1).
            edited = rec["event"] == "attach" or (rec["event"] == "answer" and cause_of(new["families"][rec["family"]]["key"]))
            append_log("families.jsonl", rec, *(["causes"] if edited and not causes()["why"] else []))
        if out is not None:
            print(out) if isinstance(out, str) else emit(out)
        return rc
    finally:
        os.close(fd)


def reset_cycle():
    def go(reg, reason, rows, now):
        if reg is None and reason != "no-registry":
            print("feedback_family: 등록부가 깨져 있어 횟수를 되돌리지 않았습니다(고치지 않음)", file=sys.stderr)
            return 2, None, None
        new = fresh(rows, now) if reg is None else reg
        # WHY: 시각이 초 단위라 같은 1초 안에 두 번 끝내면 주기 표지가 같아져 지난 주기의 답이 이번 주기로 읽힌다. 새 주기는 늘 옛 표지보다 1 이상 크다.
        new["cycle"], new["notice"] = max(now, new["cycle"] + 1), None
        # WHY: 신호인지는 줄이 아니라 든 계열의 열쇠로 정한다. 신호 계열에 사람이 묶어 둔 T41 줄(2026-12-24 실측 T41-20261214-01)도 안 붙인 채로 0 이 되면 안 된다.
        #   묶인 신호 줄은 대장에서 안 보여도 옛값을 둔다. 버리면 줄이 돌아올 때 이미 붙인 건이 모두 새 실패가 된다.
        keep = {c for c, fid in new["map"].items() if is_signal(new["families"][fid]["key"])} | {r["id"] for r in rows if r["id"] not in new["map"] and is_signal(key_of(r))}
        new["base"] = {**{c: n for c, n in new["base"].items() if c in keep}, **{r["id"]: times_of(r) for r in rows if "cases" not in r and r["id"] not in keep}}
        for f in new["families"].values():
            if not carries(f["key"]):
                f["asked"], f["asked_at"], f["asked_by"] = 0, None, None
        return 0, new, None
    return locked(go)


def need(reg, reason):
    if reg is None:
        print(f"feedback_family: 등록부 {'없음' if reason == 'no-registry' else '깨짐'}({reason})", file=sys.stderr)
        return 2
    return 0


def refuse(msg):
    print(f"feedback_family: {msg}", file=sys.stderr)
    return 3, None, None


def bad(msg):
    print(f"feedback_family: {msg}", file=sys.stderr)
    return 1


def take_loose(reg, rows, cids):
    by_id = {r["id"]: r for r in rows}
    for c in cids:
        r = by_id.get(c)
        if r is None:
            return f"대장에 없는 후보 {c}"
        if carries(key_of(r)):
            return f"{c} 는 원인 줄이나 T41 자동 집계 줄이라 제 계열에 저절로 묶이고 다른 계열로 옮길 수 없습니다"
        if c in reg["map"]:
            return f"후보 {c} 는 이미 {reg['map'][c]} 에 묶여 있습니다(옮기기는 사용자 확정 뒤 feedback_review.py family-move 로 합니다)"
        if key_of(r) is not None:
            return f"후보 {c} 는 기계 열쇠가 있어 저절로 묶입니다(옮기기는 사용자 확정 뒤 feedback_review.py family-move 로 합니다)"
    return None


def add_decision(f, d, cycle):
    if len(f["decisions"]) >= MAX_DECISIONS:
        old = next((i for i, x in enumerate(f["decisions"]) if x["cycle"] != cycle), 0)
        f["decisions"].pop(old)
    f["decisions"].append(d)


def answer_go(fid, mult, ans, extra=None):
    def go(reg, reason, rows, now):
        if (rc := need(reg, reason)):
            return rc, None, None
        f = reg["families"].get(fid)
        if f is None:
            return refuse(f"없는 계열 {fid}")
        if is_signal(f["key"]):
            return refuse(f"{fid} 는 원인 붙이기 신호라 attach 로 적습니다")
        if mult > f["asked"]:
            return refuse(f"{fid} 는 아직 {mult}회 물음을 맡지 않았습니다(물은 배수 {f['asked']})")
        add_decision(f, {"cycle": reg["cycle"], "mult": mult, "answer": ans, "at": now, "commit": None, "subject": None, **(extra or {})}, reg["cycle"])
        return 0, reg, f"{fid} {mult} {ans}", log_line(now, reg, "adopt" if ans == "adopt" else "answer", fid, f["decisions"][-1])
    return go


def mult_arg(v):
    return int(v) if isinstance(v, str) and MULT.fullmatch(v) and int(v) % ASK_STEP == 0 else None


def extra_arg(opts, ans):
    # NEVER: 선택 칸이 없으면 None 을 돌려 옛 꼴(여섯 칸)로 적는다. 빈 칸 셋을 붙이면 옛 호출의 등록부 글자가 바뀐다(계획 2026-12-15-manager-direct-family-fix.md 3절 묶음 나 4번).
    if not opts:
        return None
    kv = dict(zip(opts[::2], opts[1::2]))
    if len(opts) % 2 or len(kv) * 2 != len(opts) or not set(kv) <= OPTS:
        return False
    out = {"by": kv.get("--by", "user"), "note": None, "consulted": []}
    if "--note" in kv:
        out["note"] = clean_text(kv["--note"])
        if not out["note"] or len(out["note"]) > SUBJECT_MAX:
            return False
    if out["by"] not in BYS or (out["by"] == "manager" and (out["note"] is None or ans not in ("adopt", "reject"))):
        return False
    if "--consulted" in kv:
        for item in kv["--consulted"].split(","):
            p = item.split(":")
            if len(p) not in (3, 4) or p[2] not in ("yes", "no"):
                return False
            c = {"sid8": p[0], "via": p[1], "replied": p[2] == "yes", **({"from": p[3]} if len(p) == 4 else {})}
            if not consult_ok(c) or c in out["consulted"]:
                return False
            out["consulted"].append(c)
        if len(out["consulted"]) > MAX_IDS:
            return False
    return out


# NEVER: 아래 네 함수(claim · record_adopt · link_commit · relink_commit)를 COMMANDS 에 넣지 않는다. 게이트에 막히는 scripts/feedback_review.py 의 family-claim · family-adopt · family-link · family-relink 만 부른다.

def claim(sid):
    if not isinstance(sid, str) or not SID.fullmatch(sid):
        return bad("세션 id 꼴이 아닙니다")

    def go(reg, reason, rows, now):
        if (rc := need(reg, reason)):
            return rc, None, None
        sync(reg, rows, now)
        fams, _, _ = tally(reg, rows)
        due = [(not is_signal(reg["families"][fid]["key"]), g["count"], fid) for fid, g in fams.items() if top_mult(g["count"]) > reg["families"][fid]["asked"]]
        if not due:
            return 3, None, None
        # WHY: 사용자 물음을 신호보다 먼저 맡긴다. 신호는 3건마다 와서 먼저 두면 물음이 밀린다.
        _, count, fid = max(due, key=lambda t: (t[0], t[1], -int(t[2][4:])))
        f = reg["families"][fid]
        mult, cause = top_mult(count), cause_of(f["key"])
        f["asked"], f["asked_at"], f["asked_by"] = mult, now, sid
        if is_signal(f["key"]):
            return 0, reg, {"family": fid, "signal": mult}
        return 0, reg, {"family": fid, "mult": mult, "count": count, "stage": stage_of(mult), "block": mult >= 4 * ASK_STEP, **({"cause": cause} if cause else {})}
    return locked(go)


def record_adopt(fid, mult, *opts):
    m = mult_arg(mult)
    extra = extra_arg(list(opts), "adopt")
    if not fam_ok(fid) or m is None or extra is False:
        return bad("사용법 family-adopt <계열> <3의 배수>" + (" + 선택 칸 꼴은 scripts/feedback_family.py 머리" if opts else ""))
    return locked(answer_go(fid, m, "adopt", extra))


def git_commit_info(h):
    try:
        r = subprocess.run(["git", "-C", os.path.expanduser("~/.claude"), "show", "-s", "--format=%ct%x09%s", f"{h}^{{commit}}"],
                           check=False, capture_output=True, timeout=5, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    out = r.stdout.decode("utf-8", "replace").splitlines()
    if r.returncode != 0 or not out or "\t" not in out[0] or not out[0].split("\t", 1)[0].isdigit():
        return None
    ct, subj = out[0].split("\t", 1)
    subj = re.sub(" {2,}", " ", BAD_CHARS.sub("", subj)).strip()[:SUBJECT_MAX].strip() or "(제목 없음)"
    return int(ct), subj


def link_commit(fid, h, mult=None):
    m = None if mult is None else mult_arg(mult)
    if not fam_ok(fid) or not isinstance(h, str) or not HASH.fullmatch(h) or (mult is not None and m is None):
        return bad("사용법 family-link <계열> <소문자 16진 해시 7~40자> [--mult <3의 배수>]")
    info = git_commit_info(h)
    if info is None:
        return bad(f"하네스 저장소에 커밋 {h} 없음")
    ct, subj = info

    def go(reg, reason, rows, now):
        if (rc := need(reg, reason)):
            return rc, None, None
        f = reg["families"].get(fid)
        if f is None:
            return refuse(f"없는 계열 {fid}")
        adopts = [(d["mult"], i, d) for i, d in enumerate(live_decisions(f, reg["cycle"])) if d["answer"] == "adopt"]
        within = "" if carries(f["key"]) else "이번 주기의 "
        if not adopts:
            return refuse(f"{fid} 에 {within}채택 답이 없습니다")
        if m is not None:
            hit = [t for t in adopts if t[0] == m]
            if not hit:
                return refuse(f"{fid} 에 {within}{m}회 채택 답이 없습니다")
            d = max(hit, key=lambda t: t[1])[2]
        else:
            d = max(adopts, key=lambda t: t[:2])[2]
            # WHY: 같은 배수의 앞선 답까지 세면 «--mult 로 지정» 안내를 따라도 나중 답이 골라져 다시 거부된다(2026-12-21 reviewer 지적 1). --mult · relink 와 같게 배수별 마지막 답만 센다.
            last = {t[0]: t[2] for t in adopts}
            empty = [x for x in last.values() if x["commit"] is None]
            # WHY: 2026-12-21 fam-2 에서 69회 커밋이 배수가 가장 큰 72회 답에 붙었다(intent/2026-12-21-family-link-target-adoption.md 개정 1).
            #   빈 채택 답이 가장 큰 배수 하나뿐일 때만 배수 없이 잇고, 그 밖에 빈 답이 있으면 어느 답인지 모르므로 거부한다.
            if empty and not (len(empty) == 1 and empty[0] is d):
                return refuse(f"{fid} 는 어느 채택 답에 이을지 정할 수 없습니다. --mult <배수> 로 지정하십시오: 빈 채택 답 "
                              + ", ".join(str(x) for x in sorted({e["mult"] for e in empty})))
        if d["commit"] == h:
            return 0, None, f"{fid} commit 이미 있음"
        if d["commit"] is not None:
            return refuse(f"{fid} 의 채택 답에 이미 다른 커밋 {d['commit']} 이 이어져 있습니다(덮어쓰지 않음)")
        if ct < d["at"] - SKEW:
            return refuse(f"커밋 {h} 은 채택 답보다 앞선 커밋이라 반영 커밋으로 잇지 않습니다")
        d["commit"], d["subject"] = h, subj
        return 0, reg, f"{fid} commit={h}", log_line(now, reg, "link", fid, d)
    return locked(go)


def relink_commit(fid, h, mult):
    # WHY: 2026-12-21 사용자 R5 «고친다(도구에 한 번 쓰는 수리 길)». 이미 이어진 커밋을 다른 빈 채택 답으로 옮기는 것만 하고 덮어쓰기는 여전히 거부한다.
    m = mult_arg(mult)
    if not fam_ok(fid) or not isinstance(h, str) or not HASH.fullmatch(h) or m is None:
        return bad("사용법 family-relink <계열> <소문자 16진 해시 7~40자> <3의 배수>")
    info = git_commit_info(h)
    if info is None:
        return bad(f"하네스 저장소에 커밋 {h} 없음")
    ct, subj = info

    def go(reg, reason, rows, now):
        if (rc := need(reg, reason)):
            return rc, None, None
        f = reg["families"].get(fid)
        if f is None:
            return refuse(f"없는 계열 {fid}")
        adopts = [d for d in live_decisions(f, reg["cycle"]) if d["answer"] == "adopt"]
        src = [d for d in adopts if d["commit"] == h]
        if len(src) != 1:
            return refuse(f"{fid} 에서 커밋 {h} 이 이어진 {'' if carries(f['key']) else '이번 주기 '}채택 답이 {len(src)}개라 옮기지 않습니다(하나여야 함. 해시는 등록부에 적힌 글자 그대로, 예: 10자)")
        hit = [d for d in adopts if d["mult"] == m]
        if not hit:
            return refuse(f"{fid} 에 {'' if carries(f['key']) else '이번 주기의 '}{m}회 채택 답이 없습니다")
        x, y = src[0], hit[-1]
        if y is x:
            return refuse(f"커밋 {h} 은 이미 {m}회 채택 답에 이어져 있습니다(옮길 곳이 같음)")
        if y["commit"] is not None:
            return refuse(f"{fid} 의 {m}회 채택 답에 이미 다른 커밋 {y['commit']} 이 이어져 있습니다(덮어쓰지 않음)")
        if ct < y["at"] - SKEW:
            return refuse(f"커밋 {h} 은 {m}회 채택 답보다 앞선 커밋이라 옮기지 않습니다")
        y["commit"], y["subject"] = h, subj
        x["commit"], x["subject"] = None, None
        return 0, reg, f"{fid} commit={h} {x['mult']}->{m}", {**log_line(now, reg, "relink", fid, y), "from_mult": x["mult"]}
    return locked(go)


# REF: 기록용 명령(config/plan-confirm-gate.json record_commands, 확정 없이 통과)은 읽기 · notice · monthly · 계열 밖 후보 묶기 · 요약 쓰기 · 기각/보류 답 · 원인 붙이기만이다(2026-12-08 1차 검수 차단 A · 2차 차단 F, 원인 붙이기는 2026-12-24).

def cmd_read(name):
    def run(args):
        if args:
            return None
        reg, reason = load(int(time.time()))
        if reg is None:
            if name == "todo":
                return need(reg, reason)
            emit({"state": None, "reason": reason})
            return 2
        rows = all_rows()
        if name == "status":
            emit(build_status(reg, rows))
        else:
            print("\n".join(todo_lines(reg, rows)))
        return 0
    return run


def cmd_monthly(args):
    if args:
        return None

    # WHY: 목록을 내기 전에 잠금 안에서 기계 줄을 묶고 저장한다. 그래야 아직 계열이 없던 기계 열쇠 무리도 계열 id 를 가진 판정 대상으로 나오고
    #   세션이 그 id 로 답 · 묶음 고치기를 할 수 있다(2026-12-08 2차 검수 차단 E). 쓰는 것은 등록부뿐이고, 없거나 깨졌으면 쓰지 않고 2 다.
    def go(reg, reason, rows, now):
        if reg is None:
            return 2, None, {"state": None, "reason": reason}
        view, unread = monthly_view(reg, rows, now), unread_line(reg)
        if unread:
            print(unread, file=sys.stderr)
        return 0, reg, view
    return locked(go)


def monthly_view(reg, rows, now):
    # NEVER: 이 함수는 reg 를 메모리에서만 바꾼다(기계 줄 묶기). 저장은 cmd_monthly 의 locked 만 하고 monthly_targets 는 저장하지 않는다.
    sync(reg, rows, now)
    p, t, loose = classify(reg, rows)
    new = [{"id": s[0], "axis": s[1][len(SIGNAL_KEY):], "new": s[2]} for s in signals(reg, *tally(reg, rows)[:2])]
    out = {"state": "ok", "cycle": reg["cycle"], "processed": p, "targets": t, "unassigned": len(loose), "unattached": new,
           "counts": {"processed": len(p), "targets": len(t), "unassigned": len(loose), "unattached": sum(x["new"] for x in new)}}
    # WHY: 그달(이번 주기)에 매니저가 정한 것을 월간 보고에서 사용자가 유지 · 되돌림 · 고침으로 다시 본다(2026-12-15 의뢰서 개정 3 제안 결과 4).
    #   없으면 칸을 싣지 않아 옛 출력과 글자까지 같다.
    #   consulted · replied 는 항목 수가 아니라 서로 다른 sid8 수다. 한 세션이 원래 세션이면서 이어받은 세션이면 항목이 둘이어도 물은 세션은 하나다
    #   (계획 3절 묶음 나 5번, 2026-12-15 검수 지적). live 는 그 결정이 그 계열의 지금 살아 있는 답인지다. 기준은 processed · targets 와 같은
    #   best_decision 하나다(배수가 큰 답 먼저, 같으면 나중에 적힌 답. 2026-12-15 재검수: «마지막에 적힌 답» 기준은 큰 배수 뒤 작은 배수 답에서 엇갈린다).
    #   신호 계열에 남은 옛 결정의 배수는 역할과 축의 합계(105회)라 null 로 낸다(의뢰서 2026-12-24 성공 기준 4).
    mine = [{"id": fid, "title": f["title"], "mult": None if is_signal(f["key"]) else d["mult"], "answer": d["answer"], "note": dec_note(d), "commit": d["commit"], "subject": d["subject"],
             "consulted": len({c["sid8"] for c in cs if c["via"] != "none"}), "replied": len({c["sid8"] for c in cs if c["replied"]}),
             "live": d is best}
            for fid, f in sorted(reg["families"].items(), key=lambda kv: int(kv[0][4:])) for best in (best_decision(f, reg["cycle"]),)
            for d in f["decisions"] if d["cycle"] == reg["cycle"] and dec_by(d) == "manager" for cs in (dec_consulted(d),)]
    if mine:
        out["manager"] = mine
    return out


def monthly_targets():
    # WHY: done 이 횟수를 되돌리기 전에 그 순간의 보고 대상을 월간 기록에 남긴다(계획 2026-12-16-feedback-log.md 2-2). 등록부는 쓰지 않는다.
    #   후보 상태 · 비고는 대장 그 순간 값이다. 대장에 상태가 바뀐 시각 칸이 없어 «사용자가 고른 판정» 은 이 끝 상태로 갈음한다.
    now = int(time.time())
    reg, reason = load(now)
    if reg is None:
        return {"processed": None, "targets": None, "manager": None, "counts": {"registry": reason}}
    rows = all_rows()
    v = monthly_view(reg, rows, now)
    unread = unread_line(reg)
    if unread:
        print(unread, file=sys.stderr)
    fams = tally(reg, rows)[0]
    for t in v["targets"]:
        t["candidates"] = [{"id": r["id"], "status": r["status"], "note": r["note"]} for r in fams[t["id"]]["rows"] if "cases" not in r] if t["id"] else []
    return {"processed": v["processed"], "targets": v["targets"], "manager": v.get("manager", []), "counts": v["counts"]}


def cmd_show(args):
    if len(args) != 1:
        return None
    if not fam_ok(args[0]):
        return bad("계열 id 꼴이 아닙니다")
    reg, reason = load(int(time.time()))
    if (rc := need(reg, reason)):
        return rc
    fid, f = args[0], reg["families"].get(args[0])
    if f is None:
        print(f"feedback_family: 없는 계열 {fid}", file=sys.stderr)
        return 3
    g = tally(reg, all_rows())[0][fid]
    nxt = max(f["asked"] + ASK_STEP, top_mult(g["count"]))
    adopted = [{"cycle": d["cycle"], "mult": d["mult"], "stage": stage_of(d["mult"]), "commit": d["commit"], "subject": d["subject"], "at": d["at"]}
               for d in f["decisions"] if d["answer"] == "adopt" and d["commit"]]
    emit({"id": fid, "key": f["key"], "title": f["title"], "summary": f["summary"], "example": f["example"], "count": g["count"],
          "asked": f["asked"], "next_mult": nxt, "next_stage": stage_of(nxt), "cycle": reg["cycle"],
          "decisions": [dec_view(d) for d in live_decisions(f, reg["cycle"])], "adopted": adopted, "ids": [r["id"] for r in g["rows"]],
          "rows": [{"id": r["id"], "source": r["source"], "status": r["status"], "text": safe_text(r["text"]), "times": times_of(r)} for r in g["rows"][-10:]]})
    return 0


def cmd_notice(args):
    if args:
        return None

    def go(reg, reason, rows, now):
        if reg is None and reason != "no-registry":
            return 0, None, BROKEN_LINE
        new = fresh(rows, now) if reg is None else reg
        sync(new, rows, now)
        fams, _, loose = tally(new, rows)
        bare = [fid for fid, g in fams.items() if g["count"] > 0 and new["families"][fid]["summary"] is None and not carries(new["families"][fid]["key"])]
        ids = sorted([r["id"] for r in loose] + bare)
        line = None
        if ids:
            sig = hashlib.sha1("\n".join(ids).encode("utf-8")).hexdigest()
            old = new["notice"]
            if old is None or old["sig"] != sig or now - old["at"] >= NOTICE_TTL:
                new["notice"] = {"sig": sig, "at": now}
                line = (f"FEEDBACK_FAMILY_TODO: 계열 밖 후보 {len(loose)}건 · 요약 전 계열 {len(bare)}개. 사용자 보고 없이 "
                        "skills/learn-from-feedback/SKILL.md § 계열 묶기와 첫 요약 절차로 조용히 처리합니다(목록: ~/.claude/scripts/feedback_family.py todo)")
        return 0, new, "\n".join(x for x in (line, unread_line(new)) if x) or None
    return locked(go)


def cmd_group(name):
    def run(args):
        fid, cids = (args[0], args[1:]) if name == "add" and args else (None, args)
        if not 1 <= len(cids) <= MAX_IDS:
            return None
        if (fid is not None and not fam_ok(fid)) or not all(CID.fullmatch(c) for c in cids) or len(set(cids)) != len(cids):
            return bad("계열 · 후보 id 꼴이 아니거나 겹칩니다")

        def go(reg, reason, rows, now):
            if (rc := need(reg, reason)):
                return rc, None, None
            if fid is not None and fid not in reg["families"]:
                return refuse(f"없는 계열 {fid}")
            if fid is not None and carries(reg["families"][fid]["key"]):
                return refuse(f"{fid} 는 원인 · 신호 계열이라 후보를 넣지 않습니다")
            why = take_loose(reg, rows, cids)
            if why:
                return refuse(why)
            target = fid or new_family(reg, now)
            if target is None:
                return refuse("계열 번호가 상한에 닿았습니다")
            for c in cids:
                reg["map"][c] = target
            return 0, reg, target
        return locked(go)
    return run


def move_candidate(cid, fid):
    # NEVER: 이 함수를 COMMANDS 에 넣지 않는다. 확정 없이 소속을 바꾸면 물을 차례인 계열에서 후보를 빼 물음을 없애거나 처리됨 계열로 옮겨 판정을 건너뛸 수 있다
    #   (2026-12-08 2차 검수 차단 F). 게이트에 막히는 scripts/feedback_review.py family-move 만 부른다.
    if not isinstance(cid, str) or not CID.fullmatch(cid) or not fam_ok(fid):
        return bad("사용법 family-move <후보> <계열>")

    def go(reg, reason, rows, now):
        if (rc := need(reg, reason)):
            return rc, None, None
        if fid not in reg["families"]:
            return refuse(f"없는 계열 {fid}")
        row = next((r for r in rows if r["id"] == cid), None)
        if row is None:
            return refuse(f"대장에 없는 후보 {cid}")
        if carries(reg["families"][fid]["key"]) or carries(key_of(row)):
            return refuse(f"원인 · 신호 계열과 그 줄은 옮기지 않습니다({cid} -> {fid})")
        reg["map"][cid] = fid
        return 0, reg, f"{cid} -> {fid}"
    return locked(go)


def cmd_describe(args):
    if len(args) != 4:
        return None
    fid = args[0]
    texts = dict(zip(("title", "summary", "example"), (clean_text(a) for a in args[1:])))
    if not fam_ok(fid) or not all(t and len(t) <= LIMITS[k] for k, t in texts.items()):
        return bad("계열 id 꼴이 아니거나 글이 비었거나 길거나 줄바꿈 · 제어 문자가 있습니다(제목 40 · 요약 200 · 예시 200자)")

    def go(reg, reason, rows, now):
        if (rc := need(reg, reason)):
            return rc, None, None
        f = reg["families"].get(fid)
        if f is None:
            return refuse(f"없는 계열 {fid}")
        if any(f[k] is not None for k in texts):
            return refuse(f"{fid} 의 제목 · 요약 · 예시는 이미 쓰였습니다(다시 쓰지 않음)")
        f.update(texts)
        return 0, reg, f"{fid} described"
    return locked(go)


def cmd_answer(args):
    if len(args) < 3:
        return None
    fid, mult, ans = args[:3]
    m = mult_arg(mult)
    extra = extra_arg(args[3:], ans)
    # NEVER: 이 통로에서 채택(adopt)을 받지 않는다. 채택은 사용자의 «확정:» 답 뒤 게이트에 막히는 feedback_review.py family-adopt 로만 적는다.
    if not fam_ok(fid) or m is None or ans not in ("reject", "hold") or extra is False:
        return bad("사용법 answer <계열> <3의 배수> reject|hold (채택은 feedback_review.py family-adopt)" + (" + 선택 칸 꼴은 scripts/feedback_family.py 머리" if args[3:] else ""))
    return locked(answer_go(fid, m, ans, extra))


def no_signal(reg, fid):
    f = reg["families"].get(fid)
    if f is None:
        return f"없는 계열 {fid}"
    if not is_signal(f["key"]):
        return f"{fid} 는 원인 붙이기 신호 계열이 아닙니다"
    return None if f["asked"] else f"{fid} 에 내보낸 신호가 없습니다"


def spend(reg, rows, n):
    out = []
    for r in rows:
        take = min(contrib(reg, r), n)
        if take:
            out.append((r, take))
            n -= take
    return out


def report_dir(name):
    # NEVER: 자리를 인자로 받거나 링크를 따라가지 않는다. 이 명령은 확정 없이 도는 통로라 쓰는 곳이 이 폴더 아래 새 폴더뿐이어야 한다. ~/.claude 자체는 링크일 수 있어 푼 뒤의 요소부터 본다.
    d = os.path.realpath(os.path.expanduser("~/.claude"))
    for part in (".scratch", "feedback-reports"):
        d = os.path.join(d, part)
        try:
            os.mkdir(d)
        except FileExistsError:
            pass
        if not stat.S_ISDIR(os.lstat(d).st_mode):
            raise OSError
    return tempfile.mkdtemp(prefix=name, dir=d)


def cmd_reports(args):
    if len(args) != 1:
        return None
    fid = args[0]
    if not fam_ok(fid):
        return bad("계열 id 꼴이 아닙니다")
    now = int(time.time())
    # NEVER: 등록부 잠금을 쥔 채 돌리지 않는다. 세션 기록을 여는 동안(수 초) 다른 세션이 LOCK_WAIT 2초를 넘겨 4로 실패한다. 읽기만 하므로 잠금이 필요 없다.
    reg, reason = load(now)
    if (rc := need(reg, reason)):
        return rc
    why = no_signal(reg, fid)
    if why:
        return refuse(why)[0]
    script = Path(__file__).resolve().parents[1] / "tools" / "review-fail-analysis" / "extract.py"
    if not script.is_file():
        print("feedback_family: tools/review-fail-analysis/extract.py 가 없어 보고를 뽑지 못합니다", file=sys.stderr)
        return 2
    f = reg["families"][fid]
    axis, asked, rows = f["key"][len(SIGNAL_KEY):], f["asked"], tally(reg, all_rows())[0][fid]["rows"]
    # WHY: 신호 계열에는 사람이 묶은 줄도 있다(2026-12-24 실측 T41-20261214-01). attach 가 빼는 차례(spend)와 같게 자동 줄의 몫만 세어야 다음 신호가 같은 보고를 다시 내지 않는다.
    total = sum(contrib(reg, r) for r in rows if key_of(r) == f["key"])
    n = sum(take for r, take in spend(reg, rows, asked) if key_of(r) == f["key"])
    rx = re.compile(rf"- ([0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}) T41: {re.escape(axis)} — (?:\[t41id:([0-9a-f]{{8}})\] )?(?:\[orig=[^\]]*\] )?(?:.* \| )?from=[^\s|]+ \| ")
    try:
        lines = Path(os.path.expanduser("~/.claude/_audit/history.md")).read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError:
        lines = []
    auto = [m.groups() for m in map(rx.match, lines) if m]
    picks = [(day, tid) for day, tid in auto[max(0, len(auto) - total):][:n] if tid]
    found = {}
    if picks:
        try:
            out = report_dir(f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(now))}-{fid}-")
        except OSError:
            print("feedback_family: ~/.claude/.scratch/feedback-reports 가 링크이거나 쓸 수 없어 보고를 뽑지 않습니다", file=sys.stderr)
            return 5
        sys.dont_write_bytecode = True  # WHY: 하네스 tools/ 에 __pycache__ 를 남기지 않는다(scripts/plan-confirm-gate.py 와 같은 까닭)
        try:
            spec = importlib.util.spec_from_file_location("review_fail_extract", script)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            with contextlib.redirect_stdout(sys.stderr):
                rc = mod.main(["--out", out, f"--role-dim={axis}", "--since", min(p[0] for p in picks), "--until", max(p[0] for p in picks)])
            index = [ln.split("\t") for ln in Path(out, "index.tsv").read_text(encoding="utf-8").split("\n")[1:]] if rc == 0 else None
        except (Exception, SystemExit) as e:  # noqa: BLE001
            index, rc = None, type(e).__name__
        if index is None:
            print(f"feedback_family: 보고 뽑기 실패({rc}). 등록부는 그대로이고 다시 부르면 새 폴더에 처음부터 뽑습니다", file=sys.stderr)
            return 5
        found = {c[1]: os.path.join(out, "digest", f"{c[0]}-{c[1]}.md") for c in index if len(c) == 9 and c[7] != "못 찾음"}
    got = [f"{tid}\t{found[tid]}" for _, tid in picks if tid in found]
    if got:
        print("\n".join(got))
    if len(got) < asked:
        print(f"feedback_family: 새 실패 {asked}건 가운데 {asked - len(got)}건은 보고를 찾지 못했습니다(세션 기록 없음 · t41id 없음 · 사람이 적은 줄)", file=sys.stderr)
    return 0


def cmd_attach(args):
    if len(args) < 2:
        return None
    fid, words = args[0], args[1:]
    if not fam_ok(fid) or not all(w == "none" or CAUSE_ID.fullmatch(w) for w in words):
        return bad("사용법 attach <계열> <원인 번호(C + 숫자 1~6자리) 또는 none>…")

    def go(reg, reason, rows, now):
        if (rc := need(reg, reason)):
            return rc, None, None
        why = no_signal(reg, fid)
        if why:
            return refuse(why)
        f = reg["families"][fid]
        n = f["asked"]
        if len(words) != n:
            return refuse(f"{fid} 의 새 실패는 {n}건이라 번호나 none 이 {n}개 있어야 합니다(받은 수 {len(words)})")
        # NEVER: 표를 다 읽지 못한 채 붙이지 않는다. 신호는 빠지는데 원인의 횟수는 오르지 않아 새 실패를 잃는다(표의 꼴까지 확인하는 유일한 자리다).
        t = causes()
        if t["why"]:
            return refuse(f"원인 표를 다 읽지 못해({t['why']}) 붙이지 않습니다. 표를 고치고 다시 부릅니다")
        lost = sorted(set(words) - {"none"} - t["ids"])
        if lost:
            return refuse("원인 표에 없는 번호 " + ", ".join(lost[:MAX_IDS]))
        g = tally(reg, rows)[0][fid]
        if g["count"] < n:
            return refuse(f"{fid} 의 대장 줄이 줄어 남은 새 실패가 {g['count']}건뿐이라 {n}건을 빼지 않습니다")
        for r, take in spend(reg, g["rows"], n):
            reg["base"][r["id"]] = reg["base"].get(r["id"], 0) + take
        f["asked"], f["asked_at"], f["asked_by"] = 0, None, None
        note = " · ".join(w if k == 1 else f"{w}×{k}" for w, k in Counter(words).items())
        # WHY: 80자를 넘으면 번호 단위로 뒤를 뗀다. 글자로 자르면 C074 가 C07 로 남아 없는 원인을 가리킨다.
        if len(note) > SUBJECT_MAX:
            note = note[:SUBJECT_MAX + 3].rsplit(" · ", 1)[0]
        d = {"mult": n, "answer": None, "by": "manager", "note": note, "commit": None, "subject": None, "cycle": reg["cycle"]}
        return 0, reg, f"{fid} attached {n}", {**log_line(now, reg, "attach", fid, d), "stage": None}
    return locked(go)


COMMANDS = {"status": cmd_read("status"), "todo": cmd_read("todo"), "monthly": cmd_monthly, "show": cmd_show, "notice": cmd_notice,
            "new": cmd_group("new"), "add": cmd_group("add"), "describe": cmd_describe, "answer": cmd_answer, "reports": cmd_reports, "attach": cmd_attach}


def main(argv):
    usage = ("사용법: feedback_family.py status | todo | show <계열> | monthly | notice | new <후보>… | add <계열> <후보>… | "
             "describe <계열> <제목> <요약> <예시> | answer <계열> <배수> reject|hold | reports <계열> | attach <계열> <번호 또는 none>…")
    fn = COMMANDS.get(argv[0]) if argv else None
    rc = fn(argv[1:]) if fn else None
    if rc is None:
        print(usage, file=sys.stderr)
        return 1
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
