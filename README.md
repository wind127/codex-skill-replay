[English](README.md) · [简体中文](README.zh-CN.md)

# Codex Skill Replay

If you keep asking Codex to repeat the same work, find the expensive steps in local sessions, turn them into reviewable skills, and check whether Codex actually runs them.

[![Six real helper runs on synthetic data. Four send less text, while a short log and a clean repository cost more.](docs/demo.svg)](#quick-start)

## Quick start

```text
Follow the Quick start at https://github.com/wind127/codex-skill-replay on this machine, run only the synthetic demo and report the six checks without reading personal sessions or installing skills.
```

Git and Python 3.10+ are enough. No API key, package install or service is required. After cloning, the demo runs offline. Use `python3` if your Python command has that name.

```sh
git clone https://github.com/wind127/codex-skill-replay.git
cd codex-skill-replay
python replay.py demo
```

Look for **6 PASS rows** and `Demo complete. No personal sessions read. No skills installed.` The synthetic ledger has 8 responses, 44,960 total tokens and 32,800 cached input tokens. The chart uses **characters**, including instructions and calls. Two cases get more expensive. A passing check means the answer matched, regardless of cost.

## Audit the last 30 days

Run this only on a Codex home you are allowed to inspect. It includes archived sessions and child agents. The CLI reports counts without exporting conversations or executing recorded commands.

```sh
python replay.py audit --days 30 --replay 20
python replay.py audit --days 7 --json
```

The default home is `CODEX_HOME` or `~/.codex`. Use `--home DIR` for another local home. Look at coverage flags before comparing periods. For compressed `.jsonl.zst` files, use Python 3.14+ or install `zstandard` on earlier Python versions. The optional install requires a package source.

| What to check | What the report can establish |
|---|---|
| Session usage | Recorded input, cached input, output, reasoning and UTC daily totals. Cache and reasoning are subsets. |
| Repeated work | Tool categories ranked by returned characters, repeated bodies, empty polls and truncation markers. |
| Prompt patterns | Repeated requests, terse acknowledgements and iteration prompts without obvious checks. These are heuristics. |
| Historical replay | Up to 20 qualifying file reads followed by a literal lookup in the same turn. The comparison checks matching lines and positions. Zero eligible cases is a valid result. |

## Use it as a Codex skill

```sh
python replay.py install
python replay.py install --apply
```

The first command previews. The second creates the [main skill](skills/codex-skill-replay/SKILL.md) in `~/.agents/skills/codex-skill-replay`. It includes its runner and recipe assets. It does not install four active helpers or edit your instructions. Try this in a fresh Codex session.

> Use $codex-skill-replay to review my last 30 days locally. Pick one repeated task, test a smaller workflow, and show the evidence before changing anything.

For a recurring pattern outside the four recipes, the main skill guides Codex through a custom draft with sanitized examples and a negative control. The CLI only stages reviewed, bundled source files.

## Review a candidate

| Recipe | Use it when | Skip it when |
|---|---|---|
| [focused-read](skills/codex-skill-replay/assets/recipes/focused-read/SKILL.md) | Finding a keyword or line range in a large file | You need a complete review |
| [figure-evidence](skills/codex-skill-replay/assets/recipes/figure-evidence/SKILL.md) | Locating figure references or planning plots from a paper | You are just polishing a caption |
| [output-delta](skills/codex-skill-replay/assets/recipes/output-delta/SKILL.md) | Rechecking stable long outputs or comparing two files | The stream is short or changes continuously |
| [repo-finish-check](skills/codex-skill-replay/assets/recipes/repo-finish-check/SKILL.md) | Checking Git changes, upstream and test candidates | You just need the branch name |

```sh
python replay.py bench --skill focused-read
python replay.py stage focused-read --out candidates
python replay.py install focused-read --apply
python replay.py rules focused-read
```

Review the staged files before the third command. Installation copies the **bundled** version, never local edits. To stage every recommendation in a new folder, run `python replay.py audit --days 30 --stage review`. Existing skill directories are never overwritten. Git is required for the repository helper. PDF text extraction needs `pypdf`; DOCX, Markdown, TeX and plain text use the standard library. Some helper output labels are in Chinese.

## Verify automatic use

`rules` prints suggested instructions. It never edits AGENTS.md. After approving your chosen rules, add them only at the intended scope. Start fresh sessions, one natural request per test, without typing a skill name.

1. Positive example — “Find all retry markers in this large log, include line numbers and one line of context.”
2. Negative example — “How many checks passed in this one-line summary?”
3. Run `python replay.py triggers --days 1`. To isolate one test, use `--start` and `--end` with explicit UTC offsets or point `--home` at an isolated test home.

The report separates a visible skill, a read attempt, a script invocation and a matching tool result. An implicit-use signal needs a known user request without a direct skill mention. Child-agent calls with no attributable request remain unknown. Counts alone cannot tell you how many tasks *should* have matched.

[Measurement and limitations](docs/method.md) · [Related projects](docs/landscape.md) · [MIT license](LICENSE)
