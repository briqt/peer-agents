# Changelog

## 0.1.2 — 2026-12-22

- 收紧驱动层与编排层边界（行为变化）：`references/collaboration.md` 改为「交接与协作护栏」，移出默认「分工」「用量」及审查轮次、合入变基等编排策略；普通审查沿用指定对象，仅在明确要求独立审查或多路独立视角时使用独立实例。
- `SKILL.md` 拆开两条优先级：「谁参与、做什么」按「用户这次的要求 > 用户已采纳的项目约定」；「本机怎么启动」按「用户这次明确指定的 > 用户已采纳的项目约定里点名的本机 launcher > 用户配置里的 launcher > 官方裸命令」。项目文件给出完整命令、指定 `--config` 或放宽权限时须先确认；收尾不再默认追加审查或返修；用户确认直接用官方命令时可跳过初始化。
- 明确配置严守单一来源（默认 `~/.config/agent-skills/peer-agents/config.json` 或显式 `--config` 替代，不自动查找项目目录、不合并多个文件），同步更新 `config.schema.json`（收窄 `note` 为纯描述性备注）与 `README.md`。

## 0.1.1 — 2026-12-21

- description 改为能力边界加判断原则，不再列举具体 agent 与宿主程序：仅在用户或项目约定要求其他 agent 参与时使用，自己认为有必要时先提议，不自行启动；只用自身子代理或无头、API 调用时不适用。
- 正文：只开用户要求的 agent，多开、换人或扩大任务先问；没有配置时问一次用户怎么启动各个 agent，回答记进配置，之后不再问。`agents` 在没有配置时的提示同步。
- 更新检查加上整体时长上限（约 2 秒，含 DNS 解析），此前只有套接字超时。

## 0.1.0 — 2026-12-21

首个版本。

- SKILL.md：像用户一样在 tmux 里驱动其他 agent 的交互式 CLI；信号只认报告文件和会话记录；启动命令的选取顺序；权限显式给；用户接手时停手。
- `scripts/peer.py`：
  - `agents`：列出用户配置的 launcher，以及交互式登录 shell 能找到的 agent CLI；版本只从可执行二进制读，不执行脚本、函数和别名；探测不完整时报错（退出码 1）；不需要 tmux。
  - `config init`：从模板独占创建 `~/.config/agent-skills/peer-agents/config.json` 或 `--config` 指定的文件，已存在则保留；stdout 打印配置路径。显式 `--config` 不存在时其他命令直接报错。
  - `open`：干净登录 shell 加键入启动命令；`--agent` 取配置里的 launcher，`--` 后的参数追加给它（launcher 须是单条命令）；不用 `--agent` 时 `--` 后是 argv。记下会话的 agent 类型；会话名不得含 `.`、`:`。
  - `send`：先把目标解析成会话和窗格（裸会话名精确匹配），解析不出或指向自己时拒绝；括号粘贴加单独回车，都发往 `=会话:.%id`；stdout 打印 `wait` 可直接使用的 `<kind>:<标签>`；会话类型未知时只打印标签（改用 `file:`）；`--raw` 不打印。
  - `wait`：同时等多个 `codex:`、`agy:`、`claude:`、`file:`，先有结果先返回；状态 `done`、`blocked`、`aborted`、`superseded`；生成的标签只在用户消息开头才算数；`file:` 末行须恰为 `DONE` 或 `BLOCKED`；超时时列出未找到的查找位置；曾经找到、后来读不了的记录报 `unreadable`。
  - `check-update`：立即检查新版本与公告。其他命令结束后自动尽力检查（读仓库根目录 `notice.json`，约 1 小时一次，提示只写 stderr），可用 `--no-update-check`、`PEER_AGENTS_NO_UPDATE_CHECK=1` 或配置 `disable_update_check` 关闭；实现沿用 briqt/ip-proxy 的更新检查，Windows 上改用不发信号的进程存活判断。
  - 退出码：0 成功，1 运行环境或配置错误，2 用法错误，3 等待超时。`--version` 读 SKILL.md 的 `metadata.version`。
- Windows：终端宿主用 psmux，窗格 shell 为 PowerShell（优先 pwsh）；`agents` 用 PowerShell 的 `Get-Command` 探测；在 Windows 11 上用 Claude Code 实测 open、send、wait 往返。
- `config.json`、`config.schema.json`：用户配置模板与字段说明。
- references：协作方法；Codex CLI 0.178.0/0.179.0、agy 1.6.1、Claude Code 2.1.353、Grok Build 2.0.25 的启动、审批档位、恢复会话、会话记录与已知情况，逐条标明实测或出处；排错。
