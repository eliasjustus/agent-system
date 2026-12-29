"""Public CLI checks for task records that the open-state search cannot settle."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


class TaskDiscoveryTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.project = Path(temporary.name)
        self.tasks = self.project / "tasks"

    def record(self, name, contents):
        path = self.tasks / name / "task.md"
        path.parent.mkdir(parents=True)
        path.write_text(contents)
        return path

    def listing(self):
        result = subprocess.run(
            [sys.executable, str(Path(__file__).with_name("run.py")), "--open", self.project],
            capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout, result.stderr

    def test_running_and_stopped_both_need_inspection(self):
        heading = "# Task\n- State: running since yesterday\n"
        self.record("a", heading + "Latest output exists.\n")
        contents = heading + "Owner stopped the work.\nMaintenance followed.\n"
        stopped = self.record("b", contents)
        out, notes = self.listing()
        self.assertEqual(out, "")
        for name in ("a", "b"):
            self.assertIn(f"tasks/{name}/task.md:2", notes)
        self.assertIn("stops", notes)
        self.assertNotIn("No open tasks", notes)
        self.assertNotIn("yesterday", notes)
        self.assertEqual(stopped.read_text(), contents)

    def test_missing_empty_and_unfamiliar_without_printing_notes(self):
        self.record("empty", "- State: \t\n")
        self.record("missing", "- Next: confidential\n")
        self.record("t-20000101-old", "- State: planned confidential\n")
        self.record("odd\nname", "- State: confidential \x1b[2J\n")
        self.record("done", "- State: done, last week\n")
        self.record("closed", "- State: closed (delivered)\n")
        self.record(".hidden", "- State: planned\n")
        out, notes = self.listing()
        self.assertEqual(out, "")
        for text in ("empty/task.md:1: empty State", "missing/task.md: missing State",
                     "old/task.md:1: unrecognized State", r"odd\nname"):
            self.assertIn(text, notes)
        for text in ("done/", "closed/", "hidden/", "confidential", "odd\nname", "\x1b"):
            self.assertNotIn(text, notes)

    def test_preserve_legacy_matches_and_warn_in_either_order(self):
        self.record("a", "- State: activeish\n")
        self.record("b", "- State: closed\n- State: awaiting decision\n")
        self.record("c", "- State: paused: later\n\n- State: closed\n")
        self.record("d", "- State: active\n")
        out, notes = self.listing()
        self.assertEqual(out.splitlines(), [
            "   ? d  tasks/a/task.md: activeish",
            "   ? d  tasks/b/task.md: awaiting decision",
            "   ? d  tasks/c/task.md: paused: later",
            "   ? d  tasks/d/task.md: active"])
        for name in ("a", "b", "c"):
            self.assertIn(f"tasks/{name}/task.md", notes)
        self.assertEqual(notes.count("multiple State lines"), 2)
        self.assertIn("tasks/a/task.md:1: unrecognized State", notes)
        self.assertNotIn("tasks/d/", notes)

    def test_ordinary_records_are_quiet(self):
        for state in ("active", "awaiting", "paused", "closed", "done", "completed", "delivered"):
            self.record(state, f"- State: {state} (details)\n")
        self.assertEqual(self.listing()[1], "")
