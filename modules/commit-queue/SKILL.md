---
name: commit-queue
description: Paced commits through a queue - queue.py snapshots, the file limit, message style, the attribution grep, untracked notes, the commit timer and push scheduler (pacing, quiet hours, restarts, a push pause). Use for every commit, untrack, push question or scheduler restart in a queued repo.
---

# Commit queue

For owners who want commits to land at a human pace from a scheduler instead of in bursts. LOCAL lists the queued
repos, their queue folders and whether pushing is paused.

No hand commit or push in a queued repo, and never push, add a remote or create a repo by hand (`hooks.py` and
`gitguard.py` refuse them).

## Commit

1. **Grep** every file for LOCAL's attribution words (case-insensitive) and reword. No AI attribution anywhere: not
   in messages, trailers or files. Strip assistant meta tags from copied pages.
2. **One finished piece of work per commit**: code with its test, record and docs, not a commit per file (queue.py's
   file cap only catches a whole folder queued by mistake). Kept apart: a gate's registration, queued before its run;
   a fix made after the registration; the result. Raw outputs stay out; commit a small `record/`.
3. **Message**: conventional (`feat(scope): ...`, `fix: ...`), says what the change does; no internal stage names.
   Per-repo message rules: LOCAL.
4. **Queue only after every write in the batch succeeded**: queue.py snapshots content now (git hash-object); a
   later fix needs a new queued commit.
   `python <commit queue>/queue.py <folder> "<msg>" <paths...>`; untrack while keeping the file: `rm:<path>`, one file per path (a folder is refused: git would remove nothing); a file an earlier queued commit adds may be untracked before it lands.
5. Mark the task done in `tasks.json` and `goals.md` in the same step; append 3-5 lines to `context.md`.

Notes stay untracked or gitignored: goals.md, ambitions.md, context.md, handoff.md, untangle logs, audits, drafts.

## Schedulers (detached, outside the agent's shells)

| Process | Does |
|---|---|
| `timer.py` (commit queue folder; one min-heap) | one commit every `gap_min` minutes per folder, none in quiet hours; pushes per the folder's `plan.json` (`push` after N commits, or on a `push_gap_h` clock); runs scheduler watches |
| `push_schedule.py` (optional) | pushes other branches in small chunks at random gaps (`branches.json`) |

- The two never push the same branch. A new branch goes into `branches.json` (base before dependants), never pushed
  by hand; a branch whose base has unpushed commits on a public repo needs the owner's yes.
- Health: the status block shows the timer alive or NOT RUNNING and each folder's progress; check the push scheduler
  process before relying on it.
- **Restart:** with the timer in `services` (`lock` timer.lock, `marker` TIMER_RUNNING; `tools/README.md`),
  `devloop.py tick` starts it again after a crash or reboot and leaves it stopped once `TIMER_RUNNING` is deleted.
  After new timer code, or without that entry: delete `TIMER_RUNNING`, wait until `timer.lock` is free (up to
  60 s), start `pythonw timer.py` in the queue folder; the push scheduler likewise (its `RUNNING` file survives
  reboots). Log it in `context.md`.
- Commit times are real; never backdate.
