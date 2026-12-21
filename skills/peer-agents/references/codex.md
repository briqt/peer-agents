# Codex CLI

核实于 codex-cli 0.178.0（macOS）与 0.179.0（Linux），2026-12-21。标「实测」的是本 skill 亲自验证过的；标出处的是同类项目的经验，未复现。版本变了先按这里的做法试，对不上再看 `codex --help` 和会话文件实物。

## 启动

- 命令 `codex`；用户常有包装命令或 profile（0.179.0 的 `--help`：`-p <名字>` 把 `$CODEX_HOME/<名字>.config.toml` 叠加在基础配置上），按 SKILL.md 的优先级选。
- 推理强度：0.179.0 起 `-c model_reasoning_effort=<档位>` 仍生效，但启动时提示已弃用，建议写进配置或 profile（实测）。
- 首次启动可能出现：
  - 升级提示「Update available」：**回车选的是「Update now」，会安装并退出**（Orca 源码注释）。只按 Esc 跳过，升不升级由用户决定。启动命令里加 `-c check_for_update_on_startup=false` 可以不弹（Orca 的做法；该配置项在 0.179.0 里存在）。
  - 目录信任：确认是本任务的工作目录后回车选「Trust and continue」。实测审批策略为 `never` 的 profile 下没有出现。
- 输入框出现「Ask Codex to do anything」即可发送。全局配置里的 MCP 起不来时，右下角显示「⚠ N warning · f2 to view」，不影响收发。

## 审批与沙箱

写进启动命令，按任务风险和已有授权选。命令行参数覆盖 profile 里的设置（实测）。

| 档位 | 参数 | 依据 |
|---|---|---|
| 只读，执行命令前都问 | `-a on-request -s read-only` | 实测：写文件的命令弹出审批 |
| 工作区可写，审批交给自动审查 | `--approve-for-me` | `--help`；Orca 的「Auto」档 |
| 不审批、不沙箱 | `--dangerously-bypass-approvals-and-sandbox` | 实测 |

- 审批框里按 Esc（「No, and tell Codex what to do differently」）会结束这一轮，记录为 `turn_aborted`（实测）。
- 启动横幅的 `permissions:` 一行显示当前权限，例如 `YOLO mode`。

## 恢复会话

- `codex resume <会话 id>`；包装命令同样接 `resume <id>`。会话 id 就是 `wait` 输出里的 `session=`。`--last` 恢复最近一次。
- 实测：上下文保留，新内容续写进同一个 rollout 文件，`wait` 照常可用。
- **恢复时沿用会话里保存的权限，不跟着 profile 走**（实测；Orca #10886 记录过同一现象）。要换权限，恢复命令里显式写审批参数（实测有效）。
- 在别的目录恢复时，它会问要不要回原目录；加 `-c tui.resume_cwd=current` 留在当前目录（Orca #17745，未复现）。

## 会话记录

- 位置：`$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<本地时间>-<会话 id>.jsonl`，`CODEX_HOME` 默认 `~/.codex`。第一条消息发出后才创建文件。启动命令改了 `CODEX_HOME` 的，运行 `wait` 时也带上同样的变量。
- 首行 `type=session_meta`，`payload.id` 是会话 id，`payload.cwd` 是解析后的真实路径（macOS 上 `/tmp` 记为 `/private/tmp`）。
- 用户消息：`type=event_msg`、`payload.type=item_completed`、`payload.item.type=UserMessage`。`response_item` 里 `role=user` 的消息还包括注入的环境上下文，不用它判断。
- 一轮结束：`type=event_msg`、`payload.type=task_complete`，`payload.last_agent_message` 是最终回复。
- 被打断（Esc，或在审批框按 Esc）：`payload.type=turn_aborted`，带 `reason`。这一轮结束前又来了一条带新标签的消息，`wait` 报 `superseded`。
- 按天分目录：Orca 源码注释说跨过午夜的会话，后续内容会写进新一天的目录（未复现）。若一轮的用户消息和结束事件分在两个文件里，`wait` 等不到结束，到超时后看报告或屏幕。

## 已知情况

- Orca 和 herdr 都用 `--no-daemon` 启动 Codex。本 skill 核实过的会话都按上述位置写记录；共享 daemon 模式下是否不同，没有专门验证。
- 运行中按 Esc 会打断当前一轮。发送前先确认上一轮已结束，不要用 Esc 清输入框。
- 自动署名：程序里带有提交 trailer 与 PR 署名规则，是否启用看起来由 ChatGPT 工作区设置决定，官方文档没有本地开关。实测本机所有回合都是 `git_attribution:false`（rollout 里 `turn_context` 的字段）。需要确认时看这个字段，或让它在临时仓库里提交一次。
- macOS 上用 Homebrew 安装或升级后，附带的辅助程序（如 `codex-code-mode-host`、`codex-exec-server`）可能被系统隔离拦截，表现为命令执行一直超时；若全局配置开着计算机操作类插件，它会转而操作图形界面。查系统日志里的拦截记录，请用户放行，或执行 `xattr -d com.apple.quarantine <程序路径>`。任务书里写明只用命令行，命令行不可用就停下报告。
