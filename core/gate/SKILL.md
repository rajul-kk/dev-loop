---
name: gate
description: Registered experiment gates - draft, dry run with noise floor and cost, the owner's pass bar, registration committed before the run, one run, pinned evaluation, README with every number cited, untangle pass, and the result files. Use when designing, registering, running, evaluating or writing up any gated result.
---

# Gate

Every research result is a registered gate: the bar is fixed before the data that could pass it exists. LOCAL holds
the project's gate ids, the folder format to copy and any tool restrictions.

## Order

1. **List it** in the project's todo-gates file first.
2. **Draft** with "Lints checked: A.." and what the design does about each (read the architecture lints in full and the
   gates code-lint topic file). `memlint.py checked <registration.md>` must pass.
   Read the tool's real code path for anything the design patches.
3. **Dry run**: noise floor, replicate spread and measured cost, on the real stack, peak RAM measured on a slice
   first (`jobs`). The bar must be able to fail on the dry data.
4. **Bar: the owner's decision.** Propose a number with the reason; never set it myself. No gated run without it.
   **Delegated bars:** when the owner delegates bar-setting for a stretch of work (their words and date go in LOCAL),
   the two reviewer agents set it instead: each gets the draft, dry-run numbers and noise floor in its own brief
   (`orchestration`), without the other's answer or my proposed number, and returns a bar with its reason. Equal or
   both within the dry run's noise floor: that bar. Otherwise the stricter one (harder to pass); never the laxer.
   A reviewer that can't answer means no bar: the gate waits for the owner. The registration quotes the delegation,
   both proposals and the rule used, and says "bar set by delegated review, not by the owner".
5. **Registration** (`registration.md`): question, the change, bar, what was seen before registering, validity rules
   (INVALID, not FAIL), my prediction, run plan with cost, pins (SHA-256 of the committed LF bytes). Committed
   (`commit-queue`, or the repo's own commit route) **before** the gated run starts.
6. **Run** once (`jobs`). An INVALID run may be replaced once if the registration allows; a valid FAIL is never
   re-run. Never re-run to pass. Amendments are dated, with their reason, and committed before the run they affect.
7. **Evaluate** with the pinned evaluator; controls first; the verdict comes from its `result.json`.
8. **README**: verdict table, every number cites the output it came from (claim check), caveats.
9. **One untangle pass per gate** over the code it touched, logged with the gate id, before the gate's commits
   (`untangle-codebase`). A gate is not done without it.
10. **Record keeping**: move it to the gates file; a FAIL also to the failures file; anything interesting to the
    findings file; a `context.md` line; event log `recorded verdict=...`.

## Rules

- Commit a small `record/`, never raw outputs.
- Offloaded compute proves parity with the local environment first.
- An owner's "skip" of a gate step is recorded with their exact words.
