# Grok Build（`grok`）

核实于 Grok Build 2.0.25（unified 通道；Cursor 并入 Grok Build 后的终端产品），Linux，2026-12-21。标「实测」的是本 skill 亲自验证过的；标「文档」的来自它自带的 `~/.grok/docs/user-guide/`。版本变了先按这里的做法试，对不上再看 `grok help` 和这些文档。

## 启动

- 命令 `grok`；按官网脚本安装后，`agent`、`cursor-agent` 也指向它。
- 登录由用户完成：`grok login`；没有图形界面时 `grok login --device-auth`，在「Sign in with Grok Build」（原 Cursor 账号）和「Sign in with Grok」（xAI 账号）之间由用户选。
- 首屏是欢迎框加输入框 `❯`，右下角显示模型和权限模式（如 `Grok 4.7 (high) · always-approve`）。实测在新目录启动没有出现目录信任提示。
- 括号粘贴正常，中文实测无误。
- 关闭启动时的自动更新：环境变量 `GROK_DISABLE_AUTOUPDATER=1`（Orca 的做法；该变量在 2.0.25 里存在）。

## 审批

| 档位 | 参数 | 依据 |
|---|---|---|
| 执行前都问（只读命令除外） | `--permission-mode default` | 实测：`echo hi > y.txt` 弹出审批；`ls` 和单独的 `touch`、`mkdir` 按只读处理，直接执行（文档） |
| 自动审查 | `--permission-mode auto` | 文档 |
| 全部自动批准 | `--always-approve`，即 `--permission-mode bypassPermissions` | 文档；实测默认状态下即如此 |

**不带参数时的默认档位取决于配置**：`~/.grok/config.toml` 的 `[ui] permission_mode`，或者 Claude Code 的 `~/.claude/settings.json` 里的 `permissions.defaultMode`（文档）。后者设成 `bypassPermissions` 时，Grok 的交互界面默认就是 always-approve（实测）。要它执行前先问，启动命令里显式写 `--permission-mode default`。

## 恢复会话

`grok -r <会话 id 或标题>`，`-c` 继续当前目录最近一次（`--help`，未实测）。

## 等待结果

`wait` 不读 Grok 的会话，用 `file:` 报告文件：

- unified 版把会话存成 `~/.grok/agent-host/sessions/<id>/session.sqlite` 里的内部格式（内容寻址的二进制块），没有文档（实测）。
- 文档写的 `~/.grok/sessions/<目录>/<id>/updates.jsonl` 是另一种安装方式（非 unified 版）的布局；unified 版在这里只写了 `prompt_history.jsonl`（实测）。
- Orca 读的是 `~/.grok/agent-host/projects/<slug>/agent-transcripts/<id>/<id>.jsonl`，并配合它自己安装的 hook；本机交互会话结束后这个目录是空的（实测）。

## 已知情况

- **会读 Claude Code 的配置**（文档）：`~/.claude/settings.json` 和项目里 `.claude/settings.json` 的 hooks 会在 Grok 里执行；`permissions.defaultMode` 会改变它的默认审批档位。不想要 hook 这部分，在 `~/.grok/config.toml` 写 `[compat.claude] hooks = false`。这属于用户的全局配置，改之前问用户。
- 自动署名：原 Cursor 的署名代码还在（`Co-authored-by: Cursor`、PR 尾注 `Made with [Cursor]`），但 2.0.25 的 Grok 路径写死成不署名，实测提交没有 trailer。升级后复测。
