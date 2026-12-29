[English](README.md) · [简体中文](README.zh-CN.md)

# Codex Skill Replay

If you keep asking Codex to repeat the same work, find the expensive steps in local sessions, turn them into reviewable skills, and check whether Codex actually runs them.

[![Six real helper runs on synthetic data. Four send less text, while a short log and a clean repository cost more.](docs/demo.svg)](#quick-start)

## Quick start

```text
Follow the Quick start at https://github.com/wind127/codex-skill-replay on this machine, run only the synthetic demo and report the six checks without reading personal sessions or installing skills.
```

Run these commands with Git and Python 3.10+ (use `python3` if needed). After cloning, the demo runs offline with no extra packages or API key.

```sh
git clone https://github.com/wind127/codex-skill-replay.git
cd codex-skill-replay
python replay.py demo
```

Look for **6 rows ending in PASS** and this final line.

```text
Demo complete. No personal sessions read. No skills installed.
```

PASS means the answer matched. Four cases used fewer **characters**, including instructions and calls. The short log and clean repository used more. The separate token totals cover 8 synthetic responses and 44,960 tokens, including 32,800 cached input tokens.

### Reading the demo

Each row lists the original size, the size with the helper, the percentage change and the correctness check. A positive percentage means more text. A `FAIL` row or a mismatched replay returns exit code 1. Check the named case with `python replay.py bench` before using a helper. Exit code 2 indicates an input, coverage or local file error. Check the command's `--help` and local permissions. If the optional tokenizer is unavailable, omit `--tokens` for a character comparison.

Only `rules` accepts `--lang`. For example, `python replay.py rules focused-read --lang zh` prints a Chinese suggestion. Help, demo output and error messages stay in English. [中文结果与排错说明](README.zh-CN.md#如何读懂演示结果)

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

**Preview the [main skill](skills/codex-skill-replay/SKILL.md).** Look for `PREVIEW  /  codex-skill-replay`. This command writes no files.

```sh
python replay.py install
```

**Install only after reviewing the source.** This creates `~/.agents/skills/codex-skill-replay` with the runner and four recipe templates. The helpers stay inactive and your instructions stay unchanged. Existing skill directories are never overwritten.

```sh
python replay.py install --apply
```

In a fresh Codex session, try this on a local history you have permission to review.

> Use $codex-skill-replay to review my last 30 days locally. Pick one repeated task, test a smaller workflow, and show the evidence before changing anything.

For a recurring pattern outside the four recipes, the main skill guides Codex through a custom draft with sanitized examples and a negative control. The CLI only stages reviewed, bundled source files.

## Review a candidate

| Recipe | Use it when | Skip it when |
|---|---|---|
| [focused-read](skills/codex-skill-replay/assets/recipes/focused-read/SKILL.md) | Finding a keyword or line range in a large file | You need a complete review |
| [figure-evidence](skills/codex-skill-replay/assets/recipes/figure-evidence/SKILL.md) | Locating figure references or planning plots from a paper | You are just polishing a caption |
| [output-delta](skills/codex-skill-replay/assets/recipes/output-delta/SKILL.md) | Rechecking stable long outputs or comparing two files | The stream is short or changes continuously |
| [repo-finish-check](skills/codex-skill-replay/assets/recipes/repo-finish-check/SKILL.md) | Checking Git changes, upstream and test candidates | You just need the branch name |

**Test and stage a copy.** These commands check the long and short logs, then copy the helper into `candidates/focused-read/` for review.

```sh
python replay.py bench --skill focused-read
python replay.py stage focused-read --out candidates
```

**Review before installing.** Check `SKILL.md` and `scripts/focus.py` in the candidate folder. The next command installs the **bundled version** in `~/.agents/skills/focused-read`. Edits to the candidate copy stay in `candidates/`.

```sh
python replay.py install focused-read --apply
```

To stage all recommendations from an authorized local history, run `python replay.py audit --days 30 --stage review` with a fresh `review/` folder. The repository helper needs Git. PDF text extraction needs `pypdf`. DOCX, Markdown, TeX and plain text use the standard library. Some helper output labels are in Chinese.

## Verify automatic use

`rules` prints suggested instructions and leaves `AGENTS.md` unchanged.

```sh
python replay.py rules focused-read
```

Add only the rules you approve at the intended scope. Start fresh sessions, one natural request per test, without typing a skill name.

1. Positive example — “Find all retry markers in this large log, include line numbers and one line of context.”
2. Negative example — “How many checks passed in this one-line summary?”
3. Run `python replay.py triggers --days 1`. To isolate one test, use `--start` and `--end` with explicit UTC offsets or point `--home` at an isolated test home.

The report separates a visible skill, a read attempt, a script invocation and a matching tool result. An implicit-use signal needs a known user request without a direct skill mention. Child-agent calls with no attributable request remain unknown. Counts alone cannot tell you how many tasks *should* have matched.

[Measurement and limitations](docs/method.md) · [Related projects](docs/landscape.md) · [MIT license](LICENSE)
