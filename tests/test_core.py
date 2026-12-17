import sys
import tempfile
import unittest
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from memory_folder_checkup.core import check, estimate_tokens  # noqa: E402


def write(root: Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


class EstimateTokensTest(unittest.TestCase):
    def test_japanese_not_undercounted(self):
        tokens, cjk = estimate_tokens("あ" * 100)
        self.assertEqual(cjk, 100)
        self.assertEqual(tokens, 100)

    def test_ascii_quarter(self):
        tokens, cjk = estimate_tokens("a" * 100)
        self.assertEqual((tokens, cjk), (25, 0))


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def checks(self, report):
        return {f.check for f in report.findings}

    def test_index_over_limit(self):
        write(self.root, "MEMORY.md", "\n".join(f"- entry {i}" for i in range(250)))
        report = check(self.root, index_line_limit=200)
        self.assertIn("index-over-limit", self.checks(report))

    def test_broken_reference(self):
        write(self.root, "MEMORY.md", "- [gone](missing-topic.md)\n- see `also-gone.md`\n")
        write(self.root, "present.md", "hello\n")
        report = check(self.root)
        broken = [f for f in report.findings if f.check == "broken-reference"]
        self.assertEqual(len(broken), 2)

    def test_existing_reference_ok(self):
        write(self.root, "MEMORY.md", "- [ok](topic.md)\n")
        write(self.root, "topic.md", "content\n")
        report = check(self.root)
        self.assertNotIn("broken-reference", self.checks(report))

    def test_duplicate_line_across_files(self):
        line = "The deploy window is every Tuesday at 10:00 JST sharp."
        write(self.root, "a.md", line + "\n")
        write(self.root, "b.md", "intro\n" + line + "\n")
        report = check(self.root)
        self.assertIn("duplicate-line", self.checks(report))

    def test_duplicate_frontmatter_name(self):
        fm = "---\nname: deploy-rules\ndescription: x\n---\nbody\n"
        write(self.root, "a.md", fm)
        write(self.root, "b.md", fm.replace("body", "other"))
        report = check(self.root)
        self.assertIn("duplicate-name", self.checks(report))

    def test_stale_dates(self):
        write(self.root, "MEMORY.md", "- decided on 2024-01-15, still current?\n")
        report = check(self.root, stale_days=180, today=date(2026, 12, 16))
        self.assertIn("stale-dates", self.checks(report))

    def test_format_detection_openclaw(self):
        write(self.root, "MEMORY.md", "# memory\n")
        write(self.root, "memory/2026-12-01.md", "daily log\n")
        report = check(self.root)
        self.assertIn("openclaw", report.format_hint)

    def test_format_detection_claude_code(self):
        write(self.root, "MEMORY.md", "# index\n- [t](t.md)\n")
        write(self.root, "t.md", "---\nname: t\ndescription: d\n---\nbody\n")
        report = check(self.root)
        self.assertIn("claude-code", report.format_hint)

    def test_read_only(self):
        write(self.root, "MEMORY.md", "# index\n")
        before = sorted(p.name for p in self.root.rglob("*"))
        check(self.root)
        after = sorted(p.name for p in self.root.rglob("*"))
        self.assertEqual(before, after)


if __name__ == "__main__":
    unittest.main()
