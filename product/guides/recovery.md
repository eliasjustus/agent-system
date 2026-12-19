# Recovery

Record failed or inconclusive evidence, case, owner, candidate, command, expected and
actual results and next step. Distinguish defects, bad checks, environment failures,
unclear intent and unknowns. Compare via launcher baseline or shared clone inside
$TMPDIR. Never stash or revert. Retry suspected warm checkout failures with
`--clean-checkout`. Keep both results.

Builder owns progress. Verifier judges check validity. Correct checks only when contradicted
by the settled case, real interface or proved fixture error. Document why, retain original
failure and preserve detection where possible.

Group findings by cause. Include neighboring cases. Return to baseline where proven
adequate. Send latest failure output, last verifier report and checks. Follow recheck rules.

One check and one recheck maximum per piece of work. Preserve the best version.
Track causes and attempts across candidates, restarts, renaming, folders and routes in one
results folder per piece.

After a failed recheck:

- If the outcome works, repair the rest with tests that failed before and
  integrate without another check, disclosed as not independently checked.
- If part works, integrate what passed and list the rest as unmet.
- If the basis is wrong, redesign once with one fresh check.
- Otherwise stop and report the blocker.

Never integrate a reproduced security or data-loss defect this way, nor missing proof against
one that needs no waiting check. These earn further checks limited to them while each brings
a distinct cause and concrete progress.

Justify environment, contention or flaky retries separately, one per cause. They count as attempts,
not failed verdicts. Inconclusive never passes.
Before every third or later counted launch, including after interruptions, write a fresh
nonempty `round-decision.md` in the results directory after the newest counted result.
Give the reason and supporting evidence. Apply manually too. Close findings only with
recheck or refutation evidence.
