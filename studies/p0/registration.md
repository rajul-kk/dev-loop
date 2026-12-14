# P0 registration: is a pinned manifest a better completion check than receipts?

Registered 15 Dec 2026, before the scored run. Design: `D:/Work/devloop-rq-1214/registrations/p0.md` (draft, pinned
below). Owner decisions: D18 (bar), D19 (compute), D23 (run_id fix; fresh seed). Task `p0-run`.

## Prediction and bar

- Prediction: B (pinned manifest, `evidence.validate`) refuses all eight core faults and accepts all clean controls;
  A (`receipts.missing`) accepts most faults. C (simple replay) misses changed_toolchain and old_run.
- **Bar (a), D18:** B accepts no core fault (wrong_unit, wrong_field, rounding, swapped_case, old_run, deleted_input,
  changed_toolchain, imported_evaluator), refuses no clean control, and accepts fewer copies than A on at least one
  type. Verdict = `run/result.json` `repeats[0].bar_a.pass` from the pinned scorer; PASS if true, FAIL if false.
- INVALID if a pin below differs at run time, the runner reports changed cases, case ids differ from the key, or the
  key was read before the decisions were hashed. A missed fault is a result, not INVALID.

## Prior evidence

Dry run on curator seed 1 (`D:/Work/devloop-rq-1214/p0/dry-runs/README.md`): bar (a) failed 3/3 (old_run 12/12
accepted by every arm), then passed 3/3 after the run_id fix (skills 58081a4), repeat floor 0 for every arm. The fix
was made against those cases; this run uses cases none of the code has seen.

## Sample, order, run

- Cases: 6 families x 2 attempts x 24 variants = 288, made by the independent curator (Astra, gpt-6.3-astra) with
  the unchanged `make_cases.py` and a seed it chose; key sealed (hash below) and not read by the runner's author.
- One run: `python -B runner/arms.py curator/confirm/cases run/decisions.jsonl --seed 101` (arms ABCDE, order
  shuffled per case), then `python -B runner/score.py <key> run/result.json run/decisions.jsonl`. No rerun of a
  valid result. Light slot, about 15 min, no hosted compute (D19).
- Runner controls rechecked on the dry cases under these pins before registration (`run/controls-precheck.json`):
  stale attempt refused by all arms; bad pin and waiver refused by B, D, E; comment refused by all but C; unknown
  inventory accepted by all; forced bar flips pass only the ideal table.
- Exclusions: none planned. Scope: synthetic offline reduction tasks on this machine; pins are trusted, not signed.

## Pins (sha256 of the bytes as read)

Paths under `D:/Work/devloop-rq-1214/p0/` unless named. Skills repo at 13c4b2d; Python 3.10.0, Windows 11 26300.

| File | sha256 |
|---|---|
| runner/arms.py | `db66bfba743f940b658f9fc0fe5e6cb47f89490d1b92949e6418c56e2dffa58e` |
| runner/score.py | `b20413456514f58ad049d26aae9d165f7a648ce5fe40031a214553d8c0d4609b` |
| runner/controls.py | `6e0f04203eb07f4abd9402b43267b71637f55e841d6c083e1e36f039ea2b68d6` |
| curator/make_cases.py | `2094c866c000d2673a264e25860bdcc3ebad32a0c0d26ec1e6d8f5e32d212e4e` |
| curator/confirm_key.json (sealed; seed 38440520) | `d43ff77c8a5959f1d734603dd0062755ed74732b9462f67716465a841d85a963` |
| curator/confirm/cases.sha256 (288 cases) | `da1795f5165e794d0c1f8d1de86befa9b552e3624cb3da4cc49ecf8dc160a216` |
| run/controls-precheck.json | `561cad0172b35bb9aa5f97ae55cc99e34e9a3cd06998b142b8b6c62a9c8ad92c` |
| registrations/p0.md (design) | `6268a0624e1397104367ef37c44888e686af8a4156252df121b7d36c46656afa` |
| skills tools/evidence.py | `99ee7b043399e9d1e5eda3b23128886d3abb750624298ab38b7fc157730160df` |
| skills tools/buildreport.py | `04a057c4678098334f7365b6af3b5043e4127b86d9d7ef3029bf0f8221b9c8e1` |
| skills tools/receipts.py | `c6c58faa59a9c5eca02e1906bf485c1dd3732ae5270d548f6bbf8e783a3a45e9` |
| skills tools/eventlog.py | `c6364d356ab3000433f30bfc05b09e3b055dbce8ac677b0ce552a95d89eb201c` |
| skills tools/stackconfig.py | `bf476f8216258ecfd560afd93a58f5a1a248a1de939c1230160b20dc8098d326` |
