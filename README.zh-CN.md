[English](README.md) · [简体中文](README.zh-CN.md)

# Codex Skill Replay

如果你总让 Codex 重做同一件事，可以从本地会话找出高消耗步骤，把它们做成可审阅的技能，再核对 Codex 是否真的调用了脚本。

[![用合成数据实际运行六个案例。四项减少了文本，短日志和干净仓库两项增加。](docs/demo.svg)](#快速开始)

## 快速开始

```text
请按 https://github.com/wind127/codex-skill-replay 的快速开始在本机运行合成演示，返回六项核验结果，不读取个人会话，不安装技能。
```

只需 Git 和 Python 3.10 以上版本，无需密钥、额外软件包或在线服务。克隆后演示可离线运行。如果本机命令名是 `python3`，请用它替换 `python`。

```sh
git clone https://github.com/wind127/codex-skill-replay.git
cd codex-skill-replay
python replay.py demo
```

出现 **6 行 PASS** 和 `Demo complete. No personal sessions read. No skills installed.` 即演示成功。合成记录包含 8 次响应、44,960 个总 Token，其中 32,800 个为缓存输入。图中比较的是**字符数**，计入说明和调用命令。PASS 表示答案符合预期，其中两项实际消耗更高。

## 分析最近 30 天

仅在获准检查的 Codex 目录上运行，范围包括归档和子代理。命令行工具只输出统计，不导出会话，也不执行历史命令。

```sh
python replay.py audit --days 30 --replay 20
python replay.py audit --days 7 --json
```

默认读取 `CODEX_HOME` 或 `~/.codex`。可用 `--home DIR` 指定其他本地目录。比较之前先看覆盖警告。读取 `.jsonl.zst` 压缩记录需要 Python 3.14 以上版本，较早版本可另装 `zstandard`。安装可选依赖需要可用的软件包源。

| 要查的问题 | 报告提供的依据 |
|---|---|
| Codex 使用了多少 Token | 日志记录的输入、缓存输入、输出、推理和 UTC 每日用量。缓存和推理已经分别计入输入和输出。 |
| 哪些操作反复发生 | 按回传字符数排序的工具类别、重复正文、空轮询和截断标志。 |
| 哪些提示词值得改写 | 重复请求、简短确认、缺少明显验收条件的迭代请求。按规则筛选，需结合场景判断。 |
| 回放能不能省 | 同一轮读文件后紧接着按字面查找，最多抽取 20 例，核对命中行及位置。没有符合条件的样本会显示 0 例。 |

## 作为 Codex 技能使用

```sh
python replay.py install
python replay.py install --apply
```

第一条命令只预览。第二条在 `~/.agents/skills/codex-skill-replay` 中创建[主技能](skills/codex-skill-replay/SKILL.md)，包含运行程序和候选模板。四个助手不会一起启用，也不会修改全局规则。在新会话中可以这样说。

> 用 $codex-skill-replay 在本地复盘最近 30 天，选一项重复工作，实测更省的做法，先给依据，暂不修改配置。

遇到四种模板之外的重复任务，主技能会引导 Codex 用脱敏样例起草定制技能，并验证一个不该触发的场景。命令行工具只会生成内置模板的审阅副本。

## 审阅一个候选技能

| 技能 | 何时适用 | 何时跳过 |
|---|---|---|
| [focused-read](skills/codex-skill-replay/assets/recipes/focused-read/SKILL.md) | 按关键词或行号定位大文件片段 | 需要完整通读 |
| [figure-evidence](skills/codex-skill-replay/assets/recipes/figure-evidence/SKILL.md) | 核对论文图号、规划配图和取材 | 只润色一句图注 |
| [output-delta](skills/codex-skill-replay/assets/recipes/output-delta/SKILL.md) | 复查预计不变的长输出，比较两份文件 | 输出很短或持续变化 |
| [repo-finish-check](skills/codex-skill-replay/assets/recipes/repo-finish-check/SKILL.md) | 检查 Git 本地改动、上游和测试入口 | 只问当前分支名 |

```sh
python replay.py bench --skill focused-read
python replay.py stage focused-read --out candidates
python replay.py install focused-read --apply
python replay.py rules focused-read --lang zh
```

执行第三条前请审阅候选文件。安装命令复制**内置版本**，不会自动带入候选目录中的手动修改。若想一次生成所有推荐项，在新目录运行 `python replay.py audit --days 30 --stage review`。不会覆盖同名技能。仓库检查需要 Git，PDF 文本提取需要 `pypdf`。DOCX、Markdown、TeX 和纯文本只用标准库。部分脚本用中文标记结果。

## 验证自动触发

`rules` 只打印建议，不会修改 AGENTS.md。确认规则和适用范围后再加入对应的指令文件。在独立新会话中用自然语言测试，每次一条，不写技能名。

1. 应触发的例子是“找出这份长日志里的所有重试标记，给出行号和上下各一行”。
2. 不应触发的例子是“这份只有一行的摘要里有几项通过？”
3. 运行 `python replay.py triggers --days 1`。单独验证某次任务时，用带 UTC 偏移量的 `--start` 和 `--end`，或用 `--home` 指向隔离的测试目录。

报告区分技能可见、尝试读取说明、发出脚本调用和返回匹配结果。有明确用户请求、且请求中没有点名技能时，才记作可能的隐式调用。没有可归属请求的子代理调用单列为未知。仅靠调用计数无法得知本来应该触发多少次。

[计量方法和局限](docs/method.md) · [同类项目调研](docs/landscape.md) · [MIT 许可证](LICENSE)
