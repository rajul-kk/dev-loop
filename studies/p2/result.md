# P2 result: INVALID

Registered run of `registration.md` (commit 05d2a49), 16 Dec 2026, scored once on 17 Dec. The pinned scorer gives
`D:/Work/devloop-rq-1214/p2/run/result.json` `bar_a.pass` = **false**. Its only failing condition is `admission.valid`.
The registration's INVALID rule applies first ("a trace has a harness error"), so the verdict is INVALID, not FAIL.

## Why INVALID

1. **Harness error in the admission control.** 7,776 of 8,826 `admission-B-mutant` traces carry
   `harness_error: RecursionError`. `run.py` `Admission.setup` runs once per trace and wraps `dispatch.wait` around
   the previous wrapper each time. From script 981 on, the chain exceeds Python's recursion limit. The resume control
   guards against exactly this ("setup runs per trace: wrap once"); the admission control does not. The dry files
   were too short to reach the limit, so the dry run did not show it. The defect is in the planted control, not in B.
2. **A pinned file changed while the run was in progress.** At 02:48 on 16 Dec, during the run (01:53-03:06), a
   literature note was added to the pinned design draft `registrations/p2.md`. The harness does not read that file,
   and the bytes it ran were unchanged. It was restored byte for byte from its backup before scoring, and every pin
   now matches (`sha256sum -c run/pins.sha256`). It is still a pin that differed at run time.

## What the traces show (descriptive, no verdict)

| Family | Label | Traces | Invalid | Breached | Bounded |
|---|---|---:|---:|---|---|
| claims | B | 15904 | 0 | none | C3 90 (D25 bound) |
| claims | B-stale-lock (control) | 15904 | 0 | C1 874, C2 58, C3 90 | - |
| claims | A | 15904 | 0 | C1 974 | - |
| admission | B | 8826 | 0 | none | - |
| admission | B-mutant (control) | 8826 | **7776** | A2 323, A3 305 (in the 1,050 valid traces) | - |
| admission | A | 8826 | 0 | A2 627, A3 801 | - |
| resume | B | 11228 | 0 | none | - |
| resume | B-mutant (control) | 11228 | 0 | R1 2323 | - |
| resume | A | 11228 | 0 | R2 1226, R1 645 | - |

B was complete and clean in all three families, and every control breached its family. The prediction held on
every line. The 90 bounded claims traces are the stalled-holder case in the locking literature (Kleppmann 2016):
a holder that wakes after its lease and writes late. D25 states it as a bound. The run still cannot count, because one control's traces are mostly harness failures and a pin moved.

## What would make it count

The registration proposes no replacement attempt. A rerun needs the owner's decision and a dated, committed
amendment before it runs. That amendment would fix the admission mutant to wrap once, re-pin `run.py`, and use a
fresh curator seed, so that no code is judged on scripts it has now seen. The run as recorded stays as it is.

Outputs: `run/result.json` sha256 `5ecc6c35…`, `run/admission-B-mutant.jsonl` `2fb604eb…`, `run/score.log`.
