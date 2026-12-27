"""Offline acceptance cases for focused-read. No file writes or user data."""
import importlib.util
from pathlib import Path
import subprocess
import sys
import unittest


HERE = Path(__file__).resolve()
SCRIPT = HERE.parents[1] / "skills"/"codex-skill-replay"/"assets"/"recipes" / "focused-read" / "scripts" / "focus.py"
spec = importlib.util.spec_from_file_location("focused_read", SCRIPT)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
focus = module.focus


def run_cli(*args, path=HERE):
    return subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", str(SCRIPT),
                           str(path), *args], capture_output=True, encoding="utf-8")


class TestFocused(unittest.TestCase):
    def test_merge_adjacent_overlap_and_gaps(self):
        doc = "head\r\nA+\r\n  middle\r\nA+\r\nend\r\nskip\r\nstart\r\nA+\r\nlast"
        result = focus(doc, "A+", context=1)
        self.assertEqual(result.splitlines()[1:], [
            "1: head", "2: A+", "3:   middle", "4: A+", "5: end",
            "7: start", "8: A+", "9: last"])
        self.assertIn("命中 3 行", result)

    def test_large_document(self):
        lines = [f"合成数据 {i}" for i in range(20000)]
        lines[14231] = "金额调整，单位万元"
        result = focus("\n".join(lines), "万元")
        self.assertIn("14232: 金额调整，单位万元", result)
        self.assertEqual(len(result.splitlines()[1:]), 5)

    def test_budget_and_missing_lines(self):
        text = "a" * 10000 + "\n" + "x\n" * 2000
        output = focus(text, "x", budget=128)
        self.assertIn("2: x", output)
        self.assertIn("命中 2000 行", output)
        self.assertIn("省略", output)
        self.assertIn(f"缺 {2000-len(output.splitlines()[1:])} 条命中", output)
        displayed = len(output.splitlines()) - 1
        self.assertIn(f"省略 {2001 - displayed} 行", output)
        self.assertLessEqual(len(output), 128)

    def test_single_long_line(self):
        for i in (0, 1000, 6000):
            output = focus("a"*i + "目标abc" + "b"*(6000-i), "目标abc", budget=128)
            self.assertLessEqual(len(output), 128)
            self.assertIn("目标abc", output)
            self.assertIn("长行截断", output)

    def test_literal_and_no_match(self):
        self.assertEqual(focus("a b", "a.*"), "无匹配")
        self.assertEqual(focus("target", "TARGET"), "无匹配")
        self.assertEqual(focus("aaa\rbbb\rccc", "bbb", 0).splitlines()[1:], ["2: bbb"])

    def test_invalid_inputs(self):
        for text, query, context, budget in [
            ("a", "", 2, 180), ("a", "a", -1, 180), ("a", "a", 1, 40),
            ("a\x00", "a", 2, 180), ("a", "a\nb", 2, 180)]:
            with self.assertRaises(ValueError):
                focus(text, query, context, budget)

    def test_cli_interval(self):
        run = run_cli("--lines", "1-3")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(run.stdout.splitlines()[1:],
                         [f"{n}: {s}" for n, s in enumerate(
                             HERE.read_text(encoding="utf-8").splitlines()[:3], 1)])
        self.assertEqual(run_cli("--lines", "20000-21000").returncode, 1)
        self.assertEqual(run_cli("--lines", "3-1").returncode, 2)

    def test_cli_status(self):
        run = run_cli("--find", "Offline acceptance", "--context", "0")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn("1: ", run.stdout)
        self.assertEqual(run_cli("--find", "x" * 36).returncode, 1)
        self.assertEqual(run_cli("--find", "x", path=HERE.parent).returncode, 2)
        self.assertEqual(run_cli("--find", "x", "--encoding", "not-an-encoding").returncode, 2)


if __name__ == "__main__":
    unittest.main()
