#!/usr/bin/env bash
# codex-iso-home.sh — Claude 가 부르는 codex(교차검증 · gen_gptimg.sh)의 격리 CODEX_HOME 준비 · 확인
# 의뢰서: intent/2026-12-18-harness-sync-skill.md 개정 1 결정 Z4 · D8 · D2 · 계획: docs/superpowers/plans/2026-12-20-harness-sync.md 7절 · 13절
# 설계 근거: ~/.codex 가 하네스 저장소를 가리키게 되면 그 홈의 AGENTS.md · 설정 · 훅 · 스킬이 모든 codex 호출에 실린다.
#   교차검증 호출은 규칙이 없는 고정 홈에서만 돌게 하고(이어쓰기가 CODEX_HOME/sessions 에 기대므로 고정), 게이트
#   scripts/external-model-gate.py 가 같은 조건을 호출마다 본다.
#
# 사용:  bash codex-iso-home.sh prepare   격리 홈을 만들고 · 확인한 뒤 절대 경로 한 줄을 표준 출력에 낸다
#        bash codex-iso-home.sh status    읽기만. 상태 한 줄을 내고 깨끗하면 0
#
# 계약:
#   · 홈 = $HOME/codex-exchange/.home, 0700. 링크이거나 실경로가 ~/.codex 와 같거나 ~/workspace/.codex 아래면 거부.
#     소유자가 현재 uid 가 아니거나 그룹 · 기타 쓰기 권한이 있으면 거부(고치지 않음). 부모 폴더 권한은 바꾸지 않는다(사용자 몫).
#     게이트(external-model-gate.py ISO_HOME_REL)도 이 고정 자리만 인정한다.
#   · auth.json = 원본(~/.codex/auth.json 의 realpath)을 가리키는 심볼릭 링크. 복사하지 않는다(D8).
#     REF: Codex 는 토큰 갱신 때 링크를 풀어 실제 파일에 쓴다(codex-rs/login/src/auth/storage.rs FileAuthStorage::write).
#   · 위험 파일(AGENTS.md · AGENTS.override.md · config.toml · hooks.json · hooks/ · skills/ 안의 .system 밖 항목)이
#     있으면 지우지 않고 종료 1. skills/.system 은 Codex 가 스스로 까는 내장 스킬 폴더라 위험으로 보지 않는다
#     (codex-rs/skills/src/lib.rs SYSTEM_SKILLS_DIR_NAME).
#   · auth.json 이 일반 파일이거나 다른 곳을 가리키면 지우지 않고 종료 1.
# 종료: 0 준비됨(status 는 깨끗함) · 1 사용자 확인 필요(원본 없음 · 위험 파일 · auth 이상 · 홈이 링크 · 하네스 홈 · 소유자 · 쓰기 권한) · 64 사용법
set -euo pipefail

usage() { echo "usage: codex-iso-home.sh prepare|status" >&2; exit 64; }
[[ $# -eq 1 ]] || usage
MODE="$1"
[[ "$MODE" == prepare || "$MODE" == status ]] || usage

PARENT="$HOME/codex-exchange"
ISO="$PARENT/.home"
ORIG_PATH="$HOME/.codex/auth.json"

fail() { echo "codex-iso-home: $*" >&2; exit 1; }

ORIG="$(realpath -e -- "$ORIG_PATH" 2>/dev/null)" && [[ -f "$ORIG" ]] \
  || fail "원본 로그인 파일이 없음: $ORIG_PATH — 'codex login' 이 먼저 필요"

if [[ -L "$PARENT" || -L "$ISO" ]]; then
  fail "격리 홈 경로가 심볼릭 링크임: $ISO — 확인 필요"
fi
if [[ ! -d "$ISO" ]]; then
  [[ "$MODE" == status ]] && { echo "없음: $ISO (prepare 필요)"; exit 1; }
  [[ -e "$ISO" ]] && fail "격리 홈 자리에 폴더가 아닌 것이 있음: $ISO"
  mkdir -p -- "$PARENT"
  mkdir -m 700 -- "$ISO"
fi

REAL="$(realpath -e -- "$ISO")"
CODEX_REAL="$(realpath -m -- "$HOME/.codex")"
REPO_REAL="$(realpath -m -- "$HOME/workspace/.codex")"
if [[ "$REAL" == "$CODEX_REAL" || "$REAL" == "$REPO_REAL" || "$REAL" == "$REPO_REAL"/* ]]; then
  fail "격리 홈 실경로가 하네스 규칙이 실리는 Codex 홈임: $REAL"
fi
# WHY: ~/codex-exchange 는 그룹 쓰기 가능(drwxrwxr-x, 2026-12-20 실측)이라 .home 은 다른 계정이 먼저 만들 수 있는 자리다(U2 검수 S2).
OWNER="$(stat -c %u -- "$ISO")"
[[ "$OWNER" == "$(id -u)" ]] || fail "격리 홈 소유자(uid $OWNER)가 현재 사용자가 아님(지우지 않음, 사용자 확인 필요): $ISO"
PERM="$(stat -c %a -- "$ISO")"
(( (8#$PERM & 8#022) == 0 )) || fail "격리 홈에 그룹 · 기타 쓰기 권한이 있음($PERM, 지우지 않음, 사용자 확인 필요): $ISO"

RISKY=()
for f in AGENTS.md AGENTS.override.md config.toml hooks.json hooks; do
  if [[ -e "$ISO/$f" || -L "$ISO/$f" ]]; then RISKY+=("$f"); fi
done
if [[ -e "$ISO/skills" || -L "$ISO/skills" ]]; then
  if [[ -L "$ISO/skills" || ! -d "$ISO/skills" ]]; then
    RISKY+=(skills)
  else
    while IFS= read -r -d '' e; do
      n="${e##*/}"
      if [[ "$n" != .system || -L "$e" || ! -d "$e" ]]; then RISKY+=("skills/$n"); fi
    done < <(find "$ISO/skills" -mindepth 1 -maxdepth 1 -print0)
  fi
fi
[[ ${#RISKY[@]} -eq 0 ]] || fail "격리 홈에 규칙 · 설정 파일이 있음(지우지 않음, 사용자 확인 필요): ${RISKY[*]} — 위치 $ISO"

AUTH="$ISO/auth.json"
if [[ -L "$AUTH" ]]; then
  [[ "$(realpath -m -- "$AUTH")" == "$ORIG" ]] || fail "auth.json 링크가 원본($ORIG)이 아닌 곳을 가리킴: $(readlink -- "$AUTH")"
elif [[ -e "$AUTH" ]]; then
  fail "auth.json 이 링크가 아닌 일반 파일임(지우지 않음, 사용자 확인 필요): $AUTH"
elif [[ "$MODE" == status ]]; then
  echo "auth.json 링크 없음: $ISO (prepare 필요)"; exit 1
else
  ln -s -- "$ORIG" "$AUTH"
fi

if [[ "$MODE" == status ]]; then
  [[ "$(stat -c %a -- "$ISO")" == 700 ]] || { echo "권한이 0700 이 아님: $ISO (prepare 가 고침)"; exit 1; }
  echo "깨끗함: $REAL (auth.json → $ORIG)"
  exit 0
fi
chmod 700 -- "$ISO"
echo "$REAL"
