# devloop step 4: untangle

The refactor itself follows the `untangle-codebase` skill (third-party, installed separately; any refactor skill
that removes hidden and needless links can stand in). In this loop:

- This is devloop step 4 and is mandatory unless the owner's loop turns it off (a gate's own pass stays): no commit before it has run on the code the change touched plus whatever
  that links to. A new repo's first run covers the whole codebase as a goal of its own.
- **One pass per gate** over the code the gate touched (its folder plus the package or scripts it changed or
  calls), logged with the gate id, before the gate's commits.
- The "Ask" step (Comments / Tests) is asked once per repo and the answer kept in the repo's decision log
  (`docs/untangle-log.md`, untracked); LOCAL records the answers so far. Don't re-ask each iteration.
- Evidence: the untangle receipt records the code-graph counts for the last commit and for the change (cycles at
  startup, all cycles, hidden, needless and volatile links); a rise in cycles or hidden links is fixed or explained in
  the report. `python <tools>/codegraph.py <repo> --paths ...` gives the detail; `/ponytail-debt` lists
  `shortcut:` comments (each fixed or logged) and `/ponytail-audit` covers a whole-gate pass.
- Behaviour unchanged at the end: tests plus a before/after run on real data (outputs by sha256).
- Remove implicit state machines (mode flags, required call orders, module-level mutable state), tangled functions
  (several jobs, boolean parameter lists) and tangled tests (several behaviours, order or shared state), in the
  existing code too.
- Receipt: `receipts.py untangle <paths>` (`review-round`).
