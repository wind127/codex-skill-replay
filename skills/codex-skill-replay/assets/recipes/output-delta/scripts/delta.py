"""Compare UTF-8 text in memory. No commands are executed and no files are written."""
import argparse
import hashlib
import re
import sys
from pathlib import Path


ERROR = re.compile(
    r"\b(?:error\w*|fatal|fail(?:ed|ure|ures)?|traceback|panic|\w*exception)\b"
    r"|错误|失败|异常|崩溃|报错|拒绝访问|"
    r"(?:exit(?:ed with)?[ _-]?code|returncode)['\"]?[\s:=]+-?[1-9]", re.I
)
INCOMPLETE = re.compile(
    r"truncated output|(?:output|tokens?|lines?) (?:was )?truncated|"
    r"output (?:omitted|clipped)|已截断|输出截断|省略了?\s*\d+\s*行", re.I
)


def fingerprint(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def span(old, new):
    """Bound line changes by exact common prefix and suffix in linear time."""
    start = 0
    end_old, end_new = len(old), len(new)
    while start < min(end_old, end_new) and old[start] == new[start]:
        start += 1
    while end_old > start and end_new > start and old[end_old-1] == new[end_new-1]:
        end_old -= 1
        end_new -= 1
    return start, end_old, end_new


def preview(body, room):
    if len(body) <= room:
        return body
    # Keep a suspicious line from the middle as well as the start and end.
    marker = "\n[…]\n"
    match = ERROR.search(body)
    if match and room >= 100:
        n = (room - 2 * len(marker)) // 4
        mid = max(n, min(match.start() - n // 2, len(body) - 3*n))
        return body[:n] + marker + body[mid:mid+2*n] + marker + body[-n:]
    n = (room - len(marker)) // 2
    return body[:n] + marker + body[-n:] if n > 0 else ""


def _report(text, previous, budget, before=None, source_exit=None):
    if budget < 256:
        raise ValueError("budget must be at least 256 characters")
    if previous is not None and not re.fullmatch(r"[0-9a-fA-F]{64}", previous):
        raise ValueError("previous must be a 64-digit SHA-256 hex string")
    key = fingerprint(text)
    lines = text.splitlines(keepends=True)
    suspect = sum(bool(ERROR.search(line)) for line in lines)
    state = "BASELINE" if previous is None else (
        "UNCHANGED" if previous.lower() == key else "CHANGED")
    status = "?" if source_exit is None else str(source_exit)
    header = (f"{state} sha256={key} chars={len(text)} lines={len(lines)} "
              f"source_exit={status} suspect_lines={suspect} "
              f"trunc_hint={int(bool(INCOMPLETE.search(text)))}")
    if state == "UNCHANGED":
        return header
    body = text
    if before is not None:
        old = before.splitlines(keepends=True)
        start, a, b = span(old, lines)
        body = (f"span from L{start+1} old_count={a-start} new_count={b-start}\n"
                + "".join("- " + repr(line) + "\n" for line in old[start:a])
                + "".join("+ " + repr(line) + "\n" for line in lines[start:b]))
    cropped = len(header) + len(" clipped=0\n") + len(body) > budget
    header += f" clipped={int(cropped)}"
    return header + "\n" + preview(body, budget - len(header) - 1)


def check(text, previous=None, budget=4000):
    """Compare a text with a previous fingerprint. Budget includes the header."""
    return _report(text, previous, budget)


def read(path):
    if path is None:
        if sys.stdin.isatty():
            raise ValueError("provide --file or pipe UTF-8 text to stdin")
        data = sys.stdin.buffer.read()
    else:
        if str(path).startswith(("\\\\", "//")) or not path.is_file():
            raise ValueError("input must be an existing regular file")
        data = path.read_bytes()
    return data.decode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, help="current file, default stdin")
    parser.add_argument("--source-exit", type=int, help="exit code from upstream command")
    parser.add_argument("--budget", type=int, default=4000)
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--previous", help="SHA-256 from a previous observation")
    options.add_argument("--before", type=Path, help="existing previous file, for line spans")
    options.add_argument("--fingerprint-only", action="store_true")
    args = parser.parse_args()
    try:
        text = read(args.file)
        old = read(args.before) if args.before is not None else None
        previous = fingerprint(old) if old is not None else args.previous
        if args.source_exit is not None and not -(2**31) <= args.source_exit < 2**32:
            raise ValueError("source exit must be a 32-bit process code")
        if args.fingerprint_only:
            if args.source_exit:
                print(f"source_exit={args.source_exit}", file=sys.stderr)
            result = fingerprint(text)
        else:
            result = _report(text, previous, args.budget, old, args.source_exit)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    sys.stdout.buffer.write(result.encode("utf-8") + b"\n")
    return int(bool(args.source_exit))


if __name__ == "__main__":
    sys.exit(main())
