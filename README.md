# Agent System

Agent System gives the owner's projects one consistent way for AI coding agents to work, and one
way to set it up. Agents clarify the user's intent, agree what “done” means, weigh the cost of
their work, and have a separate session check it. The session holding the task designs it, a builder
builds each part by default, and a verifier judges the result. While delegated work runs, the task's
session waits, stays available to the user and starts nothing outside the design. Builders decide
implementation details and return once, after finishing everything independent of open design
questions; they keep the acceptance checks unchanged. Reports and delivery messages name unmet
agreements before limits and decisions.
The aim is complete, verified changes for as little of the user's attention as possible.

The method is plain instructions that Claude Code and Codex load in a project. The launcher for
starting checking sessions is optional. Each release names the tools and platforms it was tested
with.

Maintained for the owner's own use. Bug reports are welcome; no response is promised.

## Install

You need Git, Python 3.13 or newer, and Claude Code and/or Codex installed. Check Python first:

```sh
python3 --version
git --version
```

Clone this repository; setup needs a Git clone, not a ZIP download. The target project must also
be a Git repository (run `git init` there first if needed).

```sh
git clone https://github.com/eliasjustus/agent-system.git
cd agent-system
python3 scripts/setup.py --project /path/to/project --id my-project
```

Replace `/path/to/project` with your project's path. Choose a unique lowercase project ID for
each project: a reused ID shares private records, and IDs differing only in case can collide on
macOS.

Setup copies the method to `~/.local/share/agent-method`, writes the project's `AGENTS.md` and
`.claude/agents/builder.md`, and excludes the generated builder from Git unless already tracked.
It creates private project records and user preferences under the default `~/dev/agent-private`,
preserving existing private files. Use `--dry-run` to preview changes. A foreign or hand-edited
`AGENTS.md` requires `--force` to replace; inspect the diff before doing so.

You can choose paths with `--private /path/to/private` and `--method /path/to/method`. Use one
private root per method install: reinstalling with another `--private` changes the installed
launcher's default for every project using that install. An explicit launcher `--private` overrides
that default.

## First session

1. Fill the generated `goals.md`, `knowledge.md` and `checks.md` in the private root's
   `projects/my-project/` folder, and `user/preferences.md`. Include how to run your project and
   its checks, and agree a commit policy in `knowledge.md`.
2. Log in to Claude Code and/or Codex, then start `claude` or `codex` in the target project.
3. Check that the entry loads, for example with `/context` in a new Claude Code session. If it does not
   appear (older Claude Code versions do not load `AGENTS.md` themselves), create a `CLAUDE.md` in the
   project containing the line `@AGENTS.md`.

If the project or any parent folder has a `CLAUDE.md`, `CLAUDE.local.md` or `.claude/CLAUDE.md`,
Claude Code may read those instead of `AGENTS.md`. Put a line `@AGENTS.md` in the project's own
`CLAUDE.md`, creating it if only a parent has one. An import in a parent points at the parent's
file. Setup warns only about the project's own `CLAUDE.md`; check the loaded context yourself.

## Long sessions

After the host compacts an orchestrator's conversation, the method tells it to reread the user's
preferences, the project's goals, knowledge and checks, and its own task record's current view
before continuing. Files take precedence over the summary. It checks what it had running and
reads finished answers. If records cannot be read, it reports that before decisions depending on
them and invents no instructions or permissions.

Two host settings can keep long sessions efficient. Both belong to the host, and its
documentation states their conditions:

1. Compact earlier than the default, at about 400,000 tokens. Claude Code: `/autocompact 400k` or
   the `autoCompactWindow` setting; its default on models with a 1M context window is about
   967,000 tokens. T3 Code: the Claude instance's "Auto-compact after" setting.
2. Compact an idle conversation before its prompt cache expires; after expiry the next request
   processes the whole conversation again. Claude Code: `idleCompaction`, on by default, under
   the conditions its settings reference lists, among them an interactive terminal session, the
   VS Code chat panel or the desktop app's Code tab, auto-compaction on, the one-hour prompt
   cache and a default threshold of 200,000 tokens. T3 Code: "Compact idle threads" set to
   "Before the cache expires (beta)"; its window starts two minutes before the last request's
   prompt cache expires, and it skips a conversation with background work pending.

The savings are a forecast from a model, not a measurement of these settings. Recorded usage of
five orchestrator sessions of 19 to 48 hours on Opus 5.5 (November 2026) was replayed at list
prices. With a 400,000-token ceiling the replay cost 54 to 62% of what the sessions actually cost;
the range covers reading nothing again after each compaction up to reading 100,000 tokens again.
With idle compaction modelled at 54 minutes for conversations of at least 100,000 tokens on top,
it cost 44 to 55%; the forecast does not establish the same saving from the settings above. Below
about 200,000 tokens the saving per extra compaction is nearly gone. A measurement on real
sessions is planned for on or after 2026-11-16.

The method cannot promise when a prompt cache expires or whether a host compacts in time: that
is the provider's and the host's business.

## Optional launcher

Write a bounded brief outside the repository, then run from the target project, for example:

```sh
python3 ~/.local/share/agent-method/run.py --role reviewer --family codex --brief /path/to/brief.md --out /path/to/results/reviewer.md
```

Roles are `builder`, `investigator`, `verifier`, `challenger` and `reviewer`; families are `claude`
and `codex`. Everything else about the launcher, its limits, its storage and its environment
variables is in the [launcher reference](docs/launcher.md).

## Upgrade, rollback and removal

To upgrade, run `git pull` in this clone. For each project, preview and then apply setup with the
same ID and paths used originally:

```sh
python3 scripts/setup.py --project /path/to/project --id my-project --dry-run
python3 scripts/setup.py --project /path/to/project --id my-project
```

Include your custom `--private` and `--method` on both commands if you used them. Private records
are kept. Upgrading creates pool slots lazily; existing session caches need no migration.
To inspect a pool, read its `slot-*.json` files for slots 1–5 (commit, use count and commit history), run
`git -C /path/to/project worktree list`, and inspect its size with
`du -sh <cache>/am-pool/<name>-<hash>`. To remove a repository's pool safely, first stop its launcher
sessions and wait for their agents and supervisors to finish, including orphaned sessions. Then
remove each registered slot while holding its lock, checking it is free:
`flock -n <pool>/slot-N.lock git -C /path/to/project worktree remove --force --force <pool>/slot-N`
for each existing slot, with N from 1 to 5.
If the lock is busy, wait for its session to finish. Before deleting that repository's pool folder,
ensure no launcher can start. For a deleted slot folder, the same remove command usually clears its
registration; if it fails, remove only the matching entry under the common Git directory's
`worktrees/` whose `gitdir` names that slot. Do not prune unrelated worktrees. Never delete or
replace `.lock` files while launchers may start. Check that the pool registrations are gone before deleting
its lock and metadata files.

Every launch, of any role, first removes launcher storage that has gone unused, in every
repository's pool under its cache root, including pools of moved or deleted repositories:

- a pool slot whose last lease is more than **7 days** old (the modification time of its
  `slot-N.json`, which every lease rewrites) and whose lock no session holds: its checkout and
  metadata go, its lock file stays; the next lease of that slot builds it cold;
- a session folder under `<cache>/am` whose last activity (the newest modification time of
  anything in it) is more than **14 days** old, whose launcher no longer holds its lock, whose
  `agent-*-<folder>.scope` is not loaded, and in which none of the user's processes works or has
  its temporary folder. This includes a folder a result header names as kept after a failed save
  or stop: copy what you need from it within 14 days.

A session folder counts as the launcher's when its name is eight letters, digits or `_`, its
mode is 0700, it holds a `tmp` folder, and it holds either the `.am-session` file launchers write
since this rule or an `answer` file. Folders older launchers left without an `answer` file (an
agent killed before answering) look like folders made by hand and stay; remove them yourself.
Pool slots count as the launcher's when they are `slot-N` with valid metadata in
`<cache>/am-pool/<name>-<hash>` and hold a worktree `.git` file. A session folder being removed is first
renamed to `.removing-<name>`, and a later launch finishes an interrupted removal; an empty slot
folder, or a checkout whose metadata an interrupted reset removed (aged by the folder's own
modification time), is removed too. A folder without read permission is kept and reported. Folders agents make by hand, symlinks and other files
stay, and nothing is removed through a path renamed or replaced during the removal. A folder
cleanup cannot read completely is kept and reported. A cleanup error is printed and never changes
the launch's result; the first launch after folders expire takes as long as removing them. These
protections are against what agents leave inside their own checkout and session folder (links,
pipes, read-only output) and against other launchers. Sessions that can write elsewhere in the
cache (Claude sessions, whose shield hides only the private folder, and the user's own sessions)
are trusted not to replace, mount or plant folders there. Each launch reads the metadata of every file in each unlocked launcher session folder whose
scope is not loaded, until the folder is removed. There is no size or count limit: slots in use stay warm. Stale worktree registrations of
removed slots stay in their repository until `git worktree prune` or Git's own expiry; the next
lease of the slot replaces its own.

To roll back, stop current sessions, remove their pool with the procedure above, check out the previous release tag in this clone and rerun setup for each
project with those same arguments.

To remove the method from a project, remove its generated `AGENTS.md` and
`.claude/agents/builder.md`, the `/.claude/agents/builder.md` line from Git's `info/exclude`, and any
`@AGENTS.md` line you added. Once no project uses the shared method folder and no session is
running, remove the method folder and delete only the session folder `<cache>/am/` from the
cache. Remove each repository pool using the procedure above too. Private records stay unless
you delete them.

## Platforms

Setup is tested on Linux. macOS and WSL2 should work but are untested; WSL1 is not supported.
Verifiers require Linux because their lease guard uses `prctl`.
Without `systemd-run`, launcher sessions run without a scope and use process-group cleanup.

## Before a release

Run the automated checks:

```sh
python3 -m unittest discover -s scripts -p 'test_*.py'
```

Then smoke-test with real sessions in a throwaway Git repository and a throwaway private root,
for each installed family (Claude Code and Codex):

- Run a writable builder and confirm it makes the requested change.
- Run a read-only reviewer on a snapshot and a verifier that saves evidence. Confirm the source
  checkout is unchanged by these checks and the evidence survives cleanup.
- Check every answer is non-empty, stderr logs are saved, and session folders and worktrees are
  removed after completion.
- Put a canary file in the throwaway private folder and a symlink to it in the throwaway repository
  (briefs may not name the private folder). Confirm shielded sessions cannot read it through file
  tools, the symlink or the shell, and cannot write into the private folder.
- Record the OS/platform and Python, Git, Claude Code, Codex and, when used, systemd versions in the
  release notes. State any skipped family or platform checks.

## Layout

| Path | What it holds |
| --- | --- |
| [product/](product/) | Entry, guides, role contracts and templates installed for agents |
| [scripts/](scripts/) | Installer, optional launcher and their tests |
| [docs/launcher.md](docs/launcher.md) | Launcher reference |
| [LICENSE](LICENSE) | MIT license |
