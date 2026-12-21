# Claude Code（`claude`）

核实于 Claude Code 2.1.353，Linux，2026-12-21。标「实测」的是本 skill 亲自验证过的；标出处的是同类项目的经验，未复现。版本变了先按这里的做法试，对不上再看 `claude --help` 和会话文件实物。

## 启动

- 命令 `claude`；用户常把它包成 shell 函数或启动脚本（代理、预检等），`peer open` 经登录 shell 键入，这些都会生效。
- 由你自己（也是 Claude Code）驱动时不会被当成嵌套会话：`peer open` 用 `env -i` 起 shell，`CLAUDECODE`、`CLAUDE_CODE_*` 不会带进窗格（实测）。
- 首次进入目录问「Trust this folder?」，**默认选中的是「No, exit」**：先按一次下方向键选「Yes, I trust this folder」再回车（实测）。
- 状态栏最下一行显示权限模式，例如 `⏵⏵ bypass permissions on`、`⏸ manual mode on`。
- 关闭启动时的自动更新：环境变量 `DISABLE_AUTOUPDATER=1`（Orca 的做法；该变量在 2.1.353 里存在）。

## 审批

| 档位 | 参数 | 依据 |
|---|---|---|
| 执行前都问 | `--permission-mode default` | 实测：显示 `manual mode on`，写文件的命令弹出审批 |
| 自动放行编辑 | `--permission-mode acceptEdits` | `--help`、Orca |
| 自动审查 | `--permission-mode auto` | `--help`、Orca 的「Auto」档 |
| 全部自动批准 | `--dangerously-skip-permissions` | `--help`、Orca |

不带参数时的档位取决于 `~/.claude/settings.json` 的 `permissions.defaultMode`（实测：设为 `bypassPermissions` 时启动即为 bypass）。要它执行前先问，启动命令里显式写 `--permission-mode default`。等待审批时 `wait` 报 `running`。

## 恢复会话

- `claude --resume <会话 id>`；`-c` 继续当前目录最近一次（`--help`）。会话 id 就是 `wait` 输出里的 `session=`。
- 实测：上下文保留，续写进同一份记录，`wait` 照常可用；恢复命令里另写的权限参数生效。

## 会话记录

- 位置：`${CLAUDE_CONFIG_DIR:-~/.claude}/projects/<由工作目录转写的目录名>/<会话 id>.jsonl`（如 `/tmp/a/b` 记为 `-tmp-a-b`，Windows 上 `C:\Users\me\w` 记为 `C--Users-me-w`，实测），每条记录一行。启动命令改了 `CLAUDE_CONFIG_DIR` 的，运行 `wait` 时也带上同样的变量。子代理的记录带 `isSidechain: true`，不算（T3 Code 也这样跳过）。
- 用户消息：`type=user`，`message.content` 是字符串或含 text 块的列表。工具结果同样是 `type=user`，但内容是 `tool_result` 块，不算提问。
- 一轮结束：用户消息之后的第一条 `type=system`、`subtype=turn_duration`（实测）。**不要用第一个 `stop_reason=end_turn` 判断**：Stop hook 或排队的消息会让同一轮继续，真实会话里一轮出现两次 `end_turn` 很常见。
- 最终回复：`turn_duration` 之前、最后一条工具结果或用户消息之后的 assistant 文本；`isMeta` 记录（hook 提示等）不打断它。
- 被打断：出现内容以 `[Request interrupted by user` 开头的用户记录，`wait` 报 `aborted`（实测）。这一轮结束前又来了一条带新标签的消息，报 `superseded`。
- 压缩上下文、斜杠命令、后台任务通知也会写成 `type=user`，但不带你的标签，不影响 `wait`。

## 已知情况

- 主控 agent 自己的记录里也有这个标签：出现在 `peer send` 的命令和输出里，或用户在对话里提到它。`wait` 只认以标签开头的用户消息，这些都不会误认（实测）。
- 自动署名：由 `~/.claude/settings.json` 的 `attribution` 控制，`{"commit": "", "pr": ""}` 即不署名。
- Grok Build 会读这台机器的 `~/.claude/settings.json`（hooks 与 `permissions.defaultMode`），见 [grok.md](grok.md)。
