#!/usr/bin/env bash
# settings-index-refresh.sh — settings.json 의 git 인덱스 stat 기록만 새로 고쳐 status 의 가짜 M 을 지운다 (2026-12-17)
# 부르는 곳: ConfigChange(source=user_settings) 훅. `bash <경로>` 로 부른다.
# 계약: 항상 exit 0, stdout · stderr 무출력, push · commit · --no-verify 없음. 기록은 _usage/maintenance.log 한 줄.
# 조용히 건너뜀: status 에 이미 안 뜸 · git 저장소 아님 · settings.json 추적 안 함 · index.lock · rebase/merge/cherry-pick 진행 중 ·
#   스테이징분이 이미 다름 · 필터를 거친 작업본이 인덱스와 다름(진짜 설정 변경) · 잠금(_usage/settings-refresh.lock) 못 잡음.
# 시험용: SETTINGS_REFRESH_REPO 로 저장소 경로를 바꾼다(임시 저장소 시험 전용, 격리를 끄는 용도 아님).
# WHY: 2026-12-17 coder 실측, git 2.34.1 은 작업 파일 크기가 인덱스 기록과 다르면 clean 필터를 돌리지 않고 status 에 M 을 올린다(/model 이 "model" 줄을 새로 쓸 때). `git add -- settings.json` 한 번이면 필터를 거친 내용이 같아 스테이징분 없이 stat 기록만 고쳐져 M 이 사라진다.
set -u

REPO="${SETTINGS_REFRESH_REPO:-$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)}"
F="settings.json"
LOCKDIR="${REPO}/_usage/settings-refresh.lock"
LOG="${REPO}/_usage/maintenance.log"

note() { printf '%s settings-index-refresh: %s\n' "$(date -Is)" "$1" >> "${LOG}" 2>/dev/null || true; }
g() { git -C "${REPO}" "$@"; }

GD="$(g rev-parse --absolute-git-dir 2>/dev/null)" || exit 0
[ -n "${GD}" ] || exit 0
g ls-files --error-unmatch -- "${F}" >/dev/null 2>&1 || exit 0

[ -e "${GD}/index.lock" ] && exit 0
for p in rebase-merge rebase-apply MERGE_HEAD CHERRY_PICK_HEAD; do
  [ -e "${GD}/${p}" ] && exit 0
done

mkdir -p "${REPO}/_usage" 2>/dev/null || true
if [ -d "${LOCKDIR}" ] && [ -n "$(find "${LOCKDIR}" -maxdepth 0 -mmin +10 2>/dev/null)" ]; then
  rmdir "${LOCKDIR}" 2>/dev/null || true
fi
mkdir "${LOCKDIR}" 2>/dev/null || exit 0
trap 'rmdir "${LOCKDIR}" 2>/dev/null || true' EXIT

g diff --cached --quiet -- "${F}" 2>/dev/null || exit 0
g diff --quiet -- "${F}" 2>/dev/null || exit 0
[ -n "$(g status --porcelain -- "${F}" 2>/dev/null)" ] || exit 0

if g add -- "${F}" >/dev/null 2>&1; then
  note "settings.json stat 갱신"
else
  note "git add 실패 — 다음 기회에"
fi
exit 0
