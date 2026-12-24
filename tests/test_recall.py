from test_project_memory import run_cli
from pathlib import Path
import tempfile
import unittest


class RecallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "研究 项目"
        self.mem = self.root / ".project-memory"
        (self.mem / "handoffs").mkdir(parents=True)
        (self.mem / "handoffs/LATEST.md").write_text("只记录新工作", encoding="utf8")

    def find(self, query):
        def snapshot():
            return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        before = snapshot()
        r = run_cli("recall", "--root", self.root, "--query", query)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(before, snapshot())
        return r.stdout

    def test_missing_index(self):
        (self.mem / "handoffs/20260101_090000_old.md").write_text("GCI 1.23% only first minute", encoding="utf8")
        old = self.root / "02_handoff_memory"
        old.mkdir()
        (old / "old.md").write_text("时间步敏感性 DT-a", encoding="utf8")
        out = self.find("无关性")
        self.assertIn("1.23% only first minute", out)
        self.assertIn("DT-a", out)

    def test_conflicting_evidence(self):
        (self.mem / "EVIDENCE.md").write_text("caseK v1 passed\ncaseK v2 failed", encoding="utf8")
        out = self.find("casek")
        self.assertIn("v1 passed", out)
        self.assertIn("v2 failed", out)
        self.assertIn("matching_lines 0", self.find("notpresent"))

    def test_reports(self):
        paths = {f".env/site-packages/gci/{i}.pdf": "" for i in range(20)}
        paths.update({f"archive/gci/{i}.md": "" for i in range(20)})
        paths["reports/Irrelevance/review.md"] = ""
        for key in paths:
            file = self.root / key
            file.parent.mkdir(parents=True, exist_ok=True)
            file.touch()
        draft = self.root.parent / "draft.md"
        draft.write_text("new topic", encoding="utf8")
        token = run_cli("token", "--root", self.root).stdout.strip()
        saved = run_cli("save", "--root", self.root, "--expect", token, "--put", f"LATEST={draft}")
        self.assertEqual(saved.returncode, 0, saved.stderr + saved.stdout)
        out = self.find("网格无关性")
        self.assertIn("reports/Irrelevance/review.md", out)
        self.assertNotIn("site-packages", out)

    def test_pending_save(self):
        (self.mem / "COMMIT_PENDING").touch()
        self.assertEqual(run_cli("recall","--root",self.root,"--query","old").returncode, 4)
