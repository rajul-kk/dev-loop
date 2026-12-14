# Lints

Starter lints the dev loop checks at step 0 (`memlint.py lints --for <files>` ranks them for a change) and the
learning step widens or adds to. Each is `- **<id> <rule>.** why and an example`; ids are kept from the set they
were drawn from, so gaps are expected. New ids come from `memlint.py next L|A`. Starter entries carry no origin; "Enforced by" names a tool of this stack
(`tools/`), not a file in your repo.

- [Architecture lints](architecture-lints.md): data contracts, one source of truth, cost, reproducibility, evidence
- [Code lints: correctness](code-lints-correctness.md)
- [Code lints: files, shells and locks](code-lints-io-shell.md)
- [Code lints: jobs on a shared machine](code-lints-jobs.md)
- [Code lints: registered gates and experiments](code-lints-gates.md)
