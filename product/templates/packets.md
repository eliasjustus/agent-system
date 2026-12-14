# Briefs

Save briefs as `briefs/<role>-<n>.md` in the task folder. Never name private paths, except for an
investigator without `--web` needing records. Supply the `roles/` contract, relevant user decisions
verbatim with source, time and conditions, and prerequisites earlier checks proved, within the role's permissions.

## Investigator

```
You are an investigator. Follow the investigator contract.
The user asked, in their words: "<exact words>"
Question: <what to find out, and what the answer is for>
Look at: <sources and paths>
Leave alone: <running processes, worktrees or files not to touch>
```

## Builder

Give builders disjoint files. For disposable trials specify what to show, exclusions and a durable
demo path. Arm a host notice to show the first demo promptly. Without live notice end that
assignment at first demo, show it and resume authorized exploration.
Ask builders for no commit; commit candidates as the commit policy says.

```
You are a builder. Follow the builder contract.
Outcome: <observable result>
Scenarios or contract: <agreed IDs, text and user constraints>
Why: <need and design promises>
Assignment: <bounded part, mode, reference, durable checkpoint path and demo signal if needed>
Left out: <exclusions>
Acceptance checks: <commands or observations and expected results; for repairs, reproducer route
or why it cannot run>
Estimate: <range, separate from user deadline or productive minimum>
Proven failures: <approaches an earlier builder proved fail, or none>
```

## Challenger, pass 1

```
You are a challenger. Follow the challenger contract.
The user asked, in their words: "<exact words>"
The relevant code: <paths or entry points>
```

Prefer nothing else: no design, no draft scenarios, no proposed fix. If you include any, say so in
the task record with the reason.

## Challenger, pass 2

```
You are a challenger, pass 2. Follow the challenger contract.
The user asked, in their words: "<exact words>"
The relevant code: <paths or entry points>
Your pass 1 answer: <unedited>
The orchestrator's scenario list: <IDs, kinds and text only>
Compare it with your pass 1 cases, as your contract describes.
```

Never the design or your reasoning.

## Verifier

```
You are a verifier. Follow the verifier contract and the verification guide.
The user asked, in their words: "<exact words>"
Deliver: <IDs and text, including new user requirements>
Must not break: <IDs and text, including user constraints already met>
Inputs come from: <who or what produces each input, and which producers are not trusted>
Candidate: <committed candidate>   Baseline: <commit, read from Git at launch, or none>
Start the system: <commands, ports, data>
Earlier verification: <for a repair only: that candidate's commit, its verifier's report unedited, a
copy of its check scripts outside the private folder>
Evidence folder: named by the launcher
```

Never add the builder's report, rationale or an explanation of the diff.

## Reviewer

```
You are a reviewer. Follow the reviewer contract.
The user asked, in their words: "<exact words>"
Review: <pull request, commit range, design or document; exact scope>
Look especially at: <counterexamples or risks to check>
```

## Reviewer of a text

```
You are a reviewer. Follow the reviewer contract.
Text: <a copy outside the private folder>
Sources: <the user's words, files or results it must match>
List each statement the sources do not support, overstate or contradict, with a correction.
Check claims that something is absent first.
```
