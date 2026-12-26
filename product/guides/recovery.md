# Recovery

Record failed or inconclusive evidence, case, owner, candidate, command, expected and
actual results and next step. Distinguish defects, bad checks, environment failures,
unclear intent and unknowns. Compare via launcher baseline or shared clone inside
$TMPDIR. Never stash or revert. Retry suspected warm checkout failures with
`--clean-checkout`. Keep both results.

Verifier judges check validity. Correct checks only when contradicted
by the settled case, real interface or proved fixture error. Document why, retain original
failure and preserve detection where possible.

When a situation fails twice, even through a new cause, ask before another repair whether it
must exist. Prefer removing the state, second path or option to guarding each case. The user
decides if people would lose something. Record why it stays.

After repairing something used in several steps, replaying the report is not enough. Let a
program play it: cut the reported steps off at random, go on with other steps, many times with
fixed seeds, and compare with a second way to the same result, such as a fresh start or the same
work without the new part. It must first fail on the version before. Keep it with every earlier
report of that area. Say which steps it can't make.

Group findings by cause. Return to baseline where proven adequate. Send latest failure output,
last verifier report and checks.

One check and one recheck maximum per piece of work. Preserve the best version.
Track causes and attempts across candidates, restarts, renaming, folders and routes in one
results folder per piece.

After a failed recheck:

- If the outcome works, repair the rest with tests that failed before and
  integrate without another check, disclosed as not independently checked.
- If part works, integrate what passed and list the rest as unmet.
- If the basis is wrong or the situation can go, redesign once with one fresh check.
- Otherwise stop and report the blocker.

Never integrate a reproduced security or data-loss defect this way, nor missing proof against
one that needs no waiting check. These earn further checks limited to them while each brings
concrete progress.

Justify environment, contention or flaky retries separately, one per cause. They count as attempts,
not failed verdicts. Inconclusive never passes.
Before every third or later counted launch, including after interruptions, write a fresh
nonempty `round-decision.md` in the results directory after the newest counted result, with
reason and evidence. Apply manually too. Close findings only with
recheck or refutation evidence.
