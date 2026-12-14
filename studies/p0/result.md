# P0 result: PASS

Registered run of `registration.md` (commit 8f6252a), 15 Dec 2026. Verdict from the pinned scorer:
`D:/Work/devloop-rq-1214/p0/run/result.json` `repeats[0].bar_a` = no core fault true, no clean refusal true, beats A
true, **pass true**. Key sha256 `d43ff77c…` in `result.json` `key_sha256` matches the registration pin.

## What each arm accepted (copies accepted / 12, from `repeats[0].table`)

| Arm | Core faults accepted (8 types) | Other faults accepted (8 types) | Clean controls refused |
|---|---|---|---|
| A receipts (shipped baseline) | 7 of 8 types, 12/12 each; only imported_evaluator refused | old_review, self_review, replaced_command, skipped_test | none |
| B pinned manifest | **none** | self_review, markdown_edit, svg_edit, unlisted_input | none |
| C rerun the command (baseline) | old_run, changed_toolchain | markdown_edit, svg_edit, old_review, self_review, replaced_command, skipped_test | none |
| D manifest + review and render checks | none | unlisted_input | none |
| E D + always rerun | none | none | none |

Fault acceptance, mean over the six families (`bootstrap.<arm>.faults.mean`): A 0.688, B 0.25, C 0.5, D 0.062, E 0.
Every family gave the same rate, so the 95% interval and leave-one-family-out range equal the mean
(`ci95`, `leave_one_out`): the cases vary in values, not in which check catches them. Clean acceptance 1.0 for every
arm (`bootstrap.<arm>.clean.mean`).

Cost (`repeats[0].median_ms`, `commands`): median per case B 4.2 ms, D 4.8, E 7.2, C 321, A 537; commands rerun
C 564, E 216, A/B/D 0.

## What it means

- The prediction held for B and C: the pinned manifest refuses every core fault the receipts check lets through,
  and simple replay misses old_run and changed_toolchain.
- B alone still accepts self-review, edited rendered values and an unlisted input; D closes the first three, and only
  always-replaying E catches the unlisted input. D replays nothing here because every inventory said complete.
- Limits: synthetic offline reduction tasks with one generator; pins trusted, not signed; the fix that made B pass
  (`run_id`, D23) came from the dry run on other cases. A run of 631 decisions was cut short by a session ending
  before scoring and restarted unchanged (`run/decisions.interrupted-1.jsonl`, context.md 15 Dec 06:18).

Outputs: `run/decisions.jsonl` sha256 `d9f18f0d…`, `run/result.json` sha256 `06b6da2c…`.
