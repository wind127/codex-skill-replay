# What the numbers mean / 如何理解结果

[English](../README.md) · [简体中文](../README.zh-CN.md)

## Session accounting / 会话用量

Scan ordinary files under `sessions/` and `archived_sessions/`. The UTC window includes events at `--start` and excludes those at `--end`. Both bounds use the same parser as the event timestamps. Include an offset such as `Z`, `+05:30` or `+0530`. The window can begin in an old thread. A wide scan may read many GB even for a short period. No history index is created.

- Prefer per-response `token_usage_record.usage` for each thread. Count each response ID once at its earliest valid occurrence across live and archived files. A later copy cannot move a response into the window or onto a different UTC day. Skip foreign records and inherited prefixes. A fork without a boundary is treated conservatively.
- For a thread with no usable per-response records, use positive deltas of `token_count` cumulative snapshots. Use the largest valid total observed before the window as the baseline. For equal timestamps, process smaller totals first. Repeated counters add nothing. The two sources are never summed. In a mixed migration, legacy-only portions of a thread with direct records can be missed.
- Subagents contribute their own new requests. `total_tokens = input_tokens + output_tokens`. Subtract cached input **once** to measure uncached input. Reasoning is part of output. This is not a billing calculator.
- The JSON includes `valid_files`, `issues`, daily counts, long contexts (at least 100,000 input tokens) and compaction events. Partial reads can still produce numbers. Check flags for missing compression support, counter regressions, unreadable files or incomplete forks. Input with no readable headers returns exit 2.

按事件时间取 UTC 区间，包含 `--start`，不包含 `--end`。起止时间与事件时间使用同一解析规则，请带上 `Z`、`+05:30` 或 `+0530` 等时区标记。旧会话也可能有窗口内的新工作，因此短时间段仍可能扫描大量文件。逐响应计量优先，同一响应标识按活动文件和归档文件中最早的有效时间计入一次。跨日重放不会改变归属日期，窗口前已有的响应不会重新计入。

线程没有可用逐响应记录时才用旧累计值差分。以窗口前最大的有效累计总量为基线，时间戳相同的记录按总量从小到大处理。格式切换期间，同一线程只有旧计量的部分可能漏计。子代理只计算自己的新请求。缓存和推理不可重复相加。先看 `issues`，部分文件不可读时仍可能得到非零结果。没有可读会话头时退出码为 2。

## Recurring work / 重复工作

Categories are fixed keywords in tool calls. A mixed shell command gets a single label. A match does not prove that every action in a command ran. Ignore binary attachments, trim common wrappers and compare normalized text bodies of at least 256 characters within one thread. A repeated observation can be warranted. Operation sizes are characters, not provider tokens. User-message duplicates ignore case and repeated whitespace. Same-turn mirrors of identical messages are collapsed. The prompt patterns cover common English and Chinese phrasing.

| Candidate | Review threshold |
|---|---|
| focused-read | Two read/search returns of at least 4,000 characters |
| figure-evidence | Two requests containing both paper and figure terms |
| output-delta | Two signals from repeated bodies of at least 4,000 characters or output comparison requests |
| repo-finish-check | Three signals from Git inspections or repository preflight requests |

分类和推荐都是待审线索。同一线程中比较至少 256 字符的正文，忽略常见的计时包装与首尾空白。用户消息忽略大小写和重复空白，同轮相同文本合并。长文件推荐需至少两次长读取或搜索，论文取材需两次相关请求，输出比较需两次重复长正文或比较请求，仓库预检需三次相关操作或请求。长正文以 4,000 字符为界。候选之间可能重叠。

## Fair comparisons / 对照实验

```sh
python replay.py bench --json
python replay.py bench --tokens
python replay.py audit --days 30 --replay 20 --tokens --json
```

The last two commands require a locally installed `tiktoken` with a populated `o200k_base` cache. The runner uses `TIKTOKEN_CACHE_DIR`, then `DATA_GYM_CACHE_DIR`, then the system temp directory's `data-gym-cache`. It checks the cached file and fails closed if not available. It does not download a tokenizer. The default character measurements need neither package nor cache.

The baseline includes the modeled read command and its complete input. The alternative includes SKILL.md once per case, modeled calls and actual in-memory helper text. Tests include short negative controls. The Git cases cover only status parsing. Optional historical replay compares a 2,400–100,000 character multiline return to a narrower search. The next call must contain a recognized literal search in the same turn. The lookup must preserve full lines and positions. A second, larger read counts against the skill. The sample is ordered, selective and uses hindsight. Missed matches fail the check. These comparisons cannot predict a monthly saving or semantic task quality.

Both commands that read user data process it locally. The runner never executes commands from logs. Avoid publishing even aggregate results without reviewing dates, counts and workflow details. An AI assistant invoking a CLI can see whatever the CLI prints. A helper that reads a specific file for a live task can return excerpts of that file.

默认比较 Unicode 字符数。可选的 `--tokens` 使用已经安装的 tiktoken 和本地 o200k_base 缓存，不会自动下载。原流程计算读取命令和完整输入，技能侧逐例计算说明、调用和真实返回，补查也计入。Git 案例只测状态解析。历史回放按顺序选择 2,400 到 100,000 字符的多行回传，查找词来自同轮下一次可识别的字面搜索。核对完整命中行及位置，不评价整项工作的质量，也不能外推月度降幅。

扫描器不会执行日志里的命令。调用它的 AI 助手能看到输出，具体技能在处理当前文件时也可能返回原文片段。即使只分享统计，也应先审查日期、数量与工作特征。

## Trigger acceptance / 触发验收

Use separate new sessions and a known set of tasks. Hold the task wording and files constant. Change only the approved routing rule. Run the same tests again. For example, to isolate a completed test, replace both dates below with the actual test times.

```sh
python replay.py triggers --start 2026-01-01T09:00:00+08:00 --end 2026-01-01T09:05:00+08:00 --json
```

- `listed` is a catalog or rule mention. `loaded` is a recognizable read request, excluding visible failures. `invoked` is a matching script call. `confirmed` requires a matching result under the same call identifier and no visible failure. Counts use distinct thread-turn pairs per recipe.
- A direct dollar-prefixed name in a known user request is explicit. A confirmed call without that mention is a possible implicit use. Child agents and missing requests stay unknown. A single task can use multiple helpers.
- Dynamic command construction, long commands, asynchronous returns and changing client formats can prevent confirmation. A matching signature is evidence, not proof that the whole task succeeded. For each case compare the final answer with an independent reference, including negative controls. Only divide confirmed positives by a known count of eligible test tasks.

新会话逐个测试，自然语言不出现技能名。对照组与实验组保持文件和措辞不变，只调整已经批准的路由规则。目录出现、读取说明、调用脚本和收到相同调用标识下的特征输出分别统计。显式点名以美元符号开头的技能名判断。看不到请求内容或缺少归属关系时计为未知。动态命令、长命令和异步结果可能漏检。用已知的适用任务数作分母，同时核对是否误触发，不能把一次调用看成整个任务成功。

## Reproduce / 复验

```sh
python -I -B -X utf8 -m unittest discover -s tests
python -I -B -X utf8 tools/render_demo.py
```

The SVG is generated from the current synthetic benchmark. The test suite skips the optional compressed-stream case when no Zstandard reader is available.

演示图由当前合成基准结果生成。没有压缩读取支持时，测试会跳过可选的真实压缩流案例。
