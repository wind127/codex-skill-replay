# Related projects / 同类项目

GitHub API snapshot on 2026-12-27. Dates link to the latest substantive change on the default branch at the time of review (UTC). Feature comparisons cover the linked documentation, without running third-party code.

2026-12-27 通过 GitHub API 核对 Star 数。日期链接指向当时默认分支最近一次实质更新，按 UTC 计。功能对比依据公开文档，未运行第三方代码。

| Project / 项目 | Stars | Update / 更新 | Audience, demo and start / 用户、演示和上手 |
|---|---:|---|---|
| [CodeBurn](https://github.com/getagentseal/codeburn) | 12,195 | [2026-12-27](https://github.com/getagentseal/codeburn/commit/0eca7d5a561a91bf1e03dc816f99643241b8dd08) | Developers can drill into session costs in a [desktop and terminal demo](https://github.com/getagentseal/codeburn/blob/main/assets/readme/all-surfaces.gif). Run `npx codeburn` on Node 22.15+. <br>开发者可看动图了解如何追溯单次会话成本，一条命令即可启动。 |
| [Task Observer](https://github.com/rebelytics/one-skill-to-rule-them-all) | 4,280 | [2026-12-23](https://github.com/rebelytics/one-skill-to-rule-them-all/commit/dc737c8bc563b3752044f3192075a2a4a0c58457) | Claude skill authors review proposed changes based on recurring corrections. Follow [Quick install](https://github.com/rebelytics/one-skill-to-rule-them-all#quick-install), activate the skill, then check a new session. <br>用文字案例展示如何将反复纠正转成待审修改。安装技能后还需配置激活，并在新会话中核验。 |
| [Hivemind](https://github.com/activeloopai/hivemind) | 1,684 | [2026-12-16](https://github.com/activeloopai/hivemind/commit/d4ddc839be9990abc6d07872d0831a76b0e427d0) | Teams share skills from agent traces. A migration example and [benchmark](https://github.com/activeloopai/hivemind#benchmarks) illustrate shared memory. Install `@deeplake/hivemind`, run `hivemind codex install`, sign in and restart. <br>团队通过云端共享经验。迁移案例和问答基准展示复用效果。安装 Codex 钩子后登录并重启。 |

CodeBurn diagnoses rereads and compares periods. Task Observer stages changes for approval and tests behavior. Hivemind benchmarks shared memory on a question set. None of these examples shows how to connect a recurring local Codex expense to a specific recipe, replay it on comparable inputs, then check for actual use in later calls. That is the question behind Codex Skill Replay. An isolated replay cannot establish future savings.

CodeBurn 能找出反复读文件的开销并比较时段，Task Observer 把技能修改留给用户审核并测试行为，Hivemind 衡量共享记忆对问答的影响。这些示例没有演示如何从本地 Codex 历史开销选出具体流程、用同类输入复测，再核对后续调用。Codex Skill Replay 关注这几个步骤。单次回放不能证明未来能节省多少 Token。

GitHub repository searches / 仓库检索条件

- [`codex token usage stars:>100 pushed:>2026-09-01`](https://github.com/search?q=codex+token+usage+stars%3A%3E100+pushed%3A%3E2026-09-01&type=repositories)
- [`sessions skills stars:>100 pushed:>2026-09-01`](https://github.com/search?q=sessions+skills+stars%3A%3E100+pushed%3A%3E2026-09-01&type=repositories)
- [`"reusable skills" stars:>200 pushed:>2026-09-01`](https://github.com/search?q=%22reusable+skills%22+stars%3A%3E200+pushed%3A%3E2026-09-01&type=repositories)
