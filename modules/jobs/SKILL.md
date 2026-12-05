---
name: jobs
description: Running medium and heavy jobs on a shared machine and on quota-limited remote compute - job classes, RAM slots and the heavy lock, detached launches that outlive the agent's shells, peak-RAM measurement, event log and context lines, remote quota, dispatch and polling. Use before any container or VM job, full test suite, long run, scheduler watch or remote notebook push.
---

# Jobs

LOCAL holds the machine's size, the detached-launch command, the job tables and the remote-compute account.

## Local machine

| Class | Examples | At once |
|---|---|---|
| light | lint, git, one test file, remote polls | 4 |
| medium | a repo's full test suite | 2 |
| heavy | anything in a container or VM, over 3 GB, or over 2 min on most cores | 1 |

- **Start only** with free RAM >= the job's peak + 2 GB, no other VM job, 2 threads spare; under 2 GB free start
  nothing. Below that needs the owner's yes for that occasion. Check the status block's disk line: a full drive
  blocks every write.
- **Priority:** unblocks a remote run > tests for a pending commit > optional work. **Never interrupt or kill another
  project's job**; message that session or tell the owner.
- **Unknown peak:** run a small slice first and measure (`docker stats`, `/usr/bin/time -v`); claim the slot for the
  measured peak scaled to full size with a superlinear margin. Record peaks and times in LOCAL's job table.
- **Slots:** `python <tools>/slots.py status|acquire <job> <cls> <GB> <min> [pid]|release <id>` (stale when the pid
  is gone or past twice its time).
- **Detached launch** (an agent's clean-up can kill its own shells, and their watchdogs with them):
  `<tools>/with_slot.sh <dir> <job> <cls> <GB> <min> <wait_min> <log> <cmd...>`, started hidden and detached (LOCAL
  has the command for this OS); it waits for the slot, logs, writes `rc=`, releases. Stop a slot-held job from its
  leaf up, then check the slot table.
- **After:** shut down the VM or container runtime when nothing needs it.
- **Scheduler watches** that start heavy work on their own need the owner's explicit yes.

## Event log and context

On every launch, failure, relaunch and finish: `python <tools>/eventlog.py emit <job> <event> k=v`, plus a
`context.md` line (what, where, expected end, next action). To wait on a background command, use the harness's
wait tool (**job-wait** in LOCAL's Tools), not sleep loops. To wait on a detached job, run `python
<tools>/eventlog.py wait <job>...` as a background command: it exits when each job logs its finish (`with_slot.sh`
logs `end` itself), and the harness wakes the session.

## Remote compute (quota-limited notebooks, e.g. Kaggle)

- Limits and account: LOCAL. Never more sessions than the limit; never start a job whose hard stop exceeds the
  remaining quota (keep one job of margin); never re-push a kernel that is still queued. Quota beyond approved runs
  is the owner's decision.
- Every job gets a manifest row: project, notebook, slug, accelerator, expected hours, hard stop, output,
  dependencies. Notebooks time themselves, stop at the hard stop, save after each unit.
- Dispatch: short gates and parity checks > jobs others depend on > half-done results > new experiments.
- After a dataset version, wait and confirm a file new in this version is listed before pushing a kernel (or have
  the kernel check for it and exit clearly).
- Poll long runs every 30 min. Queued over 1 h: report it; after another hour tell the owner and stop polling.
- Never print tokens.
