---
name: repo-finish-check
description: Check Git changes, upstream state and test entry points. Use for local preflight before a repository handoff or sync.
---

Run from this skill folder with one or more repository roots. Each line of JSON corresponds to the same position in the input list.

```sh
python -I -B -X utf8 scripts/check.py REPO_A REPO_B
```

Staged and unstaged may overlap. Risk names include .env examples and require content review. Upstream none means unconfigured, unknown means unavailable, local uses existing refs only. Check filters_disabled and inspect affected files separately. Submodules are not fully inspected. A row with error has no valid counts.

Node and Python entries are candidates only. If verification was requested, check project instructions and actually run authorized tests. Distinguish unrelated changes. Before any authorized commit or push, verify identity, diffs, sensitive data, destination and visibility. Report local and remote status separately.
