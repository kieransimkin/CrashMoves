import json
import os
import subprocess
import sys
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from crashmoves.report import attribution, evidence, notify, public, gpu


class Diagnostics(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        self.base = Path(self.scratch.name)
        self.env = dict(
            os.environ,
            CRASHMOVES_HOME=str(self.base / "reports"),
            CODEX_THREAD_ID="private-id",
        )
        for name in ("POTBOT_TASK_ID", "POTBOT_JOB_ID", "CLAUDE_CODE_SESSION_ID"):
            self.env.pop(name, None)

    def invoke(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "crashmoves.cli", *map(str, args)],
            env=self.env,
            text=True,
            capture_output=True,
            timeout=60,
        )

    def test_trace_group_and_privacy(self):
        file = self.base / "secret job.py"
        file.write_text("def inner(): raise ValueError('secret text')\ninner()\n")
        for _ in range(2):
            result = self.invoke("run", file)
            self.assertEqual(result.returncode, 1, result.stderr)
        groups = json.loads(self.invoke("groups").stdout)
        self.assertEqual(list(groups.values()), [2])
        report = next(self.base.glob("reports/*/report.json"))
        r = json.loads(report.read_text())
        self.assertEqual(r["job"], "private-id")
        self.assertEqual(r["kind"], "python-exception")
        self.assertNotIn("secret text", report.with_name("trace.txt").read_text())
        data = self.invoke("export", report).stdout
        self.assertNotIn("private", data)
        self.assertNotIn("secret", data)
        self.assertIn("python-exception", data)

    def test_status(self):
        script = self.base / "status.py"
        script.write_text("import sys;sys.exit(int(sys.argv[1]))")
        for status in (0, 7):
            result = self.invoke("run", script, status)
            self.assertEqual(result.returncode, status, result.stderr)

    def test_sources(self):
        for k, agent in (
            ("POTBOT_JOB_ID", "potbot"),
            ("CLAUDE_CODE_SESSION_ID", "claude-code"),
            ("CODEX_THREAD_ID", "codex"),
        ):
            self.assertEqual(attribution({k: "abc"}), dict(agent=agent, job="abc"))
        self.assertEqual(attribution({})["agent"], "python")
        self.assertEqual(attribution({}, "host", "123")["job"], "123")

    def test_aslr_and_handled_exception(self):
        trace = "Native x64 first-chance exception 0xc0000005\n  #00 0xabc probe.dll+0x10 (PE 12345678 size 123) function RVA 0x10 leaf\n"
        a = evidence(trace, 0)
        self.assertEqual(a["kind"], "observed-only")
        self.assertEqual(a["native"][0]["frames"][0]["export"], "leaf")
        self.assertEqual(
            a["fingerprint"], evidence(trace.replace("abc", "def"), 0)["fingerprint"]
        )
        self.assertEqual(evidence(trace, 0xC0000005)["kind"], "native-exit")
        self.assertNotEqual(
            a["fingerprint"], evidence(trace.replace("0x10", "0x11"), 0)["fingerprint"]
        )

    def test_notification(self):
        r = dict(
            evidence("private", 1), platform=sys.platform, exit_code=1, job="private-id"
        )
        sent = []
        signal = SimpleNamespace(wait=lambda t: True)
        service = SimpleNamespace(cue_interested=signal)
        moves = SimpleNamespace(ensure_service=lambda **kw: service)
        cues = SimpleNamespace(
            publish_cue=lambda **kw: sent.append(kw) or True, flush_cues=lambda t: True
        )
        with patch.dict(
            sys.modules, {"danceflow_vibeflow": SimpleNamespace(moves=moves, cues=cues)}
        ):
            self.assertEqual(notify(r), "submitted")
            self.assertEqual(sent[0]["details"], public(r))
            signal.wait = lambda t: False
            self.assertEqual(notify(r, 0), "no-subscriber")
        self.assertNotIn("private", json.dumps(sent))

    def test_new_driver(self):
        with (
            patch("shutil.which", return_value="/gpu"),
            patch.object(Path, "is_file", return_value=True),
            patch(
                "subprocess.check_output",
                side_effect=["Model X, 123, 10, 20\n", "CUDA UMD Version: 13.5"],
            ),
        ):
            self.assertEqual(gpu()["driver_cuda_max"], "13.5")

    def test_gpu(self):
        with (
            patch("shutil.which", return_value="/gpu"),
            patch.object(Path, "is_file", return_value=True),
            patch(
                "subprocess.check_output",
                side_effect=["Model X, 123, 10, 20\n", "CUDA Version: 12.3"],
            ),
        ):
            self.assertEqual(gpu()["devices"][0]["used_mib"], 10)

    @unittest.skipUnless(sys.platform == "win32", "Windows x64")
    def test_native(self):
        dll = os.environ.get("CRASHMOVES_PROBE")
        if not dll:
            self.skipTest("Run scripts/verify.py for compiled probe")
        script = self.base / "probe.py"
        script.write_text(
            "import ctypes,os\ndef outer(): assert ctypes.WinDLL(os.environ['CRASHMOVES_PROBE']).probe_outer()==42\nouter()\n"
        )
        result = self.invoke("run", script)
        self.assertEqual(result.returncode, 0, result.stderr)
        path = next(self.base.glob("reports/*/report.json"))
        r = json.loads(path.read_text())
        self.assertEqual(r["kind"], "observed-only")
        names = [row["export"] for row in r["native"][0]["frames"]]
        self.assertLess(names.index("probe_leaf"), names.index("probe_outer"))
        self.assertIn("in outer", path.with_name("trace.txt").read_text())
