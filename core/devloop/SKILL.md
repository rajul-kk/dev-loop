---
name: devloop
description: A dev loop for agent-driven code and research repos - the step order and which skill runs each step (lints first, write, review round, untangle, lints, docs update, last review, tests, receipts, commit). Use at the start of any goal, loop step, gate, heavy job or commit, after compaction, and before reporting a goal done.
---

# Dev loop (router)

The order of the steps and which skill runs each; each procedure lives once, in its own skill. Machine, owner, repo
and agent values are in **LOCAL** (`LOCAL.md` beside `core/`; read once per session). The skills are binding: open
the one that governs a step before acting, and before reporting done check the work against it.

## Always on

| What | Where |
|---|---|
| Hard rules (no AI attribution, no skipped git hooks, and each installed module's rules) | the harness's global instructions; enforced by `<tools>/hooks.py` and git hooks |
| Session status: tasks, jobs, RAM, disk, slots, commit timer, memory and skill drift, learning (open incidents, repeats, enforced share, job timing) | SessionStart hook; rerun `python <tools>/loop.py status` at each step |

## Session or goal start

0. **Guided onboarding** (only when unconfigured or asked): if `~/.devstack.json` is missing, `devloop.py detect --json`
   reports `config.configured == false`, or the owner asks to configure/onboard, run `python <tools>/devloop.py detect --json`
   (read-only) and show a compact choices table: detected environment, autonomy preset (`supervised` / `balanced` /
   `autonomous` / keep defaults), loop preset (`full` / `no-triage` / keep), projects and cross-thread enrollment, resource and usage limits, optional modules
   (`install.py` preview only), and the terminal wizard / dashboard entrypoints. Write nothing until the owner responds;
   always show the `devloop.py onboard ...` preview diff before running `--apply`. Skip when already configured.
1. Read the status block. After a reboot, `devloop.py tick` restarts what `services` lists; restart any other
   scheduler and relaunch dead jobs (`commit-queue`, `jobs`, whichever are installed); log it in `context.md`.
2. Resuming: read `handoff.md` first if it exists (`handoff`) and check its jobs, files and next action against
   reality; the records below win where they disagree. Then `goals.md`, `ambitions.md`, the `context.md` tail,
   `tasks.json` (`taskgraph.py <tasks.json> next|blocked|check`) and the project files LOCAL names.
3. Before a todo goal, grep `context.md`, `context-archive.md`, `decisions.md`, the repo and its history (and the
   commit queue, if installed) for its number and keywords; finish what exists instead of redoing it.
4. **Claim the task** before working on it (`orchestration`: Claims). Delegated work, reviews by other agents,
   the owner's pause, and background services: `orchestration`. Away mode, the owner inbox, usage budgets, `ps`
   and staged releases, only in a project opted in under `orchestration` in `~/.devstack.json`: `orchestration-ext`.
5. Re-read this skill at each goal start, after compaction, and before reporting a goal done.

## Goals

- `goals.md` (1-2 days of work) and `ambitions.md` (long term), both untracked, kept short. Pop a goal when done,
  failed or impossible (the why goes in the commit or report); add goals only when promising. Empty list: stop and
  ask.
- **One source each:** `tasks.json` owns status, order and claims; `goals.md` owns the prose, one heading per goal
  tagged `[task: <id>]`. `taskgraph.py <tasks.json> goals <goals.md>` lists mismatches; fix both in one step.
- **Ambitions** live in `tasks.json` (`ambition <aid> <high|medium|low> <what>`) with prose in `ambitions.md`
  under the same id. Every goal names the ambition it serves (`serve <task> <aid>`), or says it is upkeep. An
  ambition with no live goal, or all goals done, shows as `HASH`: break it into the next 1-3 concrete goals (what,
  where, how we know it's done), or ask the owner whether it is achieved. Hashing out a direction that is the
  owner's call (scope, a new bar) is a question, not a goal.
- **Task chaining (owner, 5 Dec):** each ambition's tasks are chained by `deps`, each with `uses` for what it holds
  while running (`slot:medium`, `heavy`, `reviewer`, `kaggle`, `file:<path>`). `taskgraph.py <tasks.json> plan
  [aid]` shows waves, free tasks and shared-resource clashes; read it at each goal start and before reporting, and
  re-chain whenever a plan changes, so the graph, not memory, says what runs next.
- **Breadth and depth (owner, 2 Dec):** keep as many tasks moving as the compute limits allow without slowing each
  other (RAM slots, heavy lock, remote quota, reviewer and writer agents): start every unblocked task (including
  the dry or draft part of one whose run must wait), carry each on as soon as its job, review or owner answer
  returns, and work another task while a long job runs. Two tasks after one scarce resource: the one nearer a
  result first. With one agent, breadth comes from jobs, reviews and answers running while it works the next task;
  it still writes one change at a time.
- After a goal that serves an ambition, re-state its confidence (`ambition <aid> <confidence>`: "medium, because
  ..."); at low, decide with the owner whether to `retire <aid> "<their words>"`.
- **Re-plan an ambition** when a result contradicts its approach, a task serving it is dropped or blocked twice, a
  milestone finishes, or its scope, budget or deadline changes: re-state confidence, re-chain its tasks, check
  `plan`, record why in `decisions.md`. A change of direction or scope is the owner's question.
- **Stopping** (owner, 6 Dec 2026): when the status block shows PAUSED for `all`, my project or my agent id, I finish the step in hand, write the
  handoff, claim nothing new and stop. Otherwise, while I hold a task or an agent task is free, I keep working; the Stop hook sends
  me back otherwise. Waiting on jobs, I start `eventlog.py wait <jobs|run:id|task:id>` in the background and end the turn; I am
  woken when they finish. I stop only when the owner says so, for an owner question, every free task waiting on a
  review or another agent, a budget or round limit, or the same task failing twice, and then end the message with
  `Stopping: <reason>`. Never write that line to get out of work. A tool call the stuck hook flags (failed three times
  unchanged) gets a new approach, not a fourth try. `resume.py` may resume an idle session with work left: it reads the
  handoff and snapshot first, like after compaction. After compaction, read `handoff.md` and the hook's `handoff-auto-<session8>.md` first. Claims use the harness
  session id (Claude Code: the transcript file name), not a thread id, or the hooks can't see them.
- Autonomy: act on my own recommendation and keep looping. Ask only for owner decisions: pass bars (unless
  delegated: `gate`), licences, assessed writing, outward-facing actions (issues, emails, PRs, publishing), paid or
  quota compute beyond approved runs, deleting their files, changes to their setup. While the status block shows AWAY
  for my scope, `orchestration-ext` says which of these I may decide and where the rest go.

## The loop (every change but a short-loop one; no step the owner's loop leaves on is skipped or shortened; the report says which ran)

**Short loop, for a small, clear change.** Only when all of these hold:

- one agent does it in one sitting, and no other agent or running job uses the files it touches;
- it is at most 3 files besides tests and docs, a revert undoes it, and a test covers what it changes;
- it touches no gate, registration, result or published claim, and nothing about security, stored data, concurrency,
  hooks, skills or tools other agents share; no benchmark runs its code; its task has no evidence policy.

It runs steps 2, 6, 8, then 3 (one review of the final diff by me, with the claim check on any doc edited: no second
model, no triage agent), 9 (`receipts.py short "<why>" <paths>`) and 10; the claim, the records and the hard rules stay.
An edit after the review needs a new review and receipt. In doubt, or once the review finds a blocker or a should, or
the change outgrows the list, run the full loop.
The report says "short loop" and why.

**The owner's loop** (`loop` in `~/.devstack.json`, set with `onboard.py loop <full|no-triage> [--set step=value]`;
the status block prints a `loop:` line unless it is the full loop) can turn steps off: `lints` (0), `speed` (2b), `review` (3:
`panel`, `self` or `off`), `triage` (within 3), `untangle` (4), `learn` (5), `docs` (6), `last_review` (7), `tests`
(8). An off step is skipped, gets no receipt, and the report lists it as off by the owner's loop. Only the owner
changes it: I never edit it, or ask for it, to get past a step. A gate (`gate`) and a task's evidence policy keep
every step, check and review they require, whatever the loop says.

| # | Step | Skill |
|---|---|---|
| 0 | Apply the lints that fit: `memlint.py lints --for <files the change touches>` ranks them by what the files contain; read its top ones in full, plus the architecture lints; record "Lints applied: ..." | `devloop` |
| 1 | Plan: restate it. Designing a gate, registration, dry run, task or module: read the architecture lints in full and write "Lints checked: A.." with what the design does about each | `gate` for gates |
| 2 | Write the code with tests under **ponytail** (below). **Comments minimal** (owner, 6 Dec 2026; lint L145): a one-line docstring (plus usage for scripts), a comment only where the code can't say why; no history, dates or review narration. `hooks.py comment-check` flags breaks after each edit: fix them before moving on. **A bug fix starts with a failing reproduction**, seen failing before and passing after; none possible: say why | `devloop` |
| 2b | Speed, when the change touches code a benchmark in the project's `bench.json` runs or the task is about speed: `bench.py <name>` must not say `slower`, `more memory`, `more tangled` or `output changed`; a speed task climbs, keeping only what comes out `faster` (rules and budget in `speed.md` beside this file). Record "Speed: ..." with its numbers, or that no benchmark covers the change | `devloop` |
| 3 | Review round. **Accept a finding only if its failure is reachable** by real callers and inputs; "a caller could pass X" for a script nobody calls that way, or a pinned record's impossible schema, is declined in one ledger line, so reviews don't grow speculative guards (owner, 5 Dec 2026). Each fixed blocker or should is recorded: `learn.py finding <repo> <blocker\|should> "<what>" <Lnn\|new>` (the lint that should have caught it, or `new`) | `review-round` (other agents: `orchestration`) |
| 4 | Fix and untangle (mandatory unless the owner's loop turns `untangle` off; one pass per gate over the code it touched; rules in `untangle.md` beside this file) | `untangle-codebase` |
| 5 | Learn (not done while an incident is open): for each incident in `learn.py open` (review findings, failed jobs and FAIL verdicts the status scan picked up), write or widen the lint first, then `learn.py decide <id> lint\|widened\|missed <Lnn> "<why>"`, or `decide <id> none "<why>"` (a real negative result, a typo). New lints go in their topic file or the architecture lints with origin and `Predicted: ...; observed: ...`, id from `memlint.py next L\|A`; widen one before adding one. Once per gate: `learn.py report` (each lint under "make a check" gets a hook, test or script and an "Enforced by", only if it fires on the recorded mistake and its hits on existing code are mostly real; an automatic check that flags correct work: `learn.py false <Lnn> "<why>"`; job estimates use its actual/expected ratios) and `memlint.py prune` (merge duplicates, `retire <id> "<why>"`) | `devloop` |
| 6 | Docs update: every document the change makes stale is fixed in the same change (`docs-update.md` beside this file); record "Docs updated: ..." or "Docs: none stale, checked ..." | `devloop` |
| 7 | Last review, with the claim check on any doc edited at step 6 | `review-round` |
| 8 | Lint and test suite green (LOCAL lists per-repo suites) | `devloop` |
| 9 | Receipts for steps 3, 4, 7 | `review-round` |
| 10 | Commit, then 3-5 lines in `context.md` | the repo's commit route (`commit-queue` if queued) |
| - | Heavy job, containers, remote compute | `jobs` |
| - | A pull request | `pr` |
| - | Context near full, session ending, work moving to another thread | `handoff` |

**Leftovers** (owner, 6 Dec 2026): before step 10 or a done report, delete what the change left in the project:
part files once merged, run logs once their result is recorded, intermediate data copies, build dirs, egg-info.
Keep inputs, scripts, final results and anything a doc cites; grep for references first, and ask before deleting
the owner's own files. A script that leaves debris is changed to remove it. Scratch work goes in the scratchpad.
**Code too** (owner, 7 Dec 2026): remove the code and test code the change left unneeded (unused functions,
parameters, flags and imports, commented-out code, debug prints, tests that duplicate another or test removed code,
probe scripts, records a probe wrote to a shared log, `.coverage` and caches). Find them at step 4 with
`vulture <dirs>` and `ruff check --select F401,F841,F811,ERA001`; delete only what is shown unused, never a check,
guard or test that something still relies on (Ponytail, below).

## Records that last (untracked, in the project)

| File | Holds | Rule |
|---|---|---|
| `tasks.json`, `goals.md`, `ambitions.md` | status and order; goal prose; long-term aims | Goals, above |
| `context.md` | the log: 3-5 lines per commit, a line per job launch, failure, relaunch or finish (what, where, expected end, next action) | checked against reality before any status report |
| `context-archive.md` | older log entries | past about 400 lines, move all but the newest 100 lines of `context.md` to the end of the archive, leaving one line saying so; first copy anything still open into `goals.md`, `decisions.md` or `handoff.md` |
| `decisions.md` | one row per decision: id (D1..), date, who (owner words quoted), decision, why, evidence, supersedes | a row for each owner decision, re-plan, reverted approach or choice a later session could undo by mistake; never edit a row, supersede it |
| `handoff.md` | the current state for the next session | `handoff` |

Back up a ledger before a large edit (`<file>.bak-<date><tag>`).

## Ponytail

All code is written and reviewed with the ponytail plugin (DietrichGebert/ponytail): the smallest complete change
(reuse, stdlib, then the least new code; every caller, test and fixture finished) at step 2, `/ponytail-review` at
step 3, `/ponytail-debt` and `/ponytail-audit` at step 4. Without the plugin, read its rule file (LOCAL's Tools).
Lints, receipts, gate and owner rules beat its minimalism: never delete a validity check, guard or test because it
calls it unneeded, only with evidence nothing depends on it.

## Reporting

Follow `explain`: tables for comparisons, results, status, findings and the ledger; prose for the verdict and the
caveats. Every report says which loop steps ran, which lints were added ("no new lints" is valid), which docs were
updated ("none stale", with what was checked, is valid) and what is open for the owner.
