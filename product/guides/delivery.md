# Delivery and verdict

## Complete the change

Before proof: address indirect effects, simplify where justified and retire displaced code. A path
still needed by stored data, an outside consumer or rollback stays, with its removal condition
written down as open work.

## Proof

The delivery record is the pull request, or the task record where the delivery has none. Where the
project has its own publication rules (for example, proof in a review comment rather than the pull
request body), they decide where each part goes:

1. **What changed and why**, in the words of a future commit message.
2. **Proof:** each settled scenario with its result, or `unverified: <reason>`, with the verifier's
   report table and the decisive output for each scenario pasted in (short excerpts, secrets
   removed), so a reviewer can judge it without the private folder. Full outputs stay in the task
   folder, linked from the task record; nothing in the pull request names the private folder. Say
   which model verified.
3. **Limits:** anything unverified, deferred or newly risky, and any departure from these rules.
4. **Cost:** the estimate, the actual effort, the delivery time (UTC) and the size (changed lines,
   pull requests, agent sessions).

A failed scenario stays failed here. You may ship with it or narrow the outcome when you can judge
that better than the user, except that a known security or data-loss defect, or such a scenario left unverified, never ships. List every
scenario that did not pass (failed, inconclusive or unverified) with its owner and why it ships. A pass of a narrower check (one component, test intent, a partial
recheck) is named as such and is not the scenario passing.

A change meant to save cost or time names the number it should move, by how much, who measures it
and when; until then deliver it as "forecast, unmeasured". If it shows no benefit, or cannot be
measured once overdue, its owner removes the part that only saves cost.

If the code changed after verification, verify again; so too for a document, plan or synthesis
changed after review: recheck the changed passages. A linked file is not proof by itself: say what
the evidence shows. The required CI checks of the exact candidate are green, or a red or pending one
is a named limit.

## Tell the user

Send one short account of the observable result, unmet work, checks, limits and decisions
with reasons. Leave out bookkeeping, promises and requests for a verdict.

**Outward acts need the user's yes:** merging into a default branch where the project's knowledge
does not allow it, releases and tags, sending mail, sharing files, deleting a repository, changing
secrets, making something public. Commit and merge only as the project's commit policy says; if none
is recorded (an old template's "Not set" is none), commit locally and push nothing.

## On the verdict

Hold only work blocked by a reserved question. Record it under `Open for user`.
The owning session asks once, repeating only on new evidence or user request.

- **Accepted:** finish cleanup, add the delivered scenarios to the project's `checks.md` with how to
  run them, close the task record. Reply in at most three sentences.
- **Cleanup**, when a task or one of its pull requests is merged or abandoned: remove that work's
  worktrees and the build output in them, after keeping anything still needed. A worktree kept for
  later work holds no generated build output (such as `target/`, `build/` or `node_modules/`) while
  it waits. Never delete results or evidence before they are kept where the task record links them.
  Launcher pool slots are not task output.
- **Reported wrong later:** reopen the same task record with a new candidate (and a new pull
  request where the project uses them), add a dated line under the delivery it escaped from
  saying what was missed, and file the miss as a case (`templates/finding.md`).

## Findings

A problem with the project's knowledge or checks goes into `findings/` in the project's private
folder (`templates/finding.md`). A problem with the method is recorded there as a finding, marked
`core`. Record the evidence, then
continue the product work. A rule, here or in a project's knowledge, needs the same
failure in two tasks and first an attempt to show that it would not have helped.

For method changes affecting behavior, name the problem, frequency and cost (unknown
if unmeasured), a simpler alternative, expected gain in use and what would disprove it.
On substantive workflow or role model changes compare against current practice and simpler
alternatives. Pair fresh small repairs and ambitious multi-hour assignments separately.
Fix criteria before results. Match
starting context, model and available budget. Judge independently. Follow actual quality in use,
unexpected gains, user interventions, what survives integration, escaped defects and cost through
repair. Keep failures and interruptions. Mark missing observations unknown.
For findings, name the failure and prefer
checks or tools over prose. Offset added words with cuts or explain why you cannot.
