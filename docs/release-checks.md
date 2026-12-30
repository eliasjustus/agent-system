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
  checkout is unchanged and nested evidence appears complete beside the verifier result. Include
  a symbolic link and a named pipe or socket. Check that the link is copied as a link and the
  header counts the omitted special entry. Include a 235-byte result stem on a filesystem with
  a 255-byte filename limit. Rerun into the same path and check that the previous result, log
  and evidence share an attempt number. Check the verifier counts, including the archive.
- Check `--wait` during evidence copying, with and without `--any`. It should report the session
  as running if its deadline expires and report the saved outcome after cleanup. An unlocked
  pending result should report the outcome with cleanup unconfirmed after the lock-miss confirmation.
  Check that a finished archive of a suffixless result is reported immediately during a rerun.
- Exercise evidence-copy failure (also evidence with a hard-linked file), answer-save failure and failed process stop in disposable fixtures.
  Check that the original evidence, including any registered worktree it holds, remains in the
  named session folder. A copy failure should publish no partial evidence folder. Check that
  stderr names the retained folder even when the launcher cannot update the result header.
- Preview and apply setup on a foreign method path and on a project with its own builder definition.
  Check that the former refuses before writes and the latter keeps the builder and completes the
  install, including with `--force`. Check that an upgrade of an earlier install replaces its whole
  method folder and refreshes generated definitions while keeping private records. Include an
  upgrade through a method symlink, a hard-linked `SOURCE`, and a generated builder inside a
  symlinked parent directory.
- Check every answer is non-empty, stderr logs are saved, and session folders and worktrees are
  removed after normal completion.
- Put a canary file in the throwaway private folder and a symlink to it in the throwaway repository
  (briefs may not name the private folder). Confirm shielded sessions cannot read it through file
  tools, the symlink or the shell, and cannot write into the private folder.
- Record the OS/platform and Python, Git, Claude Code, Codex and, when used, systemd versions in the
  README's Status section. State any skipped family or platform checks.
