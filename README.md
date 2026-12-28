# agents-guideline: an AI coding agent workflow for Claude Code and Codex

Readers: people and AI agents who adopt, install or maintain this system.

Type: entry point (README).

English | [繁體中文](README.zh-TW.md)

A set of rules, skills, hooks and agent definitions that you install once and that then applies to every project. The agent that did the work does not get to declare it done: a separate agent with a fresh context checks it, and completion claims carry evidence you can rerun.

> **Language note: the files you install are in Chinese.** The rules, skills, agent definitions and docs in this repo, including the install guide, are written in Traditional Chinese (Taiwan usage). The Codex entry point also tells the agent to reply in that language; on Claude Code the reply language comes from a setting you choose. To read or use them in English, have your own AI agent translate them into a copy, keeping file names, paths and quoted 「」 section titles verbatim, or cross-file references break. This README is self-contained, so you can follow the design without reading Chinese.

## What this is

A working system that takes effect once installed into `~/.claude/` or `~/.codex/`. Claude Code and Codex each get one minimal global entry point: six boundaries plus a routing table.

Everything else is split into skills, agent contracts and rubrics, loaded only when needed. The goal is steady, verifiable work from different coding agents.

## Why this workflow exists

Each part answers a problem that shows up when coding agents do long or parallel work.

| Problem | What this system does |
|---|---|
| The agent that wrote the change also judges it | Acceptance goes to a fresh-context agent that judges and never produces |
| "Done" arrives without proof | Reports use three grades; "verified" needs a rerunnable command and its output |
| Instruction files grow, and every session pays for them | Only what every job needs is always loaded; skills, rubrics and docs load on demand |
| Long work loses its state between sessions | A handoff card records position, what is done, next steps and risks |
| An agent merges, publishes or deletes on its own | Outbound and irreversible actions need your authorization, per occasion and per target, with two written exceptions (see [Six boundaries](#six-boundaries)) |

## Who it is for

It suits you if:

- you use Claude Code or Codex daily and want the same working rules in every project;
- you are willing to review and adapt global agent settings, since this is one maintainer's working setup, published as is;
- you can read Traditional Chinese, or will have an agent translate a copy.

It does not suit you if:

- you want a zero-configuration install: you edit paths, write a facts file for your machine and merge settings by hand;
- you only need instructions for one repo: a project `CLAUDE.md` or `AGENTS.md` is enough.

## Quick start for Claude Code and Codex

Installing changes your global agent setup in `~/.claude/`, `~/.codex/` and `~/.agents/`, so it affects every project on the machine. The commands are in [`docs/install.md`](docs/install.md) (Chinese only); these steps are the route through it on macOS and Linux.

1. Clone this repo and note its path. The commands in the guide use the maintainer's path, so set `REPO` to yours. You need Python 3.11 or later.
2. Create a facts file for your machine by following [`docs/new-host.md`](docs/new-host.md). The files already in `global/shared/hosts/` describe the maintainer's machines. Keep yours in a fork, committed and pushed: `agl update` refuses a checkout with uncommitted changes or diverged history.
3. Back up `~/.claude` or `~/.codex` with the first command of your platform's section.
4. Run the rest of that section: [Claude Code](docs/install.md#安裝-claude-code) or [Codex](docs/install.md#安裝-codex). They preview with `scripts/agl.py install`, then write with `--apply`. Add `--host-key <name>` to use your facts file.
5. Merge by hand every file reported as 「略過（已存在，需手動處理）」. The commands skip files that already exist, so your own global `CLAUDE.md` or `AGENTS.md` stays and that part is not installed yet. Copy the whole repo version into yours; `agl doctor` checks that every line is there.
6. On Claude Code, add the SessionStart hook to `~/.claude/settings.json` as described in [「SessionStart hook：注入 controller 路由卡」](docs/install.md#sessionstart-hook注入-controller-路由卡). Without it the main conversation never gets its route card.
7. Run `agl doctor`: it lists what is missing and how to fix it. Then run the check that follows the commands in the section: one prompt for Claude Code, one named subagent spawn for Codex.

On Windows, use [the PowerShell section](docs/install.md#安裝windowspowershell) as administrator; steps 1, 2 and 6 apply there too. Move an existing global `CLAUDE.md` or `AGENTS.md` aside yourself first. `agl.py` has not been run on Windows yet. Other install variants are under [Installation](#installation).

## How it works at a glance

One agent does the work and another judges it.

1. The main conversation, called the controller, writes down acceptance criteria that can be judged pass or fail.
2. The controller plans and implements the change itself, in its own git worktree. It does not hand implementation to subagents.
3. It runs the tests or other checks and keeps the commands and output as evidence.
4. A fresh-context subagent judges the result: a verifier for documents and high-risk work, a code review for most other code changes.
5. The controller fixes what was found. The verifier's status says whether to stop, fix or get more evidence first.
6. Merging, publishing and other outbound steps wait for your authorization.

Passing tests do not settle a review. A verifier can remove a new condition and rerun the tests: if they still pass, nothing protects that condition, and the work goes back as `OPEN`. [PR #172](https://github.com/FatJohn/agents-guideline/pull/172) (in Chinese) is a real case.

Both platforms share the boundaries, skills and judgment rules. Roles, models, hooks and dispatch details differ; see [Same shape on both platforms](#same-shape-on-both-platforms).

## Beyond a single CLAUDE.md or AGENTS.md

A project's own `CLAUDE.md` or `AGENTS.md` stays in charge: it outranks this system. What you get on top of an instruction file:

- **Separate judging roles**: agent definitions for acceptance, so the judge starts without the author's context.
- **Load on demand**: the global entry point is a short list of boundaries plus a routing table that points to the rest.
- **Hooks for some rules**: on Claude Code, for example, one hook blocks the main conversation from editing CI workflows with the Edit and Write tools. Codex also has an optional `SessionStart` compact hook that reminds an inventory session to reread its own handoff card. Hooks work only after you register them in the platform settings; most other rules are still text the model has to follow.
- **Fixed formats between agents**: the same cards for briefs, reports, verdicts and session handoffs.

The price is more setup and more files to maintain than one instruction file.

## Design concepts

Keep always-loaded content minimal, and leave "who may claim done" to independent acceptance.

### Layers and load timing

Always-loaded content holds only what every job needs; everything else loads on demand.

| Layer | Installed at | When loaded | Read by |
|---|---|---|---|
| Global entry point | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md` | Always, every session | The platform's agents |
| `judgment.md` | `~/.claude/rules/` | Claude: always, in full; Codex: via the route table | Claude agents (subagents pay too); Codex on demand |
| Host facts | `~/.claude/host-facts.md` | Always; one file per machine | The platform's agents |
| Controller route card | `~/.claude/route-card.md` | Main conversation only, via SessionStart hook | Main conversation (controller) |
| Skills | `~/.claude/skills/`, `~/.agents/skills/` | Only when a description matches | Agents whose task matches |
| Agent contracts | `~/.claude/agents/`, `~/.codex/agents/` | On delegation, into the subagent context | The delegated subagent |
| Rubrics | `~/.claude/rubrics/` | Never auto-loaded | Verifier contracts; Codex `reviewer` too |
| `docs/` | In the repo, not installed | Never auto-loaded | Maintainers and agents, on demand |

`~/.claude/rules/` is an unconditionally always-loaded area: every file there loads in full each session, so only `judgment.md` is installed.

The route card stays out of that area, and subagents do not inherit it.

### Role model: controller and verifier

The main conversation is the controller: it plans, implements, checks and reports, and does all of that itself. Subagents exist for three uses only: fresh-context acceptance, fresh code review, and side research. Parallel work is done by several top-level sessions, each in its own worktree, not by implementer subagents (v4, 2026-10-29; the measurements behind it are in `docs/reviews/v4-2026-10.md`).

- Controller (main conversation): starts in its own worktree, implements and fixes itself; shows the user the diff and gets per-occasion authorization before touching CI or release config.
- `verifier`: fresh context, judges only, never produces.
- Independent issues get one top-level session each (`worktree-session` skill); the current session only inventories.

Delegation table (abridged from `global/claude/route-card.md`):

| Task | Delegate to |
|---|---|
| Acceptance | `verifier`, `model: opus`; always for any document before merge or ready, code by `docs/dispatch.md` §1 tiers, still applies when project rules name only code-review |
| Fresh review of a code diff | Fresh subagent running `code-review` skill, never the main conversation itself; adds to `verifier`, never replaces it; after fixing findings, re-verify per `docs/dispatch.md` §2 |
| Side research | Always `model: sonnet`; only the agent type varies. Answer is in the files (which files have X, lists, numbers): `Explore`, which is read-only and starts with a smaller context. Reading several long documents, cross-source comparison, conclusions that need reasoning, or output written to a file: `general-purpose`. |
| Implementation, fixes, docs, planning | Not delegated: the controller does them |

### Model per seat

Each seat sets its model in one place. The main conversation takes `settings.json` `model`/`effortLevel`; since v4 the controller implements the work itself, so the default is opus/medium, and `/model sonnet` is switched on per session for simple tasks instead of editing settings. Issue sessions are pinned to opus/medium by the `--model`/`--effort` flags that the `require-issue-session-model.sh` hook enforces. `verifier` takes its frontmatter; `Explore`/`general-purpose` take the route card. Where each is set and what breaks without it: 「每個座位的 model 在哪設、怎麼選」 in [`docs/design/mechanism.md`](docs/design/mechanism.md).

### Six boundaries

Both entry points share one set of six boundaries, mapped one-to-one in 「邊界」 of `global/claude/CLAUDE.md` and `global/codex/AGENTS.md`.

1. The project spec outranks the global entry point; when the two demand opposite things, the agent follows the project and names the conflict in its report (exceptions such as commit message style are listed in the entry point).
2. No completion claim without evidence; reports use three grades, defined in the next section.
3. Outbound or irreversible actions (sending messages or email, merging, except when all conditions of 「條件式 merge」 in worktree-session §2 hold, pushing a shared branch, publishing, deleting or overwriting files you did not create, except an issue worktree, its branch and the scratch copies declared in its result file that meet 「直接清」 in worktree-session §3) need authorization in this session, valid per occasion and per target.
4. No self-verification: acceptance goes to a fresh-context `verifier`; Codex sends high-risk acceptance to `sol_verifier`.
5. One writer per working tree at a time.
6. An interruptible long task leaves a resumable context; the format is in the `handoff` skill.

### Evidence and convergence of acceptance

A completion claim carries rerunnable evidence, and the verifier's four statuses decide when acceptance stops.

Reports use three grades: verified, pending CI and unverified. Verified needs a rerunnable command and its output.

Before marking something unverified, confirm that no tool can verify it (`global/shared/rules/judgment.md`, 「完成的三個條件」).

The verifier reports a status on its first line, highest priority first (`global/shared/rules/judgment.md`, 「驗收的停止端」):

| Status | Meaning |
|---|---|
| `INCONCLUSIVE` | UNSURE or undecided condition; get evidence first |
| `OPEN` | No missing evidence; a behavioral artifact has a FAIL |
| `PROSE-ONLY` | Only non-behavioral FAILs; stop after read-back |
| `CONVERGED` | All required conditions PASS; stop acceptance |

Irreversible side effects split into two sides that choose the acceptance path (`judgment.md`, 「不可逆副作用的定義」):

- General side: normal-flow operations the system can rebuild or resend, such as writing backend state, clearing a local cache or requesting notification permission; ordinary acceptance.
- High-risk side: decision-level work (architecture, security design, permission model) and effects that cannot be rebuilt or resent, such as deleting user data, charging money or sending email; it wins when both sides apply.

### Four handoff cards

Handoffs use four fixed-field cards, so the receiver never rereads the conversation. The fields are in `global/shared/skills/handoff/SKILL.md`.

| Card | Direction | Purpose |
|---|---|---|
| Brief card | controller → subagent | Goal, scope, acceptance criteria, report format |
| Report card | subagent → controller | Changes, status, verification output, grade |
| Verdict card | verifier → controller | Status first, then per-criterion verdicts |
| Session handoff card | session → the next session or agent | Position, done, to check, next steps, risks |

### Principles for writing rules

Rules cover this environment's gotchas and authorization boundaries, not generic ways of working.

- Judgment the model already has is not written as a decision tree; self-documenting interfaces (agent definitions) get no fill-in-the-blank examples.
- Each rule keeps exactly one canonical location.
- Only content needed at the start of every job stays always-loaded.
- A lesson goes into `docs/lessons.md` first and is promoted only through the `maintain-guideline` process, which looks for a structural fix, hook, script or test first and writes a text criterion last.

The principle is "fewer rules means a stronger model", not "more rules means safer".

### Same shape on both platforms

The Claude and Codex entry points carry the same boundaries and routing table; only platform wording differs.

- `global/shared/`: shared skills, rubrics, rules and hosts; one edit takes effect on both sides.
- `global/claude/`, `global/codex/`: platform-only content; Claude has hooks and the route card, Codex has dispatch rules, prompt templates and an optional compact hook, and both have agent definitions.
- Deliberately split roles are written separately: Claude's `verifier` also covers high-risk acceptance, while Codex sends it to `sol_verifier`.
- The mapping matrix is in 「兩平台同步矩陣」 of `.claude/skills/maintain-guideline/SKILL.md`.

## Skills

Shared skills come from `global/shared/skills/` and install into `~/.claude/skills/` and `~/.agents/skills/`. Two more are repo-only and load only when you work in this repo.

| Name | Triggers when | Installed at |
|---|---|---|
| `handoff` | Writing briefs, reports, verdicts; wrap-up, compact | Both platforms |
| `git-commit` | Writing a commit message or squash-merge title | Both platforms |
| `ticket-format` | Opening a ClickUp task or GitHub issue, or rewriting a ticket title or description | Both platforms |
| `create-pr` | Opening a Pull Request from a branch | Both platforms |
| `worktree-session` | Starting work in a worktree, one session per independent issue, cleaning worktrees | Both platforms |
| `writing-principles` | Writing, editing or reviewing READMEs, guides, design docs | Both platforms |
| `agent-rules` | Setting up or auditing a project's `AGENTS.md`/`CLAUDE.md` code rules | Both platforms |
| `layer-audit` | Only when you type its command: read-only audit of a repo's checks and CI gates | Both platforms |
| `verify-recipes` | Only when you type its command: writing user-level verification recipes for a project | Both platforms |
| `k8s-manifest-review` | After writing or changing K8s manifests or Dockerfiles, or when asked to review them | Both platforms |
| `mobile-simulator` | Before booting an iOS simulator or Android emulator, or to clean up leftover ones (macOS) | Both platforms |
| `maintain-guideline` | Changing this system itself (`global/**`, entry points) | repo-only |
| `usage-review` | Measuring Claude Code usage and dispatch behavior | repo-only |

The rules for acceptance, fresh review, side research, post-review fixes, changing course when stuck and main-conversation context are a document, not a skill: `docs/dispatch.md`, pointed to by the route card and the verifier contract.

## Agents

Claude defines only `verifier` and `brief-writer`; Codex keeps its own role set. Each definition file pins model and effort.

### Claude Code

`Explore`, `Plan` and `general-purpose` are built into Claude Code; the route card assigns their uses.

| Name | Role | model | effort | tools |
|---|---|---|---|---|
| `verifier` | Fresh-context acceptance: PASS/FAIL/UNSURE per criterion | `opus` | `high` | Read, Bash, Glob, Grep, LSP |
| `brief-writer` | Reads tickets and source for the inventory session and drafts issue briefs | `sonnet` | `high` | Read, Bash, Glob, Grep, Write, ToolSearch, ClickUp read tools |

### Codex

Codex uses three tiers, Luna, Terra and Sol, from low to high. Only `brief_writer` can create draft files in the checkout. The other five roles are read-only or probe-only. Implementation and planning stay in the main conversation (the implementer and planner roles were retired in v4, 2026-10-29).

| Name | Role | model | reasoning effort |
|---|---|---|---|
| `brief_writer` | Drafts issue briefs for the inventory session | `gpt-5.6-terra` | `high` |
| `scanner` | Side research where the answer is in the files: lists, classification, checks | `gpt-5.6-luna` | `medium` |
| `explorer` | Side research that needs reasoning: cross-file tracing, long documents, external docs | `gpt-5.6-terra` | `medium` |
| `reviewer` | Fresh-context adversarial review of a code diff | `gpt-5.6-terra` | `high` |
| `verifier` | Ordinary fresh-context acceptance; judges only | `gpt-5.6-terra` | `high` |
| `sol_verifier` | High-risk acceptance: security, irreversible, architecture | `gpt-5.6-sol` | `high` |

## Installation

Full steps are in [`docs/install.md`](docs/install.md), whose 「安裝對應」 table lists where each file installs. Everything installs through one command, `agl` (`scripts/agl.py`): `agl install` previews and writes with `--apply`, `agl doctor` checks the setup without changing it, and `agl update` pulls the repo and reruns the sync your install needs. Pick by platform and privilege:

- **Claude Code, macOS/Linux**: symlinks; edits to the repo take effect immediately.
- **Codex, macOS/Linux**: symlinks for `AGENTS.md` and skills; a sync script writes agent TOML files as regular files.
- **Windows (PowerShell)**: run in an administrator PowerShell, which installs both Claude Code and Codex.
- **Regular-file sync**: for machines that cannot elevate; `agl install --copy` writes copies; run `agl update` after every repo change.
- **Maintainers who commit to this repo** (an extra step on macOS, Linux and Windows): set `core.hooksPath` and the name-list path as described in 「本 repo 的 commit 閘門：擋專案真名」 of `docs/install.md`.

For a new machine (no file in `global/shared/hosts/`), probe it and create its file by following 「新機器建檔（5 分鐘探測清單）」 in [`docs/new-host.md`](docs/new-host.md).

How the installed pieces work at runtime (what loads when, what each hook enforces, which `settings.json` fields the system depends on, and what a rebuild has to restore on both sides) is explained in 「運作機制」 of [`docs/design/mechanism.md`](docs/design/mechanism.md).

After pulling, check [`CHANGELOG.md`](CHANGELOG.md) for behavior changes and whether you need to act (Chinese only). New date sections are mirrored to [Releases](https://github.com/FatJohn/agents-guideline/releases), one release per date; watch the repo for releases to get notified.

`docs/install.md`, `docs/new-host.md`, `docs/design/mechanism.md`, `docs/repo-layout.md` and `docs/dispatch.md` exist in Chinese only.

## Directory map

Per-file purposes are in 「檔案結構」 of [`docs/repo-layout.md`](docs/repo-layout.md).

| Path | Purpose |
|---|---|
| `CLAUDE.md`, `AGENTS.md` | This repo's own project spec, not a global entry point |
| `global/` | What installs into `~/.claude`, `~/.codex`, `~/.agents` |
| `global/claude/` | Claude Code only: entry, route card, hooks, agents |
| `global/codex/` | Codex only: entry, dispatch rules, templates, agents and optional compact hook |
| `global/shared/` | Shared: judgment, skills, rubrics, hosts |
| `.claude/skills/` | Repo-only skills, not installed globally |
| `docs/` | Design notes, rationale, install guides, lessons; on demand |
| `scripts/`, `tests/` | Sync scripts, usage scripts, tests |

## Known degradation modes and prevention (maintainers must read)

1. **Ritual death**: templates are copied but acceptance criteria are empty words → another agent must be able to decide pass or fail from the sentence alone; a verifier FAILs vague criteria.
2. **Bloat death**: every pitfall gets stuffed into the rules → lessons go to `docs/lessons.md` first (active cap: 8 entries) and move to `docs/lessons-archive.md` once promoted; a tripwire schedules a sunset review.
3. **Always-loaded-area bloat death**: long situational content sits in the always-loaded area, so every session pays → ask "does every job need this?"; if not, use a skill, a rubric or `docs/`.
4. **Over-specification death**: decision trees for judgments the model already makes → apply the sunset clause and keep only this environment's gotchas (`maintain-guideline`, 「瘦身協議」).
5. **Staleness death**: model names or tool parameters change and docs lag → facts carry a probe or verification date, are rechecked before use, and a stale one is fixed on the spot.
6. **Broken-link death**: a renamed file or heading leaves routing pointing nowhere → `rg --hidden` for references before renaming and fix them in the same change (`maintain-guideline`, 「路由完整性（防斷鏈）」).
7. **Bypass death**: "this task is simple, no need to follow the rules" → if a rule seems unreasonable, raise it through the process, never bypass it silently.

## Honesty clause: what this system cannot fix

Decomposition, templates and fresh-context acceptance raise **execution quality**, not **taste and ambiguous questions** such as long-term architecture trade-offs, copy tone or whether a feature should exist.

When you hit one, in order: follow the repo's conventions → use the strongest available model → offer candidates for the user to choose from.

If that is not enough, state plainly that "this is beyond what the system can guarantee".
