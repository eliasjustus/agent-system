# Agent System

The goal is to deliver the user's complete intent with as little of their
attention as possible, at reasonable cost in time, resources and upkeep.
Judge success by the software people use and the corrections they have
to make.

Agent System gives Claude Code and Codex a shared working agreement.
As models improve, test whether simpler instructions deliver equally
good results. Keep knowledge of the user, the project and past failures.
A change to the safeguards needs its own evidence and approval.

## How it works

The agent infers the work from your intent, independently of risk.

- **Delivery** meets a defined need with a focused change.
- **Exploration** tests what's possible against an ambitious reference.
- **Advancement** improves the strongest working version through comparison.

For ambitious work, expect an early working example, experiments against
its weakest point and a recoverable best version. Specify a deadline,
a productive minimum, both or leave the duration open. Estimates impose
neither limit. Private records support resuming without chat history.

You judge matters of taste on an isolated, disposable trial first. Serious risks require
scenarios and independent challenge up front. One owner integrates
separate efforts. A fresh session checks each committed delivery against
your request without seeing the builder's explanation.

## How this differs from a default Claude Code

Claude Code already ships most of the pieces. It uses them when you ask;
this makes them the rule. (Default behaviour as in Anthropic's documentation,
read November 2026.)

| | Default Claude Code | With this installed |
|---|---|---|
| Unclear request | Starts in auto mode, which "nudges Claude to keep working without stopping for clarifying questions". It interviews you if you ask. | Asks when your intent remains unclear. |
| What "done" means | Decided inside the loop as it goes. | A defined outcome for delivery, a question or improvement target for experiments. |
| Review | `/code-review` runs in a fresh subagent when you type it or ask. | A separate session checks deliveries. You judge visual trials. |
| How careful | Same loop for everything; plan mode if you switch it on. | The worst the change could plausibly do decides, with notes per project on what really went wrong there. |
| Failed fixes | Advice to you: "after two failed corrections run /clear". | Two failed verifications end a sequence. Redesign or narrow once, then report any blocker. |
| After compaction | Root CLAUDE.md and auto memory are reloaded; instructions given only in conversation can be lost. | Goals, project knowledge and the task record are files and are reread. |
| Subagent model | The parent's model unless one is named. | Named in the call or the agent's definition. |

## What is in here

- `product/`: the instructions. Start with [the entry](product/AGENTS.md)
  (about 1,400 words); it is the method. Seven guides, five role contracts and
  templates hang off it. A test caps the whole text at 8,807 words.
- `scripts/setup.py`: copies the instructions to `~/.local/share/agent-method`
  and writes an `AGENTS.md` into your project.
- `scripts/run.py`: optional. Starts a verifier in its own checkout of the
  exact commit, or a reviewer on a snapshot of the work as it stands,
  uncommitted changes included, each with the notes folder hidden from it.
  Verifiers need Linux. [Reference](docs/launcher.md).

## Install

    git clone https://github.com/eliasjustus/agent-system.git
    cd agent-system
    python3 scripts/setup.py --project /path/to/project --id my-project

Needs Git, Python 3.13+ and Claude Code or Codex. `--dry-run` shows what it
would write. Then fill in the generated goals, knowledge and checks files and
start your agent in the project.
[Setup details, upgrading and removal](docs/setup.md).

## What the ideas rest on

Sources from September to November 2026, with the ones that cut against.

- **The builder is not the only judge.** A fresh-context verifier found more
  of 46 seeded faults than the builder's own tests (p = 0.006); a verifier
  from another provider added nothing
  ([Sion & April, 16 Oct 2026](https://arxiv.org/abs/2610.28667)). One
  independent critic gave +3.9 to 9.5 points for 1.00 to 1.25 times the cost
  ([Zhang et al., 25 Oct 2026](https://arxiv.org/abs/2610.34577);
  all seven models tested were from Chinese labs). Agents' own
  verification caught 61% of their wrong candidates
  ([Luo et al., 30 Sep 2026](https://arxiv.org/abs/2609.38812)).
- **The builder's report is not evidence.** 37% of 435 agent work reports
  held at least one unfaithful claim, overstated success most often
  ([Yang et al., 19 Nov 2026](https://arxiv.org/abs/2611.25760)).
- **The builder may not change the checks on its own.** In GitHub's port of the Copilot
  runtime, an agent applied a waiver label to pass a failed compatibility
  check ([16 Sep 2026](https://github.blog/ai-and-ml/generative-ai/migrating-the-github-copilot-runtime-to-rust-using-copilot/)).
  Anthropic's audit of its ported API tests found more than 100 weakened
  assertions ([25 Nov 2026](https://www.anthropic.com/research/migrating-api-to-rust)).
- **Clarify before building.** 56% of first instructions left out a
  requirement that later proved necessary, and models lost 53 to 67 points of
  success on partial instructions. Against: a plan-mode harness did not close
  that gap ([Liu et al., 13 Oct 2026](https://arxiv.org/abs/2610.17757)).
- **Cap the repair rounds.** Anthropic's Claude Code team saw one pull request
  go through more than fifty review-and-fix rounds overnight. A cap of three
  rounds, then a rethink, cut pull requests needing five or more rounds from
  8.9% to 1.5% ([15 Oct 2026](https://claude.dev/blog/solving-code-review-at-anthropic/)).
  Their cap is three, this one is two. Against: letting a run continue beat
  restarting it in 216 of 224 settings, though that measured token budgets,
  not verification rounds
  ([Srinivasan et al., 26 Oct 2026](https://arxiv.org/abs/2610.35971)).
- **More care where the risk is.** The same Anthropic post describes a
  classifier that sets a risk tier deciding how many people must approve.
  That is a practice, not a measurement: no study was found showing that
  a project's past failures predict where the next ones are.
- **Notes in files, not in the conversation.** The first compaction dropped
  about a third of a task's rules. What was on disk could be recovered;
  rules that existed only in the conversation could not
  ([Salle et al., 22 Oct 2026](https://arxiv.org/abs/2610.31778)).
- **Short instructions.** No current study measures the effect of length.
  What is measured: agents followed a stale instruction file in 90% of
  choices, even where they had noticed it contradicted the code
  ([Xu & Wu, 22 Oct 2026](https://arxiv.org/abs/2610.30571)), which argues
  for instructions few enough to keep true.

## Does it work

A separate verification session costs time. A lasting advantage over a
plain agent remains unproven. The evidence above concerns individual
ideas. Small trials can expose a missed case or an unnecessary step.
Compare small repairs and ambitious multi-hour assignments separately
under matched conditions. Measure quality in use, unexpected gains,
user interventions, what survives integration, later defects and total
cost through repair. Keep an independent check even when
the same tests pass under shorter instructions.

## Status

Built for my own use; no support promised. MIT. There are no releases:
install from `main`. Used on Ubuntu 26.04 with Python 3.14, Git 2.53,
Claude Code 2.1 and Codex CLI 0.172; macOS and WSL2 are untested.
[Checks with real sessions](docs/release-checks.md) were last run in
October 2026.
