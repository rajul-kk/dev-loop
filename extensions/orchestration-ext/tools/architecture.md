# Devloop control flow and recovery

Scope: local tools and their boundaries. A command is an input, a ledger is a fact, and an event wakes a reader.
An arrow to an external process says that a launch was requested, not that useful work completed.

```mermaid
flowchart LR
  owner[Owner CLI] --> flags[flags.json]
  owner --> config[Machine config]
  owner --> question[handoff.md]
  owner --> graph
  config --> budgets & inbox & hooks & resume & installer
  owner --> availability
  worker[Agent CLI] --> question
  worker --> graph[tasks.json + leases]
  worker --> select[Role selection]
  config --> select
  flags --> select
  availability[agents-state.json] --> select
  select --> sender[Sender]
  sender --> ledger[handoffs.json]
  sender --> channel[External channel]
  channel -->|sender reads reply| sender
  sender -->|quota or timed failure| availability
  sender --> journal[usage.jsonl]
  worker --> journal
  journal --> budgets[Budget view]
  ledger -->|committed attempts| budgets
  graph & question & ledger & budgets --> inbox[Inbox view]
  config --> tick[OS tick / tick.lock]
  tick --> services[Daemon lock + marker / services.json + logs]
  services -->|if configured| resume[Resume + claim upkeep]
  tick --> deliver[Delivery / notified.json]
  inbox --> deliver -->|stdin| command[Owner notifier]
  harness[Harness events + transcripts] --> hooks[Session, stop, guard, stuck and snapshot hooks]
  hooks --> local[stop-nudges.json / stuck.json / handoff-auto markdown]
  graph & flags --> hooks
  hooks -->|allow, deny, nudge or context| harness
  hooks & graph & ledger & services & flags & availability & deliver --> events[events.jsonl + rotated file]
  events -->|selected facts at emit| durable[resume-state.json]
  durable & graph & flags & harness --> resume
  resume -->|renew or release| graph
  resume -->|reserved spawn| harness
  worker --> jobs[Launch + input pins or shell wrapper]
  jobs --> queue[queue tickets] --> slots[slot holders + heavy owner]
  slots --> child[Command and run log]
  child -->|exit and release| slots
  child & jobs --> events --> waits[Job, run, task and handoff waiters]
  child & slots --> learning
  events --> learning[learning.jsonl: incidents, timing, peaks]
  learning --> jobs
  worker --> receipts[receipts.jsonl: content hashes]
  receipts --> scheduler[External commit queue and push scheduler]
  config --> installer[Install plan, backup and rollback record]
  installer --> harness
  installer --> guards[Git hooks] --> scheduler
  owner --> release[Release writer / release.lock]
  release --> pointer[current.json + tested versions]
  pointer --> bin[Stable bin launchers] --> hooks & guards & tick
  ledger & graph & availability & slots & services & flags & harness --> ps[ps]
  ledger & graph & availability & slots & services & resume --> status
  flags & budgets & learning & events & queue & scheduler --> status[Status and learning scan]
```

## State transitions

These are independent machines. A pause changes eligibility; it does not cancel a running job. The names on
arrows are predicates or actions; some nodes are computed views, not values written to disk.

```mermaid
flowchart TD
  T[todo] -->|claim| C[running with lease] -->|renew| C
  T -->|start| U[running unclaimed] -->|claim| C
  C -->|clock| X[expired claim] -->|takeover or renew| C
  X -->|idle upkeep with transcript| T
  C -->|release| T
  T & U & C & X -->|finish| F[done or dropped]
  absent -->|set| active -->|clear or expiry| absent
  active -->|unreadable| pausedAll[effective pause all] -->|explicit clear all| absent
  pausedAll -->|restore live flags| active
  active -->|pause matches| skip[skip launch or allow stop]
  active -->|away plus listed power| delegate[decision in decisions.md]
  inService -->|down| unavailable -->|up or expiry| inService
  sent -->|deadline, stored sent| expired -->|late reply| replied
  expired --> quota & failed
  sent --> replied --> triaged
  sent --> quota
  sent --> failed
  replied --> failed -->|late reply| replied
  journaled -->|matching attempt| counted -->|rolling window| outside
  journaled -->|save failed| ignored
  ok --> warn --> over
  ok -->|large increment| over
  over -->|window moves| warn & ok
  warn -->|window moves| ok
```

```mermaid
flowchart LR
  working -->|reasoned stop| parked -->|completion or same graph done| eligible
  working -->|free work and no stop condition| nudged --> working
  nudged -->|unchanged progress at cap| allowedToStop
  working -->|background wait or pause| allowedToStop
  eligible & allowedToStop -->|idle, work, no live process, not paused, budget| reserved
  reserved -->|spawn| working
  reserved -->|spawn error, cancel| eligible
  reserved -->|crash, age out| eligible
  callFailure -->|same signature every third failure| changeApproach
  queued -->|RAM short| queued
  queued -->|class full, other classes may pass| queued
  queued --> granted -->|consume and check pins| running -->|exit| released
  granted -->|changed inputs| released
  requested -->|impossible request| refused
  requested --> queued
  queued -->|withdraw or dead requester| removed
  granted & running -->|dead holder, next prune| reclaimed
  waiting -->|end event or timeout| returned
  down -->|tick or start| starting -->|daemon holds lock| alive
  alive -->|lock free, marker gone| stopped -->|manual start| starting
  alive -->|lock free, marker present or unused| down
  due -->|run| periodic -->|exit or timeout| stamped -->|interval| due
  newAlert -->|quiet hours or delivery failed| newAlert
  newAlert -->|quiet flag set: marked sent| remembered
  remembered -->|source unreadable| remembered
  newAlert -->|success and save| remembered -->|absent at tick| forgotten
  source --> candidate -->|tests pass| staged -->|validate and replace| current
  staged -->|validation fails| rejected
  candidate -->|failure| discarded
  current -->|activate next| previous -->|rollback| current
  installPlan -->|apply| recorded -->|restore backup| restored
  incident -->|lint decision or reason| resolved
  reviewedBlob -->|edit or receipt expires| needsReview
```

## Locks, exceptions and remaining gaps

The table records the recovery path or an open issue for each boundary checked. It is a source audit, not a
proof of progress under arbitrary scheduler starvation, disk failure or process death.

| Boundary and code | Serialization, exit and recovery |
|---|---|
| `taskgraph.locked`, `stalelock.try_lock` | OS exclusive lock on an adjacent `.lock` file per graph, flags, agent state, handoffs, usage, resume state, service stamps, hook counters and learning scan. The file stays; the OS drops the lock when its holder exits or dies, so there is no stale interval; default wait 10 s. JSON replacement uses a sibling temporary. **G1 (closed):** a slow live holder keeps the lock and a killed one frees it at once (`tools/test_recovery.py::test_a_slow_holder_keeps_the_lock_and_a_killed_one_frees_it...`). Processes still running the age-based code do not exclude OS-lock holders: deploy only when none runs. |
| `handoffs.send`, `mark`, `wait`, `usage.records` | Handoffs then usage, and handoffs then agent state, no reverse nested lock. Failed save leaves an ignored attempt. Sender must read the actual channel; end events never triage. Wait uses the latest due time in the batch. **G2 (closed):** quota, or `failed --for`, takes the agent out of service inside the handoffs lock before the handoff is saved, so a crash between the two leaves the agent out and the handoff open for a retry (`tools/test_recovery_grants.py::test_quota_crash_keeps_agent_out_of_selection`). |
| `dispatch.tick`, `wait`, `slots.acquire`, `release` | Queue mkdir mutex then slot mkdir mutex, never held in reverse; each tries for about 15 s, stale after 30 s. The queue orders grants; failure for RAM stops the pass. Timeout withdrawal and grant consumption share the queue lock. A tick replaces the ticket atomically and releases the new slot on a ticket write error (`tools/test_recovery_grants.py::test_queue_grant_whose_ticket_write_fails_is_not_granted_twice`). **G3:** recurring mutex timeouts can outlast the requested wait. A dead worker between heavy directory creation and owner write can strand the directory. Inspect holders and live processes before operator recovery. |
| `launch.work`, `with_slot.sh`, `eventlog.wait` | Slot wait bounds admission, not child runtime. A command that never exits needs its own watchdog. Python catches ordinary execution errors and attempts release; shell relies on normal exit or PID cleanup. **G4:** unwritable logs or abrupt death can omit the end event; rotation or the 1 MB read window can hide it. Verify the run id and process after timeout before retrying. |
| `hooks.stop`, `session_entry`, `resume.run`, `resumestate.reserve` | Explicit stop precedes pause. A graph with no matching claim history cannot nudge. Hook errors caught in `main` allow work; lock `SystemExit` and import errors are outside that guarantee. Reservations serialize the cap and recent-session check before spawn. **G5:** an observe error is printed but the event still appends; inspect the durable park state if wake-up disagrees. Missing transcripts prevent automatic upkeep; an operator can take over an expired lease. |
| `services.tick`, `start`, `inbox.notify` | One nonblocking OS lock for both, closed in `finally`; daemon owns its own lock. Periodic commands time out at their interval. Per-service errors emit events; invalid registry or event-write failures can abort the pass. Delivery runs last under the same lock, without a second writer. A notifier failure does not acknowledge fresh ids. **G6:** external success and local acknowledgement cannot be atomic; make the receiver idempotent if duplicates matter. |
| `releases.main`, `switch`, `install.apply` | Separate nonblocking OS lock, closed on exit or death. Failed tests leave the pointer alone. Readers read once and keep old files. Rollback validates the destination even if the current files are damaged. Install backups and records are separate from release switching; a failed manual setup can require restoration from backup. |
| `loop.status`, `ps.rows`, `inbox.items`, `learn.scan` | Independent source guards expose errors. Status also scans for incidents unless `scan=False`. Raw log appends and external channel delivery are not transactions. The external schedulers own their queue and push state; no local wait implies a remote push succeeded. |
| `onboard.apply_config`, `dashboard.State` | `onboard.py` validates full config, backs up the prior file, atomically replaces `<config>` under `<config>.lock`, and writes a sha256 rollback record beside `eventlog.LOG`; `rollback` refuses to overwrite manual edits. `dashboard.py` binds `127.0.0.1`; its only writes are `POST /api/answer` (a `decisions.md` row and the `Owner:` line removed, under the project's task lock), `POST /api/quiet` and `POST /api/loop` (the previewed config change), each refused without the page's origin, per-start token and a JSON body; it calls `loop.status(scan=False)` and reads notes only for paths in its own list of discovered projects. |
