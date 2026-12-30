"""Behavior checks for launcher evidence, waiting, and setup.

From the repository root: TMPDIR=/tmp python3 /path/to/check_evidence_setup.py -v
Launcher, waiter, setup, Git and count commands run in subprocesses. The fake
agent and scope tools use only the fixture. Fault hooks act at filesystem
operations, without importing or replacing a launcher function.
"""
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import resource
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest


ROOT = Path.cwd()
RUN = ROOT / "scripts/run.py"
ANSWER = b"Result: done\nVerifier answer.\n\nVerdict: pass\n"
DESCRIPTION = ("Implements one bounded assignment from the orchestrator's brief; "
               "never judges its own work")
EXCLUDE = "/.claude/agents/builder.md"
START = "2026-01-01T00:00:00+00:00"
END = "2026-01-01T00:00:12+00:00"
NESTED = """
(evidence / "nested/empty").mkdir(parents=True)
(evidence / "nested/first").write_bytes(b"first proof")
(evidence / "nested/second").write_bytes(b"second proof")
(evidence / "top").write_bytes(b"top proof")
"""
PROOF = {"nested": ("dir",), "nested/empty": ("dir",),
         "nested/first": ("file", b"first proof"), "nested/second": ("file", b"second proof"),
         "top": ("file", b"top proof")}


def header_and_body(path):
    header, _, body = path.read_bytes().partition(b"\n\n")
    return header.decode().splitlines(), body


def fields(lines):
    return dict(line.split(": ", 1) for line in lines if ": " in line)


def tree(root):
    """Contents and entry types, without following links or opening specials."""
    result = {}
    for path in sorted(root.rglob("*")):
        key = str(path.relative_to(root))
        mode = path.lstat().st_mode
        if stat.S_ISLNK(mode):
            result[key] = ("link", os.readlink(path))
        elif stat.S_ISDIR(mode):
            result[key] = ("dir",)
        elif stat.S_ISREG(mode):
            result[key] = ("file", path.read_bytes())
        else:
            result[key] = ("special", stat.S_IFMT(mode))
    return result


def file_state(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return None
    value = (os.readlink(path) if path.is_symlink() else
             path.read_bytes() if path.is_file() else None)
    return info.st_ino, info.st_mode, info.st_nlink, info.st_mtime_ns, value


def terminal(path, cleanup=None, result=None, code=7, role="verifier"):
    text = f"Role: {role}\nFamily: codex\nStart UTC: {START}\n"
    if result is not None:
        text += f"Result: {result}\n"
    text += f"End UTC: {END}\n"
    if cleanup is not None:
        text += f"Cleanup: {cleanup}\n"
    text += f"Exit code: {code}\n"
    path.write_bytes(text.encode() + (b"\n" + ANSWER if result is None else b""))
    return path


def running(path):
    path.write_text(f"Role: verifier\nStart UTC: {START}\nResult: running\n")
    return path


class Fixture:
    def __init__(self, test, launch=True):
        self.test = test
        temp = tempfile.TemporaryDirectory(prefix="ev-", dir="/tmp")
        test.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.home, self.repo, self.bin = (self.root / p for p in ("home", "repo", "bin"))
        for path in (self.home, self.repo, self.bin):
            path.mkdir()
        self.private = self.home / "private"
        self.project_id = "demo"
        self.method = self.home / "method"
        self.out = self.root / "results/answer.md"
        self.out.parent.mkdir()
        self.record = self.root / "agent.json"
        self.brief = self.root / "brief"
        self.brief.write_text("Fixture assignment.\n")
        self.builder = self.repo / ".claude/agents/builder.md"
        self.exclude = self.repo / ".git/info/exclude"
        self.entry = self.repo / "AGENTS.md"
        self.env = {
            "PATH": str(self.bin), "HOME": str(self.home), "TMPDIR": "/tmp",
            "XDG_RUNTIME_DIR": str(self.home / "no-runtime"),
            "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
            "GIT_AUTHOR_NAME": "Fixture", "GIT_AUTHOR_EMAIL": "fixture@example.invalid",
            "GIT_COMMITTER_NAME": "Fixture", "GIT_COMMITTER_EMAIL": "fixture@example.invalid",
            "PYTHONDONTWRITEBYTECODE": "1",
            "RECORD": str(self.record), "OUT": str(self.out),
        }
        for name, target in (("git", shutil.which("git")), ("python3", sys.executable)):
            (self.bin / name).symlink_to(target)
        self.git("init", "-q")
        (self.repo / "tracked").write_text("original")
        self.git("add", "tracked")
        self.git("commit", "-qm", "fixture baseline")
        self.commit = self.git("rev-parse", "HEAD")
        if launch:
            shutil.copytree(ROOT / "product", self.method)
            self.tools()
            self.agent()

    @property
    def copied(self):
        return self.out.with_name(self.out.stem + "-evidence")

    @property
    def session(self):
        return Path(json.loads(self.record.read_text())["session"])

    def script(self, name, code):
        path = self.bin / name
        path.write_text("#!/usr/bin/env python3\n" + textwrap.dedent(code))
        path.chmod(0o755)
        return path

    def tools(self):
        self.script("systemd-run", """
            import os, sys
            args = sys.argv[1:]
            if args == ["--help"]:
                print("--expand-environment")
            else:
                command = args[args.index("--") + 1:]
                os.execvp(command[0], command)
        """)
        self.script("systemctl", """
            import os, sys
            if os.environ.get("STOP_FAIL"):
                print("fixture scope stop refused", file=sys.stderr)
                sys.exit(1)
        """)
        self.script("bwrap", """
            import os, sys
            command = sys.argv[sys.argv.index("--") + 1:]
            if command != ["true"]:
                os.execvp(command[0], command)
        """)
        for name, value in {"MEMORY_SOME": "101", "MEMORY_FULL": "101", "IO_FULL": "101",
                            "MEM_AVAILABLE": "0", "SWAP_FREE": "0", "CGROUP_HEADROOM": "0",
                            "MAX_WAIT": "0"}.items():
            self.env[f"AGENT_ADMISSION_{name}"] = value

    def agent(self, body=""):
        prefix = textwrap.dedent(f"""
            import json, os, pathlib, re, stat, sys, time
            args = sys.argv[1:]
            if args[-3:] == ["mcp", "list", "--json"] or args[:2] == ["mcp", "list"]:
                print("[]")
                sys.exit(0)
            prompt = sys.stdin.read()
            match = re.search(r"^Evidence folder: (.+?);", prompt, re.M)
            evidence = pathlib.Path(match[1]) if match else None
            session = pathlib.Path(os.environ["TMPDIR"]).parent
            if "-o" in args:
                pathlib.Path(args[args.index("-o") + 1]).write_bytes({ANSWER!r})
            else:
                sys.stdout.buffer.write({ANSWER!r})
                sys.stdout.flush()
            print("fixture log " + os.environ.get("LOG_TAG", "first"), file=sys.stderr, flush=True)
            pathlib.Path(os.environ["RECORD"]).write_text(json.dumps({{"session": str(session)}}))
        """)
        path = self.script("agent", prefix + textwrap.dedent(body)
                           + '\nsys.exit(int(os.environ.get("AGENT_EXIT", "0")))\n')
        self.env.update(AGENT_CODEX_CMD=str(path), AGENT_CLAUDE_CMD=str(path))

    def git(self, *args):
        result = subprocess.run(["git", "-C", str(self.repo), *args], env=self.env,
                                capture_output=True, text=True, timeout=10, check=True)
        return result.stdout.strip()

    def call(self, script, *args, env=None, timeout=18):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / script), *map(str, args)],
                              cwd=self.repo, env=env or self.env, capture_output=True,
                              text=True, timeout=timeout)

    def spawn(self, args, *, env=None, cwd=None):
        process = subprocess.Popen(list(map(str, args)), cwd=cwd or self.repo,
                                   env=env or self.env, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, text=True)

        def reap():
            if process.poll() is None:
                process.terminate()
            try:
                process.communicate(timeout=4)
            except subprocess.TimeoutExpired:
                process.kill()
                process.communicate(timeout=4)
        self.test.addCleanup(reap)
        return process

    def launch_args(self, role, family, extra):
        if role == "verifier":  # the launcher asks for it before a first check
            self.out.parent.mkdir(parents=True, exist_ok=True)
            (self.out.parent / "second-look.md").write_text("Tried twice, nothing found.\n")
        return ["--role", role, "--family", family, "--brief", self.brief, "--out", self.out,
                "--repo", self.repo, "--method", self.method, "--private", self.private,
                "--author-family", "claude" if family == "codex" else "codex",
                *(("--before", "none") if role == "verifier" else ()), *extra]

    def launch(self, *extra, role="verifier", family="codex", env=None):
        return self.call("run.py", *self.launch_args(role, family, extra), env=env)

    def start_launch(self, *extra, env=None):
        return self.spawn([sys.executable, RUN, *self.launch_args("verifier", "codex", extra)],
                          env=env)

    def setup(self, *extra, method=None, default=False):
        args = [] if default else ["--method", method or self.method]
        return self.call("setup.py", "--project", self.repo, "--id", self.project_id,
                         "--private", self.private,
                         *args, *extra)

    def wait(self, *args, env=None):
        return self.call("run.py", "--wait", *args, env=env, timeout=14)

    def start_wait(self, *args, env=None):
        return self.spawn([sys.executable, RUN, "--wait", *args], env=env)

    def hook(self, source, **extra):
        """Load only in the launcher CLI process, including its --wait mode."""
        site = self.root / "site"
        site.mkdir(exist_ok=True)
        (site / "sitecustomize.py").write_text(
            f"import sys\nif sys.argv[0] == {str(RUN)!r}:\n"
            + textwrap.indent(textwrap.dedent(source), "    "))
        return dict(self.env, PYTHONPATH=str(site), **extra)

    def fixture_state(self, *extra):
        paths = (self.method, self.entry, self.private, self.builder, self.exclude, *extra)
        return [(file_state(path), {name: file_state(path / name) for name in tree(path)}
                 if path.is_dir() and not path.is_symlink() else {}) for path in paths]


# Hooks only match actual filesystem operations on the throwaway paths. Auditing
# "open" covers builtins.open, io.open, and os.open, including shutil's fast copy.
COPY_FAULT = """
import errno, os
from pathlib import Path
out = Path(os.environ["OUT"])
root = out.parent
published = out.with_name(out.stem + "-evidence")
marker = Path(os.environ["FAULT_SEEN"])
kind = os.environ["FAULT_KIND"]
def audit(event, args):
    if event == "os.rename" and Path(os.fsdecode(args[1])) == published:
        if kind in ("full", "destination"):
            marker.touch()
            code = errno.ENOSPC if kind == "full" else errno.EACCES
            raise OSError(code, "fixture evidence destination denies publication", published)
    if event not in ("open", "os.mkdir") or not isinstance(args[0], (str, bytes)):
        return
    path = Path(os.fsdecode(args[0]))
    if event == "open" and args[2] & (os.O_CREAT | os.O_WRONLY | os.O_RDWR):
        if kind == "full" and path.name == "second":
            marker.touch()
            raise OSError(errno.ENOSPC, "fixture full\\nforged line " + "x" * 9000, path)
    if event == "os.mkdir" and path.is_relative_to(root) and path != root:
        if kind == "destination":
            marker.touch()
            raise PermissionError(errno.EACCES, "fixture evidence destination denies creation", path)
sys.addaudithook(audit)
"""

# Intercept final publication of an answer, or revoke directory writes after
# the answer is published. Keep the running marker and terminal recovery usable
# when testing answer-save failure. Cover both replacement syscall spellings.
PUBLISH_FAULT = """
import errno, os
from pathlib import Path
out = Path(os.environ["OUT"])
marker = Path(os.environ["FAULT_SEEN"])
kind = os.environ["FAULT_KIND"]
def intercept(operation):
    def publish(source, destination, *args, **kwargs):
        if Path(destination) != out:
            return operation(source, destination, *args, **kwargs)
        payload = Path(source).read_bytes()
        has_answer = b"Verifier answer." in payload
        if has_answer and kind == "save":
            marker.touch()
            raise OSError(errno.ENOSPC, "fixture answer publication failed", out)
        if has_answer and kind == "finish" and b"Cleanup: pending" not in payload and not marker.exists():
            marker.touch()
            raise OSError(errno.EIO, "fixture final update failed once", out)
        result = operation(source, destination, *args, **kwargs)
        if has_answer and kind == "read-only" and not marker.exists():
            marker.write_bytes(payload)
            out.parent.chmod(0o555)
            out.chmod(0o444)
        return result
    return publish
os.replace, os.rename = intercept(os.replace), intercept(os.rename)
def audit(event, args):
    if (kind != "save" or event not in ("open", "os.mkdir") or not marker.exists()
            or not isinstance(args[0], (str, bytes))):
        return
    path = Path(os.fsdecode(args[0]))
    if (event == "os.mkdir" and path.is_relative_to(out.parent) and path != out.parent
            or event == "open" and path.name == "top" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT)):
        out.with_name("copy-attempt").touch()
sys.addaudithook(audit)
"""

COPY_GATE = """
import os, time
from pathlib import Path
ready = Path(os.environ["COPY_READY"])
release = Path(os.environ["COPY_RELEASE"])
def audit(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)):
        path = Path(os.fsdecode(args[0]))
        if path.name == "top" and path.parent.name == "evidence" and not ready.exists():
            ready.touch()
            deadline = time.monotonic() + 12
            while not release.exists() and time.monotonic() < deadline:
                time.sleep(0.02)
            if not release.exists():
                raise TimeoutError("fixture did not release the evidence copy")
sys.addaudithook(audit)
"""

READ_POLLS = """
import os, time
watched = os.environ.get("WATCHED_RESULT")
trace = os.environ.get("POLL_TRACE")
def record():
    with open(trace, "a") as stream:
        print(time.monotonic(), file=stream)
def observe(event, args):
    if trace and event == "open" and (args[0] == watched or
            (os.environ.get("TRACE_LOCK") and args[0] == "/proc/locks")):
        record()
sys.addaudithook(observe)
if trace and os.environ.get("TRACE_LOCK"):
    from pathlib import Path
    lockfile = str(Path(watched).with_suffix(".lock"))
    def intercept(stat_path):
        def traced(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and str(path) == lockfile:
                record()
            return stat_path(path, *args, **kwargs)
        return traced
    os.stat, os.lstat = intercept(os.stat), intercept(os.lstat)
"""

NO_LINK_READ = """
import os
from pathlib import Path
outside = Path(os.environ["OUTSIDE"])
def audit(event, args):
    if event not in ("open", "os.scandir") or not isinstance(args[0], (str, bytes, Path)):
        return
    path = Path(os.fsdecode(args[0]))
    from_link = path.name in {"outside-directory", "outside-file", "missing", "relative"}
    follows_link = from_link and (event == "os.scandir" or not args[2] & os.O_NOFOLLOW)
    if path.is_relative_to(outside) or follows_link:
        Path(os.environ["LINK_READ"]).touch()
sys.addaudithook(audit)
"""

NO_MUTATION = """
import fcntl, os
def fail(*args, **kwargs):
    raise AssertionError("wait attempted a filesystem mutation or lock")
fcntl.flock = fcntl.lockf = fail
def audit(event, args):
    if event == "open" and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
        fail()
    if event in ("os.remove", "os.rename", "os.mkdir", "os.rmdir", "os.chmod", "os.truncate", "fcntl.fcntl"):
        fail()
sys.addaudithook(audit)
"""


class Checks(unittest.TestCase):
    def status(self, result, code):
        self.assertEqual(result.returncode, code, f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}")

    def result(self, fx):
        lines, body = header_and_body(fx.out)
        values = fields(lines)
        self.assertEqual(values.get("Snapshot commit"), fx.commit, lines)
        self.assertEqual(body, ANSWER)
        return lines, values

    def eventually(self, condition, description, seconds=7):
        limit = time.monotonic() + seconds
        while not condition():
            if time.monotonic() >= limit:
                self.fail(description)
            time.sleep(0.02)

    def collect(self, process, code, timeout=12):
        output, error = process.communicate(timeout=timeout)
        self.assertEqual(process.returncode, code, f"stdout:\n{output}\nstderr:\n{error}")
        return output, error

    @contextmanager
    def lock(self, result):
        lock = result.with_suffix(".lock")
        with lock.open("a+b") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            info = os.fstat(handle.fileno())
            identity = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
            self.eventually(lambda: identity in Path("/proc/locks").read_text(),
                            f"test flock {identity} missing from /proc/locks")
            yield

    def quiet(self, process, seconds, description):
        readable, _, _ = select.select([process.stdout], [], [], seconds)
        if readable:
            output = os.read(process.stdout.fileno(), 4096).decode(errors="replace")
            self.fail(f"{description}: waiter reported or exited before release: {output!r}")

    def state_unchanged(self, before, after):
        names = ("method", "project entry", "private records", "builder definition",
                 "Git exclude", "extra fixture path", "extra fixture target")
        changed = [name for name, old, new in zip(names, before, after) if old != new]
        self.assertFalse(changed, f"setup changed these paths before refusal: {changed!r}")

    def test_S1_copy_failures_keep_original_and_preserve_outcome(self):
        for case, agent_code, changed in (
            ("unreadable", 0, False), ("destination", 7, False), ("full", 7, True),
            ("not-a-folder", 0, False), ("read-only", 0, False),
        ):
            with self.subTest(case=case):
                fx = Fixture(self)
                fx.env["AGENT_EXIT"] = str(agent_code)
                change = '\npathlib.Path("tracked").write_text("changed")\n' if changed else ""
                fx.agent(NESTED + change)
                control = fx.launch()
                self.status(control, 4 if changed else agent_code)
                _, expected = self.result(fx)
                self.assertEqual(tree(fx.copied), PROOF)

                body = NESTED + change
                if case in ("unreadable", "read-only"):
                    body += '\n(evidence / "nested/second").chmod(0)\n'
                if case == "not-a-folder":
                    body += """
evidence.rename(evidence.with_name("original-proof"))
evidence.write_bytes(b"root is a file")
"""
                fx.agent(body)
                marker = fx.root / "fault"
                env = fx.hook(PUBLISH_FAULT if case == "read-only" else COPY_FAULT,
                              FAULT_KIND=case, FAULT_SEEN=str(marker))
                try:
                    result = fx.launch(env=env)
                finally:
                    fx.out.parent.chmod(0o755)
                self.status(result, 4 if changed else agent_code or 3)
                if case in ("full", "destination", "read-only"):
                    self.assertTrue(marker.exists(), f"{case} failure did not trigger")
                lines, actual = self.result(fx)
                self.assertEqual(actual.get("Result"), expected.get("Result"))
                self.assertEqual(actual.get("Exit code"), expected.get("Exit code"))
                if case == "read-only":
                    self.assertEqual(fx.out.read_bytes(), marker.read_bytes(),
                                     "fixture did not prevent the cleanup header update")
                self.assertFalse(any(line.startswith(("forged line", "Exit code: 999")) for line in lines))
                self.assertLess(len("\n".join(lines).encode()), 65536, "wait cannot read result header")

                errors = []
                if not fx.session.is_dir():
                    errors.append(f"original session deleted: {fx.session}")
                elif case == "not-a-folder":
                    self.assertEqual((fx.session / "evidence").read_bytes(), b"root is a file")
                    self.assertEqual(tree(fx.session / "original-proof"), PROOF)
                else:
                    if case in ("unreadable", "read-only"):
                        denied = fx.session / "evidence/nested/second"
                        self.assertEqual(stat.S_IMODE(denied.stat().st_mode), 0)
                        denied.chmod(0o600)
                    self.assertEqual(tree(fx.session / "evidence"), PROOF)
                if os.path.lexists(fx.copied):
                    errors.append(f"failed copy published at {fx.copied}: {tree(fx.copied)!r}")
                if case != "read-only":
                    path_lines = [line for line in lines if str(fx.session) in line]
                    if not path_lines:
                        errors.append(f"no single header line locates the retained session: {lines[-4:]!r}"[:600])
                    self.assertRegex(actual.get("Cleanup", ""), r"(?i)\bfailed\b")
                self.assertFalse(errors, "\n".join(errors))

        with self.subTest(own_case="success never publishes a partial copy while readers can see it"):
            fx = Fixture(self)
            fx.agent(NESTED)
            ready, release = fx.root / "copy-ready", fx.root / "copy-go"
            env = fx.hook(COPY_GATE, COPY_READY=str(ready), COPY_RELEASE=str(release))
            launcher = fx.start_launch(env=env)
            try:
                self.eventually(ready.exists, "launcher never opened the gated evidence file")
                partial_seen = os.path.lexists(fx.copied) and tree(fx.copied) != PROOF
            finally:
                release.touch()
            self.collect(launcher, 0)
            self.assertEqual(tree(fx.copied), PROOF)
            self.assertFalse(partial_seen, "an incomplete result-side evidence folder was visible during copying")

    def test_S2_special_entries_are_omitted_without_opening_them(self):
        fx = Fixture(self)
        fx.agent(NESTED + """
os.mkfifo(evidence / "named-pipe")
# A genuine filesystem socket node, without binding a live endpoint.
os.mknod(evidence / "nested/sock", stat.S_IFSOCK | 0o600)
assert stat.S_ISSOCK((evidence / "nested/sock").lstat().st_mode)
(evidence / "pipe-link").symlink_to("named-pipe")
(evidence / "nested/normal-link").symlink_to("../top")
""")
        tried = fx.root / "opened-special"
        env = fx.hook("""
            import os
            from pathlib import Path
            def audit(event, args):
                if event == "open" and isinstance(args[0], (str, bytes)):
                    path = Path(os.fsdecode(args[0]))
                    follows_pipe_link = path.name == "pipe-link" and not args[2] & os.O_NOFOLLOW
                    if path.name in {"named-pipe", "sock"} or follows_pipe_link:
                        Path(os.environ["TRIED"]).write_text(str(path))
                        raise AssertionError("launcher attempted to open a special entry")
            sys.addaudithook(audit)
        """, TRIED=str(tried))
        result = fx.launch(env=env)
        if tried.exists():
            self.fail(f"launcher tried to open special evidence entry: {tried.read_text()}")
        lines, values = self.result(fx)
        self.status(result, 0)
        self.assertNotRegex(values.get("Cleanup", ""), r"(?i)\bfailed\b")
        notice = [line for line in lines if re.search(r"(?i)skip|omit|left out|exclud|ignor|not copied", line)
                  and re.search(r"(?i)\b(2|two)\b", line)]
        self.assertTrue(notice, f"no single header line counts the two omitted entries: {lines!r}")
        self.assertEqual(tree(fx.copied), PROOF | {
            "pipe-link": ("link", "named-pipe"), "nested/normal-link": ("link", "../top")})
        self.assertFalse(fx.session.exists())

    def test_S3_waits_through_live_copy_and_early_terminal_headers(self):
        with self.subTest(stage="live copy"):
            fx = Fixture(self)
            agent_release, ready, release = (fx.root / name for name in ("agent-go", "copy-ready", "copy-go"))
            fx.agent(NESTED + f"""
gate = pathlib.Path({str(agent_release)!r})
deadline = time.monotonic() + 12
while not gate.exists() and time.monotonic() < deadline:
    time.sleep(0.02)
assert gate.exists(), "test did not release agent"
""")
            env = fx.hook(COPY_GATE + READ_POLLS, COPY_READY=str(ready), COPY_RELEASE=str(release))
            launcher = fx.start_launch(env=env)
            processes = {}
            problems = []
            try:
                self.eventually(fx.record.exists, "agent did not reach the pre-copy gate")
                self.assertIn("Result: running", fx.out.read_text())
                traces = []
                for options in ((), ("--any",)):
                    trace = fx.root / f"precopy-poll-{len(traces)}"
                    traces.append(trace)
                    processes[("before", options)] = fx.start_wait(
                        fx.out, *options, env=dict(env, WATCHED_RESULT=str(fx.out), POLL_TRACE=str(trace)))
                self.eventually(lambda: all(path.exists() for path in traces),
                                "waiters did not read the running header before the copy")
                self.assertFalse(ready.exists())
                agent_release.touch()
                self.eventually(ready.exists, "launcher did not reach the evidence copy")
                self.assertEqual(fields(header_and_body(fx.out)[0]).get("Cleanup"), "pending")
                info = fx.out.with_suffix(".lock").stat()
                identity = f"{os.major(info.st_dev):02x}:{os.minor(info.st_dev):02x}:{info.st_ino}"
                self.eventually(lambda: identity in Path("/proc/locks").read_text(),
                                "launcher's result lock was not visible during copy")
                for options in ((), ("--any",)):
                    processes[("during", options)] = fx.start_wait(fx.out, *options)
                    deadline = fx.wait(fx.out, *options, "--deadline-sec", "0.3")
                    if deadline.returncode != 3 or not re.search(r"(?i)\brunning\b", deadline.stdout):
                        problems.append(f"deadline {options} returned {deadline.returncode}: {deadline.stdout!r}")
                waiting = {p.stdout: key for key, p in processes.items()}
                premature = []
                end = time.monotonic() + 2.3
                while waiting and time.monotonic() < end:
                    readable, _, _ = select.select(waiting, [], [], max(0, end - time.monotonic()))
                    premature.extend(waiting.pop(stream) for stream in readable)
                if premature:
                    problems.append(f"waiters reported while copy was blocked: {premature}")
            finally:
                agent_release.touch()
                release.touch()
            self.collect(launcher, 0)
            _, values = self.result(fx)
            self.assertEqual(values.get("Cleanup"), "ok")
            final = fx.wait(fx.out)
            self.status(final, 0)
            self.assertRegex(final.stdout, r"\bdone, exit 0\b")
            for case, proc in processes.items():
                output, _ = self.collect(proc, 0)
                if output != final.stdout:
                    problems.append(f"{case} reported {output!r}, final report was {final.stdout!r}")
            self.assertFalse(problems, "\n".join(problems))

        for initial, code, options in (("launch refused", 2, ()), ("interrupted", 130, ("--any",))):
            with self.subTest(stage=initial):
                fx = Fixture(self, launch=False)
                terminal(fx.out, result=initial, code=code)
                with self.lock(fx.out):
                    waiter = fx.start_wait(fx.out, *options)
                    deadline = fx.wait(fx.out, *options, "--deadline-sec", "0.3")
                    self.quiet(waiter, 2.3, f"locked {initial} header")
                    self.status(deadline, 3)
                    self.assertRegex(deadline.stdout, r"(?i)\brunning\b")
                output, _ = self.collect(waiter, 0)
                self.assertIn(f"{initial}, exit {code}", output)

    def assert_unconfirmed(self, output):
        self.assertRegex(output, r"(?is)(?:cleanup|clean-up).{0,100}(?:unconfirm|unknown|uncertain|unverif|"
                                  r"not (?:confirmed|known|verified)|could not (?:be )?(?:confirm|verif)|"
                                  r"may (?:not |still )|might|incomplete)|"
                                  r"(?:unconfirm|unknown|uncertain|unverif).{0,100}(?:cleanup|clean-up)")
        self.assertNotRegex(output, r"(?i)\bevidence:?\s+(?:(?:was|is|has been)\s+)?(?:saved|copied)\b")

    def assert_confirmation(self, elapsed, trace):
        self.assertGreaterEqual(elapsed, 6, f"result reported after only {elapsed:.3f}s")
        times = [float(line) for line in trace.read_text().splitlines()]
        separated = [stamp for index, stamp in enumerate(times)
                     if index == 0 or stamp - times[index - 1] > 0.05]
        self.assertGreaterEqual(len(separated), 3, f"fewer than three separated result reads: {times!r}")

    def test_S4_unlocked_pending_result_is_confirmed_then_reported(self):
        for stale_lock in (False, True):
            with self.subTest(stale_lock=stale_lock):
                fx = Fixture(self, launch=False)
                terminal(fx.out, cleanup="pending")
                if stale_lock:
                    fx.out.with_suffix(".lock").touch()
                before = file_state(fx.out)
                trace = fx.root / "polls"
                env = fx.hook(READ_POLLS, WATCHED_RESULT=str(fx.out), POLL_TRACE=str(trace), TRACE_LOCK="1")
                started = time.monotonic()
                result = fx.wait(fx.out, env=env)
                elapsed = time.monotonic() - started
                self.status(result, 0)
                self.assertIn("done, exit 7", result.stdout)
                self.assertEqual(file_state(fx.out), before)
                self.assert_confirmation(elapsed, trace)
                self.assert_unconfirmed(result.stdout + result.stderr)

        with self.subTest(own_case="cleanup completes during unlock confirmation"):
            fx = Fixture(self, launch=False)
            terminal(fx.out, cleanup="pending", code=7)
            waiter = fx.start_wait(fx.out)
            self.quiet(waiter, 0.55, "single transient observation of unlocked pending cleanup")
            terminal(fx.out, cleanup="ok", code=7)
            output, error = self.collect(waiter, 0)
            self.assertIn("done, exit 7", output)
            self.assertNotRegex(output + error, r"(?i)unconfirm|uncertain|unknown|killed")

    def test_S5_setup_refuses_foreign_method_paths_before_changes(self):
        for kind in ("folder", "file", "link-to-folder", "link-to-file", "linked-parent"):
            for flags in (("--dry-run",), ("--dry-run", "--force"), (), ("--force",)):
                with self.subTest(kind=kind, flags=flags):
                    fx = Fixture(self, launch=False)
                    method = fx.method
                    if kind.startswith("link-to"):
                        target = fx.root / "target"
                    elif kind == "linked-parent":
                        parent = fx.root / "parent"
                        parent.mkdir()
                        (fx.root / "alias").symlink_to(parent, target_is_directory=True)
                        method = fx.root / "alias/method"
                        target = parent / "method"
                    else:
                        target = method
                    is_file = kind.endswith("file")
                    if is_file:
                        target.write_bytes(b"foreign method file")
                    else:
                        target.mkdir()
                        (target / "keep").write_bytes(b"foreign method folder")
                    if kind.startswith("link-to"):
                        method.symlink_to(target, target_is_directory=not is_file)
                    before = fx.fixture_state(method, target)
                    result = fx.setup(*flags, method=method)
                    after = fx.fixture_state(method, target)
                    self.state_unchanged(before, after)
                    message = result.stdout + result.stderr
                    self.assertEqual(result.returncode, 1, message.split("\n", 1)[0])
                    self.assertTrue(str(method) in message or str(target) in message or method.name in message,
                                    f"refusal does not identify the method path: {message!r}")
                    self.assertRegex(message, r"(?i)folder|director|file|symlink|symbolic link|"
                                              r"exist|foreign|unrecogniz|unrecognis|not (?:an? |empty|owned|install)|"
                                              r"non.empty|unowned")

        with self.subTest(kind="empty"):
            fx = Fixture(self, launch=False)
            fx.method.mkdir()
            self.status(fx.setup(), 0)
            self.assertTrue((fx.method / "SOURCE").is_file())
            self.assertTrue(fx.entry.is_file())

    def test_S6_setup_keeps_foreign_builder_definitions(self):
        for kind in ("tracked", "untracked", "link", "dangling", "hard-link"):
            for flags in (("--dry-run",), ("--dry-run", "--force"), (), ("--force",)):
                with self.subTest(kind=kind, flags=flags):
                    fx = Fixture(self, launch=False)
                    fx.builder.parent.mkdir(parents=True)
                    target = fx.root / "builder-target"
                    generated_looking = f"---\nname: builder\ndescription: {DESCRIPTION}\nmodel: old\n---\nOld body.\n"
                    if kind in ("link", "hard-link"):
                        target.write_text(generated_looking)
                    if kind in ("link", "dangling"):
                        fx.builder.symlink_to(target)
                    elif kind == "hard-link":
                        fx.builder.hardlink_to(target)
                    else:
                        fx.builder.write_bytes(b"Project-owned builder definition.\n")
                    if kind == "tracked":
                        fx.git("add", ".claude/agents/builder.md")
                        fx.git("commit", "-qm", "track custom builder")
                    before = fx.fixture_state(target)
                    result = fx.setup(*flags)
                    self.status(result, 0)
                    self.assertEqual(file_state(fx.builder), before[3][0], "builder definition was replaced or written")
                    self.assertEqual(file_state(target), before[5][0], "builder link target was changed or created")
                    self.assertNotIn(EXCLUDE, fx.exclude.read_text().splitlines())
                    message = result.stdout + result.stderr
                    builder_lines = [line for line in message.splitlines() if str(fx.builder) in line]
                    notices = [line for line in message.splitlines() if "builder" in line.lower()
                               and re.search(r"(?i)keep|kept|preserv|leav|left|unchanged|retain|skip|using", line)]
                    self.assertTrue(notices, f"setup does not say it kept the builder: {builder_lines!r}")
                    self.assertRegex(" ".join(notices),
                                     r"(?i)own|ours|foreign|custom|existing|user|project|link|not .{0,30}(?:generat|install)")
                    if "--dry-run" in flags:
                        self.assertEqual(fx.fixture_state(target), before)
                        self.assertNotIn(EXCLUDE, "\n".join(line for line in message.splitlines()
                                                             if line.startswith("+") and not line.startswith("+++")))
                    else:
                        self.assertTrue((fx.method / "SOURCE").is_file())
                        self.assertTrue(fx.entry.is_file())
                        self.assertTrue((fx.private / "user/preferences.md").is_file())

    def test_S7_failed_stop_names_retained_evidence_without_claiming_a_copy(self):
        fx = Fixture(self)
        fx.agent(NESTED)
        result = fx.launch(env=dict(fx.env, STOP_FAIL="1"))
        self.status(result, 4)
        self.assertIn("fixture scope stop refused", result.stderr)
        lines, values = self.result(fx)
        self.assertEqual(values.get("Result"), "source check failed")
        self.assertTrue(any(str(fx.session) in line for line in lines))
        self.assertEqual(tree(fx.session / "evidence"), PROOF)
        self.assertFalse(fx.copied.exists())
        false_claims = [line for line in lines if "evidence" in line.lower()
            and re.search(r"(?i)\b(?:saved|copied|published)\b", line)
            and (str(fx.copied) in line or re.search(r"(?i)\b(?:beside|next to|alongside)\b", line))
            and not re.search(r"(?i)\b(?:not|never|wasn.t|couldn.t)\b.{0,20}\b(?:saved|copied|published)\b", line)]
        self.assertFalse(false_claims, f"header makes a false evidence copy claim: {false_claims!r}")

    def assert_archive(self, fx, previous_result, previous_log):
        earlier = fx.out.with_name(f"{fx.out.stem}.attempt-1{fx.out.suffix}")
        self.assertEqual(earlier.read_bytes(), previous_result)
        self.assertEqual(earlier.with_suffix(".log").read_bytes(), previous_log)
        self.assertEqual(tree(earlier.with_name(earlier.stem + "-evidence")), PROOF)
        return earlier

    def test_P1_normal_verifiers_empty_evidence_and_rerun_archives(self):
        for family in ("codex", "claude"):
            with self.subTest(family=family):
                fx = Fixture(self)
                fx.agent(NESTED)
                self.status(fx.launch(family=family), 0)
                _, values = self.result(fx)
                self.assertEqual(values.get("Cleanup"), "ok")
                self.assertEqual(values.get("Exit code"), "0")
                self.assertEqual(tree(fx.copied), PROOF)
                self.assertFalse(fx.session.exists())
                previous_result = fx.out.read_bytes()
                previous_log = fx.out.with_suffix(".log").read_bytes()
                self.assertIn(b"fixture log first", previous_log)
                fx.agent()
                fx.env.update(AGENT_EXIT="7", LOG_TAG="second")
                self.status(fx.launch(family=family), 7)
                _, values = self.result(fx)
                self.assertEqual(values.get("Cleanup"), "ok")
                self.assertEqual(values.get("Exit code"), "7")
                self.assertFalse(fx.copied.exists())
                self.assertFalse(fx.session.exists())
                self.assertIn(b"fixture log second", fx.out.with_suffix(".log").read_bytes())
                self.assert_archive(fx, previous_result, previous_log)

    def test_P2_wait_read_only_legacy_deadlines_and_killed_confirmation(self):
        fx = Fixture(self, launch=False)
        directory = fx.out.parent
        legacy = terminal(directory / "legacy.md", result=None)
        archived = terminal(directory / "older.attempt-1.md", cleanup="ok", code=0)
        current = terminal(directory / "current.md", cleanup="ok", code=0)
        active = running(directory / "active.md")
        audit_env = fx.hook(NO_MUTATION)
        baseline = {p.name: file_state(p) for p in directory.iterdir()}
        started = time.monotonic()
        result = fx.wait(current, legacy, archived, env=audit_env)
        self.status(result, 0)
        self.assertLess(time.monotonic() - started, 2, "finished results were polled")
        for path, code in ((current, 0), (legacy, 7), (archived, 0)):
            self.assertIn(f"{path}: done, exit {code}", result.stdout)
        self.assertEqual({p.name: file_state(p) for p in directory.iterdir()}, baseline)
        link = directory / "result-link.md"
        link.symlink_to(legacy)
        fifo = directory / "result-fifo.md"
        os.mkfifo(fifo)
        for invalid in (directory / "missing.md", link, fifo):
            for flags in ((), ("--any", "--deadline-sec", "0")):
                result = fx.wait(legacy, invalid, *flags, env=audit_env)
                self.status(result, 2)
                self.assertEqual(result.stdout, "", "wait reported before validating every input")
                self.assertIn(str(invalid), result.stderr)
        for invalid in ("-1", "nan", "inf"):
            self.status(fx.wait(legacy, "--deadline-sec", invalid, env=audit_env), 2)

        with self.lock(active):
            for flags, code in ((("--deadline-sec", "0.2"), 3), (("--any",), 0)):
                result = fx.wait(legacy, active, *flags, env=audit_env)
                self.status(result, code)
                self.assertIn(f"{legacy}: done, exit 7", result.stdout)
                self.assertIn(f"{active}: running, exit unknown", result.stdout)

            waiter = fx.start_wait(active, env=audit_env)
            self.quiet(waiter, 0.4, "locked running result")
            terminal(active, cleanup="ok", code=0)
        output, _ = self.collect(waiter, 0)
        self.assertIn(f"{active}: done, exit 0", output)

        killed = running(directory / "killed.md")
        lockfile, ready = killed.with_suffix(".lock"), fx.root / "holder-ready"
        holder = fx.spawn([sys.executable, "-c", """
import fcntl, pathlib, sys, time
with open(sys.argv[1], 'w') as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)
    pathlib.Path(sys.argv[2]).touch()
    time.sleep(25)
""", lockfile, ready])
        self.eventually(ready.exists, "lock holder never started")
        result = fx.wait(killed, "--deadline-sec", "0.1", env=audit_env)
        self.status(result, 3)
        self.assertIn("running", result.stdout)
        holder.kill()
        holder.communicate(timeout=3)
        self.assertLess(holder.returncode, 0)
        before = file_state(killed)
        trace = fx.root / "killed-polls"
        trace_env = fx.hook(READ_POLLS, WATCHED_RESULT=str(killed), POLL_TRACE=str(trace), TRACE_LOCK="1")
        started = time.monotonic()
        result = fx.wait(killed, env=trace_env)
        self.status(result, 0)
        self.assert_confirmation(time.monotonic() - started, trace)
        self.assertIn(f"{killed}: killed, exit unknown", result.stdout)
        self.assertEqual(file_state(killed), before)
        self.assertTrue(lockfile.exists())

    def save_failure(self, fx, source_failure=False):
        change = '\npathlib.Path("tracked").write_text("changed")\n' if source_failure else ""
        fx.agent(NESTED + change)
        marker = fx.root / "save-denied"
        result = fx.launch(env=fx.hook(PUBLISH_FAULT, FAULT_KIND="save", FAULT_SEEN=str(marker)))
        self.status(result, 4 if source_failure else 1)
        self.assertTrue(marker.exists(), "answer save failure did not trigger")
        lines, _ = header_and_body(fx.out)
        self.assertRegex(fields(lines).get("Result", ""), r"(?i)(?:save|writ|publish).{0,20}answer")
        self.assertTrue(any(str(fx.session) in line for line in lines))
        self.assertEqual((fx.session / "answer").read_bytes(), ANSWER)
        self.assertEqual(tree(fx.session / "evidence"), PROOF)
        self.assertFalse(fx.copied.exists())
        self.assertFalse(fx.out.with_name("copy-attempt").exists())
        return fx.session

    def test_P3_answer_save_failure_keeps_answer_and_evidence_in_place(self):
        for source_failure in (False, True):
            with self.subTest(source_failure=source_failure):
                self.save_failure(Fixture(self), source_failure)

    def test_P4_later_launch_only_prunes_old_idle_owned_sessions(self):
        fx = Fixture(self)
        # A back-compatible source of a real kept session on the pre-fix build.
        # If S1 keeps its session, exercise that route on the repaired build.
        fx.agent(NESTED + '\n(evidence / "nested/second").chmod(0)\n')
        self.status(fx.launch(), 3)
        if fx.session.exists():
            original = fx.session
            (original / "evidence/nested/second").chmod(0o600)
            route = "evidence-copy failure"
        else:
            original = self.save_failure(fx)
            route = "answer-save failure (baseline retention control)"
        print(f"P4 retained session route: {route}", flush=True)

        def replica(name):
            result = original.with_name(name)
            shutil.copytree(original, result, symlinks=True)
            return result

        def age(path, days):
            old = time.time() - days * 86400
            for item in (path, *path.rglob("*")):
                os.utime(item, (old, old), follow_symlinks=False)

        fresh = replica("fresh_01")
        locked = replica("locked01")
        used = replica("in_use01")
        edge = replica("edge__01")
        untouched = replica("neighbor-01")
        unmarked = original.with_name("foreign1")
        unmarked.mkdir(mode=0o700)
        (unmarked / "evidence").write_bytes(b"neighbor-owned")
        for path in (original, fresh, locked, used, untouched, unmarked):
            age(path, 15)
        age(edge, 13.9)
        os.utime(fresh / "evidence/top", None)
        guards = {path: tree(path) for path in (fresh, locked, used, edge, untouched, unmarked)}
        held = os.open(locked, os.O_RDONLY | os.O_DIRECTORY)
        self.addCleanup(os.close, held)
        fcntl.flock(held, fcntl.LOCK_SH)
        ready = fx.root / "process-in-session"
        user = fx.spawn([sys.executable, "-c", """
import pathlib, sys, time
pathlib.Path(sys.argv[1]).touch()
time.sleep(20)
""", ready], cwd=used / "tmp")
        self.eventually(ready.exists, "process did not start in retained session")
        fx.out = fx.root / "other/answer.md"
        fx.out.parent.mkdir()
        fx.env["OUT"] = str(fx.out)
        fx.agent()
        self.status(fx.launch(), 0)
        self.assertIsNone(user.poll())
        self.assertFalse(original.exists(), f"old session survived: {original} ({route})")
        for path, expected in guards.items():
            self.assertTrue(path.is_dir(), f"storage cleanup deleted {path}")
            self.assertEqual(tree(path), expected)

    def test_P5_first_install_noop_and_legacy_method_upgrade(self):
        for default in (False, True):
            with self.subTest(default=default):
                fx = Fixture(self, launch=False)
                if default:
                    fx.method = fx.home / ".local/share/agent-method"
                self.assertFalse(fx.method.exists())
                self.status(fx.setup(default=default), 0)
                self.assertTrue((fx.method / "SOURCE").is_file())
                self.assertTrue(fx.builder.is_file())
                self.assertTrue(fx.entry.is_file())
                self.assertIn(EXCLUDE, fx.exclude.read_text().splitlines())
                snapshot = fx.fixture_state()
                repeat = fx.setup(default=default)
                self.status(repeat, 0)
                self.assertEqual(fx.fixture_state(), snapshot)
                self.assertTrue(all(line.startswith("Kept ") for line in repeat.stdout.splitlines()),
                                repeat.stdout)
                self.assertTrue(repeat.stdout.strip())

                legacy = (fx.method / "SOURCE")
                legacy.write_text("Commit: 0f37ac7ee888434b061ad35cfa7858a8b4cd2c94\n"
                                  "Dirty: no\nPath: /old/source/checkout\n")
                (fx.method / "older-dir").mkdir()
                (fx.method / "older-dir/arbitrary").write_bytes(b"old method folder addition")
                old_launcher = ('#!/usr/bin/env python3\n"""Run one builder, investigator or isolated review '
                                'session. Python 3.13+."""\n# old launcher\n')
                (fx.method / "run.py").write_text(old_launcher)
                self.status(fx.setup(default=default), 0)
                self.assertFalse((fx.method / "older-dir").exists())
                self.assertNotEqual((fx.method / "run.py").read_text(), old_launcher)
                self.assertIn("Commit: ", legacy.read_text())

    def test_P6_setup_updates_earlier_builder_in_every_project(self):
        first = Fixture(self, launch=False)
        second = Fixture(self, launch=False)
        second.private = first.private
        second.project_id = "second"
        self.status(first.setup(), 0)
        for fx, model in ((first, "old-model"), (second, "another model")):
            fx.builder.parent.mkdir(parents=True, exist_ok=True)
            fx.builder.write_text(f"---\nname: builder\ndescription: {DESCRIPTION}\n"
                                  f"model: {model}\n---\nA legacy body from this project.\n")
            if fx is second:
                fx.git("add", ".claude/agents/builder.md")
                fx.git("commit", "-qm", "track the old generated builder")
            result = fx.setup(method=first.method)
            self.status(result, 0)
            self.assertEqual(fx.builder.read_bytes(), (first.method / "claude-builder.md").read_bytes())
            self.assertNotIn("legacy body", fx.builder.read_text())
            if fx is second:
                self.assertNotIn(EXCLUDE, fx.exclude.read_text().splitlines())

    def test_P7_force_replaces_foreign_or_edited_entry_and_keeps_records(self):
        for kind in ("foreign", "edited"):
            with self.subTest(kind=kind):
                fx = Fixture(self, launch=False)
                self.status(fx.setup(), 0)
                if kind == "foreign":
                    fx.entry.write_text("Foreign project entry.\n")
                else:
                    with fx.entry.open("a") as stream:
                        stream.write("Hand-edited body.\n")
                prefs = fx.private / "user/preferences.md"
                knowledge = fx.private / "projects/demo/knowledge.md"
                prefs.write_bytes(b"Preferences the user wrote.\n")
                knowledge.write_bytes(b"Knowledge the user wrote.\n")
                before = fx.fixture_state()
                for flags in ((), ("--dry-run",)):
                    self.status(fx.setup(*flags), 1)
                    self.assertEqual(fx.fixture_state(), before)
                self.status(fx.setup("--force", "--dry-run"), 0)
                self.assertEqual(fx.fixture_state(), before)
                self.status(fx.setup("--force"), 0)
                self.assertIn("Agent System entry", fx.entry.read_text())
                self.assertNotIn("Hand-edited body.", fx.entry.read_text())
                self.assertEqual(file_state(prefs), before[2][1]["user/preferences.md"])
                self.assertEqual(file_state(knowledge), before[2][1]["projects/demo/knowledge.md"])

    def test_P8_single_line_header_late_failure_links_and_neighbors(self):
        fx = Fixture(self)
        outside = fx.root / "external"
        outside.mkdir()
        (outside / "sentinel").write_bytes(b"outside evidence target")
        (fx.out.parent / "neighbor.log").write_bytes(b"neighbor in results")
        (fx.out.parent / "neighbor-evidence").mkdir()
        (fx.out.parent / "neighbor-evidence/keep").write_bytes(b"neighbor evidence")
        outside_before = tree(outside)
        neighbor = {path: file_state(path) for path in (
            fx.out.parent / "neighbor.log", fx.out.parent / "neighbor-evidence/keep")}
        fx.agent(NESTED + f"""
target = pathlib.Path({str(outside)!r})
(evidence / "outside-directory").symlink_to(target, target_is_directory=True)
(evidence / "outside-file").symlink_to(target / "sentinel")
(evidence / "missing").symlink_to("never-created")
(evidence / "nested/relative").symlink_to("../top")
""")
        marker = fx.root / "late-failure"
        link_read = fx.root / "link-read"
        env = fx.hook(PUBLISH_FAULT + NO_LINK_READ, FAULT_KIND="finish", FAULT_SEEN=str(marker),
                      OUTSIDE=str(outside), LINK_READ=str(link_read))
        result = fx.launch("--same-family-reason", "fixture\nExit code: 999\rCleanup: forged\t",
                           env=env)
        self.assertIn(result.returncode, (0, 3), result.stderr)
        self.assertTrue(marker.exists(), "late update failure did not trigger")
        self.assertFalse(link_read.exists(), "launcher opened an evidence link or its external target")
        lines, values = self.result(fx)
        self.assertEqual(values.get("Exit code"), "0")
        self.assertEqual(sum(line.startswith("Exit code:") for line in lines), 1)
        self.assertEqual(sum(line.startswith("Cleanup:") for line in lines), 1)
        self.assertIn(values.get("Result"), (None, "done"))
        self.assertFalse(any(line.startswith("Cleanup: forged") for line in lines))
        self.assertEqual(tree(fx.copied), PROOF | {
            "outside-directory": ("link", str(outside)),
            "outside-file": ("link", str(outside / "sentinel")),
            "missing": ("link", "never-created"),
            "nested/relative": ("link", "../top"),
        })
        self.assertEqual(tree(outside), outside_before)
        self.assertEqual({path: file_state(path) for path in neighbor}, neighbor)
        self.assertFalse(fx.session.exists())

    def outside(self, fx):
        """Files and folders an agent can link to, and a reader for everything a removal could change."""
        folder = fx.root / "outside"
        folder.mkdir(mode=0o750)
        (folder / "private").write_bytes(b"outside content")
        (folder / "private").chmod(0o640)
        (folder / "inner").mkdir(mode=0o510)

        def state():
            return [(str(path), path.lstat().st_ino, oct(path.lstat().st_mode),
                     path.read_bytes() if path.is_file() else None)
                    for path in (folder, folder / "private", folder / "inner")]
        return folder, state

    def test_LINK_D1_hard_linked_evidence_keeps_the_session_and_publishes_nothing(self):
        plant = """
(evidence / "deep/er").mkdir(parents=True)
(evidence / "plain").write_bytes(b"ordinary proof")
(session / "tmp/other").write_bytes(b"session content")
source = {"outside": pathlib.Path(os.environ["OUTSIDE"]) / "private", "session": session / "tmp/other",
          "evidence": evidence / "plain"}[os.environ["LINK_KIND"]]
(evidence / "deep/er/linked").hardlink_to(source)
"""
        read_hook = """
import os
def audit(event, args):
    if event == "open" and isinstance(args[0], (str, bytes)) and os.fsdecode(args[0]).endswith("-evidence/copy/deep/er/linked"):
        open(os.environ["PUBLISHED"], "x").close()
sys.addaudithook(audit)
"""
        for kind, exit_code in (("outside", "0"), ("session", "0"), ("evidence", "0"), ("outside", "7")):
            with self.subTest(kind=kind, exit_code=exit_code):
                fx = Fixture(self)
                folder, state = self.outside(fx)
                before = state()
                fx.agent(plant)
                published = fx.root / "published"
                env = fx.hook(read_hook, OUTSIDE=str(folder), LINK_KIND=kind, AGENT_EXIT=exit_code,
                              PUBLISHED=str(published))
                result = fx.launch(env=env)
                self.status(result, int(exit_code) or 3)
                lines, values = self.result(fx)
                self.assertFalse(published.exists(), "bytes of the linked file were being copied")
                self.assertFalse(fx.copied.exists())
                self.assertEqual([path.name for path in fx.out.parent.iterdir() if ".saving-" in path.name], [])
                self.assertEqual(values.get("Exit code"), exit_code)
                # With both names in the evidence, the folder's own order decides which is met first.
                name = "(?:linked|plain)" if kind == "evidence" else "linked"
                self.assertRegex(values.get("Cleanup", ""), rf"^failed: evidence copy .*hard link.*/{name}(?:;|$)")
                self.assertEqual(values.get("Evidence"), f"left in {fx.session / 'evidence'}")
                self.assertIn(str(fx.session / "evidence"), result.stderr)
                self.assertEqual((fx.session / "evidence/plain").read_bytes(), b"ordinary proof")
                self.assertEqual((fx.session / "evidence/deep/er/linked").stat().st_nlink, 2)
                self.assertEqual(state(), before)

    def test_LINK_D2_removal_changes_nothing_outside_the_session(self):
        plant = """
outside = pathlib.Path(os.environ["OUTSIDE"])
# One entry a folder: only the first refused deletion in a folder was ever repaired the harmful way.
plants = {"hard": lambda path: path.hardlink_to(outside / "private"),
          "file-link": lambda path: path.symlink_to(outside / "private"),
          "folder-link": lambda path: path.symlink_to(outside / "inner"),
          "dangling": lambda path: path.symlink_to(outside / "absent"),
          "own": lambda path: (path.write_bytes(b"x"), path.chmod(0))}
for place in (session, session / "tmp"):
    for mode in (0o755, 0o555, 0o500, 0o400, 0o600, 0):
        for name, plant in plants.items():
            folder = place / f"{name}-{mode:o}"
            (folder / "below").mkdir(parents=True)
            plant(folder / "below" / name)
            (folder / "below").chmod(mode)
            folder.chmod(mode)
session.chmod(0o500)
if os.environ.get("HANG"):
    time.sleep(30)
"""
        cases = [("verifier", {}, (), 0), ("builder", {}, (), 0), ("investigator", {}, (), 0),
                 ("verifier", {"AGENT_EXIT": "7"}, (), 7), ("builder", {"HANG": "1"}, ("--timeout", "3"), 124)]
        for role, extra, arguments, expected in cases:
            with self.subTest(role=role, expected=expected):
                fx = Fixture(self)
                folder, state = self.outside(fx)
                before = state()
                fx.agent(plant)
                result = fx.launch(*arguments, role=role, env=dict(fx.env, OUTSIDE=str(folder), **extra))
                self.assertEqual(state(), before, "removing the session changed something outside it")
                self.status(result, expected)
                self.assertEqual(fields(header_and_body(fx.out)[0]).get("Cleanup"), "ok")
                self.assertFalse(fx.session.exists())

    def test_LINK_D3_failed_removal_is_reported_and_not_retried_at_exit(self):
        fx = Fixture(self)
        folder, state = self.outside(fx)
        before = state()
        fx.agent("""
place = session / "tmp/closed"
place.mkdir()
(place / "hard").hardlink_to(pathlib.Path(os.environ["OUTSIDE"]) / "private")
place.chmod(0o555)
""")
        # Every deletion of the linked name is refused, as on a file system that turned read-only.
        env = fx.hook("""
import errno, os
def audit(event, args):
    if event == "os.remove" and os.fsdecode(args[0]).endswith("hard"):
        with open(os.environ["OUT"], "rb") as header, open(os.environ["TRIED"], "a") as log:
            log.write("during " if b"Cleanup: pending" in header.read() else "after ")
        raise PermissionError(errno.EACCES, "fixture refuses deletion", args[0])
sys.addaudithook(audit)
""", OUTSIDE=str(folder), TRIED=str(fx.root / "tried"))
        root = fx.home / ".cache/am"
        root.mkdir(parents=True, mode=0o750)
        mode = root.stat().st_mode
        result = fx.launch(env=env)
        tried = (fx.root / "tried").read_text().split()
        self.assertEqual(set(tried), {"during"}, "deletion was tried again once cleanup had been reported")
        self.assertEqual(state(), before)
        self.status(result, 3)
        self.assertRegex(fields(header_and_body(fx.out)[0]).get("Cleanup", ""), "^failed: temporary folder ")
        self.assertTrue((fx.session / "tmp/closed/hard").exists())
        self.assertEqual(root.stat().st_mode, mode)

    def test_LINK_D4_hard_linked_answer_is_kept_and_not_published(self):
        for role, family in (("verifier", "codex"), ("investigator", "codex"), ("investigator", "claude")):
            with self.subTest(role=role, family=family):
                fx = Fixture(self)
                folder, state = self.outside(fx)
                before = state()
                fx.agent("""
answer = session / "answer"
answer.unlink()
answer.hardlink_to(pathlib.Path(os.environ["OUTSIDE"]) / "private")
""")
                result = fx.launch(role=role, family=family, env=dict(fx.env, OUTSIDE=str(folder)))
                self.status(result, 1)
                self.assertNotIn(b"outside content", fx.out.read_bytes())
                self.assertRegex(fields(header_and_body(fx.out)[0]).get("Result", ""),
                                 r"^failed: cannot save answer: .*hard link.*; answer left in ")
                self.assertTrue(fx.session.is_dir())
                self.assertEqual(state(), before)

    def test_LINK_D5_leftover_pool_metadata_is_never_written_through(self):
        fx = Fixture(self)
        folder, state = self.outside(fx)
        before = state()
        self.status(fx.launch(), 0)
        metadata, = (fx.home / ".cache/am-pool").glob("*/slot-1.json")
        leftover = metadata.with_name(metadata.name + ".tmp")
        for kind in ("hard link", "own file"):
            with self.subTest(kind=kind):
                if kind == "hard link":
                    leftover.hardlink_to(folder / "private")
                else:
                    leftover.write_text("interrupted")
                # A folder of its own: the third check in one folder would need a decision note.
                fx.out = fx.root / kind.replace(" ", "-") / "answer.md"
                fx.env["OUT"] = str(fx.out)
                self.status(fx.launch(), 0)
                self.assertEqual(state(), before)
                self.assertFalse(leftover.exists())
                self.assertEqual(json.loads(metadata.read_text())["commit"], fx.commit)
                self.assertIn("warm reset", fx.out.read_text())

    def test_LINK_P2_ordinary_evidence_keeps_contents_modes_times_and_links(self):
        fx = Fixture(self)
        fx.agent("""
import subprocess
(evidence / "closed/empty").mkdir(parents=True)
(evidence / "closed/tool").write_bytes(b"#!/bin/sh")
(evidence / "closed/tool").chmod(0o750)
(evidence / "closed/large").write_bytes(b"0123456789abcdef" * 200000)
(evidence / "none").write_bytes(b"")
os.utime(evidence / "closed/tool", (1700000000, 1600000000))
(evidence / "link").symlink_to("closed/tool")
os.link(evidence / "link", evidence / "link-twice", follow_symlinks=False)
os.mkfifo(evidence / "pipe")
(evidence / "closed").chmod(0o555)
""")
        self.status(fx.launch(), 0)
        copied = tree(fx.copied)
        self.addCleanup((fx.copied / "closed").chmod, 0o755)
        self.assertEqual(sorted(copied), ["closed", "closed/empty", "closed/large", "closed/tool", "link",
                                          "link-twice", "none"])
        self.assertEqual(copied["closed/large"], ("file", b"0123456789abcdef" * 200000))
        self.assertEqual((copied["link"], copied["link-twice"]), (("link", "closed/tool"),) * 2)
        info = (fx.copied / "closed/tool").stat()
        self.assertEqual((stat.S_IMODE(info.st_mode), info.st_mtime, info.st_nlink), (0o750, 1600000000, 1))
        self.assertEqual(stat.S_IMODE((fx.copied / "closed").stat().st_mode), 0o555)
        _, values = self.result(fx)
        self.assertEqual((values.get("Evidence"), values.get("Cleanup")), ("omitted 1 special entries", "ok"))
        self.assertFalse(fx.session.exists())

    def test_P11_count_and_cross_role_archiving_keep_attempts_together(self):
        fx = Fixture(self)
        tasks = fx.root / "tasks"
        result_folder = tasks / "demo/results"
        result_folder.mkdir(parents=True)
        fx.out = result_folder / "answer.md"
        fx.env["OUT"] = str(fx.out)
        legacy = terminal(result_folder / "prior.md", code=0)
        fx.agent(NESTED)
        self.status(fx.launch(), 0)
        self.result(fx)
        previous_result = fx.out.read_bytes()
        previous_log = fx.out.with_suffix(".log").read_bytes()
        fx.agent()
        self.status(fx.launch(role="builder"), 0)
        earlier = self.assert_archive(fx, previous_result, previous_log)
        self.assertFalse(fx.copied.exists())
        self.assertEqual(fields(header_and_body(fx.out)[0]).get("Role"), "builder")
        terminal(earlier.with_name(earlier.stem + "-evidence") / "looks-like-result.md")
        terminal(result_folder / "ignored.log")
        counted = fx.call("count.py", tasks, "--json")
        self.status(counted, 0)
        roles = json.loads(counted.stdout)[0]["roles"]
        self.assertEqual(roles["builder"]["sessions"], 1)
        verifier = roles["verifier"]
        self.assertEqual(verifier["sessions"], 2)
        self.assertEqual(verifier["results"], {"done": 2})
        self.assertEqual(verifier["verdicts"], {"pass": 2})

        fx.out = result_folder / "next.md"
        fx.env["OUT"] = str(fx.out)
        denied = fx.launch()
        self.status(denied, 2)
        self.assertIn("round-decision.md", denied.stderr)
        self.assertEqual(fields(header_and_body(fx.out)[0]).get("Result"), "launch refused")
        decision = result_folder / "round-decision.md"
        decision.write_text("Retry: check compatibility of archived and legacy results.\n")
        newest = max(earlier.stat().st_mtime_ns, legacy.stat().st_mtime_ns, decision.stat().st_mtime_ns)
        os.utime(decision, ns=(newest + 1, newest + 1))
        self.status(fx.launch(), 0)
        _, values = self.result(fx)
        self.assertRegex(values.get("Round", ""), r"^3\b")


    def test_SETUP_W1_inherited_git_variables_select_no_other_repository(self):
        fx, other = Fixture(self, launch=False), Fixture(self, launch=False)
        before = other.exclude.read_bytes()
        environment = dict(fx.env, GIT_DIR=str(other.repo / ".git"), GIT_WORK_TREE=str(other.repo),
                           GIT_INDEX_FILE=str(other.repo / ".git/index"))
        self.status(subprocess.run(
            [sys.executable, ROOT / "scripts/setup.py", "--project", fx.repo, "--id", "demo",
             "--private", fx.private, "--method", fx.method],
            env=environment, capture_output=True, text=True, timeout=30), 0)
        self.assertEqual(other.exclude.read_bytes(), before, "another repository's ignore list changed")
        self.assertIn("/.claude/agents/builder.md", fx.exclude.read_text().splitlines())
        source = (fx.method / "SOURCE").read_text().splitlines()[0]
        self.assertNotIn(other.commit, source)
        # Where the user's own Git configuration lies is still respected.
        config = fx.root / "gitconfig"
        config.write_text("[broken\n")
        refused = subprocess.run(
            [sys.executable, ROOT / "scripts/setup.py", "--project", fx.repo, "--id", "demo",
             "--private", fx.private, "--method", fx.method],
            env=dict(fx.env, GIT_CONFIG_GLOBAL=str(config)), capture_output=True, text=True, timeout=30)
        self.status(refused, 1)
        self.assertIn(str(config), refused.stderr)

    def test_SETUP_W2_a_linked_entry_is_refused_and_its_other_name_unchanged(self):
        for kind in ("symlink", "hard link", "dangling"):
            for force in ((), ("--force",)):
                with self.subTest(kind=kind, force=bool(force)):
                    fx, other = Fixture(self, launch=False), Fixture(self, launch=False)
                    self.status(other.setup(), 0)
                    target = other.entry
                    if kind == "dangling":
                        target = other.root / "nothing-here.md"
                    before = target.read_bytes() if target.exists() else None
                    if kind == "hard link":
                        os.link(target, fx.entry)
                    else:
                        fx.entry.symlink_to(target)
                    refused = fx.setup(*force)
                    self.assertEqual(target.read_bytes() if target.exists() else None, before)
                    self.status(refused, 1)
                    self.assertIn(str(fx.entry), refused.stderr)
                    self.assertFalse(fx.method.exists(), "refused after installing")
                    self.assertFalse(fx.private.exists(), "refused after creating records")

    def test_SETUP_W3_a_failed_write_keeps_the_ignore_list(self):
        fx = Fixture(self, launch=False)
        self.status(fx.setup(), 0)
        fx.exclude.write_text("secret-notes\n*.key")

        def full_disk():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))

        failed = subprocess.run(
            [sys.executable, ROOT / "scripts/setup.py", "--project", fx.repo, "--id", "demo",
             "--private", fx.private, "--method", fx.method],
            env=fx.env, capture_output=True, text=True, timeout=30, preexec_fn=full_disk)
        self.assertEqual(fx.exclude.read_text(), "secret-notes\n*.key")
        self.status(failed, 1)
        # A write that breaks off inside the new line leaves no shorter pattern, which could hide more.
        existing = fx.exclude.stat().st_size

        def nearly_full_disk():
            signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
            resource.setrlimit(resource.RLIMIT_FSIZE, (existing + 10, existing + 10))

        failed = subprocess.run(
            [sys.executable, ROOT / "scripts/setup.py", "--project", fx.repo, "--id", "demo",
             "--private", fx.private, "--method", fx.method],
            env=fx.env, capture_output=True, text=True, timeout=30, preexec_fn=nearly_full_disk)
        self.assertEqual(fx.exclude.read_text(), "secret-notes\n*.key")
        self.status(failed, 1)
        self.status(fx.setup(), 0)
        self.assertEqual(fx.exclude.read_text(), "secret-notes\n*.key\n/.claude/agents/builder.md\n")

    def test_SCOPE_H1_repository_hooks_do_not_run_outside_the_session(self):
        for family in ("claude", "codex"):
            for role in ("reviewer", "challenger", "verifier", "builder", "investigator"):
                for place in ("default", "in the work tree"):
                    with self.subTest(role=role, family=family, place=place):
                        fx = Fixture(self)
                        fx.agent()
                        ran = fx.root / "hooks-ran"
                        hooks = fx.repo / ".git/hooks"
                        if place != "default":
                            hooks = fx.repo / ".githooks"
                            fx.git("config", "core.hooksPath", ".githooks")
                        hooks.mkdir(exist_ok=True)
                        if role in ("reviewer", "challenger"):
                            (fx.repo / "tracked").write_text("changed")
                        for name in ("post-checkout", "post-index-change", "reference-transaction"):
                            (hooks / name).write_text(f'#!/bin/sh\necho {name} >>"{ran}"\n')
                            (hooks / name).chmod(0o755)
                        launched = fx.launch(role=role, family=family)
                        self.status(launched, 0)
                        self.assertFalse(ran.exists(), ran.read_text() if ran.exists() else "")

    def test_SCOPE_R1_a_results_folder_turned_into_a_link_is_not_followed(self):
        """Another folder, the agent's own renamed one, or a link higher up, for every way a run ends."""
        for role, place, ending in (
                *(("builder", place, ending) for place in ("other", "renamed", "above")
                  for ending in ("exit", "stop", "timeout")),
                ("verifier", "other", "exit"), ("verifier", "above", "exit")):
            with self.subTest(role=role, place=place, ending=ending):
                fx = Fixture(self)
                fx.out = fx.root / "job/reports/answer.md"
                fx.env["OUT"] = str(fx.out)
                fx.out.parent.mkdir(parents=True)
                other, ready = fx.root / "other", fx.root / "ready"
                other.mkdir()
                (other / fx.out.name).write_text("precious")
                (other / "answer.log").write_text("not for the launcher")
                fx.agent(f"""
                    import signal
                    if evidence:
                        (evidence / "proof").write_text("proof")
                    folder = pathlib.Path({str(fx.out.parent if place != "above" else fx.out.parent.parent)!r})
                    folder.rename(folder.with_name("renamed"))
                    folder.symlink_to("renamed" if {place!r} == "renamed" else {str(other)!r})
                    seen = pathlib.Path({str(fx.root / "seen")!r})
                    if {place!r} == "renamed":
                        seen.write_bytes((folder / {fx.out.name!r}).read_bytes())
                    pathlib.Path({str(ready)!r}).touch()
                    if {ending!r} != "exit":
                        signal.pause()
                """)
                process = fx.spawn([sys.executable, RUN, *fx.launch_args(
                    role, "codex", ("--timeout", "2") if ending == "timeout" else ())])
                if ending == "stop":
                    self.eventually(ready.exists, "the agent never replaced the folder")
                    process.terminate()
                _, stderr = process.communicate(timeout=20)
                self.assertEqual({path.name: path.read_text() for path in other.iterdir()},
                                 {fx.out.name: "precious", "answer.log": "not for the launcher"})
                self.assertNotIn("not for the launcher", stderr)
                if place == "renamed":
                    self.assertEqual((fx.root / "job/renamed" / fx.out.name).read_bytes(),
                                     (fx.root / "seen").read_bytes())
                self.assertEqual(process.returncode, 143 if ending == "stop" else 1, stderr)
                self.assertIn("cannot save answer", stderr)
                kept = re.search(r"answer left in (\S+)", stderr)
                self.assertIsNotNone(kept, stderr)
                self.assertEqual((Path(kept[1]) / "answer").read_bytes(), ANSWER)

    def test_SCOPE_R2_a_results_folder_made_anew_still_receives_the_answer(self):
        fx = Fixture(self)
        fx.agent(f"""
            import shutil
            results = pathlib.Path({str(fx.out.parent)!r})
            shutil.rmtree(results)
            results.mkdir()
        """)
        self.status(fx.launch(role="builder"), 0)
        self.assertEqual(header_and_body(fx.out)[1], ANSWER)


if __name__ == "__main__":
    unittest.main()
