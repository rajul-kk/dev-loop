---
name: devloop
description: A dev loop for agent-driven code and research repos - the step order and which skill runs each step (lints first, write, review round, untangle, lints, docs update, last review, tests, receipts, commit). Use at the start of any goal, loop step, gate, heavy job or commit, after compaction, and before reporting a goal done.
---

# Dev loop (router)

This file holds only the order of the steps and which skill runs each one; each procedure is written once, in its
own skill. Values for this machine, owner, repos and agents are in **LOCAL** (`LOCAL.md` beside `core/`): read it
once per session. Treat the skills as binding, like AGENTS.md: open the skill that governs a step before acting, and
before reporting done check the work against it and say which applied.

## Always on (no skill needed)

| What | Where |
|---|---|
| Hard rules (no AI attribution, no skipped git hooks; with the modules installed: no hand commit or push in a queued repo, never kill another project's job) | the harness's global instructions; enforced by `<tools>/hooks.py` in every shell tool |
| Session status: tasks, jobs, RAM, disk, heavy lock, commit timer, watches, memory and skill drift | SessionStart hook (`loop.py status`); rerun `python <tools>/loop.py status` at each step |
| Commit timer and push scheduler | the `commit-queue` module, if installed |

## Session or goal start

1. Read the status block. After a reboot, restart the schedulers and relaunch dead jobs (`commit-queue`, `jobs`,
   whichever are installed); log it in `context.md`.
2. Resuming: read `handoff.md` first if it exists (`handoff`), then check its running jobs, files and next action
   against reality before acting on it; the records below win where they disagree.
   Read the project's `goals.md`, `ambitions.md`, the `context.md` tail and `tasks.json`
   (`python <tools>/taskgraph.py <tasks.json> next|blocked|done <id>|check`), plus the project files LOCAL names.
3. Before a todo goal, grep `context.md` and `context-archive.md`, `decisions.md`, the repo and its history (and
   the commit queue, if installed) for its number and keywords; finish what exists instead of redoing it.
4. **Claim the task before working on it**: `python <tools>/taskgraph.py <tasks.json> claim <id> <agent-id>
   [hours]`, where agent-id is `<agent>:<first 8 chars of the session or thread id>` (two sessions of the same model
   are different agents). A refused claim means another agent holds it: pick another task, or review it read-only.
   Renew a long task (`renew`), and end the claim with `done <id> <agent-id>`, `drop` or `release`. Reviews never
   claim. Delegated work is claimed for the agent doing it (e.g. `reviewer:<thread>`), by the agent that delegates.
   A goal with no task yet gets one in `tasks.json` first.
5. Re-read this skill at each goal start, after compaction, and before reporting a goal done.

## Goals

- `goals.md` (1-2 days of agent work) and `ambitions.md` (long term), both untracked. Work as many goals at once as the breadth rule below allows; pop each when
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
- **Task chaining and free tasks (owner, 5 Dec):** every ambition is broken into tasks whose `deps` chain them in
  order, each with a `uses` list for what it holds while running (`slot:medium`, `heavy`, `reviewer`, `kaggle`,
  `file:<path>` for code two tasks would both edit). `taskgraph.py <tasks.json> plan [aid]` is the one view of
  order: waves (wave 1 startable now), the free tasks (ready and unclaimed), and tasks in one wave that share a
  resource and so run one after another. Read it at each goal start and before reporting; add or re-chain tasks
  whenever a plan changes, so the graph, not memory, says what runs next and what runs in parallel.
- **Breadth and depth (owner, 2 Dec):** across `goals.md` and `tasks.json`, keep the largest number of tasks moving
  that the compute limits allow, provided no task is slowed much by the others (RAM slots, the heavy lock, remote
  quota, the reviewer and writer agents). That means breadth (start every unblocked task, including the dry or
  draft part of one whose run must wait) and depth (carry each started task on to its next step as soon as its
  job, review or owner answer returns, rather than leaving it parked). While a long job runs, pick up another
  unblocked task instead of waiting; when two tasks compete for the same scarce resource, the one nearer a result
  goes first. With one agent, breadth comes from jobs, reviews and owner answers running while the agent works the
  next task; it still writes one change at a time through the loop.
- After a goal that serves an ambition, re-state that ambition's confidence (`ambition <aid> <confidence>` records
  it with the date; say "medium, because ..."); if it drops to low, say so and decide with the owner whether to
  retire it (`retire <aid> "<their words>"`).
- **Re-plan an ambition**, not just its next goal, when: a result contradicts its approach, a task serving it is
  dropped or blocked twice, a milestone (a group of its tasks) finishes, or its scope, budget or deadline changes.
  Re-plan means: re-state confidence, re-chain its tasks in `tasks.json` (drop, add, reorder), check `plan`, and
  record the change and its reason in `decisions.md`. A re-plan that changes direction or scope is a question for
  the owner.
- Autonomy: act on my own recommendation and keep looping. Ask only for owner decisions: pass bars (unless delegated:
  `gate`), licences, assessed writing, outward-facing actions (issues, emails, PRs, publishing), paid or quota
  compute beyond approved runs, deleting their files, changes to their setup.

## The loop (every change; no step skipped or shortened; the report says which ran)

| # | Step | Skill |
|---|---|---|
| 0 | List the lints that apply (`python <tools>/memlint.py lints`, the matching code-lint topic files, the architecture lints) and apply them before writing; record "Lints applied: ..." | `devloop` |
| 1 | Plan: restate it. Designing a gate, registration, dry run, task or module: read the architecture lints in full and write "Lints checked: A.." with what the design does about each | `gate` for gates |
| 2 | Write the code, with tests, under the **ponytail** rules (the smallest complete change: reuse, stdlib, then the least new code; finish every caller, test and fixture it touches). **Comments minimal**: a one-line docstring (plus a usage line for scripts) and a comment only where the code can't say why (a unit, a shape, a non-obvious constraint); no history, version notes, gate or review narration (those go in the commit, draft or README). **A bug fix starts with a failing reproduction** (a test or command that fails for the reported reason), seen failing before the fix and passing after; no repro possible: say why | `devloop` |
| 3 | Review round: my review, a second-model review (or the solo pass), first-pass triage, ledger. **Accept a finding only if its failure is reachable** by the code's real callers and inputs (a launch that fails, a wrong number, an input that really arrives); "a caller could pass X" for an internal script nobody calls that way, or a pinned record's impossible schema, is declined with one ledger line, so reviews do not grow the code with speculative guards (owner, 5 Dec 2026) | `review-round` (other agents: `agent-threads`) |
| 4 | Fix and untangle (mandatory; one pass per gate over the code it touched; rules in `untangle.md` beside this file) | `untangle-codebase` |
| 5 | Add lints (may be none): each new bug class or near-miss into its code-lint topic file or the architecture lints, with origin and `Predicted: ...; observed: ...`, under the id `memlint.py next L\|A` prints; widen an existing lint before adding one. Once per gate, `memlint.py prune`: merge near-duplicates, `retire <id> "<why>"` what no longer applies, add "Enforced by" where a tool or hook really checks it; an uncited lint is a candidate, not a verdict | `devloop` |
| 6 | Docs update: every document the change makes stale is fixed in the same change (`docs-update.md` beside this file); record "Docs updated: ..." or "Docs: none stale, checked ..." | `devloop` |
| 7 | Last review (`/code-review low` or a focused re-read; claim check on any README, write-up or doc edited at step 6) | `review-round` |
| 8 | Tests: lint and test suite green (LOCAL lists per-repo suites) | `devloop` |
| 9 | Receipts for steps 3, 4, 7 | `review-round` |
| 10 | Commit, then 3-5 lines in `context.md` | `commit-queue` (or the repo's own way) |
| - | Heavy job, containers, remote compute | `jobs` |
| - | A pull request | `pr` |
| - | Context near full, a session ending, or work moving to another thread | `handoff` |

## Records that last (untracked, in the project)

| File | Holds | Rule |
|---|---|---|
| `tasks.json`, `goals.md`, `ambitions.md` | status and order; goal prose; long-term aims | Goals, above |
| `context.md` | the log: 3-5 lines per commit, a line per job launch, failure, relaunch or finish (what, where, expected end, next action) | checked against reality before any status report |
| `context-archive.md` | older log entries | when `context.md` passes about 400 lines, move all but its newest 100 lines to the end of the archive (oldest first), leaving one line saying so; first copy anything still open into `goals.md`, `decisions.md` or `handoff.md` |
| `decisions.md` | one row per decision: id (D1..), date, who decided (owner decisions quoted with their words), decision, why, evidence, supersedes | add a row for each owner decision, re-plan, reverted approach or design choice a later session could undo by mistake; never edit a row, supersede it |
| `handoff.md` | the current state for the next session | `handoff`; a one-line summary per decision plus its `decisions.md` id; the full reason and evidence stay in the log |

Back up a ledger before a large edit (`<file>.bak-<date><tag>`).

## Ponytail (all code writing and development)

Every code change, script and design is written and reviewed with the ponytail plugin (DietrichGebert/ponytail):
its rules while writing (step 2), `/ponytail-review` in every review round (step 3), `/ponytail-debt` and
`/ponytail-audit` in untangle (step 4). A harness without the plugin reads its rule file (path in LOCAL's Tools
table) and applies it by hand. Lints, receipts, gate rules and owner rules beat its minimalism: never delete a
validity check, guard or test because it calls it unneeded, only with evidence nothing depends on it.

## Reporting

Explanations of code, designs or results follow `explain`. Tables for comparisons, results, status, estimates, findings (file/impact/fix) and the triage ledger; prose only for
the verdict and the caveats that matter. Every report says which loop steps ran, which lints were added ("no new
lints" is a valid answer), which docs were updated ("none stale" with what was checked is valid) and what is open
for the owner.
