"""Read local rollouts and return aggregate usage. No text is stored in the ledger."""

from __future__ import annotations

import io
import json
import re
import stat
from collections import Counter, defaultdict
from collections.abc import Iterable
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

try:
    from compression import zstd  # Python 3.14+
except ImportError:
    try:
        import zstandard as zstd
    except ImportError:
        zstd = None


_READ_ERRORS = (OSError, EOFError) + ((zstd.ZstdError,) if zstd else ())
_FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens",
           "reasoning_output_tokens", "total_tokens")
_METRICS = _FIELDS + ("uncached_input_tokens", "responses", "legacy_events",
                      "long_context_responses", "compacted")
_PREFIX = re.compile(
    rb'^\s*\{\s*(?:"timestamp"\s*:\s*"([0-9T:Z.+-]{19,48})"\s*,\s*"type"\s*:\s*"([a-z_]+)"'
    rb'|"type"\s*:\s*"([a-z_]+)"\s*,\s*"timestamp"\s*:\s*"([0-9T:Z.+-]{19,48})")'
    rb'\s*,\s*"payload"\s*:\s*\{'
    rb'(?:\s*"type"\s*:\s*"([a-z_]+)")?'
)
_MEDIA = re.compile(
    rb'("(?:image_url|url)"\s*:\s*"data:[\w.+/-]+;base64,|"encrypted_content"\s*:\s*")'
    rb'[A-Za-z0-9_+/=-]{8192,}"'
)
_IMAGE_RESULT = re.compile(rb'("result"\s*:\s*")[A-Za-z0-9+/=]{8192,}"')


def _files(path, issues, *, root=False):
    """Walk in a stable order without following symlinks or Windows junctions."""
    try:
        info = path.lstat()
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            issues["skipped_link"] += 1
        elif stat.S_ISDIR(info.st_mode):
            for child in sorted(path.iterdir()):
                yield from _files(child, issues)
        elif stat.S_ISREG(info.st_mode) and path.name.endswith((".jsonl", ".jsonl.zst")):
            yield path
    except FileNotFoundError:
        if not root:
            issues["unreadable_path"] += 1
    except OSError:
        issues["unreadable_path"] += 1


def _lines(path, issues):
    compressed = path.suffix == ".zst"
    if compressed and zstd is None:
        issues["zstd_unavailable"] += 1
        return
    try:
        opener = zstd.open if compressed else open
        with opener(path, "rb") as source:
            # Some zstandard builds provide readinto() but no line iterator.
            stream = io.BufferedReader(source, 256 * 1024) if compressed else source
            first = next(stream, None)
            if first is None:
                issues["empty_file"] += 1
            else:
                yield first
                yield from stream
    except _READ_ERRORS:
        issues["unreadable_file"] += 1


def _decode(line):
    try:
        obj = json.loads(line)
    except (ValueError, RecursionError):
        return None
    return obj if isinstance(obj, dict) and isinstance(obj.get("payload"), dict) else None


def _timestamp(value):
    if not isinstance(value, str):
        return None
    # Python 3.10 only accepts three or six fractional digits and explicit offsets.
    if value.endswith("Z"):
        value = value[:-1] + "+00:00"
    elif zone := re.search(r"([+-]\d\d):?(\d\d)$", value):
        # fromisoformat normalizes +00:60 to +01:00, even across a day boundary.
        if int(zone[2]) >= 60:
            return None
        if value[-3] != ":":
            value = value[:zone.start()] + zone[1] + ":" + zone[2]
    if value[19:20] == ".":
        offset = max(value.find("+", 20), value.find("-", 20))
        if offset > 20:
            if not value[20:offset].isdigit():
                return None
            value = value[:20] + value[20:offset].ljust(6, "0")[:6] + value[offset:]
    try:
        stamp = datetime.fromisoformat(value)
        return stamp.astimezone(timezone.utc) if stamp.tzinfo else None
    except (ValueError, OverflowError):
        return None


def _events(lines, ordinal, start, end, issues):
    for index, line in enumerate(lines, 1):
        if index < ordinal:
            continue
        # Fast path for the usual field order. Other layouts still use the JSON parser.
        prefix = _PREFIX.match(line, 0, 512)
        stamp = None
        if prefix:
            raw_time, envelope, alt_type, alt_time, nested = prefix.groups()
            envelope = envelope or alt_type
            stamp = _timestamp((raw_time or alt_time).decode("ascii"))
            if stamp and stamp >= end:
                continue
            if stamp and stamp < start:
                if envelope in (b"response_item", b"compacted"):
                    continue
                if envelope == b"event_msg" and nested and nested not in (
                    b"task_started", b"token_count", b"token_usage_record"
                ):
                    continue
        raw = line
        if len(line) >= 256 * 1024:
            line = _MEDIA.sub(rb'\1"', line)
            if prefix and nested == b"image_generation_call":
                line = _IMAGE_RESULT.sub(rb'\1"', line)
        event = _decode(line)
        if event is None:
            issues["invalid_event"] += 1
            continue
        envelope = event.get("type")
        body = event["payload"]
        kind = body.get("type") if envelope in ("response_item", "event_msg") else envelope
        if not isinstance(kind, str) or not kind:
            issues["invalid_event"] += 1
            continue
        stamp = stamp or _timestamp(event.get("timestamp"))
        if stamp is None:
            issues["invalid_timestamp"] += 1
        elif stamp < end:
            yield raw, stamp, envelope, kind, body


def _usage(data):
    if not isinstance(data, dict) or "input_tokens" not in data or "output_tokens" not in data:
        return None
    values = {key: data.get(key, 0) for key in _FIELDS}
    if any(type(v) is not int or v < 0 for v in values.values()):
        return None
    combined = values["input_tokens"] + values["output_tokens"]
    if "total_tokens" not in data:
        values["total_tokens"] = combined
    if (values["total_tokens"] != combined
            or values["cached_input_tokens"] > values["input_tokens"]
            or values["reasoning_output_tokens"] > values["output_tokens"]):
        return None
    return values


def _tally(row, usage, *, legacy=False):
    row.update(usage)
    row["uncached_input_tokens"] += usage["input_tokens"] - usage["cached_input_tokens"]
    row["responses"] += 1
    row["legacy_events"] += int(legacy)
    row["long_context_responses"] += int(usage["input_tokens"] >= 100_000)


class _Legacy:
    """Keep numeric snapshots until we know which format a thread uses."""

    def __init__(self, inherited):
        self.previous = None if inherited else dict.fromkeys(_FIELDS, 0)
        self.baseline_time = None
        self.pending = []
        self.issues = Counter()

    def record(self, info, stamp, day):
        if info is None:  # A rate-limit notification can have no usage attached.
            return
        current = _usage(info.get("total_token_usage")) if isinstance(info, dict) else None
        if current is None:
            self.issues["invalid_counter"] += 1
            return
        if day is None:
            # A replay just before the window must not lower the amount already counted.
            # Keep one high-water snapshot even if an older archive is visited last.
            if self.baseline_time is not None:
                total, previous = current["total_tokens"], self.previous["total_tokens"]
                if ((stamp > self.baseline_time and total < previous)
                        or (stamp < self.baseline_time and total > previous)):
                    self.issues["counter_regression"] += 1
                if (total, stamp) <= (previous, self.baseline_time):
                    return
            self.baseline_time = stamp
            self.previous = current
            return
        last = _usage(info.get("last_token_usage")) if self.previous is None else None
        self.pending.append((stamp, current, last))

    def merge(self, daily):
        # A newer live file may be visited before an older archived prefix.
        self.pending.sort(key=lambda item: (item[0], item[1]["total_tokens"]))
        for stamp, current, last in self.pending:
            self._delta(current, last, stamp.date().isoformat(), daily)

    def _delta(self, current, last, day, daily):
        if current == self.previous:
            return
        if self.previous is None:
            # A copied prefix can have an unknown running total.
            delta = last
            if not delta or any(delta[k] > current[k] for k in _FIELDS):
                delta = None
                self.issues["missing_baseline"] += 1
        else:
            delta = _usage({k: current[k] - self.previous[k] for k in _FIELDS})
            if delta is None:
                # Keep the high-water mark so a replay cannot bill a prefix twice.
                self.issues["counter_regression"] += 1
                return
        self.previous = current
        if delta and delta["total_tokens"]:
            _tally(daily[day], delta, legacy=True)


class _Thread:
    def __init__(self, meta, inherited, archive):
        source = meta.get("source")
        self.sub = (isinstance(source, dict) or source == "subagent"
                    or meta.get("thread_source") == "subagent" or bool(meta.get("parent_thread_id")))
        self.archive = archive
        self.turn = meta["id"]
        self.active = False
        self.legacy = _Legacy(inherited)
        self.event_files = {}


class _Report:
    def __init__(self, start, end, observe):
        if start.utcoffset() is None or end.utcoffset() is None:
            raise ValueError("Time bounds must include a UTC offset")
        self.start = start.astimezone(timezone.utc)
        self.end = end.astimezone(timezone.utc)
        if self.end <= self.start:
            raise ValueError("End must be later than start")
        self.observe = observe
        self.files = 0
        self.valid_files = 0
        self.compressed_files = 0
        self.daily = defaultdict(Counter)
        self.issues = Counter()
        self.sessions = {}
        self.responses = {}

    def scan(self, lines, archive=False, compressed=False):
        self.files += 1
        self.compressed_files += int(compressed)
        first = next(lines, None)
        if first is None:
            return
        header = _decode(first)
        meta = header["payload"] if header and header.get("type") == "session_meta" else {}
        sid = meta.get("id")
        ordinal = meta.get("subagent_history_start_ordinal")
        if ordinal is None:
            ordinal = 0
        if not isinstance(sid, str) or not sid or type(ordinal) is not int or ordinal < 0:
            self.issues["invalid_metadata"] += 1
            return
        self.valid_files += 1
        if sid in self.sessions:
            # A shard can contain a copied prefix, new responses, or both.
            self.issues["multipart_session"] += 1
        else:
            self.sessions[sid] = _Thread(meta, bool(ordinal), archive)
        thread = self.sessions[sid]
        unbounded_fork = bool(meta.get("forked_from_id")) and not ordinal
        if unbounded_fork:
            self.issues["fork_without_boundary"] += 1
        events = _events(lines, ordinal, self.start, self.end, self.issues)
        for raw, stamp, envelope, kind, body in events:
            owner = body.get("thread_id")
            if owner is not None and owner != sid:
                self.issues["foreign_thread"] += 1
                continue
            if unbounded_fork and owner != sid:
                continue
            turn_id = body.get("turn_id")
            if isinstance(turn_id, str) and turn_id:
                thread.turn = turn_id
            day = stamp.date().isoformat() if stamp >= self.start else None
            if kind == "token_usage_record":
                self.direct(thread, body, stamp)
            elif kind == "token_count":
                if thread.legacy is not None:
                    thread.legacy.record(body.get("info"), stamp, day)
            elif day and envelope in ("task_started", "event_msg", "response_item", "compacted"):
                thread.active = True
                if self.observe is None and kind != "compacted":
                    continue
                # Keep only a process-local fingerprint. Repetitions within a single
                # source are meaningful. Exact copies in a second file are not.
                if thread.event_files.setdefault(hash(raw.rstrip(b"\r\n")), self.files) != self.files:
                    self.issues["duplicate_event"] += 1
                    continue
                if kind == "compacted":
                    self.daily[day]["compacted"] += 1
                if self.observe is not None:
                    self.observe(sid, thread.turn, thread.sub, stamp, kind, body)

    def direct(self, thread, body, stamp):
        response = body.get("response_id")
        usage = _usage(body.get("usage"))
        if not isinstance(response, str) or not response:
            self.issues["missing_response_id"] += 1
            return
        if usage is None:
            self.issues["invalid_usage"] += 1
            return
        if body.get("thread_id") is None:
            self.issues["missing_thread_id"] += 1
        # Select a single meter per thread, even across separate files.
        thread.legacy = None
        if response in self.responses:
            self.issues["duplicate_response"] += 1
            previous = self.responses[response]
            if previous is None or previous[0] <= stamp:
                return
        # Attribute once at the earliest valid event, independent of shard order.
        # An ID already present before the window needs no retained usage details.
        self.responses[response] = (stamp, thread, usage) if stamp >= self.start else None

    def finish(self):
        for record in self.responses.values():
            if record is not None:
                stamp, thread, usage = record
                thread.active = True
                _tally(self.daily[stamp.date().isoformat()], usage)
        stats = dict(files=self.files, valid_files=self.valid_files, compressed_files=self.compressed_files,
                     threads=0, archived_threads=0, subagent_threads=0)
        for thread in self.sessions.values():
            if thread.legacy is not None:
                if thread.legacy.pending:
                    thread.active = True
                    thread.legacy.merge(self.daily)
                self.issues.update(thread.legacy.issues)
            if thread.active:
                stats["threads"] += 1
                stats["archived_threads"] += int(thread.archive)
                stats["subagent_threads"] += int(thread.sub)
        totals = Counter(dict.fromkeys(_METRICS, 0))
        days = {}
        for day, row in sorted(self.daily.items()):
            totals.update(row)
            days[day] = {metric: row[metric] for metric in _METRICS}
        return {**stats, **totals, "daily": days, "issues": dict(self.issues)}


def audit(home: Path, start: datetime, end: datetime, observe=None) -> dict:
    """Read [start, end) with aware bounds. Daily buckets and callbacks use UTC.

    The optional local observer receives (session, turn, subagent, time, kind, payload).
    Payloads can contain sensitive text. Large inline media and encrypted blobs may
    be elided. Only aggregate numbers leave this function in the return value.
    Legacy responses count positive counter changes.
    """
    report = _Report(start, end, observe)
    for folder in ("sessions", "archived_sessions"):
        for path in _files(Path(home) / folder, report.issues, root=True):
            with closing(_lines(path, report.issues)) as lines:
                report.scan(lines, folder == "archived_sessions", path.suffix == ".zst")
    return report.finish()


def audit_sample(lines: Iterable[bytes], start: datetime, end: datetime, observe=None) -> dict:
    """Run the same meter over a synthetic JSONL stream without reading files."""
    report = _Report(start, end, observe)
    report.scan(iter(lines))
    return report.finish()
