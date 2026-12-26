---
name: review-round
description: One dev-loop review round - my own /code-review (plus a lean review), a review by a second model that did not write the work, first-pass triage, severity triage with a ledger, the quality bars, the claim check and step receipts; panel or loop mode. Use at devloop steps 3, 7 and 9, and for any re-check of fixes.
---

# Review round

The agent registry names the second reviewer and the triage agent (`devloop.py agents for reviewer`, `for triage`);
`orchestration` says how to reach them.

## 1. Reviews (every round the owner's loop keeps: `panel`, the default, is mine plus one by a model that did not write the work, or the solo pass; `self` is mine only; `off` skips the round; a short-loop change, see `devloop`, gets one review by me)

- **Mine:** `/code-review medium <paths> --max-findings 5`, asking only for findings that would make a run,
  verdict or written claim wrong, with already-decided skips listed. Name each new untracked file as a whole-file
  target (a diff review misses them) and read the coverage line before any receipt. Plus `/ponytail-review
  <paths>` on every code change; its findings are triaged like any others.
- **Second model** (`panel`): a fresh review with a full brief (`orchestration`) every round, re-checks and claim checks too.
- **No second model** (the registry has no reviewer, or none answers): a separate self-review pass in fresh context where the harness allows (a
  subagent or new session given only the diff and the brief), reading callers and tests, not just the diff.
  Recorded as "self-review only", never called independent; owner decisions still wait for the owner. Wherever
  this skill or `devloop` says "second model", the solo pass stands in.
- **First-pass triage** (if `agents for triage` names one; the owner's loop can turn it off, and then I label every
  finding myself): it labels the combined findings; I confirm or change each.
- The same pass checks the quality bars (below) and the lints (`memlint.py lints`, the topic files the change
  touches, the architecture lints); each bar and lint hit is a table row.

**Modes:** panel (default): both reviews in one round, merged, then triage. Loop (after TStack, t3dotgg/tstack):
after fixes, the same reviewer gets only the changed diff and open ledger rows, repeated until no blocker or should
remains on the final diff; for gated-result correctness, security, data loss and concurrency.

## 2. Triage (my call, whatever a reviewer labelled it)

| Label | Meaning | Action |
|---|---|---|
| blocker | the intended case is wrong | fix, smallest change (delete or narrow before adding a helper or flag) |
| should | a real bug a caller will hit, within the change's intent | fix, smallest change |
| nit | other paths, rare cases, small cost, style | decline in one line, list as a follow-up |

Disagree only with evidence (file:line, test, output), never to end the loop. If review grew the diff, cut first.
**Budget:** 3 rounds (later rounds only changed code and open findings); up to 5 for gated-result correctness,
security, data loss or concurrency while a blocker or should is open with evidence. Stop when a round returns only
nits. Budget end is not approval: report what is open. **Ledger** (one per change, in the report): id, finding,
source, triage label, my label, outcome (fixed / disagreed + evidence / declined), round, and for each fixed blocker
or should the incident id from `learn.py finding` (devloop steps 3 and 5).

## 3. Quality bars (every review)

| Bar | Rule |
|---|---|
| Speed/RAM | Measured, not reasoned: time and peak RAM before/after on real data, outputs by sha256 (`bench.py`, devloop step 2b, does all three). No hot path changed: say which were checked. A regression is a bug. |
| Complexity | Big-O time and memory at the real sizes; watch scans in loops, repeated reads, whole-file slurps, copies. Improve only if performance, mergeability and readability don't get worse. |
| Lints | Fix hits; add new ones at devloop step 5. |
| Comments | One-line docstrings (usage for scripts), comments only for a why the code can't show, no history or review narration (devloop step 2). Every extra line is a should. |
| Security | Where code faces users, network or uploads, or nears deploy: input validation, path/upload limits, no secrets in code or logs, safe deps, auth. |
| Observability | Useful logs, timings and errors at boundaries; nothing swallowed; no noise. |
| No overengineering | Each function as simple as its job, without deleting a check, guard or test nothing proves unneeded. |

## 4. Last review (devloop step 7)

`/code-review low` or a focused re-read of the fixes, plus a second-model re-check when `review` is `panel` (the
owner's loop: `review` sets how step 3 runs and whether this re-check uses a second model; `last_review` turns
this step on or off). A diff holding a README,
report, write-up or doc edited at devloop step 6 gets the **claim check**: every number and cause cites the output
it came from, or is marked unverified, or goes. Start with `python <tools>/claimcheck.py <doc>`, which lists numbers no
cited data file holds; a number it does not list is not thereby verified.

## 5. Receipts (devloop step 9)

From the repo root, after steps 3, 4 and 7, only for files a review actually read:
`python <tools>/receipts.py review|untangle|last-review <paths>`. Owner skipped a step: `receipts.py skip <step>
"<their exact words>" <paths>`. A short-loop change (`devloop`): `receipts.py short "<why>" <paths>`. Never record a step that did not run.
