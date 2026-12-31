"""Synthetic rollout fixtures. These tests never open a real Codex home."""

import io
import json
import stat
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills" / "codex-skill-replay" / "scripts"))
from replaylib import cli, ledger


START = datetime(2025, 2, 1, tzinfo=timezone.utc)
END = START + timedelta(days=2)
HOME = Path("mock-home")


class TimestampTests(unittest.TestCase):
    def test_invalid_bound_fails_before_opening_the_session_folder(self):
        for command in ("audit", "triggers"):
            for bound in ("start", "end"):
                for invalid in ("", "2025-02-01T00:01:00+00:60", "2025-02-01T00:01:00-0679"):
                    with self.subTest(command=command, bound=bound, invalid=invalid):
                        args = cli.parser().parse_args([command, f"--{bound}", invalid, "--home", str(HOME)])
                        with patch.object(ledger, "audit") as scan, self.assertRaisesRegex(ValueError, bound):
                            cli.audit(args)
                        scan.assert_not_called()

    def test_event_and_cli_agree_on_offset_and_fraction(self):
        expected = START + timedelta(microseconds=123456)
        for offset in ("+05:30", "+0530"):
            value = "2025-02-01T05:30:00.123456789" + offset
            self.assertEqual(ledger._timestamp(value), expected)
            self.assertEqual(cli.window(value, 0), (expected, expected))

    def test_invalid_offset_must_not_shift_the_count_to_another_day(self):
        for offset in ("+00:60", "-06:79", "+24:00"):
            with self.subTest(offset=offset):
                self.assertIsNone(ledger._timestamp("2025-02-01T00:01:00" + offset))
        self.assertEqual(ledger._timestamp("2025-02-01T05:30:00+05:30"), START)


def event(kind, second=0, **payload):
    stamp = (START + timedelta(seconds=second)).isoformat().replace("+00:00", "Z")
    return {"type": kind, "timestamp": stamp, "payload": payload}


def meta(sid="mock-session", **fields):
    return event("session_meta", -100, id=sid, **fields)


def usage(tokens, cached=0, out=0, reasoning=0):
    return dict(input_tokens=tokens, cached_input_tokens=cached, output_tokens=out,
                reasoning_output_tokens=reasoning, total_tokens=tokens + out)


def direct(response, second, values, sid="mock-session"):
    return event("token_usage_record", second, thread_id=sid, response_id=response, usage=values)


def counter(second, values, **info):
    return event("event_msg", second, type="token_count",
                 info=dict(total_token_usage=values, **info))


def encode(*events):
    return b"".join(json.dumps(obj).encode() + b"\n" for obj in events)


def run_audit(files, observe=None):
    files = {HOME / name: data for name, data in files.items()}
    dirs = {parent for path in files for parent in path.parents}

    def inspect(path):
        if path in dirs:
            return SimpleNamespace(st_mode=stat.S_IFDIR)
        if path not in files:
            raise FileNotFoundError
        return SimpleNamespace(st_mode=stat.S_IFLNK if files[path] is None else stat.S_IFREG)

    def children(path):
        return (p for p in dirs.union(files) if p.parent == path)

    def read(path, mode):
        assert mode == "rb"
        return io.BytesIO(files[path])

    with (patch.object(Path, "lstat", inspect),
          patch.object(Path, "iterdir", children),
          patch.object(ledger, "open", read, create=True)):
        return ledger.audit(HOME, START, END, observe)


class LedgerTests(unittest.TestCase):
    def shards(self, first, second):
        for live, archived in ((first, second), (second, first)):
            yield run_audit({"sessions/part.jsonl": encode(meta(), *live),
                             "archived_sessions/part.jsonl": encode(meta(), *archived)})

    def test_response_first_seen_before_window_is_never_charged_again(self):
        copies = self.shards([direct("repeat", -1, usage(110))], [direct("repeat", 1, usage(110))])
        for report in copies:
            self.assertEqual(report["total_tokens"], 0)
            self.assertEqual(report["responses"], 0)
            self.assertEqual(report["threads"], 0)
            self.assertEqual(report["daily"], {})
            self.assertEqual(report["issues"]["duplicate_response"], 1)

    def test_response_belongs_to_earliest_valid_utc_day_across_files(self):
        first = usage(150, 90, 8, 3)
        copies = self.shards([direct("r", 86399, first)], [
            direct("r", 86400, first), direct("b", 86401, usage(11, 5, 2, 1))])
        for report in copies:
            self.assertEqual(report["responses"], 2)
            self.assertEqual(report["total_tokens"], 171)
            self.assertEqual(report["uncached_input_tokens"], 66)
            self.assertEqual(report["reasoning_output_tokens"], 4)
            self.assertEqual(report["daily"]["2025-02-01"]["total_tokens"], 158)
            self.assertEqual(report["daily"]["2025-02-02"]["total_tokens"], 13)

    def test_counter_replay_before_the_window_keeps_the_high_water_mark(self):
        for report in self.shards([counter(-8, usage(100, 40, 8, 3))], [
                counter(-5, usage(10)), counter(1, usage(105, 42, 10, 4))]):
            self.assertEqual(report["total_tokens"], 7)
            self.assertEqual(report["uncached_input_tokens"], 3)
            self.assertEqual(report["reasoning_output_tokens"], 1)
            self.assertEqual(report["issues"]["counter_regression"], 1)

    def test_equal_timestamp_legacy_increments_are_not_a_single_long_response(self):
        for report in self.shards([counter(1, usage(70000))], [counter(1, usage(130000))]):
            self.assertEqual(report["total_tokens"], 130000)
            self.assertEqual(report["legacy_events"], 2)
            self.assertEqual(report["long_context_responses"], 0)
            self.assertNotIn("counter_regression", report["issues"])

    def test_direct_wins_and_deduplicates_globally(self):
        data = encode(
            meta(), counter(-2, usage(1)), counter(0, usage(900)),
            direct("pre", -1, usage(4)), direct("pre", 0, usage(4)),
            direct("first", 0, usage(100_000, 90_000, 20, 7)),
            counter(1, usage(999)), direct("foreign", 2, usage(8), "other"),
            direct("next", 86400, usage(3, 1, 3, 2)), direct("excluded", 172800, usage(9)),
        )
        other = encode(meta("other"), direct("first", 5, usage(10), "other"))
        result = run_audit({"sessions/old/example.jsonl": data, "archived_sessions/copy.jsonl": other})
        self.assertEqual(result["responses"], 2)
        self.assertEqual(result["legacy_events"], 0)
        self.assertEqual(result["input_tokens"], 100_003)
        self.assertEqual(result["cached_input_tokens"], 90_001)
        self.assertEqual(result["uncached_input_tokens"], 10_002)
        self.assertEqual(result["output_tokens"], 23)
        self.assertEqual(result["reasoning_output_tokens"], 9)
        self.assertEqual(result["total_tokens"], 100_026)
        self.assertEqual(result["long_context_responses"], 1)
        self.assertEqual(result["daily"]["2025-02-02"]["total_tokens"], 6)
        self.assertEqual(result["issues"], {"duplicate_response": 2, "foreign_thread": 1})

    def test_legacy_deltas_use_pre_window_baseline_and_high_water_mark(self):
        data = encode(
            meta(), counter(-1, usage(100, 40, 10, 1)),
            counter(0, usage(120, 47, 12, 2)), counter(1, usage(120, 47, 12, 2)),
            counter(2, usage(10)), counter(3, usage(120, 47, 12, 2)),
            counter(4, usage(150, 68, 19, 3)), counter(172800, usage(1000)),
        )
        seen = []
        result = run_audit({"archived_sessions/log.jsonl": data}, lambda *args: seen.append(args))
        self.assertEqual(result["responses"], 2)
        self.assertEqual(result["legacy_events"], 2)
        self.assertEqual(result["total_tokens"], 59)
        self.assertEqual(result["uncached_input_tokens"], 22)
        self.assertEqual(result["archived_threads"], 1)
        self.assertEqual(result["issues"], {"counter_regression": 1})
        self.assertEqual(seen, [])

    def test_inheritance_duplicates_observer_and_redaction(self):
        message = event("response_item", type="message", text="private-text")
        message["timestamp"] = "2025-02-01T08:00:00.000001234+08:00"
        data = encode(
            meta(parent_thread_id="parent", subagent_history_start_ordinal=3),
            event("response_item", type="message"), direct("copied", 0, usage(300)),
            event("event_msg", -1, type="task_started", turn_id="previous-turn"),
            message, event("event_msg", 1, type="task_started", turn_id="next-turn"),
            event("response_item", 2, type="function_call"),
            event("response_item", 3, type="function_call_output"),
            event("compacted", 4), direct("own", 5, usage(20)),
            event("event_msg", 172800, type="task_complete"),
        )
        seen = []
        result = run_audit({"sessions/log.jsonl": data, "archived_sessions/log.jsonl": data},
                           lambda *args: seen.append(args))
        self.assertEqual(result["files"], 2)
        self.assertEqual(result["valid_files"], 2)
        self.assertEqual(result["subagent_threads"], 1)
        self.assertEqual(result["archived_threads"], 0)
        self.assertEqual(result["threads"], 1)
        self.assertEqual(result["compacted"], 1)
        self.assertEqual(result["total_tokens"], 20)
        self.assertEqual(result["issues"], dict(multipart_session=1, duplicate_event=5,
                                                duplicate_response=1))
        self.assertEqual([row[4] for row in seen],
                         ["message", "task_started", "function_call", "function_call_output", "compacted"])
        self.assertEqual(seen[0][:4], ("mock-session", "previous-turn", True,
                                       START + timedelta(microseconds=1)))
        self.assertEqual(seen[0][5]["text"], "private-text")
        self.assertEqual(seen[-1][1], "next-turn")
        for private in ("private-text", "mock-session", "previous-turn", "log.jsonl", "parent"):
            self.assertNotIn(private, json.dumps(result))

    def test_ambiguous_fork_only_counts_known_owner(self):
        data = encode(meta(forked_from_id="ancestor"), counter(1, usage(80)),
                      event("response_item", type="message"), direct("own", 2, usage(7)))
        result = run_audit({"sessions/a.jsonl": data}, lambda *args: self.fail("copied event"))
        self.assertEqual(result["total_tokens"], 7)
        self.assertEqual(result["issues"], {"fork_without_boundary": 1})

    def test_inherited_counter_uses_last_usage_without_charging_prefix(self):
        data = encode(meta(subagent_history_start_ordinal=2), counter(0, usage(500)),
                      counter(1, usage(508), last_token_usage=usage(8)), counter(2, usage(510)))
        result = run_audit({"sessions/log.jsonl": data})
        self.assertEqual(result["total_tokens"], 10)
        self.assertEqual(result["legacy_events"], 2)

    def test_multipart_session_preserves_distinct_responses_and_events(self):
        common = event("response_item", type="function_call")
        first = encode(meta(), counter(0, usage(1000)), common, direct("a", 1, usage(10)))
        second = encode(meta(), common, direct("a", 1, usage(10)), direct("b", 2, usage(20)),
                        event("response_item", 3, type="function_call_output"))
        seen = []
        result = run_audit({"sessions/one.jsonl": first, "sessions/two.jsonl": second},
                           lambda *args: seen.append(args[4]))
        self.assertEqual(result["threads"], 1)
        self.assertEqual(result["responses"], 2)
        self.assertEqual(result["total_tokens"], 30)
        self.assertEqual(result["legacy_events"], 0)
        self.assertEqual(seen, ["function_call", "function_call_output"])
        self.assertEqual(result["issues"], dict(multipart_session=1, duplicate_event=1,
                                                duplicate_response=1))

    def test_legacy_counters_can_be_superseded_in_a_later_file(self):
        result = run_audit({"sessions/one.jsonl": encode(meta(), counter(0, usage(400))),
                            "sessions/two.jsonl": encode(meta(), direct("only", 1, usage(7)))})
        self.assertEqual(result["total_tokens"], 7)
        self.assertEqual(result["legacy_events"], 0)
        self.assertEqual(result["issues"], {"multipart_session": 1})

    def test_legacy_archive_supplies_earlier_baseline_even_when_visited_last(self):
        recent = encode(meta(), counter(86400, usage(180)))
        older = encode(meta(), counter(-1, usage(100)), counter(1, usage(120)))
        result = run_audit({"sessions/recent.jsonl": recent, "archived_sessions/old.jsonl": older})
        self.assertEqual(result["total_tokens"], 80)
        self.assertEqual(result["daily"]["2025-02-01"]["total_tokens"], 20)
        self.assertEqual(result["daily"]["2025-02-02"]["total_tokens"], 60)
        self.assertEqual(result["issues"], {"multipart_session": 1})

    def test_sample_fast_path_skips_large_old_events_and_keeps_text(self):
        image = "data:image/png;base64," + "A" * (512 * 1024)
        data = encode(meta(), event("response_item", -1, type="message", image_url=image),
                      event("response_item", 1, type="message", image_url=image, text="sample"),
                      event("response_item", 180000, type="message", image_url=image),
                      direct("b", 2, usage(3)))
        seen = []
        with patch.object(ledger, "_decode", wraps=ledger._decode) as decode:
            result = ledger.audit_sample(data.splitlines(True), START, END,
                                         lambda *args: seen.append(args[5]))
        self.assertEqual(decode.call_count, 3)
        self.assertLess(max(len(args[0]) for args, _ in decode.call_args_list), 1024)
        self.assertEqual(seen, [dict(type="message", image_url="data:image/png;base64,", text="sample")])
        self.assertEqual(result["total_tokens"], 3)

    def test_malformed_input_keeps_valid_fallback_and_hides_content(self):
        bad = event("response_item", type="message")
        bad["timestamp"] = "broken-time"
        data = encode(meta()) + b"{private-sentinel\n" + encode(
            bad, direct(None, 0, usage(2)), direct("bad", 0, usage(1, 2)), counter(2, usage(3)))
        result = run_audit({"sessions/a.jsonl": data, "sessions/b.jsonl": encode(bad)})
        self.assertEqual(result["valid_files"], 1)
        self.assertEqual(result["total_tokens"], 3)
        self.assertEqual(result["issues"], dict(invalid_event=1, invalid_timestamp=1,
                                                missing_response_id=1, invalid_usage=1, invalid_metadata=1))
        self.assertNotIn("private-sentinel", json.dumps(result))

    def test_discovery_skips_links_other_suffixes_and_reports_missing_zstd(self):
        with patch.object(ledger, "zstd", None):
            result = run_audit({"sessions/a.jsonl.zst": b"", "sessions/b.jsonl": None,
                                "sessions/log.jsonl.bak": b"", "sessions/b.zst": b""})
        self.assertEqual(result["files"], 1)
        self.assertEqual(result["valid_files"], 0)
        self.assertEqual(result["compressed_files"], 1)
        self.assertEqual(result["issues"], {"zstd_unavailable": 1, "skipped_link": 1})

    def test_compressed_reader_needs_only_readinto(self):
        class Stream(io.BytesIO):
            def __next__(self):
                raise io.UnsupportedOperation("No direct line iterator")

        data = encode(meta(), direct("a", 0, usage(17)))
        reader = SimpleNamespace(open=lambda path, mode: Stream(data))
        with patch.object(ledger, "zstd", reader):
            result = run_audit({"sessions/test.jsonl.zst": b""})
        self.assertEqual(result["total_tokens"], 17)
        self.assertEqual(result["compressed_files"], 1)
        self.assertEqual(result["issues"], {})

    @unittest.skipUnless(ledger.zstd, "Requires compression.zstd or zstandard")
    def test_real_zstd_frames_and_corrupt_input(self):
        codec = ledger.zstd
        open_stream = codec.open
        frames = (codec.compress(encode(meta(), direct("one", 0, usage(11))))
                  + codec.compress(encode(direct("two", 1, usage(17)))))
        files = {"valid.jsonl.zst": frames, "corrupt.jsonl.zst": b"broken sample"}

        def read(path, mode):
            return open_stream(io.BytesIO(files[path.name]), mode)

        with patch.object(codec, "open", read):
            result = run_audit({"sessions/" + name: data for name, data in files.items()})
        self.assertEqual(result["responses"], 2)
        self.assertEqual(result["total_tokens"], 28)
        self.assertEqual(result["compressed_files"], 2)
        self.assertEqual(result["valid_files"], 1)
        self.assertEqual(result["issues"], {"unreadable_file": 1})

    def test_valid_file_with_no_events_in_the_window(self):
        result = run_audit({"sessions/older.jsonl": encode(meta(), direct("old", -5, usage(12)))})
        self.assertEqual(result["valid_files"], 1)
        self.assertEqual(result["threads"], 0)
        self.assertEqual(result["total_tokens"], 0)
        self.assertEqual(result["issues"], {})

    def test_checks_time_bounds(self):
        with self.assertRaises(ValueError):
            ledger.audit(HOME, START.replace(tzinfo=None), END)
        with self.assertRaises(ValueError):
            ledger.audit(HOME, END, START)


if __name__ == "__main__":
    unittest.main()
