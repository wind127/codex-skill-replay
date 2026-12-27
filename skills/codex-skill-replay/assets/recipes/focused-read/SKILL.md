---
name: focused-read
description: Locate keywords and line ranges in large local text files. Use for targeted checks in long source files, manuscripts and logs.
---

Skip if the available excerpt is enough. Resolve the script relative to this skill folder.

```sh
python -I -B -X utf8 scripts/focus.py FILE --find LITERAL --context 2
python -I -B -X utf8 scripts/focus.py FILE --lines 80-105
```

Matches are literal and case sensitive. Line numbers are one-based and inclusive. The default budget is 4000 characters. Overlapping context is merged. If the header reports missing hits (缺) or a clipped line (截断), retry with `--context 0 --budget 16000` or request the relevant range. Omitted context (省略) may need a follow-up. Exit 1 means empty, 2 means input or argument error. A slice cannot establish a full-document conclusion.
