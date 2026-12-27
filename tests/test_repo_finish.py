"""Synthetic Git/manifest data only. No commits, network access, or file writes."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "skills/codex-skill-replay/assets/recipes/repo-finish-check/scripts/check.py"
spec = importlib.util.spec_from_file_location("finish_check", SCRIPT)
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)
ROOT = Path("SYNTHETIC")


def manifest_entries(files):
    warnings = []
    with (patch.object(Path, "is_file", lambda self: self.name in files),
          patch.object(Path, "is_dir", lambda self: self.name == "tests" and "tests" in files),
          patch.object(Path, "is_symlink", return_value=False),
          patch.object(Path, "glob", return_value=()),
          patch.object(Path, "open", lambda self, *a: io.BytesIO(files[self.name].encode()))):
        result = check.discover(ROOT, warnings)
    return result, warnings


class TestFinish(unittest.TestCase):
    def test_batch_order_and_error(self):
        stream = io.StringIO()
        with patch.object(check, 'inspect_repo', side_effect=[dict(staged=2), ValueError(), dict(staged=3)]), patch('sys.stdout',stream):
            self.assertEqual(check.main(['one','two','three']),2)
        self.assertEqual([json.loads(line) for line in stream.getvalue().splitlines()],
                         [dict(staged=2),dict(error='ValueError'),dict(staged=3)])

    def test_xy_rename_conflict_and_nul(self):
        raw = (b"# branch.head PRIVATE\0# branch.upstream PRIVATE\0# branch.ab +4 -2\0"
               b"1 .M N... 100644 100644 100644 a b file one\0"
               b"1 MM N... 100644 100644 100644 a b other\0"
               b"2 R. N... 100644 100644 100644 a b R100 new\0old/.env.local\0"
               b"u UU N... 100644 100644 100644 100644 a b c both\0"
               b"? new\nline\0? test/credentials.json\0")
        self.assertEqual(check.status_summary(raw), dict(staged=2, unstaged=2, untracked=2,
            conflicts=1, risk_names=2, upstream="local", ahead=4, behind=2))

    def test_no_upstream(self):
        for raw, state in [(b"", "none"), (b"# branch.upstream private\0", "unknown")]:
            out = check.status_summary(raw)
            self.assertEqual(out["upstream"], state)
            self.assertIsNone(out["ahead"])
            self.assertIsNone(out["behind"])

    def test_candidates_and_redaction(self):
        data, warnings = manifest_entries({
            "package.json": json.dumps({"scripts": {"test": "private", "lint": "private",
                "build": "private", "unknown": "private"}, "packageManager": "pnpm@9"}),
            "pnpm-lock.yaml": "", "pyproject.toml": "[build-system]\n[tool.pytest.ini_options]\n",
            "tests": "", "tox.ini": "[testenv]\ncommands = python -m unittest discover",
        })
        self.assertEqual(warnings, [])
        self.assertEqual(data, dict(node_tool="pnpm", node=["build", "test", "lint"],
                                    python=["build", "pytest", "unittest"]))
        self.assertNotIn("private", json.dumps(data))

    def test_no_inferred_runner(self):
        data, warnings = manifest_entries({"tests": "", "package.json": '{"stale":'})
        self.assertEqual(data["python"], ["tests"])
        self.assertEqual(data["node"], [])
        self.assertEqual(warnings, ["invalid_package_json"])

    def test_conflicting_locks(self):
        data, warnings = manifest_entries({"package.json": "{}", "yarn.lock": "", "bun.lock": ""})
        self.assertIsNone(data["node_tool"])
        self.assertIn("multiple_package_managers", warnings)

    def test_git_commands_are_read_only(self):
        results = [subprocess.CompletedProcess([], 0, b"filter.sample.clean\0"),
                   subprocess.CompletedProcess([], 0, b"? .env\0")]
        with (patch.object(Path, "exists", return_value=True),
              patch.object(check, "discover", return_value={}),
              patch.object(subprocess, "run", side_effect=results) as run):
            data = check.inspect_repo(ROOT)
        self.assertEqual(data["risk_names"], 1)
        self.assertEqual(data["warnings"], ["filters_disabled"])
        self.assertEqual(run.call_count, 2)
        for invocation, cmd in zip(run.call_args_list, ["config", "status"]):
            self.assertIn(cmd, invocation.args[0])
            self.assertFalse(invocation.kwargs.get("shell"))
            self.assertEqual(invocation.kwargs["env"]["GIT_OPTIONAL_LOCKS"], "0")
            self.assertEqual(invocation.kwargs["env"]["GIT_ALLOW_PROTOCOL"], "")
            self.assertEqual(invocation.kwargs["env"]["GIT_NO_LAZY_FETCH"], "1")
            self.assertIn("core.fsmonitor=false", invocation.args[0])
        self.assertIn("filter.sample.clean=", invocation.args[0])

    def test_missing_repository(self):
        with (patch.object(Path, "exists", return_value=False),
              patch.object(subprocess, "run") as run,
              patch("sys.stdout", new_callable=io.StringIO) as error):
            self.assertEqual(check.main(["private"]), 2)
        self.assertEqual(json.loads(error.getvalue()),{"error":"ValueError"})
        self.assertNotIn("private", error.getvalue())
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
