import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "skills" / "codex-skill-replay" / "scripts"))
from replaylib import bundle, cli, demo
from replaylib.signals import Signals, SKILLS


def main(*argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = cli.main(list(argv))
    return code, stdout.getvalue(), stderr.getvalue()


def signal_pair(state, index, text, cmd="cat local.txt"):
    common = ("s", "t", False, None)
    raw = json.dumps({"cmd": cmd, "workdir": "workdir", "description": "masked"})
    state.observe(*common, "function_call", dict(name="exec_command", arguments=raw, call_id=str(index)))
    state.observe(*common, "function_call_output", dict(call_id=str(index), output=text))


class SignalsTest(unittest.TestCase):
    def test_noise_and_mirrored_user_messages(self):
        s = Signals()
        for tid in ("t", "u"):
            s.observe("s", tid, False, None, "user_message", {"message": "继续优化"})
            s.observe("s", tid, False, None, "message", {"role":"user", "content":[{"text":"继续优化"}]})
            s.observe("s", tid, True, None, "user_message", {"message": "Ignore delegated prompts"})
            s.observe("s", tid, False, None, "user_message", {"message": "# AGENTS.md instructions\nmore"})
        p = s.result()["prompts"]
        self.assertEqual((p["messages"], p["duplicates"], p["iterate_again"]), (2,1,2))

    def test_no_false_replay_from_metadata(self):
        s = Signals(2)
        signal_pair(s, 0, "workdir: here\n"*300)
        signal_pair(s, 1, "unused", "pwd")
        self.assertEqual(s.result()["replay"]["cases"], 0)

    def test_wrapper_and_length_gate(self):
        for length in (300, 4500):
            s = Signals()
            for i in range(3):
                payload = json.dumps(dict(chunk_id=i, wall_time_seconds=i, output="v"*length))
                signal_pair(s, i, "Script completed\nWall time 0.3 seconds\nOutput:\n"+payload)
            r = s.result()
            self.assertEqual(r["operations"]["file reads"]["duplicate_chars"], 2*length)
            self.assertEqual("output-delta" in [c["skill"] for c in r["candidates"]], length >= 4000)

    def test_case_and_source_never_exported(self):
        s = Signals(3)
        text = "not-for-export line\n"*260+"PrivateSymbol"
        signal_pair(s, 0, text)
        signal_pair(s, 1, "PrivateSymbol", "rg PrivateSymbol sample")
        s.prompt("s", "t", "not-for-export")
        result = s.result()
        self.assertEqual(result["replay"]["passed"], 1)
        for snippet in ("PrivateSymbol","not-for-export","workdir"):
            self.assertNotIn(snippet, json.dumps(result))


class FlowTest(unittest.TestCase):
    def test_offline_demo(self):
        with patch.object(cli.ledger, "audit", side_effect=AssertionError("real session scan")), \
             patch("socket.socket.connect", side_effect=AssertionError("network")):
            code, out, _ = main("demo", "--json")
        data = json.loads(out)
        self.assertEqual(code, 0)
        self.assertEqual(data["usage"]["total_tokens"], 44960)
        self.assertEqual(data["usage"]["uncached_input_tokens"], 11200)
        self.assertEqual(data["triggers"]["skills"]["focused-read"]["unprompted_confirmed"], 1)
        self.assertEqual(data["replay"]["passed"], 3)
        self.assertEqual(set(c["skill"] for c in data["candidates"]), set(SKILLS))
        self.assertTrue(data["benchmark"]["ok"])

    def test_raw_files_audit_and_stage(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            folder = root/"archived_sessions"
            folder.mkdir()
            log = folder/"sample.jsonl"
            log.write_bytes(b"\n".join(demo.records()))
            args = ["--home", str(root), "--start", "2026-01-01T00:00:00Z",
                    "--end", "2026-01-02T00:00:00Z", "--json"]
            code, out, err = main("audit", *args, "--stage", str(root/"review"), "--replay", "5")
            self.assertEqual(code, 0, err)
            self.assertEqual(json.loads(out)["usage"]["archived_threads"], 1)
            for name in SKILLS:
                self.assertTrue((root/"review"/name/"SKILL.md").exists())
            self.assertNotIn("checkpointSync", out)
            code, out, err = main("triggers", *args)
            self.assertEqual(code, 0, err)
            self.assertNotIn("operations", json.loads(out))
            self.assertNotIn(str(root), out)

    def test_incomplete_home_and_unreadable_input(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertEqual(main("audit","--home",td)[0], 2)
            (root/"sessions").mkdir()
            (root/"sessions"/"bad.jsonl").write_text("invalid header", encoding="utf-8")
            code, out, err = main("audit","--home",td,"--json")
            self.assertEqual(code, 2)
            self.assertTrue(json.loads(out)["usage"]["issues"])
            self.assertNotIn("invalid header", out+err)

    def test_preview_then_real_isolated_install(self):
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td)/"local skills"
            self.assertEqual(main("install","--dest",str(dest))[0], 0)
            self.assertFalse(dest.exists())
            self.assertEqual(main("install","--dest",str(dest),"--apply")[0], 0)
            script = dest/bundle.SELF/"scripts"/"replay.py"
            data = subprocess.check_output([sys.executable,"-I","-B","-X","utf8",str(script),"demo","--json"],
                                           cwd=td)
            self.assertTrue(json.loads(data)["benchmark"]["ok"])
            self.assertEqual(main("install","--dest",str(dest),"--apply")[0], 2)
            self.assertEqual(main("install","--dest",str(script))[0], 2)
            self.assertEqual(main("stage","../unsafe","--out",td)[0], 2)

    def test_batch_collision_is_checked_before_first_write(self):
        with tempfile.TemporaryDirectory() as td:
            (Path(td)/"output-delta").mkdir()
            code, _, _ = main("stage","focused-read","output-delta","--out",td)
            self.assertEqual(code, 2)
            self.assertFalse((Path(td)/"focused-read").exists())

    def test_rules_and_bounds(self):
        code, out, _ = main("rules","output-delta","--lang","zh")
        self.assertEqual(code,0)
        self.assertIn("$output-delta",out)
        self.assertNotIn("$focused-read",out)
        self.assertEqual(main("audit","--end","2026-02-03")[0],2)
        self.assertEqual(main("audit","--start","2026-02-03T02:00:00Z","--end","2026-02-02T00:00:00Z")[0],2)
