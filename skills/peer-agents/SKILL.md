---
name: peer-agents
description: 像用户一样在终端里使用其他编码 agent 的交互式 CLI（如 Codex CLI、Antigravity `agy`、Claude Code、Grok Build）并与之协作：在 tmux 里真实启动，用括号粘贴发送任务，从约定的报告文件或该 agent 自己落盘的会话记录取得结束信号与结果，不写读屏规则。需要把调研、实现或审查交给另一个 agent，或在几个 agent 之间分工时使用；只用自身子代理时不需要。
metadata:
  version: "0.1.0"
---

# peer-agents

把别的 agent 当同事用：在你和用户都能看到的终端里打开它，像人一样输入，按约定取回结果。

## 原则

- **像用户一样用。** 在 tmux 里开一个干净的登录 shell（Windows 上是加载用户 profile 的 PowerShell），键入用户平时用的启动命令，沿用用户的别名、包装命令和登录态，不带入你自己进程的环境变量。不拿二进制协议或无头模式代替。用户随时可以 `tmux attach` 来看或接手；用户在会话里操作时，你停手，等用户交回再继续。
- **信号只认结构化来源。** 报告文件的末行是交付信号；会话记录（由脚本解析）说明这一轮停没停、是不是被打断、会话 id 是什么。两者对不上时先核实。屏幕只在没有结构化信号时由你亲自看：启动阶段、等待超时、记录里找不到消息。不要把屏幕上的文字写成判断规则。
- **任务走文件，终端只传一句话。** 任务书写成文件，只发「请读 <绝对路径> 并按其执行」。每次派发用新的报告路径，旧报告不会被误认成这次的结果。
- **权限显式给。** 审批档位按任务风险和已有授权定，写进启动命令，不依赖默认值：默认值取决于用户配置，有的 CLI 还会读别家 agent 的配置。恢复会话时权限和模型不一定沿用，需要的也显式写上。各 agent 的参数见 references。
- **对方是同事，不是你的手。** 合入、发版、改依赖等不可逆或对外的动作留给你或用户。分工、任务书与审查的做法见 [references/collaboration.md](references/collaboration.md)。

## 启动命令怎么定

按这个顺序：用户这次明确指定的 > 项目 AGENTS.md 的约定 > 用户配置里的 launcher > 官方裸命令。

`peer agents` 列出用户配置里的 launcher，以及在用户的交互式 shell 里能找到的 agent CLI 和版本。配置在 `~/.config/agent-skills/peer-agents/config.json`，不存在时 `peer config init` 从模板创建，按用户的实际用法改；字段见 skill 目录下的 `config.schema.json`，不放密钥。launcher 只说明怎么启动，按用户的 shell 写（Windows 上是 PowerShell 语法），这次任务要的审批档位在 `open` 时追加。

## 流程

下文 `peer` 指 `python3 <本 skill 目录>/scripts/peer.py`（Python 3.8+ 标准库，Windows 上通常是 `python`）。`open`、`send` 另需终端宿主：macOS、Linux 用 tmux，Windows 用 psmux（兼容 tmux 的原生实现，命令也叫 `tmux`）。宿主不可用时，在当前任务已有的授权范围内安装（`brew install tmux`、`apt install tmux`、`winget install marlocarlo.psmux`），否则请用户安装。选项以 `peer <子命令> --help` 为准。

1. **开会话。** 一个任务一个会话，命名 `<agent>-<任务>`（不含 `.` 和 `:`）：

   ```bash
   peer open codex-review --agent <launcher> --dir <工作目录> -- -a on-request -s read-only   # launcher 加本次参数
   peer open codex-review --dir <工作目录> -- codex -a on-request -s read-only                # 直接给命令（argv）
   ```

   程序名是 `codex`、`agy`、`claude` 时自动认出类型；包装命令在配置里写 `kind`，或加 `--kind`。等几秒，用 `tmux capture-pane -p -t '=codex-review:'` 看屏幕（`=` 表示精确匹配会话名，tmux 默认按前缀匹配；加引号，免得 zsh 把 `=` 开头的词展开）。首次运行的提示（目录信任、升级、登录）由你判断处理，升级与登录交给用户；看到输入框就绪再继续。

2. **写任务书，发出去。**

   ```bash
   peer send codex-review "请读 /abs/path/tasks/review-42.md 并按其执行。"   # stdout: codex:peer-3fa9c1
   ```

   消息以括号粘贴发出（程序开启了括号粘贴时收到的是文本而不是按键），再单独按回车。开头自动加上 `[peer-3fa9c1]` 这样的标签；stdout 打印 `wait` 直接可用的标识，会话类型未知时只打印标签，改用 `file:` 等待。回答对方的提问也用这种方式发，才能等到那一轮的结果。`--raw` 不加标签、不打印标识，用于斜杠命令这类不需要等结果的输入。审批框、菜单里的单键、方向键和 Esc，用 `tmux send-keys -t '=<会话>:' <键>`。只在对方空闲时发；对方正在干活时，按 Esc 或 Ctrl-C 会打断它。

3. **等结果。** 可以同时等几件事，哪件先有结果就先返回：

   ```bash
   peer wait codex:peer-3fa9c1 claude:peer-81d0e2 file:/abs/path/reports/grok-7.md --timeout 540
   ```

   - `codex:`、`agy:`、`claude:` 加标签：在该 agent 的会话记录里找以这个标签开头的用户消息，等这一轮结束。
   - `file:<路径>`：等报告文件末行恰好是 `DONE` 或 `BLOCKED`，适用于任何 agent；结束后自己读报告。
   - 退出码 0：有一件有了结果。stdout 是最终回复；stderr 首行为 `[finished=<spec> status=… session=… transcript=…]`，其余的列为 `pending <spec>`，表示本次没报告它们，处理完再带上接着等。`status` 是 `done`（这一轮结束了，任务成没成要看回复和报告）、`blocked`（报告写了 BLOCKED）、`aborted`（被打断或拒绝）或 `superseded`（在这一轮的结束记下来之前，又发出了新的带标签消息；看报告或屏幕）。
   - 退出码 3：超时，还没有结果。**这不是失败；消息已经发出的话，不要重发。** stderr 逐行给出状态：`running` 表示对方在干活，也可能在等审批或在提问；`not_found` 附带查找的位置，表示记录里没有这条消息，多半没提交成功。两种情况都先看屏幕再决定。
   - 会话记录的位置跟随 `CODEX_HOME`、`CLAUDE_CONFIG_DIR`；启动命令改过它们，运行 `wait` 时也设成一样的值。
   - 长任务放到后台运行 `wait`，或者分几次等。

4. **收尾。** 读报告，核实关键结论，按 collaboration 的做法安排审查或返修。同一任务的返修和复核可以留在原会话里，延续上下文；会话关掉了，`wait` 给过 `session=` 的就用它恢复（命令见各 agent 的 references）；只有报告文件的，按报告和任务书在新会话里继续。要干净的上下文就开新会话，不依赖 CLI 内的清空命令。任务结束 `tmux kill-session -t '=<会话>'`。只操作你自己开的会话。

`peer open`、`peer send` 和你直接调用的 tmux 命令都接受 `-L <socket>`，用于指定 tmux 服务器，三者要一致；`wait`、`agents`、`config` 不经过 tmux。

## 各 agent

| agent | 官方命令 | `wait` | 细节 |
|---|---|---|---|
| Codex CLI | `codex` | `codex:` | [references/codex.md](references/codex.md) |
| Antigravity CLI | `agy` | `agy:` | [references/antigravity.md](references/antigravity.md) |
| Claude Code | `claude` | `claude:` | [references/claude-code.md](references/claude-code.md) |
| Grok Build | `grok` | `file:` | [references/grok.md](references/grok.md) |
| 其他 CLI | 按其文档 | `file:` | — |

启动、发送或解析与参考文件对不上时，先读 [references/troubleshooting.md](references/troubleshooting.md)。

## 更新

```bash
npx skills add briqt/peer-agents -g -y
python3 <本 skill 目录>/scripts/peer.py --version   # 核对已装版本
```

`peer` 的每个命令结束后会尽力检查新版本与公告（读本仓库根目录的 `notice.json`，最多约 2 秒），提示只写 stderr，不改变 stdout 与退出码。提示只是告知，有没有升级授权看用户；`peer check-update` 立即检查，关闭方式见 `peer --help`。
