---
name: output-delta
description: Check for changes in long logs or stable text snapshots. Prefer direct reads for short or continuously changing streams.
---

Run from this skill folder with UTF-8 input. Prefer outputs above 4000 characters that are likely to stay stable. Reuse the fingerprint only for identical sources, parameters, scope and encoding.

```sh
python -I -B -X utf8 scripts/delta.py --file CURRENT
python -I -B -X utf8 scripts/delta.py --file CURRENT --previous SHA256
python -I -B -X utf8 scripts/delta.py --file CURRENT --before OLD
```

Without --file the helper reads stdin. Pipe only approved local commands, capture the upstream exit status and pass --source-exit. A pipeline may change line endings. UNCHANGED only establishes text equality. Check source_exit, suspect_lines, trunc_hint and clipped. A fingerprint cannot recover the old text. To inspect changed spans use --before with an existing file. Verify errors and clipped regions before reporting success.
