"""Run with python -I -B -X utf8 tests/test_delta.py from the audit folder."""
import importlib.util
import subprocess
import sys
import unittest
from pathlib import Path

folder = Path(__file__).resolve().parents[1] / 'skills'/'codex-skill-replay'/'assets'/'recipes' / 'output-delta'
script = folder / 'scripts' / 'delta.py'
spec = importlib.util.spec_from_file_location("output_delta", script)
d = importlib.util.module_from_spec(spec)
spec.loader.exec_module(d)


def cli(*args, data=b''):
    return subprocess.run([sys.executable, '-I', '-B', '-X', 'utf8', str(script), *args],
                          input=data, capture_output=True, timeout=60)


class DeltaTests(unittest.TestCase):
    def test_exact(self):
        text = '甲\r\nbeta\n'
        self.assertEqual(d.check(text).split('\n', 1)[1], text)
        key = d.fingerprint(text)
        same = d.check(text, key)
        self.assertTrue(same.startswith('UNCHANGED '))
        self.assertNotIn('甲', same)
        self.assertIn('lines=2', same)
        for other in ['甲\nbeta\n', '甲\r\nbeta', '甲\r\nBeta\n', '']:
            self.assertTrue(d.check(other, key).startswith('CHANGED '))

    def test_signals_and_budget(self):
        text = 'abcd\n'*300 + 'ERROR new\n' + 'zyx\n'*300 + 'output truncated\n'
        for budget in (256, 512, 4000):
            report = d.check(text, d.fingerprint(''), budget)
            self.assertLessEqual(len(report), budget)
            self.assertIn('trunc_hint=1', report)
            self.assertIn('suspect_lines=1', report)
            self.assertIn('clipped=' + ('1' if budget < 4000 else '0'), report)
            if budget >= 512:
                self.assertIn('ERROR new', report)
        unchanged = d.check(text, d.fingerprint(text))
        self.assertIn('suspect_lines=1', unchanged)
        self.assertIn('trunc_hint=1', unchanged)

    def test_invalid(self):
        for key in ['', '0'*63, 'x'*64]:
            with self.assertRaises(ValueError):
                d.check('sample', key)
        with self.assertRaises(ValueError):
            d.check('sample', budget=128)
        self.assertNotEqual(cli(data=b'\xff').returncode, 0)
        self.assertNotEqual(cli('--file', str(folder)).returncode, 0)

    def test_span(self):
        for old, new, expected in [
            ('a\nc\n', 'a\nb\nc\n', (1,1,2)),
            ('a\nb\nc\n', 'a\nc\n', (1,2,1)),
            ('a\nb\n', 'z\nb\n', (0,1,1)),
            ('', 'a\n', (0,0,1)),
            ('a\n', '', (0,1,0)),
            ('a\r\n', 'a\n', (0,1,1)),
        ]:
            self.assertEqual(d.span(old.splitlines(True), new.splitlines(True)), expected)
        old, new = 'a\n1\n2\nb\n', 'a\n1\n3\nb\n'
        body = d._report(new, d.fingerprint(old), 4000, before=old).split('\n', 1)[1]
        self.assertIn("span from L3 old_count=1 new_count=1", body)
        self.assertIn("- '2\\n'", body)
        self.assertIn("+ '3\\n'", body)
        self.assertNotIn("'1\\n'", body)

    def test_native_exit(self):
        payload = '测试输出\n'.encode()
        result = cli('--fingerprint-only', data=payload)
        self.assertEqual(result.returncode, 0)
        key = result.stdout.decode().strip()
        self.assertEqual(key, d.fingerprint(payload.decode()))
        repeat = cli('--previous', key, '--source-exit', '7', data=payload)
        self.assertNotEqual(repeat.returncode, 0)
        self.assertIn(b'UNCHANGED', repeat.stdout)
        self.assertIn(b'source_exit=7', repeat.stdout)
        failed = cli('--fingerprint-only', '--source-exit', '2', data=payload)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn(b'source_exit=2', failed.stderr)

    def test_files(self):
        path = str(folder / "SKILL.md")
        result = cli('--file', path, '--before', path)
        self.assertEqual(result.returncode, 0)
        self.assertIn(b'UNCHANGED', result.stdout)
        result = cli('--before', path, '--file', str(script), '--budget', '500')
        self.assertEqual(result.returncode, 0)
        self.assertIn(b'CHANGED', result.stdout)
        self.assertIn(b'clipped=1', result.stdout)
        self.assertLessEqual(len(result.stdout.decode().rstrip('\n')), 500)


if __name__ == "__main__":
    unittest.main(verbosity=2)
