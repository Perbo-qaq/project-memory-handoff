# Project Memory Handoff

**让 Codex 在新对话里接着做上次的项目。** 交班时，它把项目背景、研究规划、已完成成果和技术决策分别写入项目目录。接班时，它检查文件变化，找回上次做到哪一步、哪些方法已经试过，以及结论依据在哪里。

例如，你可以问“上次做过这个验证吗？” Codex 可以沿着记录找到原始报告，说明当时检验了哪个版本、覆盖了哪些条件，帮你判断还需要补做什么。

适用于长期开发、实验研究和工程计算。记录保存在本地 `.project-memory/`，使用 Markdown，可直接阅读和编辑。Git 仓库和普通文件夹都能用。

[![CI](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml/badge.svg)](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

中文 | [English](README_EN.md)

## 安装

在仓库根目录运行以下命令。

```bash
python install.py --dry-run
python install.py
python install.py --upgrade
```

首次安装只需第二条。升级会备份现有版本，指定其他技能目录可加 `--target DIR`。

脚本使用 Python 3.9+ 标准库。Git 项目需要 git 命令。安装不会开启后台服务或修改全局规则。

## 开始使用

在目标项目中向 Codex 发送以下指令。首次初始化前确认实际项目根目录。

| 指令 | 作用 |
|---|---|
| 初始化项目记忆 | 创建长期记忆、失败记录、最近交接和索引 |
| 存盘 | 更新进度与校验基线，备份被替换的文件 |
| 交班 | 保存带时间戳的短报并追加索引 |
| 接班 | 检查本地状态差异，核实当前任务和授权范围 |
| 整理记忆 | 识别未核实项、超长文件和需要归档的记录 |

## 多个 Agent 怎样接力

例如，先由一个 Agent 写实现，另一个复核，最后一个整理交付。你可以直接说：

> 按实现、复核、交付的顺序串行处理。每一步写清改了什么、怎么验证、下一位要做什么。遇到阻塞就停在当前步骤。

每次只允许一位执行者通过技能交班。后继认领时检查文件变化，前一步未完成或检查发现意外变化时停止。交接记录保存在项目里，换对话后仍能接续。[查看命令与中断恢复](skills/project-memory-handoff/references/relay.md)

队列需要各执行者使用同一工作目录和支持接力的版本。它不启动 Agent，也不能阻止外部程序直接修改文件。单人任务无需启用。

## 长期记忆怎么查

| 你想知道什么 | 记录位置 |
|---|---|
| 项目解决什么问题，范围是什么？ | `BACKGROUND.md` |
| 下一步做什么，依赖哪些条件？ | `PLAN.md` |
| 做过哪些验证，原始证据在哪里？ | `EVIDENCE.md` |
| 当时为什么选这个方案？ | `DECISIONS.md` |

`MEMORY.md` 提供导航，`handoffs/LATEST.md` 保存最近进度。还可以用 `RUNS.md` 登记实验或算例。

已有项目可对 Codex 说“保留原记录，把长期记忆分成四册”。[迁移步骤](skills/project-memory-handoff/references/storage.md#分册迁移)说明如何核对旧资料、备份和保存。

## 校验范围与限制

- 不超过 8 MiB 的普通文件按 SHA-256 校验。大文件默认比较大小和修改时间，可用 `--critical` 对重要文件做完整校验，也可用 `--critical "cases/**/config.json"`。存盘前会检查疑似凭据和本机路径，--strict 会拒绝写入。部分缓存目录、链接和历史归档不参与内容校验。
- 保存会检查版本并加锁。脚本先暂存整批文件。中断后按 check 提示运行 rollback，可恢复该次事务的备份。详情见[保存与恢复](skills/project-memory-handoff/references/storage.md)。
- 本机 PID 和 Slurm 作业查询按需调用。远端查询需要预先配置可信 SSH 连接。作业状态和计算质量需分别确认。详见[运行核验](skills/project-memory-handoff/references/runtime.md)。
- 项目记忆可能包含文件名、实验参数和日志位置。共享前核对内容，避免把私有项目记录、密钥或凭据提交到仓库。

## 测试

```sh
python -I -B -X utf8 -m unittest discover -s tests
```

19 项测试使用临时项目，需要 Git。覆盖内容变化、缺失基线、并发写入、历史备份、交接归档、分支记录和本机进程查询。Slurm 测试使用模拟返回值，不连接集群。

[版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE)
