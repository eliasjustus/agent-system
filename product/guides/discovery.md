# Discovery, scenarios and design

## Discover

Find what the outcome depends on and what it displaces: the affected behavior, what produces and
consumes it, the lifecycle of any saved state, existing code to reuse and code the change retires.
For a defect, capture its conditions so a check can reproduce it, and reproduce it once on the real
system if that is cheap.

**Check the premise.** What could pass every proposed check and still fail the user?
Test the assumption behind the approach against existing behavior. If the link is weak,
recommend a cheap diagnosis or safer alternative. Stop at a credible route, representative
cases and a clear boundary. Mention unrelated opportunities once with cost. Do not pursue them.

## Decide the depth

Use the entry's section. Write the harm so a stranger could check it: "a crash while saving loses the
user's order", not "touches storage". Reassess when you find another owner of the data, the design
changes, or a check fails for an unexplained reason.
**Moving above:** stop dependent work, keep what is valid and add the missing safeguards; work you
built yourself gets full verification. **Moving below** needs another
agent to confirm the harm cannot happen. Settled scenarios are never removed by a depth change.

## Scenarios (above the floor)

Draft them yourself, never the builder.

- Stated and **implied** cases. For a boundary failure, follow the result from where it is produced
  to where the user sees it, including other paths to it. For saved state, follow creation, defaults,
  updates, restart, recovery and removal.
- Mark each **deliver** or **must not break**. Must not break is only for behavior that works today.
- Then run the challenger (`guides/handover.md`) and adopt or reject each of its cases with a
  reason; reject one that widens the outcome beyond the request.

## Tell the user once, then proceed

Send one short message without waiting. Give the finding in two or three lines, numbered
deliverables with scenario IDs in user terms, one line on preserved behavior, numbered
decisions with reasons and consequences so the user can reverse them, and a time range.

Ask only where the entry's "Deciding" section reserves the decision for the user, above all an
unclear intent; then wait only for that. Change a settled scenario only with a reason recorded in the
task record and named in the delivery. Never drop or weaken a scenario to make a check pass.

## Design

Name the problem addressed and the responsibilities the change creates or removes. Only for a
material choice, compare keeping the approach, a bounded
repair and restructuring by their cost to build, run, verify and change later. Choose the cheapest
adequate approach and write the decision in two to four sentences.
