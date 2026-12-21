# Antigravity CLI（`agy`）

核实于 agy 1.6.1，macOS 与 Linux，2026-12-21。标「实测」的是本 skill 亲自验证过的；标出处的是同类项目的经验，未复现。版本变了先按这里的做法试，对不上再看 `agy --help` 和会话文件实物。

## 启动

- 命令 `agy`。首次登录、配色、数据收集选项属于用户的决定，交给用户。没有图形界面时选「Continue with Google」，把屏幕上的链接给用户，授权码由用户贴回或按用户指示处理。
- 每进入一个新目录都会问是否信任，默认选中「Yes, I trust this folder」，确认目录无误后回车。不要信任家目录这类过宽的目录。
- 状态栏显示模型与推理强度（如 `Gemini Neon · high`）和上下文用量。接近用满时，换新会话再派下一个任务。
- 模型用 `--model <模型 id>`，id 形如 `gemini-4-carbon`；写成界面上的显示名（如 `"Gemini Carbon"`）不报错也不生效（实测）。可选模型在会话里 `/model` 查看。推理强度用 `--effort`。

## 审批

默认每条 shell 命令都要批准（实测）：「Run this command?」选 1 执行一次。

| 档位 | 参数 | 依据 |
|---|---|---|
| 每条命令都问 | 默认 | 实测 |
| 自动放行安全操作，有风险的再问 | `--mode auto` | `--help`、Orca 的「Auto」档；实测 `echo hi > z.txt && git init` 仍要批准 |
| 全部自动批准 | `--dangerously-skip-permissions` | 实测：命令直接执行，不弹审批 |

在审批框选「No, cancel」或按 Esc，这一轮就停下，屏幕显示「Interrupted · What should Antigravity CLI do instead?」（实测）。

## 发送

必须用括号粘贴（`peer.py send`）。逐键输入时，`“”` 这类字符会被当成快捷键：实测打开了侧栏 Agent View、截断了输入，回车也没有提交。

## 恢复会话

- `agy -r <会话 id>`（同 `--conversation`、`--resume`）；`-c` 继续最近一次。会话 id 就是 `wait` 输出里的 `session=`。
- 实测：上下文保留，续写进同一份 transcript，`wait` 照常可用。
- **恢复时不沿用原来的模型**，回到默认模型（实测：Carbon 会话不带 `--model` 恢复后，下一轮记录成了 Neon；Orca #39556 记录过同一现象）。要保持模型，恢复命令里再写一次 `--model`；Orca 的经验是不要重复写 `--effort`（未复现）。

## 会话记录

- 位置：`~/.gemini/antigravity-cli/brain/<会话 id>/.system_generated/logs/transcript.jsonl`，每步一行，字段有 `step_index`、`type`、`status`、`content`、`tool_calls`。
- 用户消息：`type=USER_INPUT`，原文包在 `<USER_REQUEST>` 里。
- 一轮结束：没有专门的结束事件。用户消息之后，第一条 `type=PLANNER_RESPONSE`、`status=DONE` 且没有 `tool_calls` 的步骤，就是本轮最终回复（模型不再调用工具，这一轮就结束了）。T3 Code 读 agy 会话数据库时用的是同一条规则，Multica 也按这些字段读这份记录。
- 被拒绝或被打断：留下 `status=CANCELED` 的步骤，它是最后一个完整步骤时 `wait` 报 `aborted`（实测）；之后来了不带标签的输入，视为同一轮继续。在模型第一步写出之前就打断的，记录里只有那条用户消息，`wait` 报 `running` 直到超时，看屏幕；若之后又派发了新的带标签消息，旧的那条报 `superseded`。
- 压缩上下文若裁掉了带标签的那条消息，`wait` 会报 `not_found`（未复现，按 Multica 关于原地改写的注释推断）。
- 记录里的消息内容可能被截断，压缩上下文时整份文件还会被原地改写（Multica 源码注释）。所以 `send` 把标签放在消息开头，`wait` 每次都重读整份文件。

## 已知情况

- 以下两条来自同类项目的源码与文档，本 skill 未复现。它们说明 `done` 不等于任务成功，验收以报告文件为准：
  - 会把 API 错误当成普通回复结束本轮（T3 Code `AntigravityAdapter.ts`）；
  - 后台子代理还在跑时，也可能已经算作空闲（herdr 文档）。
- 对方正在干活时发来的新消息，会被当作对当前一轮的追加指示（T3 Code）。
- 自动署名：实测在临时仓库里提交，提交说明没有署名，也没找到相关开关。
- 关闭启动时的自动更新：环境变量 `AGY_CLI_DISABLE_AUTO_UPDATE=true`（Orca 的做法；该变量在 1.6.1 里存在）。
- 登录态存在 macOS 钥匙串里。经 SSH 起的 tmux 读不到钥匙串，于是显示未登录，处理见 [troubleshooting.md](troubleshooting.md)。另外，环境里有 `SSH_*` 变量时它会改用文件存储登录态；`peer open` 开的干净 shell 不带这些变量。
