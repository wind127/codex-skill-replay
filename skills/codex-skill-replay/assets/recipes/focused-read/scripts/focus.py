"""只读定位文本。输出限制按 Unicode 字符计算。"""
import argparse
from collections import deque
from io import StringIO
from pathlib import Path
import sys


def _select(lines, query=None, context=2, budget=4000, interval=None):
    if budget < 128 or not 0 <= context <= 100:
        raise ValueError("预算不得小于 128，上下文须在 0 到 100 之间")
    if interval is None:
        if not query or "\n" in query or "\r" in query:
            raise ValueError("关键词须为非空单行文本")
    else:
        start, end = interval
        if not 1 <= start <= end:
            raise ValueError("行段应满足 1 ≤ 起点 ≤ 终点")
        context = 0

    # Separate matches and neighbours so a long preamble cannot hide the hit.
    matches, neighbours = {}, {}
    before = deque(maxlen=context)
    count = selected = after = used = nearby = 0
    clipped = False
    room = budget - 64  # reserve the brief count and omission notice

    def keep_neighbour(n, line):
        nonlocal nearby, selected
        selected += 1
        if nearby + len(line) <= room:
            row = f"{n}: {line}"
            neighbours[n] = row
            nearby += len(row) + 1

    for n, line in enumerate(lines, 1):
        if interval and n > end:
            break
        if "\x00" in line:
            raise ValueError("发现空字符，请确认是文本文件且编码正确")
        line = line.rstrip("\r\n")
        if (n >= start if interval else query in line):
            count += 1
            selected += 1
            for previous in before:
                keep_neighbour(*previous)
            before.clear()
            after = context
            prefix = f"{n}: "
            available = room - used - len(prefix) - 1
            if len(line) > available:
                if matches:
                    # Keep a contiguous prefix of the match list.
                    used = room
                    continue
                clipped = True
                pos = line.find(query) if query else 0
                width = available - 2
                offset = max(0, min(pos - max(0, width - len(query or "")) // 2,
                                    len(line) - width))
                line = ("…" if offset else "") + line[offset:offset+width] + (
                    "…" if offset + width < len(line) else "")
            row = prefix + line
            matches[n] = row
            used += len(row) + 1
        elif after:
            keep_neighbour(n, line)
            after -= 1
        elif context:
            before.append((n, line[:room + 1]))

    if not count:
        return ("区间内无内容" if interval else "无匹配"), False
    shown = matches.copy()
    for n, row in neighbours.items():
        if used + len(row) + 1 <= room:
            shown[n] = row
            used += len(row) + 1
    header = ("区间" if interval else "命中") + f" {count} 行"
    if interval and count < end - start + 1:
        header += "，已到文件末尾"
    if selected > len(shown):
        header += f"，省略 {selected - len(shown)} 行（含上下文）"
    if len(matches) < count:
        header += f"，缺 {count - len(matches)} 条命中"
    if clipped:
        header += "，长行截断"
    return "\n".join([header, *(shown[i] for i in sorted(shown))]), True


def focus(text, query, context=2, budget=4000):
    """Return a numbered, bounded slice of in-memory text."""
    return _select(StringIO(text, newline=None), query, context, budget)[0]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--find")
    mode.add_argument("--lines", metavar="A-B")
    parser.add_argument("--context", type=int, default=2)
    parser.add_argument("--budget", type=int, default=4000)
    parser.add_argument("--encoding", default="utf-8-sig")
    args = parser.parse_args(argv)
    interval = None
    if args.lines is not None:
        try:
            a, b = args.lines.split("-")
            interval = int(a), int(b)
        except ValueError:
            parser.error("行段须为 A-B，如 12-40")
    try:
        if str(args.file).startswith(("\\\\", "//")) or not args.file.is_file():
            raise ValueError("请指定可读的本地普通文件")
        with args.file.open(encoding=args.encoding) as stream:
            reply, ok = _select(stream, args.find, args.context, args.budget, interval)
    except (OSError, LookupError, UnicodeError) as exc:
        print(f"读取失败（{type(exc).__name__}），请检查文件与编码", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"参数或内容错误（{exc}）", file=sys.stderr)
        return 2
    sys.stdout.write(reply)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
