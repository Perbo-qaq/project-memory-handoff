[![CI](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml/badge.svg)](https://github.com/Perbo-qaq/project-memory-handoff/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

中文 | [English](README_EN.md)

# Project Memory Handoff

面向长周期研发与科研项目的 Codex 交接技能。当前版本为 **2.0.0**，支持 Git 仓库和普通文件夹。通过 Markdown 保存决策、失败经验与最近进度，用独立快照检查接班时哪些文件已变化。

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

科研项目可以选用 RUNS.md 登记实验或算例，用 EVIDENCE.md 追踪结论依据。旧版项目需先核实旧记录，再建立新版基线。

## 校验范围与限制

- 不超过 8 MiB 的普通文件按 SHA-256 校验。大文件默认比较大小和修改时间，可用 `--critical` 对重要文件做完整校验，也可用 `--critical "cases/**/config.json"`。存盘前会检查疑似凭据和本机路径，--strict 会拒绝写入。部分缓存目录、链接和历史归档不参与内容校验。
- 保存会检查版本并加锁。脚本先暂存整批文件。中断后按 check 提示运行 rollback，可恢复该次事务的备份。详情见[保存与恢复](skills/project-memory-handoff/references/storage.md)。
- 本机 PID 和 Slurm 作业查询按需调用。远端查询需要预先配置可信 SSH 连接。作业状态和计算质量需分别确认。详见[运行核验](skills/project-memory-handoff/references/runtime.md)。
- 项目记忆可能包含文件名、实验参数和日志位置。共享前核对内容，避免把私有项目记录、密钥或凭据提交到仓库。

## 测试

```sh
python -I -B -X utf8 tests/test_v2.py
```

19 项测试使用临时项目，需要 Git。覆盖内容变化、缺失基线、并发写入、历史备份、交接归档、分支记录和本机进程查询。Slurm 测试使用模拟返回值，不连接集群。

[版本记录](CHANGELOG.md) · [MIT 许可证](LICENSE)
