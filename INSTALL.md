# Claude Code 환경 설치 가이드

이 저장소를 새 서버에 복원하고 MCP 서버를 자동으로 설치하는 방법입니다.

## 사전 요구사항

| 패키지 | 설치 명령 |
|--------|---------|
| `git` | `sudo apt install git` |
| `curl` | `sudo apt install curl` |
| `node` + `npm` | `nvm install --lts` 권장 |
| `uv` / `uvx` | `curl -Ls https://astral.sh/uv/install.sh \| sh` |
| `claude` (Claude Code CLI) | [설치 가이드](https://docs.anthropic.com/ko/docs/claude-code) |

---

## 빠른 설치

```bash
# HTTPS 방식 (권장 — SSH 키 설정 불필요)
git clone <your-private-harness-repo> ~/.claude
bash ~/.claude/scripts/bootstrap.sh --https

# SSH 방식 (SSH 키가 GitHub에 등록된 경우 — SSH 실패 시 HTTPS 자동 폴백)
git clone <your-private-harness-repo> ~/.claude
bash ~/.claude/scripts/bootstrap.sh
```

> `bootstrap.sh`는 idempotent — 여러 번 실행해도 안전합니다.

```bash
# bootstrap 후 머신-로컬 셋업 (플러그인 설치 + statusline 배선 — bootstrap이 안 하는 부분)
bash ~/.claude/scripts/setup-harness.sh
```

> `setup-harness.sh`도 idempotent — bootstrap(클론·settings)과 기능 분담이라 둘 다 실행 필요.

---

## bootstrap.sh 옵션

```
bash bootstrap.sh                  # 전체 설치 (SSH 시도 → 실패 시 HTTPS 폴백)
bash bootstrap.sh --https          # HTTPS 방식으로 클론 (SSH 키 없을 때)
bash bootstrap.sh --skip-mcp       # MCP 설치 건너뜀
bash bootstrap.sh --skip-plugins   # 플러그인 안내 건너뜀
```

---

## env-config (bootstrap 자동 생성)

`bootstrap.sh` STEP 0에서 선택한 환경 설정이 `~/.claude/env-config`에 저장됩니다.

| 키 | 값 | 영향 |
|----|-----|------|
| `CONFLUENCE_MCP` | `true`/`false` | `false` 시 커밋 스킬에서 Jira 이슈 연결 질문 생략 |
| `BIO_PLAUSIBILITY` | `true`/`false` | 기록만 함(지금 이 값을 읽는 규칙·스크립트는 없음) |
| `DEFAULT_MODEL` | `sonnet`/`opus` (별칭 — 특정 버전 하드코딩 금지) | bootstrap 이 `settings.local.json`(gitignored)의 `model` 값으로도 적음 |

수동으로 변경하려면 파일을 직접 편집하세요:
```bash
vi ~/.claude/env-config
```

---

## bootstrap.sh가 자동으로 처리하는 항목

| 단계 | 내용 |
|------|------|
| **0. MCP 사전 선택 + 환경 설정** | Atlassian·Notion 등 MCP 사전 선택 + 생물학적 타당성 검토 여부 → `env-config` 저장 |
| **1. 사전 요구사항** | git, curl, node, npm, npx, uvx, claude 설치 확인 |
| **2. 저장소 동기화** | SSH 클론 시도 → 실패 시 HTTPS 자동 폴백 (또는 `git pull`) |
| **3. 디렉토리 초기화** | `projects/` 디렉토리 생성 (`.gitignore` 제외 항목) |
| **4. MCP 설치** | context7, sentry, playwright 자동 설치 / Atlassian·Notion STEP 0 선택분 설치 |
| **5. 플러그인 확인** | settings.json 에서 켜 둔 플러그인 목록 안내 |
| **6. ntfy 안내** | 알림 주제 설정 안내. 주제는 `config/env-config` 의 `USER_NTFY_TOPIC` 에 직접 적습니다(아래 «ntfy 알림 설정») |

---

## 자동으로 설치되는 MCP 서버

| MCP | 용도 | 설치 방식 |
|-----|------|-----------|
| `context7` | 라이브러리 최신 문서 실시간 주입 | 자동 |
| `sentry` | 에러 트래킹 연동 | 자동 |
| `playwright` | 헤드리스 브라우저 자동화 (SSH 서버 지원) | 자동 |
| `confluence` | Confluence/Jira 연동 — **문서 자동화 추천** | STEP 0 선택 시 |
| `notion` | Notion 연동 — **문서 자동화 추천** | STEP 0 선택 시 |

> 💡 **문서 자동화 추천**: Atlassian과 Notion은 Claude Code와 연결 시 페이지 생성·수정·검색을 자동화할 수 있습니다. bootstrap 실행 시 STEP 0에서 선택하거나 아래 수동 설치 방법을 참고하세요.

---

## Confluence MCP 설정

먼저 claude.ai 의 Atlassian 커넥터를 권합니다. [claude.ai/customize/connectors](https://claude.ai/customize/connectors) 에서 연결하고 같은 claude.ai 계정으로 Claude Code 에 로그인하면 자동으로 잡힙니다(`/mcp` 로 확인). 게시 전 검사(문체 · 골격) 훅은 이 커넥터의 도구만 봅니다. `mcp-atlassian` 으로 게시하면 이 검사가 돌지 않습니다.

그래도 `mcp-atlassian` 을 쓰려면 bootstrap.sh STEP 0 에서 Atlassian 을 고릅니다. STEP 4 에서 값을 대화형으로 입력받아 등록합니다. 나중에 수동으로 등록하려면:

```bash
claude mcp add confluence \
  --env CONFLUENCE_URL="https://<your-domain>.atlassian.net/wiki" \
  --env CONFLUENCE_USERNAME="<your-email>" \
  --env CONFLUENCE_API_TOKEN="<your-api-token>" \
  --env JIRA_URL="https://<your-domain>.atlassian.net" \
  --env JIRA_USERNAME="<your-email>" \
  --env JIRA_API_TOKEN="<your-api-token>" \
  -- uvx mcp-atlassian
```

API 토큰 발급: https://id.atlassian.com/manage-profile/security/api-tokens

커넥터를 쓰면 bootstrap 뒤 `~/.claude/env-config` 의 `CONFLUENCE_MCP` 를 `true` 로 고칩니다(`false` 면 커밋 스킬이 Jira 이슈 물음을 건너뜁니다). bootstrap 을 다시 돌리면 다시 고칩니다.

---

## Notion MCP 설정

bootstrap.sh STEP 0에서 Notion을 선택하면 자동 설정됩니다.

나중에 수동으로 등록하려면:

```bash
claude mcp add notion \
  --env NOTION_API_KEY="<your-api-key>" \
  -- npx -y @notionhq/notion-mcp-server
```

API 키 발급: https://www.notion.so/profile/integrations (새 통합 → 내부 통합 → API Key 복사)

---

## Claude Code 플러그인

`settings.json`의 `enabledPlugins`에 7개 플러그인이 등록되어 있고(`example-skills` 는 `false` 로 꺼 둠) 나머지 6개는 `scripts/setup-harness.sh` 섹션 2 가 `claude plugin install` 로 설치합니다. 저장소에 담긴 플러그인은 `plugins/ouroboros-budget` 하나이며 아래 목록에는 없습니다.

| 플러그인 | 용도 |
|---------|------|
| `example-skills@anthropic-agent-skills` | 예제 스킬 모음 |
| `superpowers@superpowers-marketplace` | 고급 워크플로우 스킬 |
| `ralph-loop@claude-plugins-official` | 테스트 반복 루프 |
| `code-simplifier@claude-plugins-official` | 코드 간소화 |
| `claude-md-management@claude-plugins-official` | CLAUDE.md 관리 |
| `claudenews@claudenews` | 개발 뉴스 statusline (coralline 체인) |
| `claude-security@claude-plugins-official` | 보안 스캔 (사용 전 깊이 게이트, `rules-lazy/security-scan-gate.md`) |

손으로 하나씩 설치하려면:
```bash
claude plugin install example-skills@anthropic-agent-skills
claude plugin install superpowers@superpowers-marketplace
claude plugin install ralph-loop@claude-plugins-official
claude plugin install code-simplifier@claude-plugins-official
claude plugin install claude-md-management@claude-plugins-official
claude plugin install claudenews@claudenews
claude plugin install claude-security@claude-plugins-official
```

---

## 하네스 mod (화면 기능)

하네스 화면 기능은 Claude Code mod 두 개로 들어 있습니다(`mods/`). 터미널 Claude Code v2.1.287 이상이 필요합니다.

| mod | 하는 일 |
|-----|---------|
| `mods/harness-mod` | 입력창 위 «띠»: 작업·서버 상태, 학습 에폭, 할 일, `/jira` 이슈 묶음, 화면 표시용 가림 버튼(이메일·토큰을 화면에서만 가림, 모델은 원문을 봄), 응답 속 Mermaid 를 ASCII 도해로 그리기 |
| `mods/decision-popup` | 결정 항목을 한 항목씩 띄우는 팝업 도구(`ask`): 선택지 장단점 표, 실험 정리 표, 선택지별 예시. 항목에 나온 판 이름을 실험 정리 표에서 빠뜨리면 도구가 거부 |

`settings.json` 의 `env.CLAUDE_CODE_PLUGIN_DIRS` 가 두 폴더를 가리킵니다. 경로는 **절대 경로**여야 하므로 설치한 머신의 홈 경로로 고칩니다(`~` 는 풀리지 않습니다).
```json
"CLAUDE_CODE_PLUGIN_DIRS": "/home/<사용자>/.claude/mods/harness-mod:/home/<사용자>/.claude/mods/decision-popup"
```
점검: `cd ~/.claude/mods/harness-mod && claude plugin validate . && claude plugin test .`

---

## ntfy 알림 설정

알림 주제(topic)는 추적되는 스크립트가 아니라 gitignored 설정 파일에 둡니다. `config/env-config.template` 을 `~/.claude/config/env-config`(또는 `~/.claude/env-config`)로 복사한 뒤 `USER_NTFY_TOPIC` 키에 본인만 아는 고유한 이름을 적습니다. `claude-notify.sh` 가 이 키를 읽습니다. 서버를 직접 운영하면 같은 파일의 `NTFY_SERVER` 키를 씁니다.

```bash
cp ~/.claude/config/env-config.template ~/.claude/config/env-config
vi ~/.claude/config/env-config   # USER_NTFY_TOPIC 값을 직접 입력 (절대 커밋 금지, 추적 파일에 쓰지 않음)
```

ntfy 앱(iOS/Android)에서 같은 topic 구독 → 완료. 주제 이름을 아는 사람은 누구나 알림을 읽을 수 있으므로 추측하기 어려운 이름을 쓰고, 저장소·커밋·문서에 적지 않습니다.

---

## Mem0·Tavily MCP 등록과 비밀 파일

상시 규칙(`rules/mem0-auto.md` 의 Mem0 자동 트리거, `rules-lazy/tavily-auto.md` 의 검색)이 전제하는 두 MCP 는 bootstrap·setup-harness 가 설치하지 않으므로 새 서버에서 직접 등록합니다. 두 서버 모두 키를 settings.json 이 아니라 런처 스크립트가 비밀 파일에서 읽어 주입합니다.

1. 비밀 파일 `~/.claude/mcp-secrets.env` 를 만들고 권한을 `chmod 600` 으로 둡니다(gitignored). 이 파일에 넣는 키 이름은 `MEM0_API_KEY` 와 `TAVILY_API_KEY` 입니다. 값은 각 서비스 콘솔에서 발급해 이 파일에만 적고, 다른 곳에는 쓰지 않습니다.
2. 사용자 범위로 서버를 등록합니다. 런처는 저장소에 있는 `scripts/launch-mem0.sh`·`scripts/launch-tavily.sh` 입니다.

```bash
claude mcp add --scope user --env MEM0_DEFAULT_USER_ID=<사용자 식별 이름> mem0 -- ~/.claude/scripts/launch-mem0.sh
claude mcp add --scope user tavily -- ~/.claude/scripts/launch-tavily.sh
```

3. `claude mcp list` 로 두 서버가 연결(Connected)인지 확인합니다. `MEM0_DEFAULT_USER_ID` 는 비밀은 아니지만 추적되는 settings.json 에는 들어 있지 않습니다. 위 `--env` 로 주거나 머신별 설정(커밋하지 않는 settings.local.json 의 env 블록)에 두십시오.

---

## long-term 메모리 경로 설정

long-term 메모리 뿌리는 환경변수 `LONG_TERM_ROOT`, 없으면 서버 등록부 `config/hosts/<호스트 이름>.json` 의 `paths.long_term_root` 입니다.
새 서버에서는 아래처럼 등록하세요(⚠️ `~/.claude/long-term` 은 gitignore 대상이라 만들지 않습니다):

```bash
hostname                     # 이 이름으로 ~/.claude/config/hosts/<이름>.json 을 만든다
mkdir -p ~/.claude/config/hosts
# 파일 내용: {"paths": {"long_term_root": "<장기기억을 둘 절대 경로>"}}
mkdir -p <그 절대 경로>
```

---

## 설치 확인

```bash
claude mcp list              # MCP 서버 목록
cat ~/.claude/settings.json  # 전역 설정
ls ~/.claude/skills/         # 스킬 목록 (스킬이 /name 슬래시 진입점 제공)
ls ~/.claude/commands/       # command 전용 슬래시 (goal/loop/parallel-dispatch/ralph-loop). 비공개 저장소에만 있고 공개 미러에는 없음
ls ~/.claude/agents/         # 에이전트 목록
ls ~/.claude/rules/          # 규칙 목록
```

---

## 저장소 업데이트

```bash
cd ~/.claude && git pull
```
