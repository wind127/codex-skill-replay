"""Synthetic events only. No private rollouts or live commands are required."""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "codex-skill-replay" / "scripts"))
from replaylib.triggers import TriggerAudit


FOCUS = "python3 -I ./focused-read/scripts/focus.py input --find key"
HIT = "命中 1 行\n5: example"
CHECK = '{"staged":1,"unstaged":0,"untracked":2,"upstream":"none"}'
DELTA = "UNCHANGED sha256=" + "a" * 64 + " chars=32 lines=2 source_exit=0"
NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


class TestTriggers(unittest.TestCase):
    def setUp(self):
        self.audit = TriggerAudit()

    def event(self, typ, sid="sid", turn="turn", sub=False, **payload):
        self.audit.observe(sid, turn, sub, NOW, typ, payload)

    def run_tool(self, command, output, cid="tool", cwd="", **context):
        self.event("function_call", name="exec_command", call_id=cid,
                   arguments=json.dumps({"cmd": command, "workdir": cwd}), **context)
        self.event("function_call_output", call_id=cid, output=output, **context)

    def row(self, name="focused-read"):
        return self.audit.result()["skills"][name]

    def test_rules_and_catalog_are_not_user_intent(self):
        self.event("task_started")
        self.event("message", role="developer", content=[{"text": "- focused-read (file: focused-read/SKILL.md)"}])
        self.event("message", role="user", content="# AGENTS.md instructions\nUse $focused-read")
        self.event("user_message", message="<INSTRUCTIONS>Use $focused-read</INSTRUCTIONS>")
        self.event("message", role="assistant", content="Using $focused-read")
        self.run_tool(FOCUS, HIT)
        self.assertEqual(self.row(), dict(listed=1, explicit=0, loaded=0, invoked=1, confirmed=1,
                                          unknown_confirmed=1, explicit_confirmed=0, unprompted_confirmed=0))

    def test_count_each_turn_once_even_with_mirrors_and_retries(self):
        for turn, prompt in (("t1", "使用$focused-read。"), ("t2", "focused-read and $focused-read-extra"),
                             ("t3", "Locate the line")):
            self.event("user_message", turn=turn, message=prompt)
            self.event("item_completed", turn=turn, item={"type": "UserMessage", "content": [{"text": prompt}]})
            self.run_tool(FOCUS, HIT, cid="first", turn=turn)
            self.run_tool(FOCUS, HIT, cid="second", turn=turn)
        self.event("task_started", turn="empty")
        self.assertEqual(self.audit.result()["turns"], 4)
        self.assertEqual(self.row()["confirmed"], 3)
        self.assertEqual(self.row()["explicit_confirmed"], 1)
        self.assertEqual(self.row()["unprompted_confirmed"], 2)
        self.assertEqual(self.row()["unknown_confirmed"], 0)

    def test_subagent_requests_have_unknown_user_intent(self):
        self.event("user_message", message="Use $focused-read", sub=True)
        self.run_tool(FOCUS, HIT, sub=True)
        self.assertEqual(self.row()["unknown_confirmed"], 1)
        self.assertEqual(self.row()["explicit"], 0)

    def test_windows_read_and_script(self):
        self.run_tool(r'Get-Content -Raw -LiteralPath "$HOME\.codex\skills\focused-read\SKILL.md"', "manual")
        self.run_tool(r'& "D:\Program Files\python.exe" -I -B -X utf8 "D:\My skills\focused-read\scripts\focus.py" f --lines 1-8',
                      "Process exited with code 0\nOutput:\n区间 6 行，已到文件末尾")
        self.assertEqual(self.row()["loaded"], 1)
        self.assertEqual(self.row()["confirmed"], 1)

    def test_posix_relative_and_directory(self):
        self.run_tool(["bash", "-lc", "cat assets/recipes/figure-evidence/SKILL.md"], "manual")
        self.run_tool("python3.12 scripts/evidence.py paper.md --index",
                      [{"type": "output_text", "text": "locations=4 omitted=1"}])
        self.run_tool("cat SKILL.md; py -3.11 scripts/check.py .", CHECK, cwd="/x/repo-finish-check")
        for skill in ("figure-evidence", "repo-finish-check"):
            self.assertEqual(self.row(skill)["loaded"], 1)
            self.assertEqual(self.row(skill)["confirmed"], 1)

    def test_exec_wrapper_and_nested_json(self):
        cmd = r'python "$HOME\skills\output-delta\scripts\delta.py" --file test.log'
        code = 'const r = await tools.exec_command({cmd:' + json.dumps(cmd) + '}); text(r)'
        self.event("custom_tool_call", call_id="j", name="exec", input=code)
        body = json.dumps(dict(exit_code=0, output=DELTA))
        self.event("custom_tool_call_output", call_id="j", output="Script completed\nOutput:\n" + body)
        self.assertEqual(self.row("output-delta")["confirmed"], 1)
        self.event("custom_tool_call", call_id="k", name="exec",
                   input=r'text(await tools.exec_command({cmd:String.raw`py .\figure-evidence\scripts\evidence.py p.md`}))')
        self.event("custom_tool_call_output", call_id="k",
                   output="图题=0 引用=1 方法=2 结果=2 omitted=0 clipped=0")
        self.assertEqual(self.row("figure-evidence")["confirmed"], 1)

    def test_wrong_call_session_turn_and_type(self):
        self.event("function_call", call_id="a", name="exec_command", arguments={"cmd": FOCUS})
        self.event("function_call_output", call_id="b", output=HIT)
        self.event("function_call_output", call_id="a", output=HIT, sid="other")
        self.event("function_call_output", call_id="a", output=HIT, turn="other")
        self.event("custom_tool_call_output", call_id="a", output=HIT)
        self.event("function_call_output", call_id="a", output=DELTA)
        self.run_tool(FOCUS, HIT, cid=None)
        self.assertEqual(self.row()["invoked"], 1)
        self.assertEqual(self.row()["confirmed"], 0)

    def test_failure_and_fingerprint(self):
        results = ["Exit code: 1\n" + HIT, "Process exited with code 2\nOutput:\n" + HIT,
                   {"output": HIT, "exit_code": 1}, json.dumps({"output": HIT, "metadata": {"exit_code": 2}}),
                   "Script failed\nOutput:\n" + HIT, "example: " + HIT, "无匹配"]
        for i, output in enumerate(results):
            self.run_tool(FOCUS, output, turn=str(i))
        self.assertEqual(self.row()["invoked"], len(results))
        self.assertEqual(self.row()["confirmed"], 0)
        command = "python output-delta/scripts/delta.py --file a"
        self.run_tool(command, DELTA.replace("source_exit=0", "source_exit=1"))
        self.run_tool(command, "a" * 64)
        self.run_tool(command, "CHANGED")
        self.assertEqual(self.row("output-delta")["confirmed"], 0)
        self.run_tool(command + " --fingerprint-only", "a" * 64)
        self.assertEqual(self.row("output-delta")["confirmed"], 1)

    def test_nested_read_failure_cannot_authorize_relative_call(self):
        self.run_tool("cat ./focused-read/SKILL.md",
                      "Script completed\nOutput:\n" + json.dumps({"exit_code": 1, "output": "missing"}))
        self.run_tool("python scripts/focus.py f --find test", HIT)
        self.assertEqual(self.row()["loaded"], 0)
        self.assertEqual(self.row()["invoked"], 0)
        self.run_tool("cat ./focused-read/SKILL.md", "guide")
        self.run_tool("cat ./focused-read/SKILL.md", "Exit code: 2")
        self.assertEqual(self.row()["loaded"], 1)

    def test_failed_wrapper_and_running_session(self):
        for result in ({"exit_code": 0, "output": "Process exited with code 1\n" + HIT},
                       {"exit_code": None, "session_id": 12, "output": HIT},
                       [{"type": "text", "text": HIT, "is_error": True}]):
            self.run_tool(FOCUS, result)
        self.assertEqual(self.row()["confirmed"], 0)

    def test_direct_manual_reader_and_item_message(self):
        self.event("item_completed", item={"type": "UserMessage", "content": [{"text": "Use [$output-delta]"}]})
        self.event("function_call", name="read_file", call_id="r",
                   arguments=json.dumps({"path": "./output-delta/SKILL.md"}))
        self.event("function_call_output", call_id="r", output="guide")
        self.run_tool("python scripts/delta.py --file data", DELTA)
        self.assertEqual(self.row("output-delta")["loaded"], 1)
        self.assertEqual(self.row("output-delta")["explicit_confirmed"], 1)

    def test_no_counting_examples_generic_scripts_or_lookalikes(self):
        for cmd in ("python scripts/check.py", "python check.py", "python other/scripts/check.py",
                    "python prepo-finish-check/scripts/check.py", "python repo-finish-check/scripts/check.py.bak",
                    "python -c 'print(\"repo-finish-check/scripts/check.py\")'",
                    "echo python repo-finish-check/scripts/check.py", "cat repo-finish-check/scripts/check.py",
                    "# python repo-finish-check/scripts/check.py",
                    "cat <<'TXT'\npython repo-finish-check/scripts/check.py\nTXT",
                    'Write-Output "Get-Content repo-finish-check/SKILL.md"'):
            self.run_tool(cmd, CHECK)
        self.event("custom_tool_call", name="exec", call_id="j",
                   input="""text('tools.exec_command({cmd:"python repo-finish-check/scripts/check.py"})')""")
        self.event("custom_tool_call_output", call_id="j", output=CHECK)
        self.event("custom_tool_call", name="apply_patch", call_id="p", input=FOCUS)
        self.assertFalse(any(self.row("repo-finish-check").values()))
        self.assertFalse(any(self.row().values()))
        self.run_tool("cat repo-finish-check/SKILL.md", "manual")
        self.run_tool("python check.py", CHECK)
        self.assertEqual(self.row("repo-finish-check")["invoked"], 0)

    def test_wrong_repo_output(self):
        for output in ("staged unstaged untracked", '{"error":"ValueError"}',
                       '{"staged":1,"unstaged":2,"untracked":false}'):
            self.run_tool("cd repo-finish-check && python scripts/check.py .", output)
        self.assertEqual(self.row("repo-finish-check")["invoked"], 1)
        self.assertEqual(self.row("repo-finish-check")["confirmed"], 0)

    def test_no_prompt_path_or_identifier_retained(self):
        marker = "synthetic-sensitive"
        self.event("user_message", sid=marker, turn=marker, message=marker)
        self.run_tool(FOCUS + " " + marker, HIT + marker, cid=marker, sid=marker, turn=marker)
        self.assertNotIn(marker, json.dumps(self.audit.result()))
        self.assertNotIn(marker, repr(vars(self.audit)))


if __name__ == "__main__":
    unittest.main()
