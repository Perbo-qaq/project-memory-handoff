# 保存与恢复

若 relay status 显示活动队列，请按[串行接力](relay.md)使用 relay pass。下文普通 save 示例只适用于没有活动队列时。RELAY.json 参与版本校验和事务恢复，block、resume、cancel 不会接纳工作区改动。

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
python -I -X utf8 $v save --root $r --expect $t --put "LATEST=$d\latest.md" --put "MEMORY.md=$d\memory.md" --put "BACKGROUND.md=$d\background.md" --put "PLAN.md=$d\plan.md" --put "EVIDENCE.md=$d\evidence.md" --put "DECISIONS.md=$d\decisions.md" --put "PITFALLS.md=$d\pitfalls.md" --put "handoffs/INDEX.md=$d\index.md"
if ($LASTEXITCODE -eq 0) { python -I -X utf8 $v check --root $r }
```

- 日常存盘只传有变化的项，如 `--put "LATEST=$d\latest.md"`。有算例台账时一并传入 RUNS.md。每项提交完整文件。正式交班同时加 `--put "handoffs/20261220_091530_topic.md=$d\latest.md"` 与追加后的 INDEX，原索引字节及换行必须原样保留。文件名用实际时间，旧短报拒绝重写。
- 版本号绑定项目路径、Git 分支/提交/暂存、当前记忆正文与独立基线。若工作中发生预期的提交或暂存变化，核对记忆仍一致后按新版本合并。它不锁定工作区。保存会接受当时文件状态，保存前复核 check 中的变化，未知差异先调查，不能靠刷新基线消除警告。完成后再次 check。缺基线时先人工核实项目身份、原交接与当前事实。
- 多分支可在每条命令加 `--lane featureA` 使用 LATEST.featureA.md 和 state.featureA.json。默认沿用已有分支短报，否则共享 LATEST.md。显式 `--lane -` 选共享。公共文档变化会让其他分支重新核对。
- 保存先备份到 .project-memory/backups/UTC时间/ 并暂存全部文件，再写入 COMMIT_PENDING，逐个原子替换，最后发布基线并清除标记。普通读取者可能短暂看到部分更改。脚本通过操作系统文件锁协调并发，禁止并发使用外部编辑器直接修改正文。
- check 提示 COMMIT_PENDING 时，确认写入已停止、项目和备份可信，按用户授权运行 `python -I -X utf8 $v rollback --root $r`。按标记指向的备份恢复原件，移除该次新建且内容未变的文件。外部改动或备份校验失败会停止回滚。恢复中断可重试，完成后再次 check。若只有残留锁，rollback 会清理已失效的标志并返回 NO_PENDING_TRANSACTION。异常终止可能留下 .stage-* 临时目录，避免分享。
- 对 save 的草稿逐行检查常见密钥、令牌、私钥头和疑似本机路径。默认仅警告类别和行号，仍会写入原文。`--strict` 在命中时返回 5 且不提交。请人工脱敏，扫描不能识别所有格式。
- save 可重复传 `--critical "*.yaml"` 或 `--critical-glob "cases/**/config.json"`。规则持久化至基线 config.critical_globs。无斜杠时按文件名匹配各层，带斜杠时按项目相对路径匹配，** 跨零到多层，区分大小写，允许暂时无匹配。仅覆盖扫描范围内的普通文件。
- `snapshot` 只输出当前完整 JSON，不保存。check 最多列 25 个差异，更多时在本地比较基线和 snapshot，避免把全量清单贴入聊天。audit 发现提醒返回 1。

## 覆盖范围

默认递归扫描项目，含未跟踪和被忽略的普通文件。小于等于 8 MiB 用 SHA-256，大文件只比大小及纳秒修改时间。对重要大文件在 save 时重复传 `--critical "inputs/model.cas.h5"` 强制全量校验。对已存在的必要目录或文件用 `--watch "results"`，缺失时报未核实。两者只收项目内相对路径，保存在基线中。修改范围可用 save 的 `--reset-scope` 同时重列所需项。

跳过 .git、.venv、venv、node_modules、常见 Python 缓存和链接/重解析点内容。记忆目录核对所选 LATEST、MEMORY、BACKGROUND、PLAN、EVIDENCE、DECISIONS、PITFALLS、RUNS 和 INDEX，备份与历史短报不参与。COVERAGE 报告内容校验、元数据与跳过项数量。文件总量很大时选准确的项目根，避免扫描用户目录或整盘。活动日志会产生正常变化，读取中变动会报未核实。基线含路径及散列，留在本地并按项目权限管理。

## 分册迁移

1. 标准短报路径为 .project-memory/handoffs/LATEST.md，分支用对应 LATEST.<lane>.md。若旧短报在其他位置，先人工核对并保留原件，再将内容合并到初始化草稿。首次用 draft --mode init。已有项目先 check，再在项目外新目录运行 `python -I -X utf8 scripts/verify_state.py draft --root "项目绝对路径" --mode structure --research --out "空草稿目录"`。--research 只为需要实验或作业台账的项目添加 RUNS。带分支时给全部命令传同一 --lane。四类文件共享，写明分支和适用版本。
2. structure 复制已有长期文件，缺失项取模板，不动短报、历史索引或旧原件。核对草稿 TOKEN 与读前一致。按问题查证后编辑草稿，保留原编号、决策理由、已废弃记录和可信来源。未核实的标明缺什么，勿推测补齐数值。旧混合 MEMORY 中的成果和决定迁出后保留导航及授权边界。原文随 save 备份。
3. 使用草稿末尾 NEXT 示例，删去未变化的 --put，加 --strict，采用读前 TOKEN。先复核当前工作区变化。长期整理本身无需重写 LATEST。正式交班仍需追加归档和索引。不要将示例或空白表作为已填的记忆。
4. 核实 check、audit 和四类提问。用 recall --query "主题" --section results 抽查来源和边界，去掉 --section 可查全部分册与旧交接。文件存在或 CLEAN 不保证内容完整。其他工作端也需使用支持分册的版本，防止旧版保存丢失覆盖。
