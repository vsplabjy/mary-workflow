"""Default local-record ignore policy checked against real Git and active entrypoints."""
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
import mw_cluster as cluster
import mw_experiment as experiment
from mw_paper import create_paper
from mw_runtime import ensure_workflow_gitignore


class WorkflowGitignoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.project = Path(self.temp.name)
        self.git("init", "-q")

    def tearDown(self):
        self.temp.cleanup()

    def git(self, *args):
        return subprocess.run(["git", *args], cwd=self.project, capture_output=True, check=True)

    def ignored(self, path):
        return subprocess.run(["git", "check-ignore", "-q", path], cwd=self.project).returncode == 0

    def test_runtime_cluster_experiment_and_paper_keep_records_ignored(self):
        existing = b"# custom\r\ncache/\r\n"
        target = self.project / ".gitignore"
        target.write_bytes(existing)

        self.assertTrue(ensure_workflow_gitignore(self.project))
        first = target.read_bytes()
        self.assertTrue(first.startswith(existing))
        self.assertFalse(ensure_workflow_gitignore(self.project))
        self.assertEqual(target.read_bytes(), first)

        cluster.init_config(self.project, nodes=["genesis"])
        self.assertTrue((self.project / ".mary-workflow/cluster.json").is_file())

        if sys.platform.startswith("linux"):
            res = experiment.start_run(self.project, [sys.executable, "-c", "print('ok')"])
            deadline = time.monotonic() + 5
            while experiment.status(self.project, res["run_id"])["execution_status"] not in experiment.TERMINAL and time.monotonic() < deadline:
                time.sleep(0.02)

        create_paper(self.project, source_locator="https://arxiv.org/abs/2401.12345",
                     source_fingerprint="a" * 64)

        # Only .gitignore should be visible to git status.
        self.assertEqual(self.git("status", "--porcelain").stdout, b"?? .gitignore\n")

        for path in (
            ".mary-workflow/cluster.json",
            ".mary-workflow/cluster/runs/r1.json",
            ".mary-workflow/experiments/20260214T090000-ab12cd34/run.json",
            ".mary-workflow/handoff.md",
            ".mary-workflow-worker/task/notes.md",
            ".mary-research/reading-profile.md",
            ".mary-research/papers/demo/paper-state.json",
            ".vspi/settings.json",
            "cache/a",
        ):
            self.assertTrue(self.ignored(path), path)

        for path in (
            "config.yaml",
            "src/hash.json",
            "openspec/specs/example/spec.md",
            "docs/result.md",
            "reports/index.html",
            "outputs/metrics.json",
            "index.html",
        ):
            self.assertFalse(self.ignored(path), path)

    def test_preserves_bytes_mode_and_index_and_repairs_missing_rule(self):
        target = self.project / ".gitignore"
        target.write_bytes(b"# legacy \xff\n/.mary-workflow/")
        target.chmod(0o640)
        tracked = self.project / ".mary-workflow/handoff.md"
        tracked.parent.mkdir()
        tracked.write_text("tracked handoff\n", encoding="utf-8")
        self.git("add", "-f", ".mary-workflow/handoff.md")
        before = self.git("ls-files", "--stage").stdout
        self.assertTrue(ensure_workflow_gitignore(self.project))
        self.assertTrue(target.read_bytes().startswith(b"# legacy \xff\n/.mary-workflow/\n"))
        self.assertEqual(target.stat().st_mode & 0o777, 0o640)
        self.assertEqual(self.git("ls-files", "--stage").stdout, before)
        self.assertFalse(ensure_workflow_gitignore(self.project))
        target.write_bytes(target.read_bytes().replace(b"/.mary-research/\n", b""))
        self.assertTrue(ensure_workflow_gitignore(self.project))
        self.assertTrue(self.ignored(".mary-research/hash.json"))

    def test_symlink_is_not_replaced_or_followed(self):
        external = self.project / "external.ignore"
        external.write_text("keep\n", encoding="utf-8")
        (self.project / ".gitignore").symlink_to(external)
        with self.assertRaisesRegex(ValueError, "symlinked"):
            ensure_workflow_gitignore(self.project)
        self.assertEqual(external.read_text(encoding="utf-8"), "keep\n")
        self.assertTrue((self.project / ".gitignore").is_symlink())


if __name__ == "__main__":
    unittest.main()
