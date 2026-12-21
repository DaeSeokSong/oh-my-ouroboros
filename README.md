<div align="center">

<p><b>English</b> | <a href="README.ko.md">한국어</a></p>

<img src="assets/ouroboros.svg" width="180" alt="oh-my-ouroboros logo: a serpent of git commit nodes biting a terminal cursor inside a terminal window"/>

<h1>🐍 oh-my-ouroboros</h1>

<p><em>A Claude Code harness that turns your repeated corrections into rule changes and keeps its always-on context measured against a byte budget.</em></p>

<p>
<img src="https://img.shields.io/badge/license-MIT-10b981?style=flat-square" alt="MIT license"/>
<img src="https://img.shields.io/badge/skills-34-8b5cf6?style=flat-square" alt="34 skills"/>
<img src="https://img.shields.io/badge/agents-12-06b6d4?style=flat-square" alt="12 agents"/>
<img src="https://img.shields.io/badge/lazy__rules-54-f59e0b?style=flat-square" alt="54 lazy rules"/>
<img src="https://img.shields.io/badge/mods-2-0ea5e9?style=flat-square" alt="2 mods"/>
<img src="https://img.shields.io/badge/self--audit-monthly-22c55e?style=flat-square" alt="monthly self-audit"/>
<img src="https://img.shields.io/badge/PRs-welcome-ec4899?style=flat-square" alt="PRs welcome"/>
</p>

</div>

Not related to Q00/ouroboros.

---

Rules for an AI coding assistant tend to pile up. Every correction becomes one more sentence in the always-on context, and nobody measures what that costs. This harness records your corrections and repeated requests, takes up a rule change only when the same thing keeps coming back, and measures the always-on files (`CLAUDE.md` and `rules/*.md`) in bytes against a budget. A commit hook warns when the budget is exceeded, and an audit skill lists what could be trimmed. It is meant to run monthly. A manager session decides those rule changes, you review what it decided in a monthly report, and pushes are always yours.

<!-- To lead with the decision screen instead, swap this image for assets/demo-decision.gif (see assets/tapes). -->
<p align="center"><img src="assets/demo-budget.gif" width="720" alt="Terminal recording: the budget check reports 3,159 B of always-on context against a 2,500 B budget and warns that it is 659 B over; one old rules file is removed with git rm; the check runs again and passes with 820 B to spare."/></p>
<p align="center"><sub>Real output of the <code>ouroboros-budget</code> plugin on a throwaway repository, recorded with <a href="https://github.com/charmbracelet/vhs">vhs</a> from <a href="assets/tapes/demo-budget.tape"><code>assets/tapes/demo-budget.tape</code></a>.</sub></p>

## ⚡ Try a piece in 60 seconds

Add the marketplace, then install the budget plugin:

```
/plugin marketplace add DaeSeokSong/oh-my-ouroboros
/plugin install ouroboros-budget@oh-my-ouroboros
```

<p align="center"><img src="assets/demo-install.gif" width="720" alt="Terminal recording: claude plugin marketplace add DaeSeokSong/oh-my-ouroboros clones the marketplace and reports success; claude plugin install ouroboros-budget@oh-my-ouroboros reports a successful install; claude plugin list shows ouroboros-budget version 0.1.0, user scope, enabled."/></p>
<p align="center"><sub>The same two commands in their shell form (<code>claude plugin ...</code>), run in an empty throwaway home and recorded with <a href="https://github.com/charmbracelet/vhs">vhs</a> from <a href="assets/tapes/demo-install.tape"><code>assets/tapes/demo-install.tape</code></a>. Real output.</sub></p>

After that, a commit that touches your rule files (`CLAUDE.md` or `rules/*.md`) shows a one-line warning if the always-on total is over budget (change the limit with `OUROBOROS_ALWAYS_ON_BUDGET`). The same marketplace also has `harness-mod` (a status band above the prompt) and `decision-popup`. Most of their on-screen text is Korean (see each mod's README).

The full harness is a sanitized mirror of the `~/.claude` the author actually uses, and its rule and skill bodies are written in Korean. You can read it as a reference architecture or install only the plugins above. To use the whole thing, see [`INSTALL.md`](INSTALL.md).

## 🔑 Three things it does

1. 🧮 **Byte budget** — the plugin `ouroboros-budget` adds up `CLAUDE.md` and `rules/*.md` as they sit in the git index and compares the total with a budget (75,000 B by default). Over budget, you get a one-line warning just before the commit. The commit is never blocked. Recorded always-on size: 67,212 B on 2026-07-09 (first audit record) → 73,472 B on 2026-11-18 (latest record: a trim cycle that day brought it down from 75,397 B, which had gone over the 75,000 B budget).
2. 🔍 **Monthly self-audit** — the `harness-audit` skill is meant to run monthly. It records the always-on bytes as a baseline and checks pointer integrity, model pins, MCP tool names and duplicated or conflicting rules. A monthly feedback review screen in the mod shows what the feedback loop collected.
3. 🔁 **A rule change after 3 repeats** — hooks log corrections and repeated requests. When the same correction or pattern comes back three times, a manager session takes it up and decides whether and how to fix it; every further multiple of three escalates the response, from adding a rule sentence up to a hook that warns or blocks. You only confirm which model runs the fix, you review the manager's decisions in a monthly report (keep, revert or amend), and pushes stay yours.

<details>
<summary><b>🧭 Review that is short and clear: the decision screen, the plan-confirm form and the status band</b></summary>
<br/>

The Claude Code mods turn human review into **one decision at a time, with the trade-offs already on screen**, instead of a long reply you have to dig through. You see the question, the options, and the pros/cons table together, and nothing changes until you confirm a plan.

**Decision screen** — one item per page, 2 to 5 options, no "recommended" mark, a free-text slot on every item. Hover or move the cursor to an option and its row in the pros/cons table lights up. The answer returns to the session in a fixed shape.

```text
 Decision 2/4              [pick] example terms
 Problem: one line of context
 > 1) Option A
   2) Option B
   Your own answer: [______]
 -- pros / cons (bottom of every tab) --
 > A | pro: ...  | con: ...    <- follows cursor
   B | pro: ...  | con: ...
```

**Plan-confirm form** — before an agent changes anything, it lists its plans as checkboxes. Each plan carries six lines (who · when · where · what · how · why) plus one example, shown when you point at it. Tick what may proceed. Typing in "Fix this" is not a confirmation: the agent revises and asks again. Until you confirm, a hook blocks main's write and execute tools. Only the mod can emit the confirm reply, so an agent cannot fake it. Reference documents such as a plan document or a brief go in a separate "Reference documents" tab instead of the intro text: each document shows one path line plus three indented lines saying what, how and why of this change it contains.

```text
 Confirm plans            (nothing ticked = cannot confirm)
 [x] 1. Plan A
 [ ] 2. Plan B        <- cursor here
 [x] 3. Plan C
 who / when / where / what / how / why
 example: one line
 Fix this: [______]        [ Confirm ]
```

The real screens are in Korean. There is also a general **form screen** for entering values or picking from lists (never used for pros/cons decisions), and a status band above the prompt with a mobile-mode toggle (see below). The band also has a 📝 feedback view: switch it on and the band becomes a feedback-only view, folded to a one-line summary (family count, families at 3+ hits, time left until the next monthly review) or unfolded to one entry per family with its count, title, one-line summary and one-line example. If the unfolded view is taller than the screen, scroll it with the wheel; in the "big" state a long title, summary or example is no longer cut to one line but wrapped over several lines to fit the band width. When you switch mobile mode on, any open decision screen, form screen or review prompt is closed and the session is told so, and it asks the same question again through a picker. The HTML training-plan page keeps code tables folded until you open them, shows the overall flow as a picture, and opens any picture larger when you click it.

</details>

> 🔒 Nothing here is hand-edited. A fail-closed export pipeline (allowlist → line/phrase removal → sanitize → syntax gate → forbidden-pattern gate → secret scan → fresh-history sync) regenerates this repo on each release. Even the logo is code-generated — see [`assets/gen_ouroboros.py`](assets/gen_ouroboros.py). Project-specific material (internal projects, documents, datasets, incident details) is removed on export; only the general-purpose harness is published.

## ✨ Why it's different

- 🧮 **Token budget with a zero-sum habit** — always-on context (`CLAUDE.md` + `rules/`) has a byte ceiling that a commit hook checks on every commit. Going over it raises a warning rather than a block (a deliberate choice: losing a key rule sentence to fit the ceiling costs more), and the audit's diet cycle pays the overage back. The context never bloats silently.
- 🔍 **A self-audit loop with recorded baselines** — a monthly audit skill measures inventory drift, pointer integrity, doc/implementation mismatch, and *built-but-unused rot* against numbers written down last cycle. Fixes are classified (structural vs parameter) and hit-tracked next time.
- 🧾 **Evidence-gated "done"** — no success claims without verification output; subagent claims that change downstream actions are re-checked against `file:line` before adoption.
- 🧠 **Judgment rationale lives in artifacts** — trade-offs, failure-mode definitions, and tool-selection measurements are written into the rule/skill/script that embodies them, so any future session can reproduce the reasoning from files alone.
- 🧭 **Decisions as a UI, not a wall of text** — see the folded section above. The decision-popup mod adds tabs (pick · example · terms, plus experiments when relevant), an experiment summary table (what / how / why per run) and a concrete example per option. The tool refuses a call whose text names a run (by its run-name shape) without a row for it in that table, because a written rule alone was missed twice; aliases it cannot detect stay a pre-send check.
- 🔁 **Feedback families, handled by a manager session at every third hit** — hooks log corrections, repeated patterns and agent-failure signals, and the skill groups them into families, each with a title, a one-line summary and a one-line example written once and reused. There is no daily candidate alert. At first setup you designate one session as the "harness manager" (its session id is kept in a device-local state file). When a family's count reaches a multiple of 3, that manager session handles it in three steps: 1) read and classify the items, 2) ask the session each item came from for its opinion (15-minute cap; if that session is gone, the session that took over from it, and if none, the records alone), 3) decide on its own whether to fix it and with the simplest mechanism that works. The proposed sanction gets stronger as the multiple rises (a rule sentence, then an always-on doc plus a self-check, then machine enforcement). If it decides to fix, you are asked a single question, "run it on the current model, or change the model first and tell me", and the manager then implements, has the change independently reviewed, commits and propagates it to the other sessions on the same server (pushing stays yours). If there is nothing to fix, it does not ask and only records it. You give your opinion only in the monthly feedback review, whose report lists what the manager decided (sessions asked · sessions that answered); if the designated session disappears, you are reminded once a day to designate another. One live example of the top step: if an implementation agent hands back its report without a "checks before handing back" table (including a row that compares comments and docs with the code), a hook rejects that return and gives the reason; the agent attaches the table and resubmits, and after three refusals the return passes and is only logged, so the report still gets through.
- ✍️ **Korean prose gates** — a style checker blocks inserted dashes and a dictionary of always-wrong spellings in Confluence publishes, and a Stop hook returns a final report with typos to be fixed before it reaches the user.
- 🛡️ **User sovereignty by construction** — pushes, pulls, and deploys are always user-executed, even when the user has just said yes (a hook blocks push and pull on approved commands too); data and environment changes run only after the user confirms in that turn; training runs only go up through a guarded launch set; cross-session peer messages cannot escalate permissions; untrusted web content is quarantined to read-only agents.

Here is the decision screen from the list above in a real session (a decision popup with three options, its example tab, the pros-and-cons table row that follows the cursor, then the answer going back into the session):

<p align="center"><img src="assets/demo-decision.gif" width="900" alt="Terminal recording: a decision screen opens with three storage options (SQLite, PostgreSQL, DuckDB); the example tab is shown and closed again; the keyboard cursor moves over the options and the matching row of the pros-and-cons table is highlighted; option 2 is picked, the confirmation screen appears, and the answer is sent back into the session as a message."/></p>
<p align="center"><sub>A real Claude Code session in an empty folder with the haiku model, recorded with <a href="https://github.com/charmbracelet/vhs">vhs</a> from <a href="assets/tapes/demo-decision.tape"><code>assets/tapes/demo-decision.tape</code></a>. The mods draw their screen text in Korean. The band under the popup is the real mod reading made-up numbers: the session runs in a throwaway home whose band collector is a demo stand-in (<a href="assets/tapes/demo-decision-setup.sh"><code>assets/tapes/demo-decision-setup.sh</code></a>, <a href="assets/tapes/demo-band-server.py"><code>assets/tapes/demo-band-server.py</code></a>), so the GPU, memory, disk and session figures are not those of the recording machine.</sub></p>

The status band above the prompt, which the decision screen sits on, is shown below. The real band prints the live numbers and session names of the machine it runs on, so this clip is a separate screen drawn from invented data in the same layout:

<p align="center"><img src="assets/demo-band.gif" width="900" alt="Mock-up recording of the status band with made-up data (not the real mod): a collapsed two-row band with GPU usage numbers that change every second; the mobile-mode toggle is focused and switches from off to on; the masking toggle switches from on to off; the details view opens with training runs, a todo group, a session table with demo-api, demo-web, demo-docs and demo-worker, GPU, free memory and disk columns, then collapses again."/></p>
<p align="center"><sub><b>Not the real mod:</b> a mock-up of the band drawn from made-up data by <a href="assets/tapes/demo-band-mock.py"><code>assets/tapes/demo-band-mock.py</code></a> and recorded with <a href="https://github.com/charmbracelet/vhs">vhs</a> from <a href="assets/tapes/demo-band.tape"><code>assets/tapes/demo-band.tape</code></a>. The layout follows the real band code; every name and number is invented.</sub></p>

## 🔄 The ouroboros loop

```mermaid
flowchart LR
    W["⚙️ Daily work<br/>sessions · experiments"] --> F["📥 Feedback capture<br/>QA fails · corrections · repeated patterns"]
    F --> A["🔍 Monthly self-audit<br/>baselines · pointer integrity · rot check"]
    A --> D["✂️ Zero-sum diet<br/>token budget · rule compression"]
    D --> B["🧪 Bench (when rules change)<br/>before/after check on a temp branch"]
    B --> W
```

The tail feeds the mouth: waste found by the audit becomes the budget for the next rule.

## 🗂️ What's inside

| Layer | Contents |
|-------|----------|
| 📌 `CLAUDE.md` + `rules/` | Always-on tier: routing, model delegation (opus/sonnet/haiku), code-execution policy, memory triggers, prompt preprocessing |
| 💤 `rules-lazy/` | 54 lazy-loaded policies: QA process, context management, error handling, untrusted-content quarantine, secret handling, decision sovereignty, … |
| 🤖 `agents/` | 12 specialized subagents (scout · coder · qa · security · reviewer · planner · researcher · searcher · docs · gitops · citation-verifier · tutor) with spawn-prompt contracts. Agents never call each other: main relays between them. Figures are made by main through the `figure` skill, not by an agent |
| 🧰 `skills/` | 34 skills: intent docs, experiment workflow, paper reading, multi-perspective discussion, harness audit & bench, weight-edit logging, wandb/checkpoint cleanup, cost breakdown, … |
| 🔩 `scripts/` | Hook scripts & automation: plan-confirm gate, commit gates, session-start pattern mining, nightly ontology refresh, cost snapshots, this export pipeline |
| 🧩 `mods/` | 2 Claude Code mods that make review short and clear. `decision-popup` provides the decision screen, the form screen, the plan-confirm form and the monthly-review prompt. `harness-mod` draws a band above the prompt: session and server status, training epochs, todos, time left until the next monthly feedback review, a 📝 feedback view switch, a news-line on/off switch, a mobile-mode toggle (mobile mode asks with a picker instead of a popup, and offers to delete pages posted meanwhile when switched off), a `/jira` group of your open issues (buttons only fill the prompt; posting stays behind preview and approval), a screen-only mask toggle for emails and tokens, and Mermaid blocks in replies drawn as ASCII |
| ⚙️ `settings.json` | The receipts: the actual hook wiring |

<details>
<summary><b>🤖 The 12 agents, one line each</b></summary>
<br/>

| Agent | Model | Role |
|-------|-------|------|
| `scout` | haiku | Read-only recon — finds the files, symbols, and wiring before anyone edits |
| `coder` | sonnet | Implementation — writes and modifies code to spec |
| `qa` | sonnet | Verification — tests, call-site impact analysis, causal bug tracing |
| `security` | sonnet | Code vulnerability review (4 lenses) — runs alongside qa by default, same evidence bar |
| `reviewer` | opus | Depth-first code review, one function at a time — where the code drifts from its stated design |
| `planner` | opus | Architecture & experiment design consulting; final calls stay with main |
| `researcher` | opus | Paper writing, result analysis, adversarial design review |
| `searcher` | sonnet | The open-web search agent — returns summaries treated as untrusted data |
| `docs` | sonnet | Writes Confluence/Jira page drafts and comment bodies to files and returns the path; lookup, publishing, and recording stay with main |
| `gitops` | sonnet | Commits, branches, diffs, tags — push always stays with the human |
| `citation-verifier` | sonnet | Before a paper is cited: retraction lookup, then comparison of the quoted numbers and claims against the source text. A supporting/contrasting stance debate runs only for contested citations |
| `tutor` | opus | Teaches from finished artifacts: quiz → diagnose → re-explain → re-quiz until every answer is right |

</details>

<details>
<summary><b>🧰 The 34 skills, one line each</b></summary>
<br/>

| Skill | What it does |
|-------|--------------|
| `solve` | Opinion/planning questions via a 5-step method; ambiguous execution requests get meta-prompt convergence |
| `discuss` | Multi-agent debate with a devil's advocate, persuasion-attack guards, and consensus-quality metrics |
| `experiment` | Experiment lifecycle: design → dry-run → launch → analysis → cleanup gates |
| `workflow` | Phase-based workflow design with auto-generated rubric gates |
| `harness-audit` | The monthly self-audit: baselines, pointer integrity, recurring-defect catalog |
| `harness-bench` | Before/after measurement tool for rule changes, run on a temporary branch before approval; self-reported; two benches are on record so far (the October 2026 audit and a fixed 24-question sheet from November 2026) |
| `learn-from-feedback` | Groups hook-logged signals into families and asks the user (accept, reject, defer) each time a family's count hits a multiple of 3, with stronger proposed sanctions at higher multiples; the rest is judged in the monthly review |
| `weight-edit` | Logs one no-retraining weight edit (pruning, quantization, targeted edits) as a procedure with a before-edit decision rule and a cumulative ledger with comparison tables; guarantees the record, not an accuracy gain |
| `intent` | Writes the "why" doc (problem, outcome, constraints, open questions, premises) before non-trivial work; feature commits must cite it |
| `paper-read` | 9-source parallel paper search + full-PDF close reading + review doc |
| `paper` | Paper writing: abstract, sections, review responses |
| `research` | Deep multi-source research with citation verification |
| `neuro-explain` | Neuroscience mechanism citations with mandatory plain-language analogies |
| `figure` | Paper figures: TikZ for structure, matplotlib for data; run by main (there is no figure agent) |
| `confluence` | Page format standards, macro-escaping lore, media-preserving edit protocol |
| `confluence-research-record` | 4-level research-note hierarchy (overview → year → month → day) |
| `storytelling` | But/therefore narrative structure for research records and talks |
| `dumbify` | Rewrites expert prose for non-expert readers without losing the numbers |
| `commit` | Commit conventions + a rejected-pattern check against feedback history |
| `wandb-cleanup` | 3-tier run triage + workspace visibility via raw GraphQL (no global hide API exists) |
| `ckpt-cleanup` | KEEP/DELETE/HOLD checkpoint classification against wandb run states; purge script is user-executed |
| `cost` | Per-model, per-agent cost breakdown rendered as a bar chart |
| `cost-reset` | Wipe accumulated cost ledgers (destructive, user-executed) |
| `graphify` | Turn any input into a persistent knowledge graph; query it before grepping |
| `project-init` | New research project scaffolding |
| `quick-skill` | Define a new rule/skill/agent quickly, with a write-time bloat gate |
| `setup-panels` | tmux panel layouts for teammate sessions |
| `mobile-bang` | In mobile mode, a `! <command>` line the user types runs once, exactly as written, when a hook blocked that command; the hook checks by machine that a human typed it, the bytes match and it is single-use, and push, pull, deploy and multi-line commands are never unlocked |
| `grok` | Second opinions from Grok through an isolated wrapper, behind a send-level gate |
| `drawio-skill` | Editable draw.io diagrams (imported, MIT) |
| `experimental-design` | Study design before data: randomization, blocking, factorial layouts (imported, MIT) |
| `statistical-analysis` | Test selection, assumption checks, effect sizes, reporting (imported, MIT) |
| `statistical-power` | Sample-size and power calculations (imported, MIT) |
| `pydicom` | Reading and preflighting DICOM data safely, with bounded de-identification review (imported, MIT) |

</details>

## 🧪 Battle-tested details you won't find in most harnesses

- 📉 **Measured, not vibes** — every audit writes down always-on bytes and rule counts, so growth is visible from one cycle to the next and diet cycles have a baseline to beat.
- 🪤 **A catalog of defects that actually recur** — the audit greps first for nine patterns that have really bitten before, among them label/reality drift, catalog desync, hook cache isolation, MCP tool renames, built-but-unused rot (including "trigger conditions no real utterance can reach"), and one-sided symlink resolution in path guards.
- 🧹 **ML lifecycle cleanup gates** — after a training cycle: wandb run triage (3-tier tagging + workspace visibility) and checkpoint purge planning (KEEP/DELETE/HOLD matched against run states), destructive steps always user-executed.
- 🖼️ **Media-preserving Confluence edits** — verbatim fetch → literal single-match substitution → node-count check, encoded as a rule after a real incident where full-body regeneration destroyed every image on a page.

## 🛠️ Using this

Read it as a **reference architecture**, or install the plugins from the section near the top. The pieces most worth stealing:

1. ✂️ the zero-sum always-on budget hook (commit gate + byte ceiling),
2. 🔍 the audit skill and its baseline/history discipline,
3. 💤 the two-tier rule layout (always-on summary → lazy detail) with pointer-integrity checks,
4. 📋 the spawn-prompt 5-element contract (objective / output format / tools and sources / task boundary / the user's instruction quoted or linked).

Paths and identifiers are genericized. Private layers are intentionally absent: project knowledge, internal document formats and the skeleton gate built on them, the audit history, and personal memory. Some pointers to them are left dangling on purpose; `scripts/confluence_patch_page.py` still expects that gate's stamp, so it refuses to apply edits in this mirror.

## 🤝 Feedback

Issues and PRs are welcome — they are reviewed, back-ported into the private source of truth, and re-published here. Derivatives are part of the loop too: if you build on this, link it in an issue. See [`CONTRIBUTING.md`](CONTRIBUTING.md).

## ⚖️ License

MIT — see [`LICENSE`](LICENSE).

<div align="center"><sub>🐍 The serpent renews itself by eating its own tail. So does this repo.</sub></div>
