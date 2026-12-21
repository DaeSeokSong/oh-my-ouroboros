"""external-model-gate.py — 외부 모델(Grok·Codex) 호출 직전 PreToolUse(Bash) 게이트

■ 판정 (둘 다 통과해야 허용)
  1) 모델·effort 명시: 이 세션 **main transcript** 의 마지막 실제 사용자 메시지(도구 결과·시스템 주입 제외)에
     명령의 모델 문자열과 effort 단어가 글자 그대로 들어 있어야 한다. subagent 가 호출해도 subagent 의
     spawn prompt(main 이 쓴 글)가 아니라 사용자 메시지를 본다 — 그래서 transcript_path 가 sidechain 이면
     session_id 로 main transcript 를 찾는다.
     **클릭 답 인정**: 마지막 사용자 메시지에
     글자가 없으면 그 메시지 **뒤에** 온 AskUserQuestion 답(user 항목의 tool_result, tool_use_id 가 assistant 의
     AskUserQuestion tool_use 이고 toolUseResult.questions 가 있는 것)의 답 문자열에서 같은 검사를 한다. Bash 등
     다른 도구 결과에 같은 문장이 찍혀도 id 가 다르므로 불인정. 앞선 메시지의 답은 이번 요청에 안 쓴다(매회 질문 유지).
     **결정 팝업 답 인정**: 같은 구간의 결정 팝업 확정 메시지(origin=plugin·decision-popup)도 클릭 답으로
     친다. 각 줄의 답 부분만 본다(popup_answers 의 WHY 주석).
     크로스 세션 피어 메시지(<cross-session-message>)는 user 항목으로 기록되지만 사용자 글자가 아니다 — 제외(2026-09-03 실측).
  2) 전송 전 검사: external_send_preflight.py 를 도구가 닿는 트리(Grok=교환 디렉터리, Codex=-C 인자 또는 cwd)에
     실행해 차단 0건(exit 0).

■ 대상 명령
  · tools/grok-exchange/grok-ask.sh   (--model 기본 grok-4.7, --effort 기본 xhigh — 생략해도 기본값이 사용자 글자에 있어야 한다)
  · scripts/gen_gptimg.sh              (--model, --effort 둘 다 필수 — 2026-11-05 게이트 대상 편입, 아래 «gen_gptimg.sh» 항)
  · codex exec …                       (-m/--model, -c model_reasoning_effort=…)
  · codex-companion.mjs task …         (--model, --effort — /codex:rescue 플러그인 경로)
  대상이 아니면 즉시 통과(출력 없음). 해석 불가(jq·json 오류·transcript 없음)는 fail-closed.

■ fail-closed 근거
  판정 도중 예상 못 한 예외가 나면 훅이 비정상 종료하고, 그 경우 도구 호출은 차단 없이 그대로 진행된다.
  그래서 진입점을 try/except 로
  감싸 어떤 예외든 deny 로 떨어뜨린다. preflight 하위 프로세스는 전체 마감(DEADLINE_S=50초)을 공유한다.
  settings.json 의 훅 timeout 이 60초라, 그 안에 끝나지 않으면 훅 자체가 잘려 같은 무차단 통과가 된다.

■ 래퍼 추적
  xhigh 호출은 Bash 10분 한도 때문에 `setsid bash 래퍼.sh &` 로 백그라운드 기동하는 관행이 정착돼 있다.
  명령 위치 토큰이 위 대상이 아니고 실재하는 셸 래퍼 파일(.sh 확장자 또는 #! 셔뱅, 256KB 이하)이면
  그 파일의 주석 아닌 각 논리행을 1단계만 재분류한다. 줄 끝 백슬래시 연속행은 한 논리행으로 합친 뒤 본다.
  래퍼 안 `codex exec` 의 CODEX_HOME 은 그 논리행의 `CODEX_HOME=` 접두가 먼저이고, 없으면 같은 파일 앞쪽의
  한 줄짜리 `export CODEX_HOME=<값>` 줄 가운데 마지막 것의 값이다. 순수 export 한 줄이 아닌데 CODEX_HOME 을 적은 줄이 있으면
  그 줄부터(같은 줄의 codex 포함) export 값은 판정 불능(거부)이다. export 값을 받는 codex 줄의 접두도 아래 허용 목록 안이어야 한다.

■ 격리 CODEX_HOME (2026-12-20, 의뢰서 intent/2026-12-18-harness-sync-skill.md 개정 1 결정 Z4 · D8 · D2)
  REQUIRE_ISOLATED_CODEX_HOME 이 참이면 `codex exec`(와 `codex exec resume`)는 같은 세그먼트 앞의 `CODEX_HOME=<절대 경로>`
  (`env CODEX_HOME=…` 포함)가 있어야 한다. 그 폴더는 하네스 규칙이 실리지 않는 고정 격리 홈 ~/codex-exchange/.home 이어야 한다:
  ~/.codex 와 같지 않고 ~/workspace/.codex 밖, realpath 가 고정 격리 홈과 같음, 소유자가 현재 uid 이고 그룹 · 기타 쓰기 권한 없음,
  위험 파일(AGENTS.md · AGENTS.override.md · config.toml · hooks.json · hooks/ · skills/ 안의 .system 밖 항목) 없음,
  auth.json 은 원본(~/.codex/auth.json 의 realpath)을 가리키는 링크. 준비는 scripts/codex-iso-home.sh prepare.
  같은 세그먼트에 CODEX_HOME 할당이 둘 이상이거나 `-u CODEX_HOME` 처럼 다른 꼴로 적혔거나, 할당과 codex 사이에
  허용 목록(setsid · nohup · `timeout <기간>` · 옵션 없는 env 와 그 뒤 VAR=값) 밖의 토큰이 하나라도 있으면 판정 불능(거부)이다.
  환경을 비우는 꼴(env -i 변형 · exec -c · setpriv --reset-env · su · runuser · sudo 등)을 글자로 따라가지 않고 허용 목록으로 닫는다.
  codex 플러그인(codex-companion.mjs) 경로는 이 규칙을 받지 않는다: broker 가 작업 폴더마다 하나 떠서 재사용되고 그 app-server 는
  broker 를 띄운 때의 환경으로 돌아(플러그인 1.0.6 lib/broker-lifecycle.mjs ensureBrokerSession), 명령 앞 CODEX_HOME 이 격리를 보장하지 못한다.
  그 경로는 하네스 설정이 실린 채로 돈다.

■ 분류 규칙
  · 접두 명령의 옵션(`bash -e 래퍼.sh`·`nohup setsid bash -x …`): 접두를 걷어낸 뒤 `-` 로 시작하는 토큰을 건너뛴다.
  · 한 명령의 여러 호출: classify_all 로 전부 본다.
  · 같은 옵션 중복(`-m a -m b`): 실제로 쓰이는 값은 뒤 값이다. 정당한 용법이 없으므로 차단한다.
    ■ gen_gptimg.sh (2026-11-05, 의뢰서 intent/2026-11-05-gptimg-direct-generation.md): grok-ask.sh 와 같은 «알려진 래퍼» 로 이름 판정한다.
      · `--model`·`--effort` 가 둘 다 있어야 하고(없으면 차단) 이번 사용자 메시지나 그 뒤 팝업·AskUserQuestion 답에 글자가 있어야 통과한다.
      · 래퍼 파일 안의 `codex exec … -s workspace-write`(그림을 쓰려면 read-only 일 수 없다)는 다시 스캔하지 않는다. 래퍼 밖에서 직접 부른
        `codex exec -s workspace-write` 는 종전처럼 차단이다.
      · 이름만 보면 아무 폴더의 같은 이름 파일이 안쪽 검사를 피한다(2026-10-01 감사). 그래서 실경로가 하네스 scripts/gen_gptimg.sh 가 아닌
        같은 이름 파일은 모델·effort 판정에 더해 안쪽 줄도 분류한다. 실경로를 풀지 못하는 `$HOME/…` 꼴도 이 쪽이라 한 번 더 읽힌다.
      · 서브에이전트(훅 입력에 agent_id 가 있음)의 호출은 사용자 글자와 무관하게 차단한다. 실행은 main 만 한다.
      · 사전검사(트리)는 하지 않는다: 래퍼가 호출마다 만드는 빈 폴더(mktemp, 저장소 밖)만 Codex 에 열리므로 훑을 트리가 없다.
        대신 그림 설명문(프롬프트)은 codex exec 와 같이 고신뢰 비밀값 패턴으로 거른다. 같은 한계: 명령문 리터럴만 본다.

  ■ 막지 못하는 것 (알려진 한계 — 이 목록 자체가 규약이다)
    · 래퍼 속 래퍼(깊이 2 이상). 셸 래퍼 1단계만 따라간다.
    · 파이썬·노드 등 다른 언어로 쓴 래퍼. 셸 스크립트만 읽는다.
    · `bash -c "…"` 처럼 인용 문자열 안에 넣어 실행하는 경우.
    · `eval`·`source` 로 조립·주입해 실행하는 경우.
    · 접두 제거 목록 밖의 명령을 앞에 세우는 경우(목록: bash·sh·nohup·time·env·exec·setsid·nice·timeout·stdbuf·ionice·taskset·command·sudo·doas — basename 비교, 소괄호·중괄호 묶음은 벗김, 접두 뒤 옵션 값은 첫 codex·grok-ask.sh·node 토큰부터 다시 본다).
    · 변수로 조립한 명령 이름(`C=grok-ask.sh; bash "$C"` 처럼 실행 시점에야 이름이 정해지는 것).
    · 상대 경로로 적힌 래퍼. 적힌 그대로 파일을 열기 때문에 훅의 실행 디렉터리가 다르면 못 연다.
    · 래퍼 안 `export CODEX_HOME=…` 줄이 조건문 · 함수 안에 있어 실제로는 실행되지 않는 경우. 줄 꼴만 보고 앞쪽 줄이면 인정한다.
    · 래퍼 안에서 source · eval 이나 이름을 조립한 export(`export "$N"=…`)로 CODEX_HOME 을 바꾸는 경우. 글자 «CODEX_HOME» 이 없는 줄은 보지 않는다.
    · 검사 뒤 실행 전에 다른 프로세스가 ~/codex-exchange/.home 안을 바꾸는 경우. 소유자 · 권한 검사(남이 쓸 수 없는 폴더)로 줄이지만 닫지는 못한다.
    · Codex 가 CODEX_HOME 과 상관없이 읽는 ~/.agents/skills 와 작업 폴더 조상들의 .agents/skills. 격리 홈으로는 막지 못한다.
  이 게이트는 «매번 기억해서 지킨다» 대신 서는 1차 방어선이지 우회 불가 통제가 아니다.
  우회 의도가 있으면 뚫리며, 뚫리는 경로를 위에 적어 두는 것이 목적이다.

■ 우회 금지
  명령에 주석으로 모델을 적거나 spawn prompt 에 넣는 것은 명시가 아니다. 통과 조건은 오직 사용자 메시지 원문이다.
  «지난번처럼»·«늘 쓰던 걸로»·compact 요약의 «게이트 답 재사용» 은 전부 불일치로 판정한다.
  정본 규칙: rules-lazy/codex-model-gate.md · skills/grok/SKILL.md Step 1.5
  2026-10-17 보강(Codex 반례): `codex exec -C` 는 절대 경로만(상대·~·$HOME 은 훅이 풀지 않아 사전검사 트리와 실제 루트가 어긋난다),
  `codex exec` 의 프롬프트 본문도 고신뢰 비밀값 패턴(sk-·AKIA·xox[bp]-·ntfy.sh/·개인키)으로 검사한다. 본문 검사는 명령문의 리터럴만 본다:
  `$(cat …)`·변수·stdin·분할 문자열·codex 플러그인 경유 프롬프트·래퍼 파일 속 호출은 못 본다.
■ Grok 이 이어받은 세션 (의뢰서 intent/2026-12-06-grok-session-gate-compat.md)
  tool_name 은 grok_compat.claude_name() 으로 바꿔 본다(run_terminal_command → Bash). transcript_path 가 Grok 기록이면
  grok_compat.claude_entries() 가 옮긴 Claude 항목으로 같은 판정을 한다(선택 창 답의 고른 라벨 · 직접 입력 글 = Claude 답 문자열).
  훅 입력의 toolInputTruncated 가 false 가 아니면(Grok 이 128KiB 넘는 입력의 긴 문자열 끝을 잘랐음) 셸 명령을 막는다.
  grok_compat.py 를 못 불러오면 Bash 와 Claude 기록은 종전대로 보고, Bash 아닌 이름에 잘린 입력이나 외부 모델 호출 명령이 실려 오면 막는다.
  회귀 테스트: python3 ~/.claude/scripts/tests/test_external_model_gate.py (자체 완결) — 이 파일을 고치면 먼저 돌린다.
  Grok 짝 시험: scripts/tests/test_grok_compat.py
REF: knowledge/harness/code-history/scripts__external-model-gate.py.md
"""
from __future__ import annotations

import importlib.util
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
PREFLIGHT = HOME / ".claude/scripts/external_send_preflight.py"
EXCHANGE = HOME / "grok-exchange"
EFFORTS = ("xhigh", "high", "medium", "low", "max", "minimal")
DEADLINE_S = 50.0   # WHY: settings.json 훅 timeout(60초)보다 짧게 — 사전검사 전체가 공유하는 마감
# WHY: Grok 기록은 끝에서 이만큼만 읽는다(plan-confirm-gate.py SCAN_LIMIT_BYTES 와 같은 64MB). 앞이 잘리면 더 오래된 사용자 글 · 답만 빠지므로
# 마지막 사용자 글을 못 찾거나 그 뒤 답의 질문 호출을 못 찾아 막는 쪽으로만 틀린다.
GROK_SCAN_LIMIT_BYTES = 64 * 1024 * 1024
# WHY: 2026-12-20 결정 Z4(intent/2026-12-18-harness-sync-skill.md 개정 1). 계획 docs/superpowers/plans/2026-12-20-harness-sync.md 4.1 절 C5 점검이 이 값을 읽는다.
REQUIRE_ISOLATED_CODEX_HOME = True
# REF: 목록은 계획 7절 · U2 명세의 «위험 파일»(skills/ 는 codex_home_problem 이 따로 본다). 전역 지시 파일 근거는 codex-rs/codex-home/src/instructions/mod.rs
ISO_RISK_NAMES = ("AGENTS.md", "AGENTS.override.md", "config.toml", "hooks.json", "hooks")
HOME_AMBIGUOUS = "<판정 불능>"
ISO_HOME_REL = "codex-exchange/.home"   # WHY: scripts/codex-iso-home.sh 의 ISO 와 같은 자리(2026-12-20 U2 검수 S1)


def deny(reason: str) -> None:
    print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                             "permissionDecision": "deny",
                                             "permissionDecisionReason": reason}}, ensure_ascii=False))
    sys.exit(0)


PREFIX_CMDS = ("bash", "sh", "nohup", "time", "env", "exec", "setsid", "nice",
               "timeout", "stdbuf", "ionice", "taskset", "command", "sudo", "doas", "xargs", "flock")
LAUNCHERS = ("codex", "grok-ask.sh", "gen_gptimg.sh", "node")
DURATION_RX = re.compile(r"^\d+(?:\.\d+)?[smhd]?$")


def _logical_lines(text: str):
    # NEVER: 주석 줄(#)의 줄 끝 백슬래시로 다음 줄을 잇지 않는다(셸과 같다). 이으면 주석이 뒤 실행 줄을 삼켜 감춘다.
    buf = ""
    for line in text.splitlines():
        buf += line
        if buf.endswith("\\") and not buf.lstrip().startswith("#"):
            buf = buf[:-1] + " "
            continue
        yield buf
        buf = ""
    if buf:
        yield buf


def _segments(cmd: str):
    for _prefix, toks in _segments_p(cmd):
        yield toks


def _segments_p(cmd: str):
    # WHY: 걷어 낸 접두 토큰을 함께 내야 같은 세그먼트의 CODEX_HOME= 할당을 읽는다(접두 제거가 VAR= 토큰을 지운다, 2026-12-20 Z4).
    # WHY: 단일 `&`(백그라운드)도 구분자다(2026-10-02 I: `sleep 1 & codex exec …` 의 codex 가 sleep 의 인자로 묻혔다). `2>&1`·`&>`·`|&` 의 `&` 는 구분자가 아니다.
    # 따옴표 안의 `|` 도 구분자로 자르는 기존 동작은 그대로다: `grep "a|codex exec" f` 가 전송으로 오분류되는 닫힘 방향 오탐을 알고 둔다.
    for seg in re.split(r"\s*(?:&&|\|\||\|&|;|\||(?<![>&])&(?![>&])|\n)\s*", "\n".join(_logical_lines(cmd))):
        # WHY: 2026-10-01 P6 보안 재검수 H: `(codex exec …)`·`{ codex exec …; }`·`$(codex exec …)` 의 묶음 기호가 head 를 가려 분류가 샜다 — 양끝 묶음 기호를 벗긴다.
        seg = re.sub(r"[\s)}`]+$", "", re.sub(r"^(?:[\s({`]|\$\()+", "", seg.strip()))
        if not seg:
            continue
        try:
            toks = shlex.split(seg, posix=True)
        except ValueError:
            toks = [t.strip("\"'") for t in seg.split()]
        full = list(toks)
        stripped = False
        while toks:
            # WHY: 실행 파일은 basename 으로 비교한다(`/usr/bin/env`·`/usr/bin/sudo` — 2026-10-01 P6 보안 재검수 H)
            if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[0]) or os.path.basename(toks[0]) in PREFIX_CMDS:
                toks.pop(0)
                stripped = True
                continue
            if stripped and DURATION_RX.match(toks[0]):
                toks.pop(0)
                continue
            # WHY: 접두 명령의 옵션 (`bash -e 래퍼.sh`·`nohup setsid bash -x 래퍼.sh`).
            # 2026-09-08 security 재현: 옵션에서 루프가 멈춰 head 가 `-e` 가 되는 바람에 분류가 통째로 샜다.
            # `-` 로 시작하는 토큰만 건너뛴다. 값이 따로 오는 옵션(`env -u VAR cmd`)의 값을 옵션으로 오해하지 않기 위해서다.
            if stripped and toks[0].startswith("-"):
                toks.pop(0)
                continue
            break
        if toks:
            yield full[:len(full) - len(toks)], toks
            # WHY: 접두를 걷은 뒤에도 head 가 호출 이름이 아니면(`env -u X codex exec` 의 X 같은 옵션 값) 첫 호출 이름 토큰부터 한 번 더 낸다.
            # 판정이 애매하면 전송으로 본다(D3, docs/superpowers/plans/2026-10-01-harness-structural-redesign.md) — 그래서 원래 목록도 위에서 그대로 냈다(래퍼 파일 head 판정 보존).
            if stripped and os.path.basename(toks[0]) not in LAUNCHERS:
                for i, t in enumerate(toks):
                    if os.path.basename(t) in LAUNCHERS:
                        yield full[:len(full) - len(toks) + i], toks[i:]
                        break


PLUGIN_SEND_SUBCMDS = ("task", "review", "adversarial-review", "transfer")


class DuplicateFlag(Exception):
    """같은 옵션이 두 번 이상 쓰였다는 신호.

    2026-09-08 security 재현: `-m a -m b` 처럼 두 번 적으면 실제로는 뒤 값이 쓰이는데 종전 판정은 앞 값만 읽었다.
    사용자 메시지에 앞 값만 적어 두고 뒤에 다른 모델을 붙이면 게이트가 열린다. 정당한 용법이 없으므로 차단한다.
    """


CODEX_VALUE_OPTS = frozenset((
    "-c", "--config", "-m", "--model", "-C", "--cd", "-s", "--sandbox", "-p", "--profile", "-i", "--image",
    "-a", "--ask-for-approval", "--add-dir", "--color", "--output-schema", "-o", "--output-last-message",
    "--local-provider", "--enable", "--disable"))


def _codex_split(toks):
    opts, positionals, i = [], [], 1
    while i < len(toks):
        t = toks[i]
        if t.startswith("-"):
            opts.append(t)
            if "=" not in t and t in CODEX_VALUE_OPTS and i + 1 < len(toks):
                i += 1
                opts.append(toks[i])
        else:
            positionals.append(t)
        i += 1
    return opts, positionals


def _codex_exec_options(toks):
    opts, positionals = _codex_split(toks)
    # WHY: 2026-10-01 P6 보안 재검수 H: 값을 받는 줄 모르는 전역 옵션(`codex --foo bar exec`)의 값이 첫 위치 인자가 돼 exec 를 가렸다.
    # 위치 인자 어디든 exec·e 가 있으면 exec 로 본다 — 판정 불능은 전송(D3).
    if any(p in ("exec", "e") for p in positionals):
        return [toks[0]] + opts
    return None


# WHY: codex `-c`/`--config` 허용 키 (2026-10-17 검수팀): 모델 선택·읽기 성격 키와 «MCP 끄기»·«읽기 전용 샌드박스» 만 연다. 임의 키(mcp_servers.*.command 로 서버 실행,
# shell_environment_policy.* 로 환경 노출, sandbox_workspace_write.* 로 쓰기 범위 확장 등)는 -s read-only 와 MCP 끄기를 무력화하므로 목록 밖은 전부 거부한다. (키 정규식, 값 정규식 또는 None=아무 값)
CODEX_CONFIG_OK = (
    (r"model_reasoning_effort|model_reasoning_summary|model_verbosity|model_provider|model", None),
    (r"mcp_servers\.[A-Za-z0-9_-]+\.enabled", r"false"),
    (r"sandbox_mode", r"read-only"),
)


def codex_config_violation(cmd: str):
    for toks in _segments(cmd):
        if os.path.basename(toks[0]) != "codex":
            continue
        opts, pos = _codex_split(toks)
        if not any(p in ("exec", "e") for p in pos):
            continue
        for i, t in enumerate(opts):
            if t == "--add-dir" or t.startswith("--add-dir="):
                return "--add-dir 은 읽기·쓰기 범위를 -C 밖으로 넓힌다"
            if t in ("-c", "--config") and i + 1 < len(opts):
                kv = opts[i + 1]
            elif t.startswith("--config="):
                kv = t[len("--config="):]
            elif t.startswith("-c") and not t.startswith("--") and len(t) > 2:
                kv = t[2:].lstrip("=")
            else:
                continue
            key, _, val = kv.partition("=")
            key, val = key.strip(), val.strip().strip("\"'").strip()
            if not any(re.fullmatch(k, key) and (v is None or re.fullmatch(v, val)) for k, v in CODEX_CONFIG_OK):
                return f"-c/--config 키 «{key[:60]}» 는 허용 목록 밖이다"
    return None


SANDBOX_BYPASS = (
    r"--dangerously[a-z-]*|--yolo|--full-?auto",
    r"(?:^|\s)(?:-a|--ask[a-z-]*)(?:\s+|=)never\b",
    r"approval_policy\s*=\s*\W*never",
    r"sandbox_mode\s*=\s*\W*(?!read-only)[a-z]",
)

PROMPT_SECRET_PATTERNS = (
    ("sk- 키", r"sk-[A-Za-z0-9]{20,}"),
    ("Anthropic 키", r"sk-ant-[A-Za-z0-9_-]{20,}"),
    ("OpenAI 프로젝트 키", r"sk-proj-[A-Za-z0-9_-]{20,}"),
    ("GitHub 토큰", r"ghp_[A-Za-z0-9]{36}|github_pat_[A-Za-z0-9_]{20,}"),
    ("AWS 키", r"AKIA[0-9A-Z]{16}"),
    ("Slack 토큰", r"xox[bp]-[A-Za-z0-9-]{8,}"),
    ("ntfy 주제", r"ntfy\.sh/[A-Za-z0-9_-]{8,}"),
    ("개인키", r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)


def prompt_secret_names(prompts):
    # NEVER: 프롬프트 본문 검사(이 함수)에는 preflight 의 일반 `token:` 대입 패턴을 쓰지 않는다. 프롬프트는 설명문이라 `token: validation_logic` 같은 문장이 오탐된다(security 재검수).
    blob = "\n".join(prompts)
    return [name for name, rx in PROMPT_SECRET_PATTERNS if re.search(rx, blob)]


def _prefix_keeps_env(toks):
    # WHY: 2026-12-20 U2 검수 반송(security · reviewer): 환경을 비우는 꼴을 글자로 막으면 `env -iu X` · `env --ignore-e` · `exec -c` ·
    # setpriv --reset-env · su · runuser 처럼 표기 변형이 샌다. 그래서 환경을 그대로 넘기는 것이 확실한 접두만 허용 목록으로 둔다.
    i = 0
    while i < len(toks):
        name = os.path.basename(toks[i])
        if name in ("setsid", "nohup"):
            i += 1
        elif name == "timeout" and i + 1 < len(toks) and DURATION_RX.match(toks[i + 1]):
            i += 2
        elif name == "env":
            i += 1
            while i < len(toks) and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", toks[i]):
                i += 1
        else:
            return False
    return True


def codex_home_from_prefix(prefix):
    # NEVER: 할당 뒤 접두가 허용 목록(setsid · nohup · timeout <기간> · 옵션 없는 env 와 VAR=값) 밖이면 codex 가 받는 값을 확정할 수 없어 인정하지 않는다.
    idx = [i for i, t in enumerate(prefix) if t.startswith("CODEX_HOME=")]
    if not idx and not any("CODEX_HOME" in t for t in prefix):
        return None
    if len(idx) != 1 or sum("CODEX_HOME" in t for t in prefix) != 1 or not _prefix_keeps_env(prefix[idx[0] + 1:]):
        return HOME_AMBIGUOUS
    return prefix[idx[0]].split("=", 1)[1]


def iso_home_owner_problem(path):
    st = os.lstat(path)
    if st.st_uid != os.getuid():
        return f"폴더 {path} 의 소유자(uid {st.st_uid})가 현재 사용자가 아니다"
    if st.st_mode & 0o022:
        return f"폴더 {path} 에 그룹 · 기타 쓰기 권한이 있다({oct(st.st_mode & 0o777)})"
    return None


def codex_home_problem(value):
    if value is None:
        return "가 없다"
    if value == HOME_AMBIGUOUS:
        return ("를 판정할 수 없다(할당이 둘 이상 · `-u CODEX_HOME` · 할당 뒤 허용 목록 밖 접두(env 옵션 · sudo · exec 등), "
                "또는 래퍼에서 export 뒤 CODEX_HOME 을 다른 꼴로 건드림)")
    if not value or re.search(r"""[\s;|&$`"'\\*?\[\]{}()<>!~]""", value):
        return f"값 «{value[:80]}» 에 전개 · 구분 문자가 있다"
    if not value.startswith("/"):
        return f"값 «{value[:80]}» 이 절대 경로가 아니다"
    real = os.path.realpath(value)
    repo = os.path.realpath(HOME / "workspace/.codex")
    if real == os.path.realpath(HOME / ".codex") or real == repo or real.startswith(repo + os.sep):
        return f"가 하네스 규칙이 실리는 Codex 홈({real})이다"
    fixed = os.path.realpath(HOME / ISO_HOME_REL)
    # WHY: 2026-12-20 U2 검수 S1: 격리 홈은 prepare 가 만드는 한 곳만 인정한다(게이트 · codex-iso-home.sh 같은 기준).
    if real != fixed:
        return f"가 고정 격리 홈({fixed})이 아니다(실경로 {real})"
    if not os.path.isdir(real):
        return f"폴더 {real} 이 없다"
    owner = iso_home_owner_problem(real)
    if owner:
        return owner
    home = Path(real)
    bad = [n for n in ISO_RISK_NAMES if os.path.lexists(home / n)]
    skills = home / "skills"
    if os.path.lexists(skills):
        if skills.is_symlink() or not skills.is_dir():
            bad.append("skills")
        else:
            # WHY: Codex 는 시작할 때 내장 스킬을 $CODEX_HOME/skills/.system 에 스스로 깐다(codex-rs/skills/src/lib.rs SYSTEM_SKILLS_DIR_NAME, 이 서버 ~/.codex/skills 도 .system 하나뿐).
            bad += [f"skills/{e.name}" for e in skills.iterdir() if e.name != ".system" or e.is_symlink() or not e.is_dir()]
    if bad:
        return f"폴더 {real} 에 규칙 · 설정 파일이 있다({', '.join(sorted(bad))})"
    auth = home / "auth.json"
    orig = os.path.realpath(HOME / ".codex/auth.json")
    if not auth.is_symlink() or os.path.realpath(auth) != orig or not os.path.isfile(orig):
        return f"폴더 {real} 의 auth.json 이 원본({orig})을 가리키는 링크가 아니다"
    return None


def _classify_tokens(toks, prefix=()):

    def val(flag_names, default=None):
        found = []
        for i, t in enumerate(toks):
            for f in flag_names:
                if t == f and i + 1 < len(toks):
                    found.append(toks[i + 1])
                elif t.startswith(f + "="):
                    found.append(t.split("=", 1)[1])
        if len(found) > 1:
            raise DuplicateFlag("/".join(flag_names))
        return found[0] if found else default

    head = os.path.basename(toks[0])
    if head == "grok-ask.sh":
        return ("grok", val(["--model"], "grok-4.7"), val(["--effort"], "xhigh"), str(EXCHANGE), True, None)
    if head == "gen_gptimg.sh":
        return ("gptimg", val(["--model"]), val(["--effort"]), None, True, None)
    opts = _codex_exec_options(toks) if head == "codex" else None
    if opts is not None:
        # WHY: 2026-10-01 P6 검수: `codex -C /x exec hi`·`codex --cd /x -m m exec hi`·별칭 `e` 처럼 전역 옵션이 앞서도 exec 이다.
        # 옵션과 그 값만 모은 목록(opts)을 읽으므로 프롬프트·하위명령 토큰은 -m·-c·-s 값으로 오인되지 않는다.
        toks = opts
        # WHY: 2026-10-01 감사: 모든 토큰을 훑으면 프롬프트 속 `model_reasoning_effort="high"` 같은 글이 effort 를 덮는다.
        # 옵션 위치의 값(`-c`·`--config` 바로 다음 토큰, `--config=` 뒤)만 인정한다.
        eff = None
        for i, t in enumerate(toks):
            if t in ("-c", "--config") and i + 1 < len(toks):
                cand = toks[i + 1]
            elif t.startswith("--config="):
                cand = t.split("=", 1)[1]
            else:
                continue
            m = re.match(r'model_reasoning_effort=["\']?([a-z]+)', cand)
            if m:
                eff = m.group(1)
        # WHY: §0: `-s read-only` 없는 호출도 금지다(판정 불능=거부). 값은 main 이 거부 문구에 쓴다.
        return ("codex-exec", val(["-m", "--model"]), eff, val(["-C", "--cd"]),
                val(["-s", "--sandbox"]) == "read-only", codex_home_from_prefix(prefix))
    # WHY: 2026-10-01 감사: task 만 보면 /codex:review·adversarial-review·transfer 가 게이트·사전검사 없이 나간다. 전부 전송이다.
    if head == "node" and len(toks) > 2 and os.path.basename(toks[1]) == "codex-companion.mjs" \
            and any(s in toks[2:] for s in PLUGIN_SEND_SUBCMDS):
        return ("codex-plugin", val(["--model"]), val(["--effort"]), None, True, None)
    return None


MAX_WRAPPER_BYTES = 256 * 1024


# WHY: 2026-11-05: 면제가 아니라 «알려진 래퍼» 식별용이다. 하네스의 실경로와 같은 파일만 안쪽 `codex exec` 줄을 다시 읽지 않는다(classify_all 참조).
KNOWN_GPTIMG = Path(__file__).resolve().parent / "gen_gptimg.sh"


def _is_known_gptimg(head_tok):
    try:
        return Path(os.path.expanduser(head_tok.strip("\"'"))).resolve() == KNOWN_GPTIMG
    except OSError:
        return False


def _classify_wrapper_file(head_tok):
    p = Path(os.path.expanduser(head_tok.strip("\"'")))
    try:
        if not p.is_file() or p.stat().st_size > MAX_WRAPPER_BYTES:
            return []
        text = p.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    lines = list(_logical_lines(text))
    if not (p.suffix == ".sh" or (lines and lines[0].startswith("#!"))):
        return []
    hits = []
    exported = None
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        # NEVER: CODEX_HOME 을 건드리는 줄은 그 줄을 분류하기 전에 판정 불능으로 둔다. 뒤에 두면 같은 줄의
        # `unset CODEX_HOME; codex exec` · `export CODEX_HOME=~/.codex; codex exec` 가 앞 export 값으로 통과한다(2026-12-20 U2 검수 B2).
        if "CODEX_HOME" in line:
            m = re.fullmatch(r"export\s+CODEX_HOME=(\S+)", line)
            try:
                toks = shlex.split(line) if m else []
            except ValueError:
                toks = []
            exported = toks[1].split("=", 1)[1] if len(toks) == 2 else HOME_AMBIGUOUS
        for prefix, toks in _segments_p(line):
            hit = _classify_tokens(toks, prefix)
            if hit:
                if hit[0] == "codex-exec" and hit[5] is None:
                    hit = hit[:5] + (exported if exported is None or _prefix_keeps_env(prefix) else HOME_AMBIGUOUS,)
                hits.append(hit)
    return hits


def classify_all(cmd: str):
    hits = []
    for prefix, toks in _segments_p(cmd):
        hit = _classify_tokens(toks, prefix)
        if hit:
            hits.append(hit)
            # WHY: 하네스 실경로의 gen_gptimg.sh 는 안쪽(-s workspace-write 의 codex exec)을 다시 읽지 않는다. 같은 이름의 다른 파일(2026-10-01 감사)은 안쪽도 본다.
            if hit[0] == "gptimg" and not _is_known_gptimg(toks[0]):
                hits.extend(_classify_wrapper_file(toks[0]))
            continue
        hits.extend(_classify_wrapper_file(toks[0]))
    return hits


def classify(cmd: str):
    hits = classify_all(cmd)
    return hits[0] if hits else None


ASK_PREFIXES = ("Your questions have been answered:", "The user answered:")   # WHY: 옛 문구 + Claude Code 2.1.286 이후 문구 (2026-10-01 실측)
NON_USER_PREFIXES = ("Base directory for this skill:", "[SYSTEM NOTIFICATION", "[Subagent hand-back]",
                     "This session is being continued from a previous conversation",
                     "Another Claude session sent a message",
                     "[Request interrupted by user")   # WHY: 인터럽트 안내문(2026-10-01 감사): 사람이 친 글자가 아닌데 직전 선택을 가려 정당한 호출을 막았다


def _is_non_user(d: dict, t: str) -> bool:
    # WHY: 스킬 본문·compact 요약·자동 알림·피어/subagent 전달문은 사용자 글자가 아니다. 이 본문의 모델 이름
    # (예: skills/grok/SKILL.md 의 «grok-4.6 … xhigh»)으로 게이트가 열리면 사용자 선택 없이 통과하는 세탁 경로가 되고(2026-10-01
    # 보안 검수 실측), 반대로 스킬 호출 때문에 «마지막 사용자 메시지»가 스킬 본문으로 바뀌면 그 앞의 진짜 지정을 못 봐 정당한
    # 호출까지 막힌다. 식별은 기록의 구조 필드(isMeta·isCompactSummary·origin)가 우선이고 본문 접두는 보조다.
    # 실측 모양: 스킬 주입=isMeta:true / compact 요약=isCompactSummary:true / 자동 알림·피어·subagent 전달=origin 이
    # {"kind":"task-notification"} 또는 {"body":…} / 사람이 친 글자=origin 없음 또는 {"kind":"human"} / teammate 전달문은 «<» 로 시작.
    if d.get("isMeta") or d.get("isCompactSummary"):
        return True
    origin = d.get("origin")
    if origin is not None and not (isinstance(origin, dict) and origin.get("kind") == "human"):
        return True
    return t.startswith(NON_USER_PREFIXES) or "<cross-session-message" in t


POPUP_ORIGIN = {"kind": "plugin", "name": "decision-popup"}
POPUP_MARK = "[결정 팝업 확인]"


def popup_answers(d: dict) -> list[str]:
    # WHY: 결정 팝업 확정 메시지에서 사용자가 고른 «답» 부분만 꺼낸다(2026-10-21 사용자 결정 팝업 Q1=1 «팝업 답을 인정»).
    # 왜 이렇게 좁히는가(판단 근거 이식):
    # · 출처: 기록 항목의 origin 이 엔진이 붙인 {"kind":"plugin","name":"decision-popup"} 와 정확히 같을 때만 본다. 본문 접두
    #   «[결정 팝업 확인]» 은 피어 메시지·다른 플러그인·사용자 붙여넣기로도 만들 수 있어 단독 근거가 아니다. 그 플러그인은 사람이
    #   팝업에서 «이대로 확정»(y)을 눌렀을 때만 이 메시지를 넣는다(mods/decision-popup/hooks/register.tsx). «[결정 팝업 닫힘]» 은 답이 아니다.
    # · 답 부분만: 줄 꼴은 «- <id> <제목>: <답>» 이고 제목은 모델이 쓴 글이다. 줄 전체를 보면 제목에 «gpt-6.1-sol high» 를 적고
    #   사용자가 «아니오» 를 골라도 열린다. 그래서 각 줄의 마지막 «: » 뒤만 답으로 친다. 선택지 이름에 «: » 가 있으면 그 뒤만 읽히는데
    #   (예: 이름 «아니오: grok-4.6 xhigh»), 그 이름은 사용자가 화면에서 보고 고른 것이라 AskUserQuestion 보기와 같은 수준이다.
    #   제목 쪽 «: » 는 마지막이 아니므로 답으로 읽히지 않는다. 팝업은 제목·이름의 줄 구분 문자를 « / » 로 바꿔 가짜 «- » 줄을 만들 수 없게 하고,
    #   여기서도 «\n» 에서만 줄을 나눈다(아래).
    # · AskUserQuestion 답과 신뢰 수준이 같다: 둘 다 보기는 모델이 쓰고 고르는 것은 사람이다.
    if d.get("origin") != POPUP_ORIGIN or d.get("isSidechain") or d.get("isMeta"):
        return []
    c = d.get("message", {}).get("content")
    if isinstance(c, list):
        c = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
    if not isinstance(c, str):
        return []
    # WHY: 줄은 엔진·팝업이 쓰는 «\n» 에서만 나눈다. splitlines() 는 U+0085·U+001C~001E·U+2028 등에서도 나눠, 모델이 제목에 그 문자를
    # 숨기면 팝업 화면에서는 한 줄인데 여기서는 가짜 «- » 줄이 생긴다(qa 2026-10-21).
    lines = c.split("\n")
    # WHY: 엔진 머리말 다음에 처음 나오는 «[결정 팝업 …]» 줄이 «확인» 으로 «시작» 해야 한다. 본문 어딘가에 문구가 있기만 하면 인정하던
    # 처음 판은, 모델이 제목에 «[결정 팝업 확인]» 과 가짜 답 줄을 숨기고 사용자가 닫기만 해도 «[결정 팝업 닫힘] <제목>» 메시지로
    # 열렸다(security 2026-10-21 [상]).
    head = next((i for i, ln in enumerate(lines) if ln.lstrip().startswith("[결정 팝업 ")), None)
    if head is None or not lines[head].lstrip().startswith(POPUP_MARK):
        return []
    out = []
    for line in lines[head + 1:]:
        line = line.strip()
        if line.startswith("- ") and ": " in line:
            out.append(line.rsplit(": ", 1)[1])
    return out


def load_grok_compat():
    sys.dont_write_bytecode = True   # WHY: 하네스 scripts/ 에 __pycache__ 를 남기지 않는다(plan-confirm-gate.py 와 같은 까닭)
    try:
        spec = importlib.util.spec_from_file_location("grok_compat", Path(__file__).resolve().parent / "grok_compat.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001
        return None


def _entries(path: Path, compat=None):
    grok = compat.claude_entries(path, GROK_SCAN_LIMIT_BYTES) if compat else None
    if grok is not None:
        yield from grok[0]
        return
    with open(path, encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                yield json.loads(line)
            except Exception:  # noqa: BLE001, S112
                continue


def last_user_message(path: Path, compat=None):
    last, last_idx, entries = None, -1, []
    for i, d in enumerate(_entries(path, compat)):
        entries.append(d)
        if d.get("type") != "user" or d.get("isSidechain"):
            continue
        c = d.get("message", {}).get("content")
        if isinstance(c, str):
            t = c
        elif isinstance(c, list):
            if any(isinstance(x, dict) and x.get("type") == "tool_result" for x in c):
                continue
            t = " ".join(x.get("text", "") for x in c if isinstance(x, dict) and x.get("type") == "text")
        else:
            continue
        t = t.strip()
        # WHY: 슬래시 명령은 `<command-name>/x</command-name>…<command-args>사용자가 친 인자</command-args>` 모양으로 기록된다
        # (2026-10-01 감사). 인자는 사용자 글자이므로 그것만 꺼내 쓴다. 인자가 비면 아래에서 건너뛴다.
        if t.startswith("<command-name>"):
            a = re.search(r"<command-args>(.*?)</command-args>", t, re.DOTALL)
            t = a.group(1).strip() if a else ""
        if not t or t.startswith("<"):
            continue
        if _is_non_user(d, t):
            continue
        last, last_idx = t, i
    ask_ids = set()
    answers = []
    for d in entries[last_idx + 1:] if last_idx >= 0 else []:
        if d.get("type") == "user":
            answers.extend(popup_answers(d))   # WHY: 결정 팝업 확정 답(2026-10-21) — 위 루프에서는 origin=plugin 이라 사용자 글자로 안 셌다
        c = d.get("message", {}).get("content")
        if not isinstance(c, list):
            continue
        if d.get("type") == "assistant":
            for blk in c:
                if isinstance(blk, dict) and blk.get("type") == "tool_use" and blk.get("name") == "AskUserQuestion":
                    ask_ids.add(blk.get("id"))
        elif d.get("type") == "user" and not d.get("isSidechain"):
            tur = d.get("toolUseResult")
            has_q = isinstance(tur, dict) and isinstance(tur.get("questions"), list)
            for blk in c:
                if not (isinstance(blk, dict) and blk.get("type") == "tool_result"):
                    continue
                if blk.get("tool_use_id") not in ask_ids or not has_q:
                    continue
                structured = tur.get("answers")
                if isinstance(structured, dict) and structured and all(isinstance(v, str) for v in structured.values()):
                    answers.extend(structured.values())
                    continue
                content = blk.get("content")
                if isinstance(content, list):
                    content = " ".join(x.get("text", "") for x in content if isinstance(x, dict))
                if isinstance(content, str) and content.startswith(ASK_PREFIXES):
                    answers.extend(m.group(2) for m in re.finditer(r'"((?:[^"\\]|\\.)*)"="((?:[^"\\]|\\.)*)"', content))
    return last, answers


def main_transcript(transcript_path: str, session_id: str, compat=None) -> Path | None:
    p = Path(transcript_path) if transcript_path else None
    # WHY: Grok 기록(updates.jsonl)에는 위로 찾아갈 <session_id>.jsonl 이 없어(2026-12-06 검수 F3), 위 폴더에 같은 이름 파일을 심으면 그 파일이 이긴다. Grok 기록이면 받은 경로만 쓴다.
    if compat and p and p.is_file() and compat.is_grok_record(p):
        return p
    if session_id:
        base = p.parent if p else None
        for _ in range(6):
            if base is None:
                break
            cand = base / f"{session_id}.jsonl"
            if cand.is_file():
                return cand
            base = base.parent
    if p and p.is_file():
        return p
    return None


def main() -> None:
    t0 = time.monotonic()
    try:
        inp = json.load(sys.stdin)
    except Exception:  # noqa: BLE001
        deny("[외부 모델 게이트] 훅 입력을 해석할 수 없어 fail-closed.")
    compat = load_grok_compat()
    truncated_msg = ("[외부 모델 게이트] 셸 명령이 잘려 넘어왔다(toolInputTruncated 가 false 가 아님). 명령 전체를 볼 수 없어 외부 모델 호출 여부를 "
                     "판정하지 못하므로 막는다. 명령을 128KiB 안으로 줄이거나 긴 내용은 파일로 넘겨 다시 실행하라.")
    if (compat.claude_name(inp.get("tool_name")) if compat else inp.get("tool_name")) != "Bash":
        ti = inp.get("tool_input")
        cmd = ti.get("command") if isinstance(ti, dict) else None
        if compat is None and isinstance(cmd, str):
            # WHY: 모듈을 못 불러와도 잘린 입력은 막는다. grok_compat.input_truncated() 와 같은 판정이다(Grok 문서 docs/user-guide/10-hooks.md 464행).
            if "toolInputTruncated" in inp and inp["toolInputTruncated"] is not False:
                deny(truncated_msg)
            try:
                carried = bool(classify_all(cmd))
            except DuplicateFlag:
                carried = True
            # WHY: 이름 표(grok_compat.py)를 못 읽으면 Grok 셸 이름을 알아보지 못한다. 그 상태에서 외부 모델 호출 명령이 실려 오면 통과시키지 않는다(fail-closed).
            if carried:
                deny(f"[외부 모델 게이트] grok_compat.py 를 불러오지 못해 도구 이름 «{inp.get('tool_name')}» 을 판정할 수 없는데 외부 모델 호출 명령이 있다 — fail-closed.")
        return
    # REF: Grok 문서 docs/user-guide/10-hooks.md 464행 «a guard that checks a string's text should deny unless toolInputTruncated is false»
    if compat and compat.input_truncated(inp):
        deny(truncated_msg)
    cmd = (inp.get("tool_input") or {}).get("command") or ""
    try:
        hits = classify_all(cmd)
    except DuplicateFlag as e:
        deny(f"[외부 모델 게이트] 같은 옵션이 두 번 이상 있다({e}).\n"
             "  실제로 쓰이는 값은 뒤 값이라 앞 값으로 한 판정을 믿을 수 없다. 옵션을 하나만 남겨 다시 실행하라.")
    if not hits:
        return

    # WHY: 2026-11-05 검수: gen_gptimg.sh 는 main 만 실행한다. 서브에이전트 호출은 훅 입력에 agent_id 가 붙는다(read-once.sh 가 읽는 필드와 같다).
    if inp.get("agent_id") and any(h[0] == "gptimg" for h in hits):
        deny("[외부 모델 게이트] gptimg: 서브에이전트는 gen_gptimg.sh 실행 금지 — 사용자가 그릴 주체 팝업에서 Codex 이미지 생성을 고르면 main 이 실행한다"
             "(rules/code-execution.md, skills/figure/SKILL.md). 그림이 필요하면 main 에 NEEDS_CONTEXT 로 돌려라.")

    # WHY: -C/--cd 값은 분류기가 `;` 등에서 조각낸 뒤 읽으므로(`-C "/clean;private"` → `/clean`) 사전검사 경로와 실제 루트가 어긋날 수 있다.
    # 따옴표 제거 전 원문에서 값을 다시 뽑아 구분자·전개 문자가 하나라도 있으면 경로를 확정할 수 없어 거부한다(2026-10-17 Codex 3차).
    # 조각난 호출이 아래 모델·샌드박스 판정에 먼저 걸리지 않도록 그 앞에서 본다.
    # 4차(Codex): 옵션 이름 자체가 따옴표로 묶이면(`"-C" "/clean;private"`) 원문 정규식이 놓친다 → 이름의 따옴표도 허용하고,
    #   원문과 «따옴표 문자만 뗀 사본» 양쪽에서 값을 뽑아 어느 쪽이든 구분자·전개 문자·공백·따옴표가 있거나 두 쪽 값이 다르면 거부한다.
    if any(h[0] == "codex-exec" for h in hits):
        rx = r"""(?:^|\s)(["']?)(?:-C|--cd)\1(?:\s+|=)("[^"]*"|'[^']*'|\S+)"""
        raw_vals = [m.group(2) for m in re.finditer(rx, cmd)]
        uq_vals = [m.group(2) for m in re.finditer(rx, re.sub(r"""["']""", "", cmd))]
        if any(re.search(r"""[\s;|&$`"']""", v) for v in raw_vals + uq_vals) \
                or sorted(re.sub(r"""["']""", "", v) for v in raw_vals) != sorted(uq_vals):
            deny("[외부 모델 게이트] -C 값에 구분자·전개 문자 — 검사 경로를 확정할 수 없음. 공백·`;|&$`·따옴표 없는 절대 경로만 쓴다"
                 "(rules-lazy/codex-model-gate.md §0).")
        # WHY: 2026-10-17 검수팀 보안: `-s read-only` 가 있어도 같은 명령에 샌드박스·승인 해제가 있으면 읽기 전용이 아니다(뒤 설정이 이긴다). 원문·따옴표 제거본 양쪽에서 본다.
        for text in (cmd, re.sub(r"""["']""", "", cmd)):
            if any(re.search(rx_b, text) for rx_b in SANDBOX_BYPASS):
                deny("[외부 모델 게이트] 샌드박스·승인 해제 옵션이 같이 있다(--dangerously-bypass…·--full-auto·-a never·sandbox_mode/approval_policy 설정) — "
                     "`-s read-only` 만 허용한다(rules-lazy/codex-model-gate.md §0).")
        # WHY: 17차: -c/--config 는 허용 키 목록으로 제한하고 --add-dir 는 거부한다(위 해제 옵션은 더 구체적인 사유라 먼저 본다).
        bad_cfg = codex_config_violation(cmd)
        if bad_cfg:
            deny(f"[외부 모델 게이트] {bad_cfg}. 허용: model_reasoning_effort 류 모델 키·mcp_servers.<이름>.enabled=false·sandbox_mode=read-only "
                 "(rules-lazy/codex-model-gate.md §0, 상수 CODEX_CONFIG_OK).")

    for kind, model, effort, reach, sandbox_ok, codex_home in hits:
        if not model or not effort:
            deny(f"[외부 모델 게이트] {kind}: 명령에 모델·effort 가 없다. 사용자에게 보기로 질문한 뒤 답을 명령에 명시하라.")
        # WHY: 2026-10-01 감사: `cd X && codex exec …`(-C 없음)는 cd 를 추적하지 않아 훅 cwd 를 검사하게 되고, 실제 codex 루트는
        # 검사하지 않은 트리다. 규칙(rules-lazy/codex-model-gate.md §0)이 -C 없는 호출을 금지하므로 판정 불능=거부(D3).
        if kind == "codex-exec" and not reach:
            deny("[외부 모델 게이트] codex exec 에 -C(--cd) 가 없다. 작업 루트를 못박지 않은 호출은 금지다"
                 "(rules-lazy/codex-model-gate.md §0). `-C <깨끗한 폴더> -s read-only` 를 명시해 다시 실행하라.")
        # WHY: 2026-10-17 Codex 반례: 상대 경로 -C 는 codex 가 자기 cwd 기준으로 풀어 훅이 사전검사한 트리와 어긋난다. ~·$HOME 도 훅이 풀지 않는다.
        if kind == "codex-exec" and not reach.startswith("/"):
            deny("[외부 모델 게이트] -C 는 절대 경로만(rules-lazy/codex-model-gate.md §0). 상대 경로·~·$HOME 은 훅이 풀지 않는다.")
        if kind == "codex-exec" and not sandbox_ok:
            deny("[외부 모델 게이트] codex exec 에 `-s read-only`(--sandbox read-only)가 없다. 읽기 전용 샌드박스를 못박지 않은 호출은 금지다"
                 "(rules-lazy/codex-model-gate.md §0 «이 두 플래그를 뺀 호출은 금지»). `-C <깨끗한 폴더> -s read-only` 를 명시해 다시 실행하라.")
        problem = codex_home_problem(codex_home) if kind == "codex-exec" and REQUIRE_ISOLATED_CODEX_HOME else None
        if problem:
            deny(f"[외부 모델 게이트] codex exec 의 CODEX_HOME {problem}. 교차검증 codex 는 하네스 규칙이 실리지 않는 격리 홈에서만 부른다"
                 "(rules-lazy/codex-model-gate.md §0). `bash ~/.claude/scripts/codex-iso-home.sh prepare` 가 낸 절대 경로를 "
                 "같은 세그먼트 앞에 `CODEX_HOME=<그 경로> codex exec …` 꼴로 붙여 다시 실행하라($HOME · ~ 는 훅이 풀지 않는다). "
                 "할당과 codex 사이에는 setsid · nohup · `timeout <기간>` · 옵션 없는 env 만 둘 수 있다. "
                 "래퍼는 파일 안 그 줄의 접두나 앞쪽 한 줄짜리 `export CODEX_HOME=<절대 경로>` 로 적는다.")

    # WHY: 2026-10-17 Codex 반례: 트리는 사전검사하지만 프롬프트 본문은 안 봤다. 비밀값 꼴 문자열이 본문에 있으면 막는다.
    # 위치 인자만 뽑지 않고 명령 전체를 훑는다(2026-10-17 Codex 2차): 분류기는 따옴표 안의 `;` 에서도 조각을 내고(`"review; sk-…"`)
    # `--` 뒤 `-` 로 시작하는 프롬프트(`-- "-----BEGIN …"`)를 옵션으로 읽어 위치 인자 추출은 이 둘을 놓쳤다.
    leaked = prompt_secret_names([cmd]) if any(h[0] in ("codex-exec", "gptimg") for h in hits) else []
    if leaked:
        deny(f"[외부 모델 게이트] 프롬프트 본문에 비밀값 꼴 문자열({', '.join(leaked)}) — 보내지 않는다. 값을 빼고 다시 실행하라.")

    tp = main_transcript(inp.get("transcript_path", ""), inp.get("session_id", ""), compat)
    if tp is None:
        deny("[외부 모델 게이트] main transcript 를 찾지 못해 fail-closed. (transcript_path/session_id 확인)")
    msg, answers = last_user_message(tp, compat)
    if not msg:
        deny("[외부 모델 게이트] 사용자 메시지를 찾지 못해 fail-closed.")

    def matches(text: str, model: str, effort: str):
        low = text.lower()
        return (model.lower() in low,
                re.search(rf"(?<![a-z]){re.escape(effort.lower())}(?![a-z])", low) is not None)

    for kind, model, effort, _reach, _sb, _home in hits:
        ok_model, ok_effort = matches(msg, model, effort)
        if not (ok_model and ok_effort) and answers:
            ok_model, ok_effort = matches(" ".join(answers), model, effort)
        if not (ok_model and ok_effort):
            head = msg[:120].replace("\n", " ")
            deny("[외부 모델 게이트] 이번 사용자 메시지에도, 그 뒤 AskUserQuestion·결정 팝업 답에도 모델·effort 가 없다 — 재질문 필수(2026-09-02 실사고 재발 방지).\n"
                 f"  명령: {kind} model={model} effort={effort} (한 명령의 호출 {len(hits)}건 중 하나)\n"
                 f"  마지막 사용자 메시지: «{head}…» · 클릭 답: {answers or '없음'}\n"
                 f"  모델 일치={ok_model} · effort 일치={ok_effort}\n"
                 "  같은 세션의 앞선 답·compact 요약·메모리·«지난번처럼»은 명시가 아니다. 결정 팝업(mcp__decision-popup__ask) 또는 AskUserQuestion 으로 모델 보기(grok-4.7/grok-4.6 또는 Codex 모델)와 effort 보기(xhigh/high/medium/low)를 띄워 사용자가 고르게 한 뒤 다시 실행하라(2026-09-03: 타이핑 요구 금지). 팝업은 선택지 이름(label)에 모델·effort 를 적는다(제목만으로는 인정하지 않는다).")

    if not PREFLIGHT.is_file():
        deny(f"[외부 모델 게이트] preflight 스크립트 없음: {PREFLIGHT}")
    reaches = []
    for _kind, _model, _effort, reach, _sb, _home in hits:
        if _kind == "gptimg":
            continue
        reach = reach or inp.get("cwd") or os.getcwd()
        if reach not in reaches:
            reaches.append(reach)
    # WHY: 전체 마감(DEADLINE_S) 공유 — settings.json 의 훅 timeout 이 60초라, 하위 프로세스가 늘어지면 훅이 통째로 잘려
    # deny 를 내지 못하고 무차단 통과가 된다. 2026-10-01 감사: 루트마다 45초씩 새로 걸면 합계가 60초를 넘는다.
    # 그래서 시작 시각부터 하나의 마감을 두고, 남은 시간만큼만 준다. 마감 안에 못 끝내면 우리가 먼저 deny 한다.
    for reach in reaches:
        left = DEADLINE_S - (time.monotonic() - t0)
        if left < 1:
            deny(f"[외부 모델 게이트] 사전검사 전체 마감({DEADLINE_S:.0f}초)에 도달해 트리 {reach} 를 검사하지 못함 — 안전을 위해 차단.\n"
                 "  검사할 트리가 많거나 크다. -C 로 좁은 폴더를 지정해 다시 실행하라.")
        try:
            r = subprocess.run([sys.executable, str(PREFLIGHT), reach], check=False, capture_output=True, text=True, timeout=left)
        except subprocess.TimeoutExpired:
            deny(f"[외부 모델 게이트] external_send_preflight.py 가 전체 마감({DEADLINE_S:.0f}초) 안에 끝나지 않음 (트리: {reach}) — 안전을 위해 차단.\n"
                 "  트리가 너무 크면 -C 로 좁은 폴더를 지정한 뒤 다시 실행하라.")
        if r.returncode != 0:
            tail = "\n".join((r.stdout + r.stderr).strip().splitlines()[-6:])
            deny(f"[외부 모델 게이트] external_send_preflight.py 차단 (트리: {reach})\n{tail}")


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # noqa: BLE001
        deny(f"[외부 모델 게이트] 게이트 내부 오류 — 안전을 위해 차단: {type(e).__name__}: {e}\n"
             "  훅 자체의 결함일 수 있다. python3 ~/.claude/scripts/tests/test_external_model_gate.py 로 확인하라.")
