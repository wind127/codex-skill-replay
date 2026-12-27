import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "codex-skill-replay" / "scripts"))

from replaylib import bench


class BenchmarkTests(unittest.TestCase):
    def test_reproducible_real_cases_and_negative_controls(self):
        with patch("subprocess.run", side_effect=AssertionError("offline only")), \
             patch("socket.socket.connect", side_effect=AssertionError("offline only")):
            report = bench.run()
        self.assertEqual(report, bench.run())
        self.assertTrue(report["ok"])
        self.assertEqual(report["unit"], "chars")
        rows = report["cases"]
        self.assertEqual(len(rows), 6)
        self.assertEqual({r["skill"] for r in rows}, {
            "focused-read", "figure-evidence", "output-delta", "repo-finish-check",
        })
        self.assertEqual(sum(r["after"] > r["before"] for r in rows), 2)
        for row in rows:
            self.assertEqual(set(row), {"skill", "case", "before", "after", "ok"})
            self.assertTrue(row["ok"])
            self.assertGreater(row["after"], bench._overhead(row["skill"], False))
        for name in {r["skill"] for r in rows}:
            self.assertEqual(bench.run(name)["cases"], [r for r in rows if r["skill"] == name])
        with self.assertRaisesRegex(ValueError, "Unknown recipe"):
            bench.run("../arbitrary-script")

    def test_wrong_figure_locations_fail_even_if_shorter(self):
        wrong = "locations=3 omitted=0\nnote\nL9 Figure 1\nL78 Fig. 1 | Figure 2\nL101 Figure 2"
        with patch.object(bench, "_helper", return_value={"parse": Mock(return_value=wrong)}):
            report = bench.run("figure-evidence")
        self.assertFalse(report["ok"])
        self.assertFalse(report["cases"][0]["ok"])

    def test_focus_is_literal_and_does_not_return_input(self):
        text = "private 🧪\r\n[odd']\rno match\n[odd'] again\n"
        result = bench.replay_focus(text, "[odd']")
        self.assertEqual(set(result), {"before", "after", "ok", "matched"})
        self.assertTrue(all(isinstance(v, int) for v in result.values()))
        self.assertEqual(result["before"], len("Get-Content -Raw -Encoding utf8 replay.log") + len(text))
        self.assertEqual(result["matched"], 2)
        self.assertTrue(result["ok"])
        absent = bench.replay_focus(text, "[ODD']")
        self.assertTrue(absent["ok"])
        self.assertEqual(absent["matched"], 0)
        for query in ("", "two\nlines", "one\rtwo", "\0"):
            with self.assertRaises(ValueError):
                bench.replay_focus(text, query)

    def test_focus_checks_positions_and_complete_line_text(self):
        for reply in ("1 hit\n1: needle", "1 hit\n2: needle!", "1 hit\n2: nee"):
            with patch.object(bench, "_helper", return_value={"focus": Mock(return_value=reply)}):
                result = bench.replay_focus("context\nneedle", "needle")
            self.assertEqual(result["matched"], 1)
            self.assertFalse(result["ok"])

    def test_focus_retry_cost_and_hard_limit(self):
        text = "needle\n" * 500
        focus = bench._helper("focused-read")["focus"]
        spy = Mock(wraps=focus)
        with patch.object(bench, "_helper", return_value={"focus": spy}):
            result = bench.replay_focus(text, "needle")
        self.assertTrue(result["ok"])
        self.assertEqual([c.kwargs for c in spy.call_args_list], [
            {"context": 2, "budget": 4000}, {"context": 0, "budget": 16000},
        ])
        expected = bench._overhead("focused-read", False)
        for context, budget in ((2, 4000), (0, 16000)):
            args = f"replay.log --find='needle' --context {context} --budget {budget}"
            expected += len(bench._command("focused-read", args))
            expected += len(focus(text, "needle", context, budget))
        self.assertEqual(result["after"], expected)
        for overflow in ("needle\n" * 2500, "needle" + "x" * 20000):
            self.assertFalse(bench.replay_focus(overflow, "needle")["ok"])

    def test_missing_tokenizer_or_cache_never_downloads(self):
        self.assertEqual(bench.measure("🧪\nabc"), 5)
        with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": ""}), \
             patch("socket.socket.connect", side_effect=AssertionError("no network")):
            with patch.dict(sys.modules, {"tiktoken": None}):
                with self.assertRaisesRegex(ValueError, "o200k_base"):
                    bench.measure("sample", tokens=True)
            with self.assertRaisesRegex(ValueError, "TIKTOKEN_CACHE_DIR"):
                bench.run(tokens=True)


if __name__ == "__main__":
    unittest.main()
