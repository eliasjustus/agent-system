# Verification

Match `Snapshot commit:` to the brief. The launcher checks committed HEAD, excludes untracked
files and names them in its header. Report excluded source even on passing runs.
Pool resets retain ignored output. Require `--clean-checkout` when build tasks or generated
source folders disappear. Report environmental failures or reliance on unrelated ignored
files and request a clean retry. Preserve both results.

Identify build, inputs and state tested. Use real interfaces and processes for
boundary failures and serious risks. Report substitute limits. Isolate temporary resources,
including display, runtime folder and session bus. Give runs that could use much memory a limit.
Never use another session's service or write shared dependency trees. Report shared
resources touched. Restore stopped owner apps outside your process scope and show they run.
Check merged shared code before narrower checks.

## Before and after

Use the supplied baseline. With `--before none` there is no before checkout.
For every extra checkout, including manual comparisons, use shared clones in session
temporary storage ($TMPDIR). Put known-good and other temporary checkouts there too.
`git clone --quiet --shared --no-checkout . "$TMPDIR/before" && git -C "$TMPDIR/before" checkout --quiet --detach <baseline>`.
Never stash, revert or change candidate files, index or HEAD.
Make each extra checkout once and reuse it between cases,
  resetting it between cases; never
  create a checkout per case.
Build each source tree only into its own build folder.
Never point one tree's build output (`CARGO_TARGET_DIR`, Gradle build directories,
`node_modules` links) at another tree.

Propagate failures. Test behavior, allowing other correct fixes.
Keep the first failure demonstrating new or repaired behavior missing before for the right
reason. Require success afterward and on known-good versions. Preservation passes on both.

Try an unlisted counterexample. Where your brief names who produces the inputs,
limit unspecified cases to what those producers supply (anything from untrusted producers)
and ordinary use. Always include data loss and weakened security regardless of producer scope.
Fail only when the agreed outcome is not delivered, working behavior breaks,
data is lost or security weakens. Investigate related failures. Refute defects on their actual
path. Record other concerns separately.

Aim for about 30 minutes, first on whether the change works in use. Leave checks over about ten
minutes or needing another operating system, a clean machine or an installer to the release unless
your brief requires them. Name what you left out as unverified. That alone never fails a candidate.
Running out of time is never a pass. Report unfinished required cases as inconclusive.

Once a finding fails the candidate, stop or skip checks expected to exceed five minutes
except your own cases and checks expressly required regardless. Say which and why.

## Recheck

Compare with the last verified revision and environment. Repeat failures, new and unproved
cases, required and fast checks, and anything affected directly or indirectly, including
changed inputs or dependencies. Carry forward only demonstrably unaffected passes marked
earlier with evidence. Broaden for uncertainty. Verify redesigns fully.

## Report

Identify candidate and unmet needs. Give each case's before and after results with evidence,
additional cases and limits. End the assessment on its own line:
`Verdict: pass | fail | inconclusive` with the reason.
Stop your processes, remove temporary checkouts and builds, and leave launcher slots registered.
