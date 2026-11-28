---
name: devloop
description: A dev loop for agent-driven code and research repos - the step order and which skill runs each step (lints first, write, review round, untangle, lints, last review, tests, receipts, commit). Use at the start of any goal, loop step, gate, heavy job or commit, after compaction, and before reporting a goal done.
---

# Dev loop (router)

This file holds only the order of the steps and which skill runs each one; each procedure is written once, in its
own skill. Values for this machine, owner, repos and agents are in **LOCAL** (`LOCAL.md` beside `core/`): read it
once per session. Treat the skills as binding, like AGENTS.md: open the skill that governs a step before acting, and
before reporting done check the work against it and say which applied.

## Always on (no skill needed)

| What | Where |
|---|---|
| Hard rules (no hand commit or push, no AI attribution, never kill another project's job) | the harness's global instructions; enforced by `<tools>/hooks.py` in every shell tool |
| Session status: tasks, jobs, RAM, disk, heavy lock, commit timer, watches, memory and skill drift | SessionStart hook (`loop.py status`); rerun `python <tools>/loop.py status` at each step |
| Commit timer and push scheduler | the `commit-queue` module, if installed |

## Session or goal start

1. Read the status block. After a reboot, restart the schedulers and relaunch dead jobs (`commit-queue`, `jobs`);
   log it in `context.md`.
2. Read the project's `goals.md`, `ambitions.md`, the `context.md` tail and `tasks.json`
   (`python <tools>/taskgraph.py <tasks.json> next|blocked|done <id>|check`), plus the project files LOCAL names.
3. Before a todo goal, grep `context.md`, the repo and the commit queue for its number and keywords; finish what
   exists instead of redoing it.
4. **Claim the task before working on it**: `python <tools>/taskgraph.py <tasks.json> claim <id> <agent-id>
   [hours]`, where agent-id is `<agent>:<first 8 chars of the session or thread id>` (two sessions of the same model
   are different agents). A refused claim means another agent holds it: pick another task, or review it read-only.
   Renew a long task (`renew`), and end the claim with `done <id> <agent-id>`, `drop` or `release`. Reviews never
   claim. Delegated work is claimed for the agent doing it (e.g. `sol:<thread>`), by the agent that delegates.
   A goal with no task yet gets one in `tasks.json` first.
5. Re-read this skill at each goal start, after compaction, and before reporting a goal done.

## Goals

- `goals.md` (1-2 days of agent work) and `ambitions.md` (long term), both untracked. Work the top goal; pop it when
  done; a goal that fails or can't be done is removed too (the why goes in the commit or report). Add goals only when
  promising; keep the lists short. Empty list: stop and ask.
- **One source each:** `tasks.json` owns status, order and claims; `goals.md` owns the prose, one heading per goal
  tagged `[task: <id>]`. `taskgraph.py <tasks.json> goals <goals.md>` lists headings to pop and live tasks with no
  heading; fix both in the same step.
- **Ambitions have ids and are hashed out into goals.** Each ambition lives in `tasks.json` under `ambitions`
  (`taskgraph.py <tasks.json> ambition <aid> <high|medium|low> <what>`), with its prose in `ambitions.md` under a
  heading that carries the same id. Every goal names the ambition it serves (`serve <task> <aid>`); a goal serving
  none is fine for upkeep, but say so. `taskgraph.py ambitions` shows each ambition's goals and its derived state:
  **needs-hash-out** (no live goal yet) or **goals-done** (all its goals done) shows in the status block as `HASH`:
  break it into the next 1-3 concrete goals (what, where, how we know it's done), or ask the owner whether it is
  achieved. Hashing out an ambition whose direction is the owner's call (scope, a new bar) is a question, not a
  goal.
- After a goal that serves an ambition, re-state that ambition's confidence (`ambition <aid> <confidence>` records
  it with the date; say "medium, because ..."); if it drops to low, say so and decide with the owner whether to
  retire it (`retire <aid> "<their words>"`).
- Autonomy: act on my own recommendation and keep looping. Ask only for owner decisions: pass bars (unless delegated:
  `gate`), licences, assessed writing, outward-facing actions (issues, emails, PRs, publishing), paid or quota
  compute beyond approved runs, deleting their files, changes to their setup.

## The loop (every change; no step skipped or shortened; the report says which ran)

| # | Step | Skill |
|---|---|---|
| 0 | List the lints that apply (`python <tools>/memlint.py lints`, the matching code-lint topic files, the architecture lints) and apply them before writing; record "Lints applied: ..." | `devloop` |
| 1 | Plan: restate it. Designing a gate, registration, dry run, task or module: read the architecture lints in full and write "Lints checked: A.." with what the design does about each | `gate` for gates |
| 2 | Write the code, with tests, under the **ponytail** rules (the smallest complete change: reuse, stdlib, then the least new code; finish every caller, test and fixture it touches). **A bug fix starts with a failing reproduction** (a test or command that fails for the reported reason), seen failing before the fix and passing after; no repro possible: say why | `devloop` |
| 3 | Review round: my review, a second-model review, first-pass triage, ledger | `review-round` (other agents: `agent-threads`) |
| 4 | Fix and untangle (mandatory; one pass per gate over the code it touched) | `untangle-codebase` |
| 5 | Add lints (may be none): each new bug class or near-miss into its code-lint topic file or the architecture lints, with origin and `Predicted: ...; observed: ...`, under the id `memlint.py next L\|A` prints; widen an existing lint before adding one. Once per gate, `memlint.py prune`: merge near-duplicates, `retire <id> "<why>"` what no longer applies, add "Enforced by" where a tool or hook really checks it; an uncited lint is a candidate, not a verdict | `devloop` |
| 6 | Last review (`/code-review low` or a focused re-read; claim check on any README or write-up) | `review-round` |
| 7 | Tests: lint and test suite green (LOCAL lists per-repo suites) | `devloop` |
| 8 | Receipts for steps 3, 4, 6 | `review-round` |
| 9 | Commit, then 3-5 lines in `context.md` | `commit-queue` (or the repo's own way) |
| - | Heavy job, containers, remote compute | `jobs` |
| - | A pull request | `pr` |
| - | Context near full, a session ending, or work moving to another thread | `handoff` |

## Step 4: untangle

The refactor itself follows the `untangle-codebase` skill (third-party, installed separately; any refactor skill
that removes hidden and needless links can stand in). In this loop:

- This is devloop step 4 and is mandatory: no commit before it has run on the code the change touched plus whatever
  that links to. A new repo's first run covers the whole codebase as a goal of its own.
- **One pass per gate** over the code the gate touched (its folder plus the package or scripts it changed or
  calls), logged with the gate id, before the gate's commits.
- The "Ask" step (Comments / Tests) is asked once per repo and the answer kept in the repo's decision log
  (`docs/untangle-log.md`, untracked); LOCAL records the answers so far. Don't re-ask each iteration.
- Evidence: `python <tools>/codegraph.py <repo> --paths ...` at the start and end; `/ponytail-debt` lists
  `shortcut:` comments (each fixed or logged) and `/ponytail-audit` covers a whole-gate pass.
- Behaviour unchanged at the end: tests plus a before/after run on real data (outputs by sha256).
- Remove implicit state machines (mode flags, required call orders, module-level mutable state), tangled functions
  (several jobs, boolean parameter lists) and tangled tests (several behaviours, order or shared state), in the
  existing code too.
- Receipt: `receipts.py untangle <paths>` (`review-round`).

`context.md` also gets a line whenever a long job launches, fails, is relaunched or finishes (what, where, expected
end, next action), and is checked against reality before any status report.

## Ponytail (all code writing and development)

Every code change, script and design is written and reviewed with the ponytail plugin (DietrichGebert/ponytail):
its rules while writing (step 2), `/ponytail-review` in every review round (step 3), `/ponytail-debt` and
`/ponytail-audit` in untangle (step 4). A harness without the plugin reads its rule file (path in LOCAL's Tools
table) and applies it by hand. Lints, receipts, gate rules and owner rules beat its minimalism: never delete a
validity check, guard or test because it calls it unneeded, only with evidence nothing depends on it.

## Reporting

Explanations of code, designs or results follow `explain`. Tables for comparisons, results, status, estimates, findings (file/impact/fix) and the triage ledger; prose only for
the verdict and the caveats that matter. Every report says which loop steps ran, which lints were added ("no new
lints" is a valid answer) and what is open for the owner.
