#!/usr/bin/env bash
# 사용자가 일반 터미널에서 직접 실행하는 명령의 화면 글과 종료 코드를 기록 파일에 남긴다.
# 쓰는 법: bash <하네스>/scripts/user-run.sh <명령> [인자…]
#   인자는 한 명령의 낱말 그대로다. 파이프 · && 로 이은 것은 .sh 로 묶어 넘긴다. 셸 별칭 · 함수는 부를 수 없다.
# 종료 코드: 실행한 명령의 것 그대로. 2 = 이 스크립트가 거부(명령은 실행하지 않음).
# 기록: <하네스>/.scratch/user-runs/<YYYYMMDD-HHMMSS>-<이름>-<PID>.log
#   끝 줄(«끝: …»)이 없는 기록은 끝나지 않았거나 중간에 끊긴 것이다.
# 한계: 명령이 끝날 때 남아 있는 배경 프로세스는 SIGHUP 을 받는다. 남길 것은 setsid 로 띄운다
#   (nohup 만 붙이면 명령이 바로 끝날 때 죽을 수 있다). macOS 의 script 는 인자가 달라 돌지 않는다.
#   git 의 로그인 캐시 데몬은 남는다. 감싼 명령의 GIT_CONFIG_* 환경 변수에 credentialCache.ignoreSIGHUP 을
#   하나 덧붙이기 때문이다(GIT_CONFIG_COUNT 가 숫자가 아니면 덧붙이지 않는다).
# NEVER: 세션과 서브에이전트는 이 스크립트를 실행하지 않는다. 다른 명령을 감싸므로 훅이 막는 명령을 숨기는 길이 된다.

refuse() {
  printf '%s\n' "$1" >&2
  exit 2
}

[ $# -gt 0 ] || refuse '사용법: bash user-run.sh <명령> [인자…]'
[ -t 0 ] || refuse '일반 터미널에서 실행해 주십시오(여기는 키보드 입력이 없습니다). 아무것도 하지 않았습니다.'
command -v script >/dev/null || refuse 'script 명령이 없어 기록할 수 없습니다. 명령은 실행하지 않았습니다.'

# WHY: assigning a name the caller exported rewrites what the wrapped command sees (tests/test_user_run.py), hence the ur_ prefix.
ur_root=$(CDPATH='' cd -P -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
ur_dir=$ur_root/.scratch/user-runs

ur_name=${1##*/}
if [[ ($ur_name == bash || $ur_name == sh) && $# -ge 2 && $2 != -* ]]; then
  ur_name=${2##*/}
fi
ur_name=${ur_name//[^A-Za-z0-9._-]/_}
ur_name=${ur_name:0:40}
ur_log=$ur_dir/$(date +%Y%m%d-%H%M%S)-${ur_name:-cmd}-$$.log

ur_quoted=$(printf ' %q' "$@")
(
  umask 077
  mkdir -p -- "$ur_dir" &&
    printf '명령: %s\n폴더: %s\n시작: %s\n' "${ur_quoted# }" "$PWD" "$(date -Iseconds)" >"$ur_log"
) || refuse "기록 파일을 만들 수 없습니다: $ur_log. 명령은 실행하지 않았습니다."

# WHY: closing the pty of script sends SIGHUP to git-credential-cache--daemon and drops the login just typed (reproduced 2026-12-29).
ur_count=${GIT_CONFIG_COUNT:-0}
if [[ $ur_count =~ ^[0-9]+$ ]]; then
  ur_count=$((10#$ur_count))
  export "GIT_CONFIG_KEY_$ur_count=credentialCache.ignoreSIGHUP" "GIT_CONFIG_VALUE_$ur_count=true"
  export GIT_CONFIG_COUNT=$((ur_count + 1))
fi

ur_restore='unset SHELL'
if ur_shell=$(printenv SHELL); then
  ur_restore="SHELL=$(printf %q "$ur_shell")"
fi
# WHY: %q output is bash syntax and the user's shell is zsh (2026-12-29); words expanded from "$@" are never read as assignments or keywords.
SHELL=$BASH script -qefa -c "$ur_restore; set --$ur_quoted; exec -- \"\$@\"" "$ur_log"
ur_rc=$?

[ "$(tail -c1 -- "$ur_log" | wc -l)" -eq 1 ] || printf '\n' >>"$ur_log"
printf '끝: %s · 종료 코드 %s\n' "$(date -Iseconds)" "$ur_rc" >>"$ur_log"
LC_ALL=C sed -i -E 's#//[^/[:space:]]+@#//#g' "$ur_log"
printf '\n종료 코드 %s · 기록: %s\n' "$ur_rc" "$ur_log"
exit "$ur_rc"
