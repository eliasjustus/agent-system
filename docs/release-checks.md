# Checks with real sessions

Before telling anyone a change to setup or the launcher works, beyond the automated suite.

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
  README's Status section. State any skipped family or platform checks.
