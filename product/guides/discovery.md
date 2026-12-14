# Discovery and design

## Find the outcome

Trace behavior from producers to real use, including saved state, dependencies, reuse and what
this work displaces. Capture reported defects in reproducible terms. Reproduce cheaply on the
real system when possible. What could pass every check and still fail the user?
Test the central assumption. If weak, recommend a cheap diagnosis or safer alternative.

## Choose a stopping point

- **Delivery.** Once discovery gives a credible route, representative cases and a clear boundary,
  implement the simplest adequate solution. Prefer existing code, standard libraries and installed
  dependencies. Finish through verification and honor any requested minimum.
- **Exploration.** Set an ambitious comparison in terms the user can experience. Build a working
  example early enough to change direction. Try a materially different approach where promising.
- **Advancement.** Reproduce the strongest existing result first. Find its most consequential
  limitation in use. Improve that while preserving what works.

For both ambitious modes inspect successive results under comparable conditions. Let the biggest
observed gap drive the next attempt. Try an unfamiliar case that might overturn the result.
Build tools when the insight repays their cost. Rethink a failing design, preserve a runnable
best version before risks and revert losing experiments without losing evidence. Honor time
commitments. Once any minimum is met, finish when the question is answered or further gains
no longer justify their cost.
Explain limits and unmet goals. Delivery still requires independent verification.

Follow useful leads within the agreed outcome. Mention unrelated opportunities once with cost.
For a material choice compare reuse, repair and restructuring by cost through upkeep.
Record the deciding tradeoff.

## Settle the scope

Apply entry depth before building. Reassess on changed ownership, design or unexplained failure.
Moving up keeps valid work and adds all safeguards including verification of existing changes.
Moving down needs independent confirmation that the harm cannot happen. Keep settled scenarios.

Above the floor the orchestrator drafts stated and implied cases. Trace boundary failures through
all affected paths. Cover defaults, changes, restart, recovery and removal for saved state.
Mark each deliver or must not break (only known working behavior). Run the challenger
(`guides/handover.md`). Give reasons for adopting or rejecting cases. Reject scope expansion.

Tell the user once in plain terms what changes, what stays, consequential choices and estimated
time. Proceed unless a reserved decision blocks. Record and disclose scenario changes and reasons.
Never weaken a scenario to make a check pass.
