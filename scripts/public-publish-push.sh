#!/usr/bin/env bash
# public-publish-push.sh — 공개 미러 갱신을 한 번에: 검사 재확인 → 발행(미러 폴더 맞추기 + 커밋) → 공개 미러 push.
#
# 사용자 전용: 세션 · 서브에이전트는 실행하지 않는다(배포는 사용자 직접). 시험은 가짜 하네스 · 가짜 원격으로만 한다.
# 사용: bash scripts/public-publish-push.sh [미러 폴더] [y <걸린 줄 수> <새 줄 수> | n]
#   폴더 기본: ~/workspace/oh-my-ouroboros(public-export.sh 와 같다). 첫 인자가 y · Y · n · N 이면 폴더를 생략한 것으로 본다(이름이 y 인 폴더는 ./y 로 준다).
#   답 인자가 없으면 걸린 줄이 있을 때 실행 중에 묻는다. y 와 두 수는 지금 검사의 수치와 같을 때만 발행하고, n 은 검사 결과만 보이고 멈춘다.
# 환경 변수: PUBLIC_MIRROR_ORIGIN_RE = push 를 허락할 origin 주소 꼴(기본값은 public-export.sh 와 같다).
#
# WHY: 세션은 점검(정제본 게이트 · 범주 검사)까지만 하고 발행 · push 는 사용자가 한 줄로 한다
#      (intent/2026-10-23-public-mirror-refresh.md 개정 3, 2026-12-08). 발행 · 게이트 로직은 복제하지 않고
#      기존 스크립트를 그대로 불러 출력을 그대로 보인다(금지 패턴 줄의 내용은 여기서 다시 찍지 않는다).
# WHY: 정제본 게이트(종료 코드 3)가 막거나 config/public-export-scan.txt 설정이 틀리면(종료 코드 2) 묻지 않고 멈춘다. 막는 쪽이 실패 모드다.
# WHY: 범주 검사는 일반 낱말도 잡아 이미 공개된 미러에서도 0줄이 아니다(2026-12-08 실측). 걸린 줄이 있으면
#      scripts/public-publish-scan-diff.py 가 범주별 줄 수 · 공개본 대비 새 줄 · 새 줄의 파일:줄 을 보이고, 답 인자가 없으면 y/N 을 묻는다.
# WHY: 답을 인자로도 받는다(2026-12-29 사용자 결정, intent/2026-10-23-public-mirror-refresh.md 개정 4). Claude Code 의 ! 실행은 키보드 답을
#      전달하지 않아 빈 답으로 멈췄다. 보고 뒤에 걸린 줄 수나 새 줄 수가 바뀌면 멈추게(걸리지 않는 글이나 수가 같은 바뀜은 잡지 못한다) y 를 보고받은 두 수치와 묶었다.
# WHY: «공개본» 은 미러 폴더의 작업 내용이 아니라 원격에 실제로 올라가 있는 커밋의 내용이다(git ls-remote 로 조회, git archive 로 임시 폴더에 풂).
#      미러 폴더의 미커밋 변경 · 미푸시 로컬 커밋 · 앞선 실행이 남긴 발행 커밋은 기준에 쓰지 않는다. 쓰면 사람이 확인하지 않은 걸린 줄이
#      다시 실행하는 순간 «새 줄 0» 으로 보인다(2026-12-08 검수 2회차 재현).
# WHY: 정제본 게이트 · 범주 검사는 임시 폴더에서 먼저 돌려 미러 폴더를 건드리기 전에 막는다(scripts/tests/test_public_publish_push.py 가 미러 폴더 무변화를 확인한다).
# WHY: 발행 뒤 push 전(3.5 단계)에 발행된 미러를 사람이 확인한 임시 정제본과 견줘 확인하지 않은 새 걸린 줄이 있으면 push 하지 않고,
#      이번 실행이 만든 발행 커밋을 브랜치에서 되돌린다(미러 폴더의 파일은 그대로). push 실패(종료 코드 5)로 남은 커밋은 되돌리지 않고 다음 실행이 이어서 올린다.
# NEVER: 강제 push · 태그 push 를 하지 않는다. 비공개 하네스 저장소는 push 하지 않는다.
# NEVER: 수치 없는 y 를 받는 인자 · 환경 변수를 두지 않는다. y 인자는 두 수치가 모두 맞을 때만 물음을 대신한다.
#
# 종료 코드: 0 완료(또는 올릴 것 없음) · 1 범주 검사 발견 후 사용자가 계속하지 않음, n 인자, y 인자의 수치가 지금 검사와 다름,
#             또는 발행본에 확인하지 않은 새 걸린 줄(push 안 함)
#           2 입력(인자 꼴 포함) · 설정 오류(자식 스크립트 · 검사 규칙 0줄 · 검사 요약이 없거나 숫자가 아님 포함) · 3 정제본 게이트 차단
#           4 push 대상 부적합(origin 가져오기 · push 주소 어긋남 · remote.origin.mirror 켜짐 · 브랜치 없음)
#           5 push 불가(원격 조회 실패 · 원격 커밋을 이 폴더가 모름 · 원격 커밋의 내용을 풀지 못함 · y 인자 실행의 로그인 · push 권한 확인 실패 ·
#             확인 중 원격이 바뀜 · 갈라짐 · 거부)
set -euo pipefail

# WHY: 바깥 셸이 남긴 git 환경 변수가 다른 저장소를 가리키면 미러 폴더 점검이 엉뚱한 저장소를 본다(2026-12-08 검수).
# GIT_CONFIG_GLOBAL · GIT_CONFIG_NOSYSTEM 은 시험 격리가 쓰므로 건드리지 않는다.
unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_COMMON_DIR GIT_NAMESPACE

SCRIPTS=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
HARNESS="$HOME/.claude"
usage_error() {
  echo "오류: 인자 꼴이 틀렸습니다. 사용: public-publish-push.sh [미러 폴더] [y <걸린 줄 수> <새 줄 수> | n] (이름이 y · n 인 폴더는 ./y 처럼). 아무것도 건드리지 않았습니다." >&2
  exit 2
}
folder=""
case "${1-}" in
  y|Y|n|N) ;;
  *) folder=${1-}; [ "$#" -eq 0 ] || shift ;;
esac
answer="" want_total="" want_new=""
case "$#:${1-}" in
  0:) ;;
  1:n|1:N) answer=n ;;
  3:y|3:Y)
    [[ "$2" =~ ^[0-9]+$ && "$3" =~ ^[0-9]+$ ]] || usage_error
    answer=y want_total=$2 want_new=$3 ;;
  *) usage_error ;;
esac
# WHY: public-export.sh 는 하네스로 cd 한 뒤 대상을 해석한다. 상대 경로를 그대로 넘기면 점검한 폴더와 발행되는 폴더가 달라지므로(2026-12-08 검수) 여기서 절대 경로로 고정한다.
TARGET=$(realpath -m -- "${folder:-$HOME/workspace/oh-my-ouroboros}")
MIRROR_RE="${PUBLIC_MIRROR_ORIGIN_RE:-[:/]oh-my-ouroboros(\\.git)?\$}"

# WHY: 대상 점검을 맨 앞에 둔다. 주소가 틀린 폴더는 게이트 · 발행 전에 아무것도 건드리지 않고 알린다(종료 코드 4, 의뢰서 개정 3 개-2).
case "$(realpath -m "$TARGET")/" in
  "$(realpath -m "$HARNESS")"/*) echo "오류: 대상이 하네스 자신 안입니다: $TARGET — 비공개 저장소는 push 하지 않습니다." >&2; exit 2 ;;
esac
# WHY: push 전용 주소(remote.origin.pushurl)와 주소 다시쓰기(url.<다른>.insteadOf)는 remote.origin.url 만 봐서는 보이지 않는다(2026-12-08 결정).
# remote get-url 은 다시쓰기를 적용한 최종 주소를 내므로 fetch · push 주소 전부가 공개 미러 꼴인지 이 명령의 결과로 본다.
# remote.origin.mirror 가 켜져 있으면 push 가 모든 참조를 원격에 덮어쓰므로 이 스크립트의 «브랜치 하나만 push» 가정이 깨진다.
check_mirror_origin() {
  local bad="" u any=0
  while IFS= read -r u; do
    [ -n "$u" ] || continue
    any=1
    [[ "$u" =~ $MIRROR_RE ]] || bad="$u"
  done < <([ -e "$TARGET/.git" ] && { git -C "$TARGET" remote get-url --all origin; git -C "$TARGET" remote get-url --push --all origin; } 2>/dev/null)
  if [ "$any" = 0 ] || [ -n "$bad" ]; then
    # NEVER: 주소의 인증 정보(마지막 @ 앞까지)와 ? · # 뒤(쿼리)는 화면에 찍지 않는다.
    echo "push 하지 않고 멈춥니다: $TARGET 의 origin(가져오기 · push 주소 전부)이 공개 미러 주소가 아닙니다(어긋난 주소: $(printf '%s' "${bad:-없음}" | sed -E 's|//[^/]*@|//|; s|[?#].*$||'))." >&2
    echo "  할 일: 공개 미러 저장소를 clone 한 폴더를 첫 인자로 주시거나, 그 폴더에서 git remote add origin <공개 미러 주소> 를 하고 push 전용 주소 · 주소 다시쓰기 설정이 다른 곳을 가리키지 않는지 확인해 주십시오." >&2
    return 1
  fi
  if [ "$(git -C "$TARGET" config --type=bool --get remote.origin.mirror 2>/dev/null || true)" = true ]; then
    echo "push 하지 않고 멈춥니다: $TARGET 의 remote.origin.mirror 가 켜져 있습니다. 모든 참조를 덮어쓰는 push 가 되므로 끈 뒤 다시 실행해 주십시오." >&2
    return 1
  fi
}
check_mirror_origin || exit 4
# WHY: detached HEAD 점검이 발행 뒤에 있으면 종료 코드 4 로 멈춰도 미러 폴더가 이미 바뀐다(2026-12-08 검수). 커밋 없는 첫 발행 폴더(unborn 브랜치)는 통과한다.
branch=$(git -C "$TARGET" symbolic-ref -q --short HEAD) \
  || { echo "push 하지 않고 멈춥니다: $TARGET 이 브랜치 위에 있지 않습니다(detached HEAD). 브랜치로 돌아간 뒤 다시 실행해 주십시오." >&2; exit 4; }

# WHY: ls-remote 는 패턴을 꼬리 일치로 맞추므로(refs/heads/x/refs/heads/main 도 걸림) 두 번째 칸이 정확히 같은 줄만 쓴다.
remote_commit() {
  local out
  out=$(git -C "$TARGET" ls-remote --heads origin "refs/heads/$branch") || return 1
  printf '%s\n' "$out" | awk -v r="refs/heads/$branch" '$2 == r { print $1; exit }'
}

summary_numbers() {
  local line
  line=$(printf '%s\n' "$1" | grep '^검사 결과: ' | tail -n 1 || true)
  printf '%s\n' "$line" | sed -nE 's/^검사 결과: 발견 ([0-9]+)줄 .* 새 줄 ([0-9]+)$/\1 \2/p'
}

WORK=$(mktemp -d "${TMPDIR:-/tmp}/pubpush.XXXXXX")
trap 'rm -rf "$WORK"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

echo "== 0/4 공개본(원격에 올라가 있는 내용) 확인 =="
remote0=$(remote_commit) \
  || { echo "push 하지 않고 멈춥니다: 원격 상태를 조회하지 못했습니다. 네트워크 · 인증을 확인한 뒤 다시 실행해 주십시오. 아무것도 건드리지 않았습니다." >&2; exit 5; }
mkdir "$WORK/pub"
if [ -n "$remote0" ]; then
  git -C "$TARGET" cat-file -e "$remote0^{commit}" 2>/dev/null \
    || { echo "push 하지 않고 멈춥니다: 원격 $branch 의 커밋(${remote0:0:10})을 이 폴더가 모릅니다. 갈라졌거나 가져오기(git fetch)가 필요합니다. 아무것도 건드리지 않았습니다." >&2; exit 5; }
  # WHY: 12-09 실행은 107초 뒤 마지막 단계에서 GitHub 로그인이 없어 실패했다(의뢰서 개정 4). y 인자 실행은 게이트 앞에서 push 시험(--dry-run, 원격 불변)을 한 번 한다.
  # 원격에 이미 있는 커밋을 같은 브랜치에 올리는 시험이라 갈라짐과 로그인 문제가 섞이지 않는다. 터미널이 아니면 git 이 로그인을 묻고 기다리지 않게 한다.
  if [ "$answer" = y ]; then
    if [ -t 0 ]; then prompt=1; else prompt=0; fi
    login_out=$(GIT_TERMINAL_PROMPT=$prompt git -C "$TARGET" push --dry-run --no-follow-tags origin "$remote0:refs/heads/$branch" 2>&1) \
      || {
        printf '%s\n' "$login_out" | sed -E 's|//[^/]*@|//|g; s|[?#].*$||' >&2
        echo "push 하지 않고 멈춥니다: GitHub 로그인이 없거나 push 권한이 없습니다. 아무것도 건드리지 않았습니다. 키보드를 칠 수 있는 터미널에서 같은 명령을 실행해 주십시오." >&2
        exit 5
      }
  fi
  # WHY: git archive 는 미러 폴더의 작업 내용 · 색인을 건드리지 않고 그 커밋의 트리만 낸다(scripts/tests/test_public_publish_push.py 의 test_baseline_is_remote_not_mirror_worktree 가 확인한다).
  git -C "$TARGET" archive "$remote0" | tar -x --no-same-owner -C "$WORK/pub" \
    || { echo "중단: 원격 커밋(${remote0:0:10})의 내용을 풀지 못했습니다. 아무것도 건드리지 않았습니다." >&2; exit 5; }
  echo "공개본 기준: 원격 $branch ${remote0:0:10}"
else
  echo "공개본 기준: 원격에 $branch 가 아직 없습니다(빈 폴더, 전부 새 줄로 셉니다)."
fi

rc=0
echo "== 1/4 정제본 게이트 =="
bash "$SCRIPTS/public-export.sh" --stage-out "$WORK/stage" || rc=$?
[ "$rc" -eq 0 ] || { echo "중단: 정제본 게이트가 막았습니다(종료 코드 $rc). 미러 폴더는 건드리지 않았습니다." >&2; exit "$rc"; }

echo "== 2/4 범주 검사 =="
# WHY: y 를 미리 넣으면 세션이 이 새 줄 목록으로 하는 확인이 유일한 확인이라 잘리면 보지 못한 줄이 남는다(intent/2026-10-23-public-mirror-refresh.md 개정 4 «검수에서 더한 것»).
# 그래서 여기와 3.5 재검사는 도우미 기본값 30 대신 1000 줄까지 낸다.
scan_out=$(python3 -I "$SCRIPTS/public-publish-scan-diff.py" "$WORK/stage" "$WORK/pub" --max 1000) || rc=$?
printf '%s\n' "$scan_out"
scan_note="범주 검사 통과(발견 0줄)"
scan_total=0 scan_new=0
stop_unpublished() {
  echo "멈춥니다: 발행하지 않았습니다. 미러 폴더는 건드리지 않았습니다." >&2
  exit 1
}
case "$rc" in
  0) ;;
  1)
    # WHY: 도우미가 불러오기 단계에서 죽으면(구문 오류 · import 실패) 파이썬 기본 종료 코드 1 이 «걸린 줄 있음» 과 같아진다.
    # 요약 줄(검사 결과:)이 없거나 수가 숫자가 아닌 1 은 묻지 않고 막는다(2026-12-08 검수).
    read -r scan_total scan_new <<< "$(summary_numbers "$scan_out")"
    [[ "${scan_total:-}" =~ ^[0-9]+$ && "${scan_new:-}" =~ ^[0-9]+$ ]] \
      || { echo "중단: 범주 검사 요약을 읽지 못했습니다(종료 코드 1). 미러 폴더는 건드리지 않았습니다." >&2; exit 2; } ;;
  *) echo "중단: 범주 검사 설정 · 실행 오류(종료 코드 $rc). 미러 폴더는 건드리지 않았습니다." >&2; exit 2 ;;
esac
if [ "$answer" = n ]; then
  stop_unpublished
elif [ "$answer" = y ]; then
  # NEVER: 수치 없는 y 를 받는 인자 · 환경 변수를 두지 않는다. 두 수가 글자까지 같을 때만 물음을 대신한다.
  [ "$want_total" = "$scan_total" ] && [ "$want_new" = "$scan_new" ] \
    || { echo "중단: 입력한 수치 $want_total · $want_new 와 지금 수치 $scan_total · $scan_new 가 다릅니다(걸린 줄 · 새 줄). 위의 새 줄을 확인한 뒤 다시 실행해 주십시오. 미러 폴더는 건드리지 않았습니다." >&2; exit 1; }
  scan_note="범주 검사 발견 ${scan_total}줄 · 새 줄 ${scan_new} 이 입력한 수치와 같아 계속(y 인자)"
elif [ "$rc" -eq 1 ]; then
  # WHY: 범주 검사는 «환자» 같은 일반 낱말도 잡아 이미 공개된 미러에서도 0줄이 아니다. 멈추는 대신 새 줄을 보이고 사람이 고른다.
  # 물음에서는 빈 입력 · 입력 끝 · y 가 아닌 답이 전부 멈춤이다.
  printf '계속 발행할까요? [y/N] '
  ans=""
  IFS= read -r ans || true
  ans=$(printf '%s' "$ans" | tr -d '[:space:]')
  echo
  if [ "$ans" != y ] && [ "$ans" != Y ]; then stop_unpublished; fi
  scan_note="범주 검사 발견 ${scan_total}줄 · 새 줄 ${scan_new} 을 확인하고 계속(사용자 y)"
fi
rc=0

echo "== 3/4 발행(미러 폴더 맞추기 + 커밋) =="
before=$(git -C "$TARGET" rev-parse -q --verify HEAD || echo none)
echo "(아래 «push는 직접 실행하세요» 안내는 다음 단계에서 이 스크립트가 처리합니다)"
bash "$SCRIPTS/public-export.sh" --publish "$TARGET" || rc=$?
[ "$rc" -eq 0 ] || { echo "중단: 발행이 실패했습니다(종료 코드 $rc). push 하지 않았습니다." >&2; exit "$rc"; }

# WHY: 사람이 확인한 것은 임시 정제본이고 발행은 public-export.sh 가 하네스에서 정제본을 다시 만든다. 그 사이(y/N 대기 · y 인자의 수치 대조 뒤 포함)에 하네스가 바뀌면
# 확인하지 않은 줄이 올라갈 수 있다(2026-12-08 검수). 발행된 미러를 «확인한 정제본» 과 견줘 새로 생긴 걸린 줄이 있으면 push 하지 않는다.
# 처음 검사가 0줄이었어도 한다. 줄기만 했거나 같으면 계속한다. 멈춘 뒤 다시 실행하면 공개본이 원격 기준이라 그 줄들이 새 줄로 다시 보인다.
# WHY: 3.5 에서 멈출 때 이번 실행이 만든 발행 커밋이 미러 저장소에 남으면, 사용자가 하네스에서 그 줄을 지우고 다시 실행했을 때 두 커밋이 함께
# push 되어 확인하지 않은 줄이 공개 이력에 남는다(2026-12-08 검수 3회차). 그래서 멈추는 모든 경로에서 브랜치를 발행 전 커밋으로 되돌린다.
# NEVER: git reset --hard 를 쓰지 않는다(작업 폴더를 덮어쓴다). update-ref 에 예상 옛 값을 줘 그 사이 브랜치가 움직였으면 실패하게 한다.
# 이번 실행이 만든 커밋 하나뿐일 때만 되돌리고(부모가 정확히 발행 전 커밋), 아니면 되돌리지 않고 직접 확인하라고 알린다. push 는 어느 경우도 하지 않는다.
undo_publish_commit() {
  local now parent="" ok=0
  now=$(git -C "$TARGET" rev-parse -q --verify HEAD || true)
  if [ -z "$now" ] || [ "$now" = "$before" ]; then return 0; fi
  if [ "$before" = none ]; then
    git -C "$TARGET" rev-parse -q --verify "$now^" >/dev/null 2>&1 || parent=none
  else
    parent=$(git -C "$TARGET" rev-parse -q --verify "$now^" 2>/dev/null || true)
  fi
  if [ "$parent" = "$before" ] && [ "$(git -C "$TARGET" symbolic-ref -q --short HEAD || true)" = "$branch" ]; then
    if [ "$before" = none ]; then
      git -C "$TARGET" update-ref -d "refs/heads/$branch" "$now" 2>/dev/null && ok=1
    else
      git -C "$TARGET" update-ref -m "public-publish-push: 확인하지 않은 발행 커밋 되돌림" "refs/heads/$branch" "$before" "$now" 2>/dev/null && ok=1
    fi
  fi
  if [ "$ok" = 1 ]; then
    echo "  발행 커밋(${now:0:10})을 되돌렸습니다: 미러 저장소의 $branch 를 발행 전 상태로 돌렸습니다. 미러 폴더의 파일은 그대로이고 다음 실행의 발행이 다시 맞춥니다. 다시 실행하면 이 줄들이 새 줄로 다시 보입니다." >&2
  else
    echo "  발행 커밋을 되돌리지 못했습니다(이번 실행이 만든 커밋 하나뿐이 아니거나 되돌리기에 실패). 미러 저장소($TARGET)에 확인하지 않은 커밋(${now:0:10})이 남아 있습니다. push 하지 않았으니 직접 확인해 주십시오." >&2
  fi
}
echo "== 3.5 발행본 재검사 =="
rrc=0
re_out=$(python3 -I "$SCRIPTS/public-publish-scan-diff.py" "$TARGET" "$WORK/stage" --max 1000) || rrc=$?
case "$rrc" in
  0) echo "확인한 정제본에 없던 걸린 줄: 없음" ;;
  1)
    read -r _ re_new <<< "$(summary_numbers "$re_out")"
    [[ "${re_new:-}" =~ ^[0-9]+$ ]] \
      || { echo "중단: 발행본 재검사 요약을 읽지 못했습니다. push 하지 않았습니다." >&2; undo_publish_commit; exit 2; }
    if [ "$re_new" -gt 0 ]; then
      printf '%s\n' "$re_out"
      echo "중단: 발행된 미러에 확인하지 않은 걸린 줄이 ${re_new}줄 있습니다(위 «공개본» 은 확인한 정제본, «새 줄» 은 확인 뒤에 생긴 줄). push 하지 않았습니다." >&2
      undo_publish_commit
      exit 1
    fi
    echo "확인한 정제본에 없던 걸린 줄: 없음" ;;
  *) echo "중단: 발행본 재검사 오류(종료 코드 $rrc). push 하지 않았습니다." >&2; undo_publish_commit; exit 2 ;;
esac
head=$(git -C "$TARGET" rev-parse -q --verify HEAD) || { echo "올릴 커밋이 없어 멈춥니다: $TARGET" >&2; exit 4; }
if [ "$head" = "$before" ]; then commit_note="커밋 없음(변경 없음)"; else commit_note="커밋 ${head:0:10}"; fi

echo "== 4/4 공개 미러 push =="
[ "$(git -C "$TARGET" symbolic-ref -q --short HEAD || true)" = "$branch" ] \
  || { echo "push 하지 않고 멈춥니다: 실행 중에 $TARGET 의 브랜치가 바뀌었습니다($branch → 다른 위치)." >&2; exit 4; }
check_mirror_origin || exit 4
remote=$(remote_commit) \
  || { echo "push 하지 않고 멈춥니다: 원격 상태를 조회하지 못했습니다. 네트워크 · 인증을 확인한 뒤 다시 실행해 주십시오(이어서 올립니다)." >&2; exit 5; }
[ "$remote" = "$remote0" ] \
  || { echo "push 하지 않고 멈춥니다: 확인하는 동안 원격 $branch 가 바뀌었습니다. 새 상태를 확인한 뒤 다시 실행해 주십시오." >&2; exit 5; }
if [ "$remote" = "$head" ]; then
  echo "올릴 것이 없습니다: 공개 미러가 이미 최신입니다(${head:0:10})."
  echo "요약: 게이트 통과 · $scan_note · $commit_note · push 안 함(올릴 것 없음)"
  exit 0
fi
if [ -n "$remote" ] && ! git -C "$TARGET" merge-base --is-ancestor "$remote" "$head"; then
  echo "push 하지 않고 멈춥니다: 원격 $branch 가 이 폴더의 기록과 갈라져 있습니다. 강제 push 는 하지 않으니 원격 상태를 확인해 주십시오." >&2
  exit 5
fi
git -C "$TARGET" push --no-follow-tags origin "refs/heads/$branch:refs/heads/$branch" \
  || { echo "push 가 실패했습니다. 원인을 해결한 뒤 같은 명령을 다시 실행하면 이어서 올립니다." >&2; exit 5; }
echo "요약: 게이트 통과 · $scan_note · $commit_note · push 함(origin/$branch ← ${head:0:10})"
