"""Generate a deterministic, wholly synthetic Codex session in memory."""
import json
from datetime import datetime, timedelta, timezone

END = datetime(2026, 1, 2, tzinfo=timezone.utc)
SID = "demo-session"


def records():
    stamp = END - timedelta(hours=1)
    serial = 0

    def event(envelope, kind=None, **data):
        nonlocal stamp
        stamp += timedelta(seconds=1)
        if kind:
            data["type"] = kind
        return json.dumps(dict(timestamp=stamp.isoformat(), type=envelope, payload=data)).encode()

    def call(code, output):
        nonlocal serial
        serial += 1
        cid = f"tool-{serial}"
        yield event("response_item", "function_call", name="exec_command",
                    arguments=json.dumps({"cmd": code}), call_id=cid)
        yield event("response_item", "function_call_output", output=output, call_id=cid)

    yield event("session_meta", id=SID, source="cli")
    lines = [f"Step {n:03}: validate daily import for the next collection." for n in range(100)]
    lines[27] = "Step 027: checkpointSync finished"
    long_result = "\n".join(lines)
    for index, request in enumerate((
        "Find checkpointSync and show the matching line.",
        "Find checkpointSync and show the matching line.",
        "Improve it further.",
        "Which plots are supported by this paper?",
        "Check figure references in this paper.",
        "Check Git status and test entry points before sync.",
        "Check Git status and test entry points before sync.",
        "Locate the checkpoint in this file and show the surrounding lines.",
    )):
        tid = f"turn-{index}"
        yield event("event_msg", "task_started", turn_id=tid)
        yield event("event_msg", "user_message", message=request)
        if index < 3:
            yield from call("Get-Content pipeline.txt", long_result)
            yield from call("rg checkpointSync pipeline.txt", lines[27])
        if index in (5, 6):
            yield from call("git status --short", " M pipeline.txt")
        if index == 7:
            # Synthetic trace for the evidence parser. No command is executed.
            yield from call("cat skills/focused-read/SKILL.md", "---\nname: focused-read\n---\n")
            yield from call("python skills/focused-read/scripts/focus.py pipeline.txt --lines 28-28",
                            "区间 1 行\n28: Step 027: checkpointSync finished")
        incoming = 2000 + 1000 * index
        usage = dict(input_tokens=incoming, cached_input_tokens=incoming-1400,
                     output_tokens=120, reasoning_output_tokens=20, total_tokens=incoming+120)
        yield event("token_usage_record", thread_id=SID, turn_id=tid,
                    response_id=f"response-{index}", usage=usage)
