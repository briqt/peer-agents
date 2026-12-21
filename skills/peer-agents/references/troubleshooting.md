# 排错

| 现象 | 原因 | 处理 |
|---|---|---|
| `wait` 一直报 `not_found` | 消息没提交：还留在输入框、被弹窗吞掉，或程序还停在启动画面；也可能 `wait` 查的位置不对（启动命令改了 `CODEX_HOME`、`CLAUDE_CONFIG_DIR`），或 agy 压缩上下文时裁掉了那条消息 | 看屏幕和 `not_found` 后面列出的查找位置。确认没提交再重发，不要盲目重发 |
| `file:` 一开始就报完成 | 报告路径沿用了上一次派发的旧文件 | 每次派发用新的报告路径，旧报告留着备查 |
| `wait` 一直报 `running` | 在等审批、在问你问题、卡在长命令，或者确实还在干活；agy 在模型第一步之前被打断时，记录里也只有这条消息 | 看屏幕，按授权范围作答；拿不准就问用户 |
| `send` 报 `no pane for target` | 会话名写错，或会话已关；tmux 默认按前缀匹配，`send` 对裸会话名改用精确匹配，不会退而发给名字相近的会话 | `tmux ls` 核对；直接调用 tmux 时也写成 `'=<会话>:'`（加引号，zsh 会展开 `=` 开头的词） |
| `send` 只打印标签，没有 `codex:` 这样的前缀 | 会话不知道 agent 类型：启动的是包装命令，或该 agent 不支持读会话记录 | 开会话时用 `--agent`（配置里写 `kind`）或 `--kind`；不支持的 agent 用 `file:` |
| 对方不问就执行，或者事事都问 | 没写审批参数，用了默认值；默认值来自用户配置，Grok 还会读 Claude Code 的 `permissions.defaultMode` | 启动命令里显式写审批参数，见各 agent 的 references |
| 恢复会话后权限或模型不对 | codex 恢复时沿用会话里保存的权限；agy 恢复时回到默认模型 | 恢复命令里显式写权限参数和 `--model` |
| Codex 启动后自己升级并退出了 | 升级提示上收到了回车，回车选的是「Update now」 | 告诉用户已升级；以后启动后先看屏幕，升级提示按 Esc，或启动命令加 `-c check_for_update_on_startup=false` |
| `peer agents` 报登录 shell 超时 | 用户的 shell 启动脚本在等输入（口令、确认） | 请用户处理启动脚本，或直接按用户告知的命令启动 |
| 输入被截断、焦点跳走、回车没提交 | 逐键发送时，非 ASCII 字符被程序当成快捷键 | 一律用 `peer.py send` 的括号粘贴 |
| 中文变成乱码或被截断 | tmux 服务器不是 UTF-8 locale（例如由 launchd 启动，没有 `LANG`） | 让 tmux 服务器带上 UTF-8 的 `LANG` 重启 |
| Windows 上 `send` 的文本被拆成几个参数，或引号丢了 | PowerShell 把中文弯引号 `“ ” ‘ ’` 也当字符串定界符；Windows PowerShell 5.1 传给原生程序的参数会丢内层双引号，管道传非 ASCII 会变问号 | 文本放进变量再传，或只发「请读 <路径> 并按其执行」这样的短句，任务内容写进文件 |
| Windows 上直接调用 `tmux` 报 `no server running on session` | psmux 每个会话一个服务器，命令按 `-t` 里的会话名找服务器 | 目标写全 `'=<会话>:'`；`peer` 的 `-L` 在 psmux 上是会话名前缀，直接调用时同样带上 |
| 别名、包装命令或登录态没生效 | 用 `tmux new-session "<命令>"` 直接起程序，没经过用户的交互式 shell | 用 `peer open`：先开登录 shell，再键入启动命令 |
| 对方行为异常，像是以为自己是子进程或嵌套会话 | 窗格继承了你自己进程的环境变量（如 `CLAUDECODE`、会话令牌） | 用 `peer open`，它以 `env -i` 起登录 shell |
| macOS 上显示未登录，或钥匙串报 `User interaction is not allowed` | 经 SSH 起的 tmux 服务器在 SSH 安全会话里，读不到登录钥匙串 | 见下文 |

## macOS：经 SSH 操作时的钥匙串

主代理本身在用户的图形终端里运行时没有这个问题。只有经 SSH 起 tmux 时才需要处理，任选一种：

1. 请用户在图形终端里起 tmux 服务器，你再经 SSH 往这个服务器里开会话。
2. 在会话里执行 `security unlock-keychain`，口令由用户在终端里亲自输入，不经你转手。
3. 用 launchd 在图形会话域起一个独立的 tmux 服务器：

   ```xml
   <!-- 存成任意路径的 .plist；tmux 写绝对路径（`command -v tmux`） -->
   <plist version="1.0"><dict>
     <key>Label</key><string>peer.tmux</string>
     <key>ProgramArguments</key><array>
       <string>/opt/homebrew/bin/tmux</string><string>-L</string><string>peer</string>
       <string>new-session</string><string>-d</string><string>-s</string><string>host</string>
     </array>
     <key>EnvironmentVariables</key><dict><key>LANG</key><string>en_US.UTF-8</string></dict>
     <key>RunAtLoad</key><true/>
     <key>AbandonProcessGroup</key><true/>
   </dict></plist>
   ```

   `launchctl bootstrap gui/$(id -u) <plist>` 启动后立即 `launchctl bootout gui/$(id -u)/peer.tmux`，tmux 服务器会留下。之后直接调用的 tmux 命令和 `peer open`、`peer send` 都带 `-L peer`。

agy 还有一个相关现象：环境里有 `SSH_*` 变量时它把登录态存在文件里，`peer open` 开的干净 shell 没有这些变量，会去钥匙串里找。经 SSH 登录过 agy 的，在 `peer open` 的会话里可能显示未登录，按上面的办法处理后重新登录。
