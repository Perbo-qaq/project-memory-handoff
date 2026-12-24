"""Exercise serial handoffs using real CLI processes and synthetic workspaces."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from test_project_memory import VERIFY, run_cli


class RelayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.root = self.base / "共享 work"
        self.root.mkdir()
        self.mem = self.root / ".project-memory"
        self.note = self.base / "draft.md"
        self.note.write_bytes("初版\n".encode())
        self.latest = self.mem / "handoffs" / "LATEST.md"
        self.index = self.latest.with_name("INDEX.md")
        self.state = self.mem / "state.json"
        self.queue = self.mem / "RELAY.json"
        self.call("save", "--expect", self.token(), "--put", f"LATEST={self.note}",
                  "--put", f"handoffs/INDEX.md={self.note}")

    def call(self, *args, code=0):
        p = run_cli(*args, "--root", self.root)
        self.assertEqual(p.returncode, code, p.stderr + p.stdout)
        return p.stdout

    def token(self):
        return self.call("token").strip()

    def hop(self, op, *args, code=0):
        return self.call("relay", op, "--expect", self.token(), *args, code=code)

    def start(self):
        self.hop("start", "--order", "设计,build,review", "--task", "只改测试")

    def claim(self, agent, op="claim"):
        reply = self.hop(op, "--agent", agent)
        self.assertEqual(reply.split("TOKEN ")[1].strip(), self.token())
        return reply.split("TICKET ")[1].split()[0]

    def finish(self, agent, ticket, *args, code=0):
        return self.hop("pass", "--agent", agent, "--ticket", ticket, "--result", agent + "完成",
                        "--evidence", "report.md line 7", *args, code=code)

    def test_sequence_and_receipts(self):
        before = self.index.read_bytes()
        self.start()
        for i, agent in enumerate(("设计", "build", "review")):
            ticket = self.claim(agent)
            self.assertNotIn(ticket, self.call("relay", "status"))
            self.assertNotIn(ticket, self.queue.read_text("utf8"))
            self.hop("claim", "--agent", agent, code=4)
            (self.root / "report.md").write_text(str(i), encoding="utf8")
            next_args = ("--next", "核实上一步") if i != 2 else ()
            self.finish(agent, ticket, *next_args, "--put", f"EVIDENCE.md={self.note}")
            self.call("check")
            q = json.loads(self.queue.read_bytes())
            self.assertEqual(q["phase"], "DONE" if i == 2 else "READY")
            self.assertEqual(self.latest.read_bytes(), self.latest.with_name(q["last"]).read_bytes())
            self.assertIn(q["last"], self.index.read_text("utf8"))
            self.assertTrue(self.index.read_bytes().startswith(before))
            self.assertEqual((self.mem / "EVIDENCE.md").read_bytes(), self.note.read_bytes())
            self.finish(agent, ticket, *next_args, code=4)
        self.assertEqual(len(list(self.latest.parent.glob("*_relay_*.md"))), 3)
        self.assertIn("report.md line 7", self.call("recall", "--query", "report.md"))
        self.call("save", "--expect", self.token(), "--put", f"LATEST={self.note}")
        self.start()

    def test_no_bypass_or_early_pass(self):
        old = self.token()
        self.start()
        self.call("relay", "claim", "--agent", "设计", "--expect", old, code=4)
        self.hop("claim", "--agent", "review", code=4)
        self.hop("start", "--order", "x,y", "--task", "overlap", code=4)
        for lane in ("-", "elsewhere"):
            tok = self.call("token", "--lane", lane).strip()
            self.call("save", "--lane", lane, "--expect", tok, "--put", f"LATEST={self.note}", code=4)
        ticket = self.claim("设计")
        self.finish("设计", ticket, code=3)
        self.finish("设计", ticket, "--next", "go", "--put", f"LATEST={self.note}", code=3)
        self.finish("设计", ticket, "--next", "sk-" + "x"*28, code=5)
        self.assertEqual(self.latest.read_bytes(), self.note.read_bytes())
        self.assertEqual(json.loads(self.queue.read_bytes())["phase"], "RUNNING")

    def test_block_resume_cancel_preserve_drift(self):
        self.start()
        old = self.claim("设计")
        original = self.state.read_bytes()
        (self.root / "edited.txt").touch()
        self.hop("block", "--agent", "设计", "--reason", "interrupted")
        self.hop("claim", "--agent", "build", code=4)
        self.hop("resume", "--agent", "build", code=4)
        ticket = self.claim("设计", "resume")
        self.assertNotEqual(ticket, old)
        self.finish("设计", old, "--next", "go", code=4)
        self.hop("cancel", "--reason", "stopped")
        self.assertEqual(self.state.read_bytes(), original)
        self.call("check", code=1)
        self.assertEqual(json.loads(self.queue.read_bytes())["phase"], "CANCELLED")

    def test_unexpected_changes_before_next_claim(self):
        self.start()
        self.finish("设计", self.claim("设计"), "--next", "edit")
        original = self.state.read_bytes()
        (self.root / "unexpected").touch()
        self.hop("claim", "--agent", "build", code=1)
        self.assertEqual(self.state.read_bytes(), original)
        self.assertEqual(json.loads(self.queue.read_bytes())["phase"], "READY")

    def test_one_winner(self):
        self.start()
        args = [sys.executable, "-I", "-B", "-X", "utf8", VERIFY, "relay", "claim",
                "--root", self.root, "--agent", "设计", "--expect", self.token()]
        jobs = [subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE) for _ in range(3)]
        logs = [p.communicate(timeout=30) for p in jobs]
        self.assertEqual(sorted(p.returncode for p in jobs), [0,4,4], logs)
        self.assertEqual(sum(b"TICKET " in out for out, _ in logs), 1)

    def test_interrupted_publish(self):
        self.start()
        ticket = self.claim("设计")
        before = [self.latest.read_bytes(), self.queue.read_bytes(), self.index.read_bytes(), self.state.read_bytes()]
        code = """
import sys,os,runpy
sys.argv=sys.argv[1:]
v=runpy.run_path(sys.argv[0])
orig=v['atomic']
def crash(p,*args):
    if p.name=='state.json' and p.parent.name=='.project-memory':
        os._exit(71)
    orig(p,*args)
v['main'].__globals__['atomic']=crash
v['main']()
"""
        p = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", "-c", code, VERIFY,
                            "relay", "pass", "--agent", "设计", "--ticket", ticket,
                            "--root", self.root, "--expect", self.token(), "--result", "ready",
                            "--next", "build", "--evidence", "fixture"])
        self.assertEqual(p.returncode, 71)
        self.call("relay", "status", code=4)
        self.call("rollback")
        self.assertEqual(before, [self.latest.read_bytes(), self.queue.read_bytes(),
                                  self.index.read_bytes(), self.state.read_bytes()])
        self.assertFalse(list(self.latest.parent.glob("*_relay_*.md")))
        self.finish("设计", ticket, "--next", "build")

    def test_status_read_only_and_bad_inputs(self):
        before = self.token()
        self.assertIn("RELAY NONE", self.call("relay", "status"))
        self.hop("start", "--order", "same,same", "--task", "job", code=3)
        self.hop("start", "--order", "a,b", "--task", "sk-" + "f"*20, code=5)
        self.assertFalse(self.queue.exists())
        self.assertEqual(before, self.token())
