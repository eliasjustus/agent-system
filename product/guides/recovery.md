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

When a sequence of steps caused the fault, replaying the report is not enough. Let a program
play it: stop partway through the reported steps at random, go on with other steps, many times
with fixed seeds, and compare with a second way to the same result, such as a fresh start or the
same work without the repaired part. It must first fail on the version before. If it can't, say so
and stop tuning. Keep the program and add later reports to it. Say which steps it can't make.
Record older faults it finds as findings.

For a repair name the cause and where else it can act. Test another such place if one exists,
and what the repair itself could break: neighbouring behaviour that worked before.

Group findings by cause. Return to baseline where proven adequate. Send latest failure output,
last verifier report and checks.

Preserve the best version.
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
