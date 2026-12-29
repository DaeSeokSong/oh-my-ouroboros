#!/usr/bin/env bash
# audit-history-autocommit.sh — 감사 기록 파일 셋에 덧붙은 줄만 저절로 커밋한다 (2026-11-16, 2026-12-17 셋으로 넓힘)
# 대상(파일마다 커밋 하나, 제목은 FILES 표):
#   _audit/history.md · _audit/feedback-log/families.jsonl · _audit/feedback-log/monthly.jsonl
#   첫 인자가 정확히 causes 일 때만 knowledge/harness/feedback-causes.md 를 넷째로 더한다(2026-12-24, docs/superpowers/plans/2026-12-24-feedback-fires-per-cause.md 3.8).
#   이 파일은 줄을 고치고 옮기는 표라 «삭제·수정 있음» 건너뜀만 받지 않고 나머지 안전장치는 셋과 같다.
#   WHY: 늘 대상에 두면 다른 훅(t41-append.sh 등)이 부를 때 세션이 고치는 중인 표가 커밋된다. feedback_family.py 가 표를 다 읽은 attach · 원인 answer 뒤에만 causes 를 준다.
#   첫 인자가 정확히 lineage 일 때만 _audit/lineage/<서버>/{YYYY-MM-DD,server}.jsonl 을 넷째로 더한다(2026-12-29, intent/2026-10-19-subagent-contribution-lineage.md 개정 1).
#   여러 파일을 커밋 하나로 묶고, 색인과 HEAD 에 모두 없는 새 파일도 넣는다(`git add -N` 뒤 경로 지정 커밋, 실패하면 색인에서 다시 뺀다). 그 꼴이 아닌 이름과 링크는 넣지 않는다.
#   WHY: 늘 대상에 두면 세션 시작이 기다리는 동기 호출이 이 커밋까지 떠안는다(개정 1 성공 기준 5).
# 부르는 곳: t41-append.sh(백그라운드) · harness-usage-check.sh(동기, lineage 는 백그라운드) ·
#   feedback_family.py append_log(families.jsonl · monthly.jsonl 을 쓴 직후 백그라운드, 2026-12-17).
#   동기로 부르는 쪽(harness-usage-check.sh)은 커밋이 실패한 파일마다 재시도 대기(기본 5초) 이상 더 기다린다.
#   5초는 하한이다: 둘째 시도가 커밋 훅을 다시 돌리는 시간이 더해지고, 둘째가 취소돼도 대기는 이미 지난 뒤다.
#
# 안전장치(사람 몫을 건드리지 않기 위해 모두 «조용히 건너뜀», 항상 exit 0, push 없음, --no-verify 없음):
#   - 추적 중이 아님(lineage 의 새 파일은 예외) / 바뀐 게 없음 / index.lock / rebase·merge·cherry-pick 진행 중: 다른 git 작업과 부딪히지 않는다.
#   - 삭제·수정(삭제 수 != 0)이 있음: 덧붙임만 자동, 그 밖은 사람이 본다(원인 표는 예외).
#   - 이 파일의 스테이징분이 워킹 트리와 다름: 누가 손보는 중이므로 건드리지 않는다.
#   - `git commit -- <경로>`(--only): 다른 파일의 스테이징분이 섞이지 않는다.
#   - mkdir 잠금(_usage/audit-autocommit.lock): 동시 실행 방지, 대상 파일 전체에 한 번만 잡는다. 10분 넘은 잠금은 정리.
#   - 한 파일의 건너뜀 · 커밋 실패는 다음 파일 처리를 막지 않는다.
#   - 커밋 실패(git 종료 코드 != 0): 사유(출력 앞 200자)를 로그에 적고 AUDIT_RETRY_SLEEP 초(기본 5, 숫자 아니면 5) 뒤
#     같은 파일을 정확히 한 번만 더 시도한다. 둘째 시도 전에 위 건너뜀 조건 전부를 다시 평가하고(그사이 사람이
#     커밋했거나 git 을 쓰는 중이면 안 함), 둘째도 실패하면 사유를 한 번 더 적고 끝낸다(미커밋은 사람 몫).
#     WHY: 2026-12-18 11:12:20 families.jsonl 두 줄이 «커밋 실패» 한 줄(사유 없음)만 남기고 미커밋으로 남음(_usage/maintenance.log 실측).
#     NEVER: 재시도를 건너뜀 조건에 걸린 파일에 적용하지 않는다(사람 몫을 건드리지 않는 장치를 우회하게 됨).
#     알려진 한계(2026-12-18 reviewer 검수): ① 거부가 계속되면 SessionStart 동기 호출은 실패한 파일마다 대기가 쌓여
#       훅 시간 제한(15초)에 가까워질 수 있다. ② 대기 동안 잠금을 잡고 있어, 이 실행에서 이미 지나온 앞 파일에
#       그사이 덧붙은 줄은 다음 호출까지 미커밋으로 남는다.
# 시험용: AUDIT_REPO 로 저장소 경로를, AUDIT_RETRY_SLEEP 로 재시도 대기 초를 바꾼다(시험 전용, 격리를 끄는 용도 아님).
# REF: knowledge/harness/code-history/scripts__audit-history-autocommit.sh.md
set -u

REPO="${AUDIT_REPO:-$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)}"
FILES=(
  "_audit/history.md|chore: Record audit history lines"
  "_audit/feedback-log/families.jsonl|chore: Record feedback family log lines"
  "_audit/feedback-log/monthly.jsonl|chore: Record monthly feedback review lines"
)
CAUSES="knowledge/harness/feedback-causes.md"
[ "${1:-}" = "causes" ] && FILES+=("${CAUSES}|chore: Record feedback causes")
LINEAGE="_audit/lineage"
[ "${1:-}" = "lineage" ] && FILES+=("${LINEAGE}|chore: Record harness lineage")
LOCKDIR="${REPO}/_usage/audit-autocommit.lock"
LOG="${REPO}/_usage/maintenance.log"

note() { printf '%s audit-autocommit: %s\n' "$(date -Is)" "$1" >> "${LOG}" 2>/dev/null || true; }
g() { git -C "${REPO}" "$@"; }

GD="$(g rev-parse --absolute-git-dir 2>/dev/null)" || exit 0
[ -n "${GD}" ] || exit 0

PATHS=()
for e in "${FILES[@]}"; do PATHS+=("${e%%|*}"); done
[ "${1:-}" != "lineage" ] && g diff --quiet HEAD -- "${PATHS[@]}" 2>/dev/null && exit 0

busy() {
  [ -e "${GD}/index.lock" ] && return 0
  local p
  for p in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD; do
    [ -e "${GD}/${p}" ] && return 0
  done
  return 1
}
busy && exit 0

RETRY_SLEEP="${AUDIT_RETRY_SLEEP:-5}"
case "${RETRY_SLEEP}" in ''|*[!0-9]*) RETRY_SLEEP=5 ;; esac

mkdir -p "${REPO}/_usage" 2>/dev/null || true
if [ -d "${LOCKDIR}" ] && [ -n "$(find "${LOCKDIR}" -maxdepth 0 -mmin +10 2>/dev/null)" ]; then
  rmdir "${LOCKDIR}" 2>/dev/null || true
fi
mkdir "${LOCKDIR}" 2>/dev/null || exit 0
trap 'rmdir "${LOCKDIR}" 2>/dev/null || true' EXIT

safe() {
  local F="$1" NUMSTAT DEL
  NUMSTAT="$(g diff --numstat HEAD -- "${F}" 2>/dev/null)"
  DEL="$(printf '%s' "${NUMSTAT}" | awk 'NR==1{print $2}')"
  if [ "${DEL}" != "0" ] && [ "${F}" != "${CAUSES}" ]; then
    note "${F}: 삭제·수정 있음(del=${DEL:-?}) — 사람 몫이라 건너뜀"
    return 1
  fi

  if ! g diff --cached --quiet -- "${F}" 2>/dev/null; then
    g diff --quiet -- "${F}" 2>/dev/null || { note "${F}: 스테이징분과 워킹 트리가 다름 — 건너뜀"; return 1; }
  fi
}

lineage_file() {
  [[ "$1" =~ ^_audit/lineage/[A-Za-z0-9][A-Za-z0-9_-]*/([0-9]{4}-[0-9]{2}-[0-9]{2}|server)\.jsonl$ ]] && [ -f "${REPO}/$1" ] && [ ! -L "${REPO}/$1" ]
}

commit_one() {
  local F="$1" SUBJ="$2" attempt OUT f PICK NEW
  for attempt in 1 2; do
    if [ "${attempt}" = 2 ]; then
      sleep "${RETRY_SLEEP}"
      busy && { note "${F}: 재시도 전에 다른 git 작업이 진행 중 — 건너뜀"; return 0; }
    fi
    PICK=() NEW=()
    if [ "${F}" = "${LINEAGE}" ]; then
      # WHY: 사람이 `git rm --cached` 로 뺀 파일도 ls-files -o 에 나온다(2026-12-29 검수). HEAD 에 있으면 새 파일이 아니다.
      while IFS= read -r -d '' f; do lineage_file "${f}" && ! g cat-file -e "HEAD:${f}" 2>/dev/null && NEW+=("${f}"); done < <(g ls-files -oz --exclude-standard -- "${F}" 2>/dev/null)
      while IFS= read -r -d '' f; do lineage_file "${f}" && safe "${f}" && PICK+=("${f}"); done < <(g diff -z --name-only HEAD -- "${F}" 2>/dev/null)
      PICK+=(${NEW[@]+"${NEW[@]}"})
    elif [ -f "${REPO}/${F}" ] && g ls-files --error-unmatch -- "${F}" >/dev/null 2>&1 && ! g diff --quiet HEAD -- "${F}" 2>/dev/null; then
      safe "${F}" || return 0
      PICK=("${F}")
    fi
    if [ "${#PICK[@]}" = 0 ]; then
      [ "${attempt}" = 2 ] && note "${F}: 재시도 전에 이미 처리됨(바뀐 게 없음 등) — 끝"
      return 0
    fi

    # WHY: 추적 전 파일은 경로 지정 커밋이 «pathspec did not match» 로 거부한다(git 2.34.1). -N 은 내용 없이 이름만 올려 다른 세션의 커밋에 섞이지 않는다.
    [ "${#NEW[@]}" = 0 ] || g add -N -- "${NEW[@]}" 2>/dev/null
    if OUT="$(g commit -q -m "${SUBJ}" -- "${PICK[@]}" 2>&1)"; then
      if [ "${attempt}" = 2 ]; then note "${F} 커밋(재시도 성공)"; else note "${F} 커밋"; fi
      return 0
    fi
    [ "${#NEW[@]}" = 0 ] || g reset -q -- "${NEW[@]}" >/dev/null 2>&1 || note "${F}: 새 파일 이름을 색인에서 빼지 못함(git add -N 이 남음)"
    OUT="${OUT//$'\n'/ }"
    OUT="${OUT//$'\r'/ }"
    if [ "${attempt}" = 1 ]; then
      note "${F}: 커밋 실패(1/2), ${RETRY_SLEEP}초 뒤 한 번 더 시도 — 사유: ${OUT:0:200}"
    else
      note "${F}: 커밋 실패(2/2), 더 시도하지 않음(사람 몫) — 사유: ${OUT:0:200}"
    fi
  done
  return 0
}

for e in "${FILES[@]}"; do
  commit_one "${e%%|*}" "${e#*|}"
done
exit 0
