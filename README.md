# peer-agents

一个 skill：让 agent 像用户一样，在终端里使用其他编码 agent 的交互式 CLI（Codex CLI、Antigravity `agy`、Claude Code、Grok Build 等），并与之协作。支持 macOS、Linux 与 Windows。

```bash
npx skills add briqt/peer-agents -g -y
```

需要 Python 3.8+，以及终端宿主：macOS、Linux 用 tmux，Windows 用 [psmux](https://github.com/psmux/psmux)（`winget install marlocarlo.psmux`）。

| 文件 | 内容 |
|---|---|
| [skills/peer-agents/SKILL.md](skills/peer-agents/SKILL.md) | 原则与核心流程，每次触发都会加载 |
| [skills/peer-agents/scripts/peer.py](skills/peer-agents/scripts/peer.py) | `agents` / `config init` / `open` / `send` / `wait` / `check-update`，只用 Python 标准库 |
| [skills/peer-agents/scripts/update_check.py](skills/peer-agents/scripts/update_check.py) | 更新检查：读本仓库的 [notice.json](notice.json) |
| [skills/peer-agents/config.json](skills/peer-agents/config.json)、[config.schema.json](skills/peer-agents/config.schema.json) | 用户配置的模板与字段说明；实际配置在 `~/.config/agent-skills/peer-agents/config.json` |
| [skills/peer-agents/references/collaboration.md](skills/peer-agents/references/collaboration.md) | 任务书、交接护栏、审查与并行隔离的做法（不规定分工） |
| [skills/peer-agents/references/codex.md](skills/peer-agents/references/codex.md) | Codex CLI：启动、审批档位、恢复会话、会话记录、已知情况 |
| [skills/peer-agents/references/antigravity.md](skills/peer-agents/references/antigravity.md) | Antigravity CLI（`agy`）的同类内容 |
| [skills/peer-agents/references/claude-code.md](skills/peer-agents/references/claude-code.md) | Claude Code 的同类内容 |
| [skills/peer-agents/references/grok.md](skills/peer-agents/references/grok.md) | Grok Build 的同类内容；`wait` 用报告文件 |
| [skills/peer-agents/references/troubleshooting.md](skills/peer-agents/references/troubleshooting.md) | 排错，含 macOS 经 SSH 操作时的钥匙串问题 |
| [tests/test_scan.py](tests/test_scan.py) | 用构造的会话记录测解析规则与命令行辅助函数：`python3 -I tests/test_scan.py` |
| [tests/test_update_check.py](tests/test_update_check.py) | 更新检查：`python3 -I tests/test_update_check.py` |

## 首次配置（可选）

```bash
python3 ~/.agents/skills/peer-agents/scripts/peer.py config init    # 生成 ~/.config/agent-skills/peer-agents/config.json
python3 ~/.agents/skills/peer-agents/scripts/peer.py agents         # 看配置和本机装了哪些 agent CLI
```

在配置里写下你平时怎么启动各个 agent（包装命令、profile、别名都行），不放密钥。没有配置时主控会先问一次怎么启动，或经你确认后直接传官方命令（`open --agent` 需要配置里存在该 launcher，不会静默回退）。

## 更新

```bash
npx skills add briqt/peer-agents -g -y
```

脚本运行后会读本仓库的 [notice.json](notice.json) 提示新版本（只写 stderr，约 1 小时联网一次，最多约 2 秒）；`--no-update-check`、`PEER_AGENTS_NO_UPDATE_CHECK=1` 或配置 `"disable_update_check": true` 可关闭。变更记录见 [CHANGELOG.md](CHANGELOG.md)。

## 背景与取舍

正文只写结论，这里记录原因。

- **为什么驱动真实的交互式 CLI，而不是协议。** 各家的结构化协议（Codex app-server、Claude SDK、ACP）确定性好，但与用户自己使用的原生界面不互通，也难以随时交还给用户；无头调用还有账号风控的顾虑。在终端里真实运行官方 CLI，相当于一个用户在用，用户可以随时接入、接手。
- **为什么不写读屏规则。** 按屏幕文字判断状态的规则会随界面改版失效。herdr 旧版按 agent 维护正则规则，规则绑定具体版本，并要远程下发更新；遇到不认识的弹窗还会当作空闲，结果把输入打进审批框。本 skill 的结束信号只来自报告文件和会话记录；需要看屏幕时，由 agent 自己看、自己判断。
- **为什么是 tmux。** 用户可以 `tmux attach` 观看或接手；会话独立于驱动它的 agent 进程存活；macOS 与 Linux 上都现成可用。pty-bridge 目前没有给人接入的入口。
- **为什么用括号粘贴。** 实测逐键发送时，agy 把中文引号当成快捷键，打开侧栏并截断了输入。粘贴让程序收到的是文本而不是按键。
- **为什么开干净的登录 shell。** 用户的别名、包装命令和登录态都在 shell 配置里，直接起程序会绕过它们；从 agent 进程里起的 tmux 又会把该 agent 的会话变量带进每个窗格。
- **为什么启动命令放在用户配置里。** 同一个 agent 的启动方式因人而异：官方裸命令、带 profile 或临时配置的命令、包装脚本或 shell 函数。这些是用户机器上的事实，不该写进 skill；skill 只带模板和字段说明。主控 agent 用 `peer agents` 看到配置和本机实际装了什么；谁参与、做什么按「用户当场要求 > 用户已采纳的项目约定」决定，本机怎么启动则按「用户当场指定 > 已采纳的项目约定点名的本机 launcher > 用户配置 > 官方命令」选（项目文件只能点名可信用户配置里符合授权的 launcher；给出完整命令、指定 `--config` 或放宽权限须经用户确认）。launcher 只管怎么启动，审批档位随任务在 `open --agent X -- <参数>` 时追加。版本信息只从可执行的二进制读；函数、别名和脚本（可能是带副作用的包装，比如解锁钥匙串、读密钥）不执行。
- **为什么只管驱动与交接，不规定分工、不读项目目录里的配置。** 谁参与、怎么分工、审几轮属于编排层，因项目和个人习惯而异，应由用户当场指定或写在项目自己的约定（如 `AGENTS.md`）里，不该硬编码进驱动 skill。配置也严守单一来源：默认 `~/.config/agent-skills/peer-agents/config.json`，或用户显式传入 `--config` 替代，不自动查找项目目录，也不按 key 合并多个文件。原因有二：一是 `launchers.*.command` 会原样键入用户登录 shell 执行，允许项目目录覆盖等于把外部仓库或沙箱内 agent 改写的内容送进宿主机 shell；二是编排规则没有程序消费，拆进 JSON 合并既会引入浅/深合并失配和工作树定位问题，也会让 `peer.py` 偏离轻脚本定位。
- **为什么审批档位要显式写。** 实测各家默认值都不可靠：Grok 的默认档位会读 Claude Code 的 `permissions.defaultMode`，于是在一台把 Claude 设成 bypass 的机器上默认全部自动批准；codex 恢复会话时沿用会话里保存的权限而不是 profile；agy 恢复时回到默认模型。所以原则写成「权限显式给」，具体参数放 references，每条标明实测还是出处。
- **为什么 Grok 只用报告文件。** unified 版把会话存成内部的内容寻址二进制块（sqlite 里），没有文档；官方 CLI 也没有查询一轮状态的命令。同类项目要么装全局 hook（Orca、herdr），要么走 ACP 无头协议（Multica），都不符合本 skill 的路线。解析内部格式会随版本失效，所以不做。
- **为什么 Claude Code 以 `turn_duration` 为结束。** 实测真实会话里，一条提问之后常出现两次 `end_turn`（Stop hook 拦下后继续、排队消息并入同一轮），`system/turn_duration` 基本每轮恰好一条；没有它的都是压缩摘要、斜杠命令这类系统条目。同类项目没有从文件判断 Claude 结束的做法可借鉴，这条规则是从记录本身归纳的。
- **为什么目标要精确匹配。** tmux 的 `-t` 对会话名默认按前缀匹配，`codex-review` 关掉后再发会落到 `codex-review-2`；不存在的目标交给 `display-message` 时还会返回空 id 且不报错，空的 `-t` 又被当成当前窗格。开发中实测出过一次：测试「目标不存在」时，消息被粘贴进了运行 `peer send` 的那个窗格。所以 `send` 先把目标解析成 `%id`，裸会话名用 `=名字:` 精确匹配，解析不出、或解析到自己的窗格都拒绝发送；粘贴和回车发往同一个 `%id`，用户中途切换窗格也不会错位。
- **为什么每条消息带随机标签。** 首条消息发出前还没有会话文件，按工作目录和时间去猜会话不可靠。最初拿任务书路径当标记，实测同一份任务书第二次派发时，`wait` 认成了旧会话里早已结束的那条消息；每次派发生成新标签，就不会认错。标签放在开头，记录里的内容即使被截断，标签也还在；`wait` 也只认以标签开头的用户消息，用户在对话里提到某个标签不会被当成派发。在一轮的结束记下来之前又出现了新标签的消息，旧的那条报 `superseded`，不会把新一轮的回复算到它头上。

- **Windows 怎么做。** 宿主用 psmux：Windows 原生的 tmux 实现，每个窗格是真的 ConPTY，用到的 tmux 命令都兼容。差别有三处，脚本按平台处理：Windows 没有登录 shell，窗格起加载用户 profile 的 PowerShell，环境继承调用方但剔除 agent 给子进程打的会话变量（清单取自 Orca）；psmux 每个会话一个服务器、窗格 id 各会话从 `%1` 起，所以目标一律写 `=会话:.%id`，缓冲区命令也带上会话；启动命令按 PowerShell 引号规则拼。

### 审查

0.1.0 发布前用本 skill 自己派了两路独立审查（Codex CLI xhigh、agy Gemini Neon xhigh），各自只读快照写报告。两份结论都是「改后可合」；必须改的条目逐条用构造的会话记录复现后修复，并保留为回归用例。

### 参考来源

以下机制参考了同类开源项目（2026-12 读取的源码），`peer.py` 文件头注释也逐条写明：

| 机制 | 参考 |
|---|---|
| 子终端去掉父 agent 的会话环境变量 | Orca `src/shared/agent-launch/startup/parent-agent-session-env.ts`；herdr-core CHANGELOG |
| 括号粘贴前替换掉 ESC，回车单独发并等待，多行另加时间 | Orca `terminal-bracketed-paste-text.ts`、`agent-prompt-injection.ts`；herdr-core `src/input.rs`；T3 Code `ProjectSetupScriptRunner.ts` |
| 等待超时只是一次例行检查，不是失败；没发出去的消息先看屏幕再说，不盲目重发 | herdr-core `hc wait` 与其 skill 说明 |
| 消息开头带随机标签，标签出现在会话记录的用户消息里即算送达 | Multica `server/pkg/agent/antigravity_supplement.go` |
| Codex rollout 的位置与 `session_meta` | Multica `server/pkg/agent/codex.go`；T3 Code `AgentSessionScanner.ts` |
| agy 的一轮结束规则（不带工具调用、状态为 DONE 的模型回复） | T3 Code `AntigravityTurnOutcome.ts`；Multica `antigravity.go` |
| 结果写成文件、只回报路径 | herdr 文档 `agent-automation.mdx`；Orca `worker_done`；Multica `--content-file` |
| 用交互式登录 shell（`-ilc`，sh/dash 用 `-lc`）探测 PATH 和命令 | Orca `src/main/startup/shell-environment/shell-path-probe.ts`、`src/wsl-guest/commands/preflight-handler.ts` |
| Claude Code 记录里跳过 `isSidechain` 的子代理条目 | T3 Code `AgentSessionScanner.ts` |
| 各 agent 的审批档位参数、恢复参数、关闭更新提示的开关，以及恢复时的坑（codex 沿用保存的权限 #10886、agy 丢模型 #39556、codex 升级提示上回车即升级） | Orca `src/shared/agent-launch/permissions/tui-agent-permissions.ts`、`startup/agent-resume-argv.ts`、`startup/tui-agent-resume-startup.ts`、`startup/agent-startup-update-prompt.ts`。只当线索，写进 references 的都在本机核对过，未复现的标明出处 |

### 看过但没采用

| 做法 | 出处 | 不采用的原因 |
|---|---|---|
| 往全局配置注入 hook，回调本地服务上报状态 | Orca、Multica、herdr | 要改用户的全局配置、维护信任与回调服务，偏重；会话记录已能给出结束信号 |
| OSC 7501 终端状态协议 | herdr-core、Orca | 需要被驱动方主动发出，目前用到的 CLI 都没有；tmux 会不会放行也未验证 |
| 预先写入目录信任，跳过信任提示 | Orca | 改的是用户的配置；提示由 agent 看屏幕处理就够了 |
| 按屏幕判断输入框就绪、粘贴是否展开 | Orca | 属于读屏规则 |
| 人工草稿保护、单终端发送队列 | herdr-core、T3 Code | 需要常驻进程看住输入；本 skill 约定只在对方空闲、用户不在打字时发送 |
| app-server、SDK、ACP 等无头协议 | T3 Code、Multica | 见上文「为什么驱动真实的交互式 CLI」 |
| Grok：装 hook 上报状态，或走 `grok agent stdio` | Orca、herdr；Multica | 见上文「为什么 Grok 只用报告文件」 |
| 启动时自动加关闭更新提示的参数或变量 | Orca | 改变了用户的启动命令；references 里列出开关，由用户或主控 agent 按需写进启动命令 |
| 限制用户自定义参数里与托管参数冲突的项 | Multica `grokBlockedArgs` 等 | 本 skill 不托管参数，启动命令整条由用户配置或主控 agent 给出 |
