---
name: review-round
description: One dev-loop review round - my own /code-review (plus a lean review), a review by a second model that did not write the work, first-pass triage, severity triage with a ledger, the quality bars, the claim check and step receipts; panel or loop mode. Use at devloop steps 3, 7 and 9, and for any re-check of fixes.
---

# Review round

LOCAL names the second reviewer and the triage agent; `agent-threads` says how to reach them.

## 1. Reviews (every round: at least one of mine + one by a model that did not write the work, or the solo pass)

- **Mine:** `/code-review medium <paths> --max-findings 5`, args asking only for findings that would make a run,
  verdict or written claim wrong; list already-decided skips in the args. A diff review misses new untracked files:
  name each one as a whole-file target and read the coverage line before any receipt. Every code change also
  gets a lean review (`/ponytail-review <paths>`, devloop's Ponytail section); its findings are triaged like any others.
- **Second model:** a fresh review with a full brief (`agent-threads`), each round, including re-checks and claim
  checks. Fresh context for new files and designs.
- **No second model** (LOCAL names no second reviewer): a separate self-review pass after a break from writing
  (fresh context where the harness allows: a subagent or new session given only the diff and the brief), reading
  callers and tests, not just the diff. Record it as "self-review only" in the ledger and report; never call it an
  independent review. Bars and other owner decisions still wait for the owner. Wherever this skill or `devloop`
  says "second model" (modes, re-checks, step 7), the solo pass stands in.
- **First-pass triage** (if LOCAL names a triage agent): it labels the combined findings; I confirm or change each.
- The same pass checks the quality bars (below) and the lints: `memlint.py lints`, the code-lint topic files for
  the topics the change touches, and the architecture lints. Each bar and each lint hit is a table row.

**Modes** (the loop mode follows TStack, t3dotgg/tstack):

| Mode | How | Use for |
|---|---|---|
| panel (default) | my review and the second model's in the same round, findings merged, then triage | every round |
| loop | after fixes, send the same reviewer only the changed diff and the open ledger rows; repeat until it returns no blocker or should on the final diff, within the round budget | gated-result correctness, security, data loss, concurrency |

## 2. Triage (my call, whatever a reviewer labelled it)

| Label | Meaning | Action |
|---|---|---|
| blocker | the intended case is wrong | fix, smallest change (delete or narrow before adding a helper or flag) |
| should | a real bug a caller will hit, within the change's intent | fix, smallest change |
| nit | other paths, rare cases, small cost, style | decline in one line, list as a follow-up |

Disagree only with evidence (file:line, test, output), never to end the loop. If review grew the diff, cut first.

**Budget:** at most 3 rounds (round 1 full; later rounds only changed code and open findings). Up to 5 only for
correctness of a gated result, security, data loss or concurrency while a blocker or should is open with evidence.
Stop early when a round returns only nits. Budget end is not approval: report what is still open.

**Ledger** (one table per change, shown in the report): id, finding, source, triage label, my label, outcome
(fixed / disagreed + evidence / declined), round.

## 3. Quality bars (every review)

| Bar | Rule |
|---|---|
| Speed/RAM | Measured, not reasoned: time and peak RAM before/after on real data, outputs by sha256, one row. If no hot path changed, say which paths were checked. A regression is a bug. |
| Complexity | Big-O time and memory of new or changed algorithms at the real sizes; watch per-item scans in loops, repeated reads, whole-file slurps, copies. Improve only if performance, mergeability and readability don't get worse. |
| Lints | Code lints (line level) and architecture lints (design level); fix hits, add new ones at devloop step 5. |
| Security | Where code faces users, network or uploads, or nears deploy: input validation, path/upload limits, no secrets in code or logs, safe deps, auth. |
| Observability | Useful logs, timings and errors at boundaries; nothing swallowed; no noise. |
| No overengineering | Each function as simple as its job. Never delete a validity check, guard or test because a lean review calls it unneeded; only with evidence nothing depends on it. |

## 4. Last review (devloop step 7)

`/code-review low` or a focused re-read of the fixes, plus a second-model re-check. If the diff holds a README,
report, result write-up or a doc edited at devloop step 6, run the **claim check**: every number and cause cites the output it came from, or is
marked unverified, or goes.

## 5. Receipts (devloop step 9)

From the repo root, after steps 3, 4 and 7, only for files a review actually read:
`python <tools>/receipts.py review|untangle|last-review <paths>`. The commit queue warns on gaps.
Owner skipped a step: `receipts.py skip <step> "<their exact words>" <paths>`. Never record a step that did not run.
