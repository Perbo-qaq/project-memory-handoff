# 多 Agent 串行接力

适用于多个 Agent 先后处理同一个工作目录、后一步依赖前一步结果的任务。执行端须使用同一版技能并能访问同一份文件、锁和原子替换。不会启动 Agent、分发凭据或自动提交任务。队列约束本工具的写入，无法阻止直接编辑、旧客户端或其他机器上的独立副本。

## 协调者

1. 确认已获准串行任务和记忆写入，固定同一项目与 lane。先跑 `check`，若尚无基线先[初始化](storage.md)。有变化先查明来源。已有活动队列时沿用它，不能另起一条来跳过阻塞。
2. 用唯一的步骤名列出顺序，例如 `plan,build,review`。同一角色再上场用 `build2`。在 task 写清目标、边界、第一步责任和验收条件。大段规范用项目内相对路径指向原件。核对队列后只通知当前执行者。
3. 协调者可以把步骤分配给已获准的 Agent，或让不同会话手动接班。当前步骤未交出前，不让后继提前写文件。若由主 Agent 代管命令，凭据留在主 Agent，等本步结果核实后只交班一次。临时只读咨询不必排队。

## 当前执行者

- 用 `relay status` 查看 agent、task、next、last 和当前 TOKEN。无活动队列则按普通接班处理。只有 READY 且轮到本人时才能 claim。claim 会核对上一步基线。认领成功后保留本次 TICKET 和新 TOKEN，认领失败不得开工。
- 读当前 LATEST、任务边界与 P0，仅按需读取相关分册和原件。先复核前一步的产物与验证依据。遇到冲突、缺证、权限不足或失败，用 block 明确阻塞和解除条件，不传给后继。
- 完成后校验产物，核对工作区变更。pass 填写 result、evidence 和下一步的目标及验收条件。引用真实文件、测试命令、数值或限制，勿粘贴整段日志。可同批 `--put "EVIDENCE.md=外部完整草稿路径"` 更新长期记录。不能另传 LATEST、短报或 INDEX。最后一步必须省略 --next。
- pass 原子发布 LATEST、时间戳归档、索引、可选分册、校验基线和队列进度。成功后立即停止写入，下一位独立 claim。DONE 仅代表队列结束，最终交付仍核对 check 和实际验收条件。串行期间不要用普通 save、定时存盘或另一 lane 旁路写入。

## 示例

从技能目录运行。下列命令分步执行，不能整段盲跑。先将 $r 改为项目路径，每次将 $rev 设为刚核实的 TOKEN。每位执行者只保留自己 claim 或 resume 输出的 TICKET，存入 $ticket，不写进短报或仓库。分支场景每次带同一 --lane。

```powershell
$v = 'scripts/verify_state.py'
$r = 'D:\work\demo'
python -I -X utf8 $v check --root $r
# 协调者使用 check 的 TOKEN
python -I -X utf8 $v relay start --root $r --expect $rev --order build,review --task "修复空输入，补测试，限定本地，不发布"

# build 先看队列，使用 status 的 TOKEN 认领
python -I -X utf8 $v relay status --root $r
python -I -X utf8 $v relay claim --root $r --expect $rev --agent build
# 真正完成并验证后，使用 claim 的新 TOKEN 和 TICKET
python -I -X utf8 $v relay pass --root $r --expect $rev --agent build --ticket $ticket --result "增加空输入分支" --evidence "tests/test_empty.py 通过" --next "复查兼容性，运行全套测试"

# review 从 status 取得最新版本，认领后使用自己的新 TOKEN 和 TICKET
python -I -X utf8 $v relay status --root $r
python -I -X utf8 $v relay claim --root $r --expect $rev --agent review
python -I -X utf8 $v relay pass --root $r --expect $rev --agent review --ticket $ticket --result "兼容性复核完成" --evidence "python -m unittest discover 通过"
python -I -X utf8 $v check --root $r
```

## 中断与冲突

| 情况 | 处理 |
|---|---|
| READY 认领时报 DRIFT | 用 check 比对上次交班后变化。误改经授权修复后再认领。确需重新接受基线时由协调者按授权取消、核对存盘并重排余下步骤。 |
| RUNNING 任务失败、执行者消失或 TICKET 丢失 | 确认原执行者已停止写入。本人或获准协调者用 `relay block --agent build --reason "缺少输入，等待补全"`，不推进队列。 |
| BLOCKED | 核查未完成的变更及阻塞原因，确认可恢复后 `relay resume --agent build`，仅恢复同一步，发新 TICKET，旧凭据失效。不会自动接受未保存的变化。 |
| 任务撤销 | 按授权用 `relay cancel --reason "用户取消"`，停止接力，保留实际文件和上一次基线。不会取消外部作业。 |
| BUSY、CONFLICT、RELAY_CONFLICT | 停止写入，重读 status 和 check，核对负责人、lane、Git HEAD、暂存区和记录差异。不得只换 TOKEN 强行重试。 |
| COMMIT_PENDING | 先按[恢复说明](storage.md)查明中断，恢复后复核队列、文件和上一份短报，防止重复执行。 |

上述写操作都要加 `--root $r --expect $rev`。状态保存在项目的 `.project-memory/RELAY.json`，整个项目共用一个写入顺序。队列状态变更不更新文件基线，只有 pass 会接纳工作成果。TOKEN 跟踪记忆和 Git 元数据，不能锁定工作区内容。TICKET 用于避免重复交班，不提供用户身份认证。参数使用脱敏的单行文字，命令行与记录均不得包含密钥。
