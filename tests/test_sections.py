"""Long-term migration and cold start. No external fixtures or connections."""
from pathlib import Path
import tempfile
import unittest
import json
import hashlib
from test_project_memory import run_cli


class SectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "历史 试验"
        self.root.mkdir()
        self.mem = self.root / ".project-memory"
        self.sections = dict(background="BACKGROUND.md", plan="PLAN.md",
                             results="EVIDENCE.md", decisions="DECISIONS.md")

    def call(self, action, *args, code=0):
        p = run_cli(action, "--root", self.root, *args)
        self.assertEqual(p.returncode, code, p.stdout + p.stderr)
        return p.stdout

    def save(self, data, expected=None, code=0):
        token = expected or self.call("token").strip()
        puts = []
        for i, (name, body) in enumerate(data.items()):
            src = self.base / f"part{i}.md"
            src.write_bytes(body.encode())
            puts.extend(["--put", f"{name}={src}"])
        return self.call("save", "--strict", "--expect", token, *puts, code=code)

    def test_legacy_merge_and_cold_start(self):
        old = {"LATEST": "短报", "MEMORY.md": "原始记录", "EVIDENCE.md": "老试验 0-10 s\r\n"}
        self.save(old)
        before = self.call("token")
        out = self.base / "草稿"
        self.call("draft", "--mode", "structure", "--research", "--out", out)
        self.assertEqual(self.call("token"), before)
        self.assertEqual((out / "evidence.md").read_bytes(), old["EVIDENCE.md"].encode())
        self.assertFalse((out / "latest.md").exists())
        self.assertTrue((out / "runs.md").exists())
        data = {file: "试验甲 " + sec for sec, file in self.sections.items()}
        data["EVIDENCE.md"] = old["EVIDENCE.md"] + data["EVIDENCE.md"]
        self.save(data, before.strip())
        self.call("check")
        self.save({"LATEST": "次日完全换了主题"})
        self.call("check")
        self.assertIn("0-10 s", self.call("recall", "--query", "老试验"))
        for sec, name in self.sections.items():
            result = self.call("recall", "--query", "试验甲", "--section", sec)
            self.assertIn("试验甲 "+sec, result)
            self.assertEqual(result.count("试验甲 "), 1)
            self.assertIn(name, self.call("recall", "--query", "试验甲"))
        self.assertEqual((self.mem / "MEMORY.md").read_text(encoding="utf8"), old["MEMORY.md"])

    def test_new_project_and_reused_drafts(self):
        d = self.base / "init"
        self.call("draft", "--out", d)
        for filename in self.sections.values():
            self.assertTrue((d / filename.lower()).is_file())
        (d / "plan.md").write_bytes(b"owner data")
        self.call("draft", "--out", d, code=3)
        self.assertEqual((d / "plan.md").read_bytes(), b"owner data")

    def test_conflict_drift_and_secret(self):
        self.save({"LATEST":"ok","PLAN.md":"plan"})
        token = self.call("token").strip()
        (self.mem/"PLAN.md").write_bytes(b"changed")
        self.assertIn("PLAN.md", self.call("check", code=1))
        self.save({"PLAN.md":"stale"}, token, code=4)
        self.save({"BACKGROUND.md":"key=sk-1234567890abcdef"}, code=5)
        self.assertFalse((self.mem / "BACKGROUND.md").exists())
        self.assertIn("MISSING DECISIONS.md", self.call("audit", code=1))

    def test_rollback_section(self):
        self.save({"LATEST":"ok","DECISIONS.md":"original"})
        path = self.mem/"DECISIONS.md"
        stamp = "20261220T120000000000Z"
        backup = self.mem/"backups"/stamp
        backup.mkdir(parents=True)
        (backup / path.name).write_bytes(path.read_bytes())
        path.write_bytes(b"interrupted")
        record = {"stamp": stamp, "targets": {path.name: [hashlib.sha256(s).hexdigest()
                  for s in (b"original", b"interrupted")]}}
        (self.mem/"COMMIT_PENDING").write_text(json.dumps(record), encoding="utf8")
        self.call("rollback")
        self.assertEqual(path.read_bytes(), b"original")
        self.call("check")


    def test_handoff_and_lane(self):
        self.save({"LATEST":"first","handoffs/INDEX.md":"a\r\n","PLAN.md":"保留规划"})
        out = self.base / "update"
        status = self.call("draft", "--mode", "handoff", "--out", out, "--lane", "work")
        self.assertEqual((out / "index.md").read_bytes(), b"a\r\n")
        self.assertIn("--lane work", status)
        self.assertIn("handoffs/INDEX.md=", status)
        self.assertFalse((out / "plan.md").exists())
        self.assertEqual((self.mem / "PLAN.md").read_text(encoding="utf8"), "保留规划")
