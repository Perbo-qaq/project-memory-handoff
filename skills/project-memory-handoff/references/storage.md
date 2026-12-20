# 保存与恢复

在项目外运行。以下为 PowerShell 示例，替换路径。草稿和工具应放在项目目录之外。以下命令不依赖全局规则。

```powershell
$v = "$HOME\.codex\skills\project-memory-handoff\scripts\verify_state.py"
$r = 'D:\project'
$d = 'D:\drafts'
python -I -X utf8 $v check --root $r
# 开始读记忆前取得版本。若已经读过，使用当时 check 的 TOKEN，不可用新值强行覆盖。
$t = python -I -X utf8 $v token --root $r
if ($LASTEXITCODE -ne 0) { throw 'token unavailable' }
# 在项目外准备草稿后，首次建立基线
python -I -X utf8 $v save --root $r --expect $t --put "LATEST=$d\latest.md" --put "MEMORY.md=$d\memory.md" --put "PITFALLS.md=$d\pitfalls.md" --put "handoffs/INDEX.md=$d\index.md"
if ($LASTEXITCODE -eq 0) { python -I -X utf8 $v check --root $r }
```

- 日常存盘只传有变化的项，如 `--put "LATEST=$d\latest.md"`。可选 `--put "RUNS.md=$d\runs.md"`、`--put "EVIDENCE.md=$d\evidence.md"`。每项提交完整文件。正式交班同时加 `--put "handoffs/20261220_091530_topic.md=$d\latest.md"` 与追加后的 INDEX，原索引字节及换行必须原样保留。文件名用实际时间，旧短报拒绝重写。
- 版本号绑定项目路径、Git 分支/提交/暂存、当前记忆正文与独立基线。若工作中发生预期的提交或暂存变化，核对记忆仍一致后按新版本合并。它不锁定工作区。保存会接受当时文件状态，保存前复核 check 中的变化，未知差异先调查，不能靠刷新基线消除警告。完成后再次 check。缺基线时先人工核实项目身份、原交接与当前事实。
- 多分支可在每条命令加 `--lane featureA` 使用 LATEST.featureA.md 和 state.featureA.json。默认沿用已有分支短报，否则共享 LATEST.md。显式 `--lane -` 选共享。公共文档变化会让其他分支重新核对。
- 脚本用排他锁协调保存，替换前备份至 .project-memory/backups/UTC时间/，每个文件单独原子替换，最后发布 state.json。多文件不保证整体回滚。冲突时读取差异合并，禁止无条件重试。意外中断先检查写入进程、锁及备份，确认没有活动写入后再按授权恢复。恢复正文可从备份作草稿重存，索引追加纠正行。损坏基线须先单独保留并人工核查后再重建。不要并发使用外部编辑器直接改记忆。
- `snapshot` 只输出当前完整 JSON，不保存。check 最多列 25 个差异，更多时在本地比较基线和 snapshot，避免把全量清单贴入聊天。audit 发现提醒返回 1。

## 覆盖范围

默认递归扫描项目，含未跟踪和被忽略的普通文件。小于等于 8 MiB 用 SHA-256，大文件只比大小及纳秒修改时间。对重要大文件在 save 时重复传 `--critical "inputs/model.cas.h5"` 强制全量校验。对已存在的必要目录或文件用 `--watch "results"`，缺失时报未核实。两者只收项目内相对路径，保存在基线中。修改范围可用 save 的 `--reset-scope` 同时重列所需项。

跳过 .git、.venv、venv、node_modules、常见 Python 缓存和链接/重解析点内容。记忆目录只核对当前 LATEST、四类主文档和 INDEX，备份与历史短报不参与。COVERAGE 报告内容校验、元数据与跳过项数量。文件总量很大时选准确的项目根，避免扫描用户目录或整盘。活动日志会产生正常变化，读取中变动会报未核实。基线含路径及散列，留在本地并按项目权限管理。
