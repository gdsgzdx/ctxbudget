import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from ctxbudget import estimate_tokens

SCRIPT = Path(__file__).parent / "ctxbudget.py"
EXAMPLES = Path(__file__).parent / "examples"


class CtxBudgetTests(unittest.TestCase):
    def test_token_estimation_ascii_and_cjk(self) -> None:
        self.assertEqual(estimate_tokens("a" * 400), 100)
        self.assertGreater(estimate_tokens("中文上下文预算测试" * 10), 40)

    def test_missing_path_exits_2_instead_of_silent_zero(self) -> None:
        res = subprocess.run(
            [sys.executable, str(SCRIPT), "does-not-exist-dir"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(res.returncode, 2)
        self.assertIn("target path not found", res.stderr)

    def test_respects_gitignore_and_follow_links(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / ".gitignore").write_text("ignored_dir/\n", encoding="utf-8")
            (root / "ignored_dir").mkdir()
            (root / "ignored_dir" / "AGENTS.md").write_text("x" * 30000, encoding="utf-8")
            (root / "AGENTS.md").write_text("Read [guide](docs/guide.md).\n", encoding="utf-8")
            (root / "docs").mkdir()
            (root / "docs" / "guide.md").write_text("word " * 1200, encoding="utf-8")

            base = subprocess.run(
                [sys.executable, str(SCRIPT), str(root), "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(base.returncode, 0, base.stdout + base.stderr)
            base_data = json.loads(base.stdout)
            self.assertEqual([f["file"] for f in base_data["files"]], ["AGENTS.md"])

            linked = subprocess.run(
                [sys.executable, str(SCRIPT), str(root), "--follow-links", "--max-file", "1000", "--json"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(linked.returncode, 1)
            linked_data = json.loads(linked.stdout)
            names = {f["file"] for f in linked_data["files"]}
            self.assertEqual(names, {"AGENTS.md", "docs/guide.md"})

    def test_examples_bloated_and_lean(self) -> None:
        bloated = subprocess.run(
            [sys.executable, str(SCRIPT), str(EXAMPLES / "bloated-repo"), "--color", "always"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(bloated.returncode, 1)
        self.assertIn("\x1b[31m", bloated.stdout)
        self.assertIn("OVER", bloated.stdout)

        lean = subprocess.run(
            [sys.executable, str(SCRIPT), str(EXAMPLES / "lean-repo"), "--color", "never"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(lean.returncode, 0, lean.stdout + lean.stderr)
        self.assertNotIn("\x1b[", lean.stdout)
        self.assertIn("OK", lean.stdout)


if __name__ == "__main__":
    unittest.main()
