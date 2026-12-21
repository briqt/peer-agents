#!/usr/bin/env python3
"""peer.py: run agent CLIs in tmux the way a user would, and wait on structured completion signals.

agents                          configured launchers and the agent CLIs a login shell finds
config init                     create the user config from the bundled template (never overwrites)
open  NAME --agent L [-- ARGS]  new tmux session, fresh login shell, type the launcher (plus ARGS)
open  NAME -- ARGV              same, typing ARGV
send  TARGET [TEXT]             bracketed-paste "[peer-xxxxxx] TEXT" (or stdin), press Enter, print the wait spec
wait  SPEC... [--timeout]       return as soon as one SPEC reaches a final state
check-update                    check for a newer version and notices now

SPEC is codex:TAG, agy:TAG, claude:TAG or file:PATH. `send` prints KIND:TAG when the session's agent
kind is known (launcher, --kind, or a codex/agy/claude program name). A generated tag must lead the
user message; any other TAG text matches anywhere and must be unique. Final states: done, blocked
(file: only), aborted, superseded (a newer tagged message arrived before this turn's end was
recorded). Config: ~/.config/agent-skills/peer-agents/config.json, or --config PATH.
After each command a best-effort update check reads notice.json from the distribution repository
(at most about 2 s, once an hour); tips go to stderr, stdout and the exit code are unchanged. Off with
--no-update-check, PEER_AGENTS_NO_UPDATE_CHECK=1 or "disable_update_check": true in the config.
Terminal host: tmux; on Windows psmux (a tmux-compatible host whose binary is also tmux), with
PowerShell as the pane shell. Python 3.8+ standard library only.

Where mechanisms come from (beyond what the bundled references record):
- Fresh login shell per pane, without the caller's agent-session variables: Orca
  src/shared/agent-launch/startup/parent-agent-session-env.ts; herdr-core CHANGELOG (a core
  started from Claude Code leaked CLAUDE_CODE_* and TERM=dumb into every terminal).
- Bracketed paste with ESC neutralised, then Enter as a separate key after ~0.5 s plus a per-line
  allowance: Orca terminal-bracketed-paste-text.ts and agent-prompt-injection.ts; herdr-core
  crates/herdr-core/src/input.rs; T3 Code ProjectSetupScriptRunner.ts.
- "Timeout is a check-in, not a failure" and "unsent message: look, never resend blindly":
  herdr-core `hc wait` and its skill notes.
- A random tag leading each message, counted as delivered once the agent's own transcript records
  it as user input: Multica server/pkg/agent/antigravity_supplement.go.
- Codex rollout layout and session_meta id: Multica server/pkg/agent/codex.go; T3 Code
  AgentSessionScanner.ts. agy end-of-turn rule (model reply with status DONE and no tool calls):
  T3 Code AntigravityTurnOutcome.ts; Multica antigravity.go.
- Claude Code transcripts: skipping isSidechain records follows T3 Code AgentSessionScanner.ts.
  The end-of-turn rule (system turn_duration, not the first end_turn), the agy CANCELED rule and
  the "next tagged message closes an unfinished turn" rule were derived here from real transcripts.
- Asking an interactive login shell (`-ilc`, plain `-lc` for sh/dash; fish hands its PATH to
  /bin/sh) for PATH and commands: Orca src/main/startup/shell-environment/shell-path-probe.ts,
  src/wsl-guest/commands/preflight-handler.ts.
- Windows: the list of agent-session variables a child must not inherit is Orca's
  parent-agent-session-env.ts; psmux routing by the session in -t (also for load-buffer) and
  `=session:.%pane` targets were checked against psmux src/main.rs and on a real machine.
"""
import argparse
import glob
import json
import math
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

EXIT_ENV, EXIT_USAGE, EXIT_TIMEOUT = 1, 2, 3
KINDS = ("codex", "agy", "claude")  # agents whose own transcripts `wait` can read; any other agent uses file:
OFFICIAL = ("codex", "agy", "grok", "claude")  # commands `agents` looks for
FINAL = ("done", "blocked", "aborted", "superseded")
SKILL_DIR = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
DEFAULT_CONFIG = os.path.join(os.path.expanduser("~"), ".config", "agent-skills", "peer-agents", "config.json")
TAG = re.compile(r"peer-[0-9a-f]{6}")
LEADING_TAG = re.compile(r"\s*\[(peer-[0-9a-f]{6})\]")
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*=")
WINDOWS = os.name == "nt"
INSTALL_HOST = "`winget install marlocarlo.psmux`" if WINDOWS else "e.g. `brew install tmux`, `apt install tmux`"
# What an agent stamps on the processes it starts (Orca src/shared/agent-launch/startup/
# parent-agent-session-env.ts), plus the SSH and tmux variables of the caller's own terminal.
# POSIX panes start from `env -i`; Windows panes inherit the environment minus these.
PARENT_SESSION_VARS = {
    "CLAUDECODE", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_BRIDGE_SESSION_ID",
    "CLAUDE_CODE_HOST_SESSION_ID", "CLAUDE_CODE_SESSION_ATTENDED", "CLAUDE_CODE_MESSAGING_SOCKET",
    "CLAUDE_CODE_MESSAGING_TOKEN", "CLAUDE_CODE_EXECPATH", "CLAUDE_CODE_DESKTOP_APP_VERSION", "CLAUDE_EFFORT",
    "CLAUDE_PID", "CLAUDE_AGENT_SDK_VERSION", "CODEX_THREAD_ID", "CODEX_SESSION_ID", "CODEX_TOOL_CALL_ID",
    "CODEX_VERSION", "CODEX_CI", "CODEX_PERMISSION_PROFILE", "CODEX_APPLY_PATCH_PRESERVE_LINE_ENDINGS",
    "CODEX_PLUGIN_METRICS_OUTPUT", "CODEX_WINDOWS_REGISTERED_CORE",
    "SSH_CLIENT", "SSH_CONNECTION", "SSH_TTY", "TMUX", "TMUX_PANE",
}


def fail(msg, code=EXIT_USAGE):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def skill_version():
    """metadata.version from SKILL.md, the single place the version is kept."""
    try:
        with open(os.path.join(SKILL_DIR, "SKILL.md"), encoding="utf-8") as f:
            head = f.read().split("\n---", 1)[0]  # frontmatter only
    except OSError:
        return "unknown"
    m = re.search(r'^\s+version:\s*["\']?([^"\'\s]+)["\']?\s*$', head, re.M)
    return m.group(1) if m else "unknown"


def self_cmd(*args):
    """A command line that runs this script, for fix hints the agent can execute as is."""
    return join_argv([sys.executable, os.path.realpath(__file__), *args])


def number(minimum, positive=False, integer=False):
    """argparse type: a finite number >= minimum (> minimum when positive)."""
    def parse(text):
        try:
            value = int(text) if integer else float(text)
        except ValueError:
            raise argparse.ArgumentTypeError(f"not a number: {text!r}")
        if not math.isfinite(value) or value < minimum or (positive and value == minimum):
            raise argparse.ArgumentTypeError(f"must be {'>' if positive else '>='} {minimum}: {text!r}")
        return value
    return parse


def require_terminal_host():
    """open/send drive tmux (psmux on Windows); wait, agents and config do not."""
    if not shutil.which("tmux"):
        fail(f"tmux not found; install it ({INSTALL_HOST}) or ask the user to", EXIT_ENV)


# ---------- config ----------

def config_path(a):
    """(path, explicit): --config when given, else the standard location."""
    if a.config is None:
        return DEFAULT_CONFIG, False
    if not a.config.strip():
        fail("--config needs a path")
    return os.path.abspath(os.path.expanduser(a.config)), True


def init_hint(path, explicit):
    return self_cmd("config", "init", *(["--config", path] if explicit else []))


def load_config(path, explicit):
    """The launchers table; None when the default file is missing. Anything else wrong is an error."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        if explicit:
            fail(f"config {path} does not exist; create it with `{init_hint(path, explicit)}`", EXIT_ENV)
        return None
    except ValueError as e:
        backup = f"{path}.bak-{time.strftime('%Y%m%d%H%M%S')}"
        move = (f"Move-Item -LiteralPath {ps_quote(path)} {ps_quote(backup)}; " if WINDOWS
                else f"mv -n {shlex.quote(path)} {shlex.quote(backup)} && ")
        fail(f"config {path} is not valid JSON ({e}); fix it, or keep a copy and start over: "
             f"`{move}{init_hint(path, explicit)}`", EXIT_ENV)
    except OSError as e:
        fail(f"config {path}: {e}; check the path and its permissions", EXIT_ENV)

    def bad(why):
        fail(f"config {path}: {why}; fix the file (fields: {os.path.join(SKILL_DIR, 'config.schema.json')})",
             EXIT_ENV)
    if not isinstance(data, dict) or set(data) - {"launchers", "disable_update_check"}:
        bad('expected an object with "launchers" and optional "disable_update_check"')
    if not isinstance(data.get("disable_update_check", False), bool):
        bad('"disable_update_check" must be true or false')
    launchers = data.get("launchers", {})
    if not isinstance(launchers, dict):
        bad('"launchers" must be an object')
    for name, l in launchers.items():
        if not name.strip():
            bad("launcher names must not be empty")
        if not isinstance(l, dict) or set(l) - {"command", "kind", "note"}:
            bad(f'launcher {name!r}: expected an object with "command" and optional "kind", "note"')
        command = l.get("command")
        if not isinstance(command, str) or not command.strip() or bad_line(command):
            bad(f'launcher {name!r}: "command" must be one non-empty line without control characters')
        if "kind" in l and l["kind"] not in KINDS:
            bad(f'launcher {name!r}: "kind" must be one of {", ".join(KINDS)}; leave it out for other agents')
        if "note" in l and not isinstance(l["note"], str):
            bad(f'launcher {name!r}: "note" must be a string')
    return launchers


def cmd_config_init(a):
    path, _ = config_path(a)
    if os.path.lexists(path):
        if os.path.isfile(path):
            print(path)
            print("[kept the existing file]", file=sys.stderr)
            return 0
        fail(f"{path} exists but is not a regular file; move it aside first", EXIT_ENV)
    with open(os.path.join(SKILL_DIR, "config.json"), "rb") as f:
        template = f.read()
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
    except OSError as e:
        fail(f"cannot create the directory for {path}: {e}", EXIT_ENV)
    try:
        with open(path, "xb") as f:  # exclusive: never truncate a file that appeared meanwhile
            f.write(template)
    except FileExistsError:
        if not os.path.isfile(path):
            fail(f"{path} exists but is not a regular file; move it aside first", EXIT_ENV)
        print(path)
        print("[kept the existing file]", file=sys.stderr)
        return 0
    except OSError as e:
        fail(f"cannot create {path}: {e}", EXIT_ENV)
    print(path)
    print("[created from the template; edit the launchers to match how this user starts each agent]",
          file=sys.stderr)


# ---------- shell ----------

def bad_line(line):
    """A launch line is typed into a shell: it must be one line of printable text."""
    return any(ord(ch) < 32 and ch != "\t" for ch in line) or "\x7f" in line


def program_word(line):
    """The program a command line runs: first word after VAR=value prefixes (POSIX) or a leading
    call operator & (PowerShell); '' if unparsable."""
    try:
        if WINDOWS:  # backslashes are path separators, not escapes
            words = [w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in "'\"" else w
                     for w in shlex.split(line, posix=False)]
            return next((w for w in words if w != "&"), "")
        return next((w for w in shlex.split(line) if not ASSIGNMENT.match(w)), "")
    except ValueError:  # unbalanced quotes: leave it to the shell
        return ""


def program_name(line):
    """Bare program name, for kind inference: no directory, no Windows extension."""
    name = os.path.basename(program_word(line))
    if WINDOWS:
        root, ext = os.path.splitext(name)
        name = root.lower() if ext.lower() in (".exe", ".com", ".cmd", ".bat", ".ps1") else name.lower()
    return name


def ps_quote(word):
    """Quote a word for PowerShell: single quotes, with ' doubled."""
    return word if re.fullmatch(r"[A-Za-z0-9_\-.:\\/=+]+", word) else "'" + word.replace("'", "''") + "'"


def join_argv(argv):
    """Quote argv for the pane's shell. POSIX: leading VAR=value words stay assignments (only the value
    is quoted). PowerShell: a quoted program needs the call operator &."""
    if WINDOWS:
        if argv and ASSIGNMENT.match(argv[0]):
            fail("VAR=value prefixes are POSIX shell syntax; on Windows put the setting in a launcher "
                 "written for PowerShell (e.g. $env:VAR='value'; program)")
        words = [ps_quote(w) for w in argv]
        return ("& " if words and words[0].startswith("'") else "") + " ".join(words)
    out, leading = [], True
    for w in argv:
        if leading and ASSIGNMENT.match(w):
            k, _, v = w.partition("=")
            out.append(f"{k}={shlex.quote(v)}")
            continue
        leading = False
        out.append(shlex.quote(w))
    return " ".join(out)


def is_simple_command(line):
    """True when the line is one plain command (words only), so appended arguments reach it."""
    lex = shlex.shlex(line, posix=not WINDOWS, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        tokens = list(lex)
    except ValueError:
        return False
    return bool(tokens) and not any(t and set(t) <= set("();<>|&") for t in tokens) \
        and "`" not in line and "$(" not in line


def session_name_problem(name):
    if not name or name.startswith(("-", "=")) or any(ch in name for ch in ".:") or bad_line(name):
        return "session names must be non-empty, not start with - or =, and contain no . or : (tmux separators)"
    return None


def quote_target(target):
    """For hints the agent copies into a shell: always quoted, since zsh expands a leading =."""
    return "'" + target.replace("'", "''" if WINDOWS else "'\\''") + "'"


def exact_target(target):
    """A bare session name becomes an exact match: tmux otherwise matches names by prefix."""
    if target and not target.startswith(("%", "=")) and not any(ch in target for ch in ".:"):
        return f"={target}:"
    return target


def infer_kind(line):
    name = program_name(line)
    return name if name in KINDS else None


def utf8_lang():
    for k in ("LC_ALL", "LC_CTYPE", "LANG"):
        v = os.environ.get(k, "")
        if "UTF-8" in v.upper() or "UTF8" in v.upper():
            return v
    return "en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8"


def windows_shell():
    """PowerShell 7 if installed, else Windows PowerShell; the environment minus the caller's agent stamps."""
    shell = "pwsh" if shutil.which("pwsh") else "powershell"
    env = {k: v for k, v in os.environ.items() if k.upper() not in PARENT_SESSION_VARS}
    return shell, env


def login_env():
    """What a terminal the user just opened starts from: the login shell rebuilds the rest."""
    import pwd  # POSIX only; callers have passed require_terminal_host()
    pw = pwd.getpwuid(os.getuid())
    shell = pw.pw_shell or "/bin/sh"
    env = {"HOME": pw.pw_dir, "USER": pw.pw_name, "LOGNAME": pw.pw_name, "SHELL": shell,
           "LANG": utf8_lang(), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin"}
    return shell, env


def is_script(path):
    if WINDOWS:  # .cmd, .bat and .ps1 shims may be the user's wrappers too
        return os.path.splitext(path)[1].lower() not in (".exe", ".com")
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"#!"
    except OSError:
        return False


def probe_argv(names):
    """A command that prints the user's PATH and where each name resolves, as their shell sees it."""
    if WINDOWS:
        # The profile loads (no -NoProfile), so the user's functions and aliases count.
        shell, env = windows_shell()
        script = ("[Console]::OutputEncoding = [Text.Encoding]::UTF8; "
                  "Write-Output ('__peer_path__' + $env:PATH); foreach ($n in @(" + ", ".join("'" + n.replace("'", "''") + "'" for n in names)
                  + ")) { $c = Get-Command $n -ErrorAction SilentlyContinue | Select-Object -First 1; "
                  "$v = if (-not $c) { '' } elseif ($c.CommandType -in 'Application', 'ExternalScript') "
                  "{ $c.Source } else { [string]$c.CommandType }; Write-Output ('__peer_cmd__' + $n + \"`t\" + $v) }")
        return [shell, "-NoLogo", "-NonInteractive", "-Command", script], env, f"{shell} -Command"
    shell, env = login_env()
    mode = "-lc" if os.path.basename(shell) in ("sh", "dash") else "-ilc"
    script = 'printf "\\n__peer_path__%s\\n" "$PATH"; for n in ' + " ".join(shlex.quote(n) for n in names) \
        + '; do printf "__peer_cmd__%s\\t%s\\n" "$n" "$(command -v "$n" 2>/dev/null | head -n 1)"; done'
    if os.path.basename(shell) == "fish":
        # fish supplies its login PATH; the POSIX lookup runs under it (fish functions are not seen).
        script = "exec /bin/sh -c " + shlex.quote(script)
    return [shell, mode, script], env, f"{shell} {mode}"


def cmd_agents(a):
    path, explicit = config_path(a)
    launchers = load_config(path, explicit)
    names = list(OFFICIAL)
    for l in (launchers or {}).values():
        word = program_word(l["command"])
        if word and word not in names and "/" not in word and "\\" not in word:
            names.append(word)
    # Ask the user's interactive shell, so aliases, functions and PATH from their startup files count.
    argv, env, shown = probe_argv(names)
    try:
        r = subprocess.run(argv, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=a.timeout)
    except subprocess.TimeoutExpired:
        fail(f"{shown} did not finish in {a.timeout:g}s; the user's shell startup may be waiting for input",
             EXIT_ENV)
    except OSError as e:
        fail(f"cannot run {shown}: {e}", EXIT_ENV)
    out = r.stdout.decode("utf-8", errors="replace")
    answered = {ln[len("__peer_cmd__"):].partition("\t")[0] for ln in out.splitlines() if ln.startswith("__peer_cmd__")}
    if "__peer_path__" not in out or answered != set(names):
        fail(f"could not probe the user's shell ({shown} exited {r.returncode}); check its startup files", EXIT_ENV)
    found, user_path = {}, env["PATH"]
    for line in out.splitlines():
        if line.startswith("__peer_path__"):
            user_path = line[len("__peer_path__"):]
        elif line.startswith("__peer_cmd__"):
            n, _, v = line[len("__peer_cmd__"):].partition("\t")
            found[n] = v.strip()

    if launchers is None:
        print("launchers: none")
        print(f"[no config at {path}: first use. Ask the user how they usually start these agents (wrappers, "
              f"profiles, aliases), then `{init_hint(path, explicit)}` and edit it; the template holds the official "
              "commands]", file=sys.stderr)
    else:
        print(f"launchers ({path}):")
        for name, l in launchers.items():
            print(f"  {name}: {l['command']}" + (f"  kind={l['kind']}" if "kind" in l else "")
                  + (f"  # {l['note']}" if l.get("note") else ""))
    print("commands (the user's interactive shell):")
    for n in names:
        v = found.get(n, "")
        if not v:
            if n in OFFICIAL:
                print(f"  {n}: not found")
            continue
        what = v if os.path.isabs(v) else "shell function or alias"
        version = ""
        if n in OFFICIAL:
            binary = v if os.path.isabs(v) else shutil.which(n, path=user_path)
            if binary and not os.path.isabs(v):
                what += f", file {binary}"
            if binary and is_script(binary):
                # A script may be the user's wrapper with side effects (keys, keychain); do not run it.
                version = "  (script; --version not run)"
            elif binary:
                try:
                    vr = subprocess.run([binary, "--version"], env=dict(env, PATH=user_path),
                                        stdin=subprocess.DEVNULL, capture_output=True, timeout=15)
                    first = vr.stdout.decode(errors="replace").strip().splitlines()[:1]
                    if vr.returncode == 0 and first:
                        version = "  " + first[0][:100]
                    else:
                        version = f"  (--version exited {vr.returncode})"
                except (OSError, subprocess.TimeoutExpired):
                    version = "  (--version failed)"
        print(f"  {n}: {what}{version}")


# ---------- terminal ----------

def tmux(socket, args, data=None, what=None, env=None):
    cmd = ["tmux"] + (["-L", socket] if socket else []) + args
    try:
        r = subprocess.run(cmd, input=data, capture_output=True, env=env)
    except FileNotFoundError:
        fail(f"tmux not found; install it ({INSTALL_HOST}) or ask the user to", EXIT_ENV)
    if r.returncode != 0:
        fail(f"{what or 'tmux ' + args[0]}: {r.stderr.decode(errors='replace').strip()}", EXIT_ENV)
    return r.stdout.decode(errors="replace")


def tmux_hint(socket, rest):
    return "tmux " + (f"-L {shlex.quote(socket)} " if socket else "") + rest


def cmd_open(a):
    require_terminal_host()
    kind = a.kind
    if a.agent is not None:
        path, explicit = config_path(a)
        launchers = load_config(path, explicit)
        if not launchers or a.agent not in launchers:
            have = ", ".join(launchers) if launchers else "none"
            fail(f"no launcher {a.agent!r} in {path} (have: {have}); add it there, "
                 f"`{init_hint(path, explicit)}` if the file is missing, or give the command after --")
        line = launchers[a.agent]["command"]
        if a.command:  # extra arguments for this task, e.g. an approval mode
            if not is_simple_command(line):
                fail(f"launcher {a.agent!r} is not a single plain command ({line!r}), so arguments after -- "
                     "would reach the wrong program; give the full command after -- instead, or make the "
                     "launcher a wrapper that passes its arguments on")
            line += " " + join_argv(a.command)
        kind = kind or launchers[a.agent].get("kind")
    elif a.command:
        line = join_argv(a.command)  # argv, quoted as given; shell syntax belongs in a launcher
    else:
        fail("give --agent <launcher> or the command after --, e.g. peer.py open codex-review --dir . -- codex")
    if bad_line(line):
        fail("the launch command must be one line without control characters")
    problem = session_name_problem(a.name)
    if problem:
        fail(f"bad session name {a.name!r}: {problem}")
    kind = kind or infer_kind(line)
    workdir = os.path.abspath(os.path.expanduser(a.dir))
    if not os.path.isdir(workdir):
        fail(f"--dir {workdir} is not a directory")
    cols, _, rows = a.size.partition("x")
    if not (cols.isdigit() and rows.isdigit()):
        fail(f"--size must be COLSxROWS, got {a.size!r}")
    # A pane must look like a terminal the user just opened. POSIX: drop the caller's environment
    # (agent session variables, tokens, SSH_*) and let the login shell rebuild it from the user's rc
    # files; TERM is left to tmux and "$TERM" expands inside the pane. Windows has no login shell:
    # PowerShell with the user's profile, from our environment minus the agent stamps (psmux starts
    # a server per session, which inherits the environment of this call).
    if WINDOWS:
        shell, run_env = windows_shell()
        pane_argv = ["--", shell, "-NoLogo"]
    else:
        shell, env = login_env()
        run_env = None
        pane_argv = ["exec env -i " + " ".join(f"{k}={shlex.quote(v)}" for k, v in env.items())
                     + ' TERM="$TERM" ' + shlex.quote(shell) + " -l"]
    pane = tmux(a.socket, ["new-session", "-d", "-P", "-F", "#{pane_id}", "-s", a.name, "-x", cols, "-y", rows,
                           "-c", workdir] + pane_argv, env=run_env).strip()
    if not re.fullmatch(r"%\d+", pane):  # an empty -t would mean the caller's own pane
        fail(f"tmux new-session gave no pane id ({pane!r}); look with `{tmux_hint(a.socket, 'ls')}`", EXIT_ENV)
    # Session plus pane: psmux numbers panes per session, and routes each command by the session.
    target = f"={a.name}:.{pane}"
    if kind:
        # Remembered on the session, so `send` can print a spec `wait` takes as is.
        tmux(a.socket, ["set-option", "-t", target, "@peer-kind", kind])
    time.sleep(a.settle)
    # Typed into this exact pane, even if a user attached and split the window meanwhile.
    tmux(a.socket, ["send-keys", "-t", target, "-l", "--", line])
    tmux(a.socket, ["send-keys", "-t", target, "Enter"])
    meta = f"opened={a.name} pane={pane}" + (f" kind={kind}" if kind else " kind=none (wait with file:)")
    print(f"[{meta}] next: wait a few seconds, then look with "
          f"`{tmux_hint(a.socket, 'capture-pane -p -t ' + quote_target(target))}`", file=sys.stderr)


def cmd_send(a):
    require_terminal_host()
    text = a.text if a.text is not None else sys.stdin.read()
    # An ESC inside the text could end the paste early or start a key sequence; show it instead.
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\x1b", "\u241b").rstrip("\n")
    if not text:
        fail("nothing to send")
    # Resolve the target once: the paste and the Enter go to this pane, not whichever is active later.
    if not a.target.strip():
        fail("empty target (nothing sent)")
    fmt = "#{socket_path}\t#{session_name}\t#{pane_id}"
    who = tmux(a.socket, ["display-message", "-p", "-t", exact_target(a.target), fmt],
               what=f"target {a.target!r} (nothing sent)").strip()
    server, session, pane = (who.split("\t") + ["", "", ""])[:3]
    # tmux answers an unknown target with an empty id and exit 0; an empty -t then means the
    # caller's own pane. Never send anywhere but a resolved pane, and never to ourselves.
    if not (session and re.fullmatch(r"%\d+", pane)):
        fail(f"no pane for target {a.target!r} (nothing sent); check `{tmux_hint(a.socket, 'ls')}`", EXIT_ENV)
    if os.environ.get("TMUX"):
        # Without -t the host names the caller's own pane, in the same format.
        me = subprocess.run(["tmux", "display-message", "-p", fmt], capture_output=True)
        if me.returncode == 0 and me.stdout.decode(errors="replace").strip() == who:
            fail(f"target {a.target!r} is the pane this command runs in (nothing sent)", EXIT_USAGE)
    target = f"={session}:.{pane}"
    kind = tmux(a.socket, ["show-options", "-qv", "-t", target, "@peer-kind"]).strip()
    tag = None
    if not a.raw:
        # A fresh tag at the start of every message, so `wait` finds this very message even when the
        # same task text was sent before, and the tag survives truncated transcript content.
        tag = "peer-" + uuid.uuid4().hex[:6]
        text = f"[{tag}] {text}"
    spec = (f"{kind}:{tag}" if kind in KINDS else tag) if tag else None
    note = f" (tag {spec})" if spec else ""
    buf = "peer-" + uuid.uuid4().hex[:8]
    # psmux keeps buffers per session server and routes each command by the session in -t.
    route = ["-t", f"={session}:"] if WINDOWS else []
    tmux(a.socket, ["load-buffer", "-b", buf] + route + ["-"], text.encode(), what="load-buffer (nothing sent)")
    # -p: bracketed paste when the program asked for it, so it receives text, not keystrokes.
    r = subprocess.run(["tmux"] + (["-L", a.socket] if a.socket else [])
                       + ["paste-buffer", "-p", "-d", "-b", buf, "-t", target], capture_output=True)
    if r.returncode != 0:
        subprocess.run(["tmux"] + (["-L", a.socket] if a.socket else [])
                       + ["delete-buffer", "-b", buf] + route, capture_output=True)
        fail(f"paste into {target} failed{note}: {r.stderr.decode(errors='replace').strip()}; "
             "look at the pane before resending", EXIT_ENV)
    if not a.no_enter:
        # Enter as a separate key after a pause; multi-line pastes need longer to settle.
        time.sleep(a.delay + min(5.0, 0.05 * text.count("\n")))
        tmux(a.socket, ["send-keys", "-t", target, "Enter"],
             what=f"pasted into {target} but Enter failed{note}; look at the pane before resending")
    if spec:
        print(spec)


# ---------- update check ----------

_checker = None


def update_checker():
    """The bundled update_check module, loaded once by path (python -I does not put the script dir on sys.path)."""
    global _checker
    if _checker is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "peer_agents_update_check", os.path.join(os.path.dirname(os.path.realpath(__file__)), "update_check.py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _checker = module
    return _checker


def update_check_disabled(a, checker):
    if getattr(a, "no_update_check", False) or checker.disabled_by_env():
        return True
    try:
        with open(getattr(a, "config", None) or DEFAULT_CONFIG, encoding="utf-8") as f:
            data = json.load(f)
        return isinstance(data, dict) and data.get("disable_update_check") is True
    except (OSError, ValueError):
        return False  # a broken config is reported by the commands that use it


def runtime_dir():
    return os.path.dirname(DEFAULT_CONFIG)


def cmd_check_update(a):
    checker = update_checker()
    version = skill_version()
    if update_check_disabled(a, checker):
        print(f"current={version} status=disabled")
        return 0
    r = checker.check_update(Path(runtime_dir()), version, force=True)
    print(f"current={r['current_version']} latest={r.get('latest_version')} "
          f"update_available={str(r.get('update_available', False)).lower()} status={r['status']}")
    if r.get("error"):
        print(f"error: {r['error']}", file=sys.stderr)
    return 0 if r["status"] == "checked" else EXIT_ENV


def auto_update_check(a):
    try:
        checker = update_checker()
        if not update_check_disabled(a, checker):
            checker.check_update(Path(runtime_dir()), skill_version())
    except Exception:
        pass  # optional; never changes the command's result


# ---------- wait ----------

def recent_files(pattern, hours):
    cutoff = time.time() - hours * 3600
    out = []
    for p in glob.glob(pattern):
        try:
            m = os.path.getmtime(p)
        except OSError:
            continue
        if m >= cutoff and os.path.isfile(p):
            out.append((m, p))
    return [p for _, p in sorted(out, reverse=True)]


def needles(marker):
    # The marker may be stored raw (UTF-8) or JSON-escaped.
    return {marker.encode(), json.dumps(marker)[1:-1].encode(), json.dumps(marker, ensure_ascii=False)[1:-1].encode()}


def has_any(line, ns):
    return any(n in line for n in ns)


def loads(line):
    try:
        o = json.loads(line)
    except ValueError:
        return None
    return o if isinstance(o, dict) else None


def as_dict(v):
    return v if isinstance(v, dict) else {}


def leading_tag(text):
    m = LEADING_TAG.match(text)
    return m.group(1) if m else None


def is_dispatch(text, marker):
    """A generated tag counts only where `send` puts it, at the start; other text matches anywhere."""
    return leading_tag(text) == marker if TAG.fullmatch(marker) else marker in text


def codex_user_text(o):
    """The text of a Codex user-message event, or None for any other record."""
    if o.get("type") != "event_msg":
        return None
    p = as_dict(o.get("payload"))
    if p.get("type") == "item_completed":
        item = as_dict(p.get("item"))
        if item.get("type") == "UserMessage":
            content = item.get("content") if isinstance(item.get("content"), list) else []
            return "\n".join(str(c.get("text") or "") for c in content if isinstance(c, dict))
    elif p.get("type") == "user_message":
        return str(p.get("message") or "")
    return None


def scan_codex(path, marker, ns, data):
    """The user message dispatching marker -> first task_complete / turn_aborted event after it."""
    lines = data.splitlines()
    meta = loads(lines[0]) if lines else None
    session = str(as_dict(meta.get("payload")).get("id") or "") if meta and meta.get("type") == "session_meta" else ""
    found, result = False, None
    for line in lines:
        if not has_any(line, ns) and not (found and result is None and b'"event_msg"' in line):
            continue
        o = loads(line)
        if not o:
            continue
        text = codex_user_text(o)
        if text is not None:
            if is_dispatch(text, marker):
                found, result = True, None
            elif found and result is None and leading_tag(text):
                result = ("superseded", "")
            continue
        if found and result is None and o.get("type") == "event_msg":
            p = as_dict(o.get("payload"))
            if p.get("type") == "task_complete":
                result = ("done", str(p.get("last_agent_message") or ""))
            elif p.get("type") == "turn_aborted":
                result = ("aborted", "")
    if not found:
        return None
    status, message = result or ("running", "")
    return {"status": status, "message": message, "session": session, "transcript": path}


def agy_request(content):
    s = str(content or "").lstrip()
    return s[len("<USER_REQUEST>"):] if s.startswith("<USER_REQUEST>") else s


def scan_agy(path, marker, ns, data):
    """The USER_INPUT dispatching marker -> first model reply without tool calls after it."""
    found, result, canceled = False, None, False
    for line in data.splitlines():
        if not has_any(line, ns) and not (found and result is None):
            continue
        o = loads(line)
        if not o:
            continue
        if o.get("type") == "USER_INPUT":
            text = agy_request(o.get("content"))
            if is_dispatch(text, marker):
                found, result, canceled = True, None, False
            elif found and result is None and leading_tag(text):
                result = ("aborted", "") if canceled else ("superseded", "")
            elif found and result is None:
                canceled = False  # an untagged follow-up continues the turn
            continue
        if not found or result is not None:
            continue
        # A declined approval or an interrupt leaves a CANCELED step; it ends the turn only while
        # nothing follows it.
        canceled = o.get("status") == "CANCELED"
        if o.get("type") == "PLANNER_RESPONSE" and o.get("source", "MODEL") == "MODEL" \
                and o.get("status") == "DONE" and not o.get("tool_calls"):
            result = ("done", str(o.get("content") or ""))
    if not found:
        return None
    # CANCELED counts only when it is the last complete line: a line still being written may follow it.
    settled = canceled and data.endswith(b"\n")
    status, message = result or (("aborted", "") if settled else ("running", ""))
    session = os.path.basename(os.path.dirname(os.path.dirname(os.path.dirname(path))))
    return {"status": status, "message": message, "session": session, "transcript": path}


def claude_text(o):
    c = as_dict(o.get("message")).get("content")
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(str(b.get("text") or "") for b in c if isinstance(b, dict) and b.get("type") == "text")
    return ""


def scan_claude(path, marker, ns, data):
    """The user prompt dispatching marker -> first system turn_duration after it.

    An assistant stop_reason of end_turn is not the end: a Stop hook or a queued message can carry
    the same turn on. The reply is the assistant text after the last user-side record (tool result,
    hook feedback) before turn_duration."""
    found, result, reply, session = False, None, [], ""
    for line in data.splitlines():
        if not has_any(line, ns) and not (found and result is None):
            continue
        o = loads(line)
        if not o or o.get("isSidechain"):
            continue
        kind = o.get("type")
        if kind == "user":
            c = as_dict(o.get("message")).get("content")
            tool = isinstance(c, list) and any(isinstance(b, dict) and b.get("type") == "tool_result" for b in c)
            text = claude_text(o)
            prompt = not tool and not o.get("isMeta")
            if prompt and is_dispatch(text, marker):
                found, result, reply = True, None, []
                session = str(o.get("sessionId") or os.path.splitext(os.path.basename(path))[0])
            elif found and result is None:
                if prompt and text.lstrip().startswith("[Request interrupted by user"):
                    result = ("aborted", "")
                elif prompt and leading_tag(text):
                    result = ("superseded", "")
                if tool or prompt:  # isMeta records (hook notes, reminders) keep the reply so far
                    reply = []
        elif found and result is None and kind == "assistant":
            text = claude_text(o)
            if text:
                reply.append(text)
        elif found and result is None and kind == "system" and o.get("subtype") == "turn_duration":
            result = ("done", "\n\n".join(reply))
    if not found:
        return None
    status, message = result or ("running", "")
    return {"status": status, "message": message, "session": session, "transcript": path}


AGENTS = {
    "codex": (lambda: os.path.join(os.environ.get("CODEX_HOME") or os.path.expanduser("~/.codex"),
                                   "sessions", "*", "*", "*", "rollout-*.jsonl"), scan_codex),
    "agy": (lambda: os.path.expanduser("~/.gemini/antigravity-cli/brain/*/.system_generated/logs/transcript.jsonl"),
            scan_agy),
    "claude": (lambda: os.path.join(os.environ.get("CLAUDE_CONFIG_DIR") or os.path.expanduser("~/.claude"),
                                    "projects", "*", "*.jsonl"), scan_claude),
}


def scan_file(scan, path, marker, ns):
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError as e:
        return {"status": "unreadable", "detail": f"{path}: {e}"}
    if not has_any(data, ns):
        return None
    try:
        return scan(path, marker, ns, data)
    except (TypeError, ValueError, AttributeError):  # an odd record must not stop the other waits
        return None


def check(spec, kind, arg, hours, cache):
    if kind == "file":
        try:
            with open(arg, encoding="utf-8", errors="replace") as f:
                rows = [r.strip() for r in f.read().splitlines() if r.strip()]
        except FileNotFoundError:
            return {"status": "not_found", "detail": "no such file yet"}
        except OSError as e:
            return {"status": "unreadable", "detail": str(e)}
        last = rows[-1] if rows else ""
        status = {"DONE": "done", "BLOCKED": "blocked"}.get(last, "running")
        return {"status": status}
    pattern, scan = AGENTS[kind]
    ns = needles(arg)
    cached, lost = cache.get(spec), None
    if cached:
        r = scan_file(scan, cached, arg, ns)
        if r and r["status"] != "unreadable":
            return r
        lost = r  # moved, rewritten or unreadable: look again, but remember why
        del cache[spec]
    for p in recent_files(pattern(), hours):
        r = scan_file(scan, p, arg, ns)
        if r and r["status"] != "unreadable":
            cache[spec] = p
            return r
    if lost:
        return lost  # the message was seen before; do not report it as never sent
    return {"status": "not_found", "detail": f"searched {pattern()}, files changed in the last {hours:g}h"}


def cmd_wait(a):
    parsed = []
    for s in a.specs:
        kind, sep, arg = s.partition(":")
        if not sep or not arg or kind not in KINDS + ("file",):
            fail(f"bad spec {s!r}: use " + ", ".join(f"{k}:TAG" for k in KINDS) + " or file:PATH")
        if kind == "file":
            arg = os.path.abspath(os.path.expanduser(arg))
            if os.path.isdir(arg):  # a directory never becomes a report; do not wait out the timeout
                fail(f"bad spec {s!r}: {arg} is a directory; give the report file's path")
        parsed.append((s, kind, arg))
    deadline = time.monotonic() + a.timeout
    cache, states = {}, {}
    while True:
        for s, kind, arg in parsed:
            r = check(s, kind, arg, a.lookback_hours, cache)
            states[s] = r
            if r["status"] in FINAL:
                msg = r.get("message") or ""
                meta = [f"finished={s}", f"status={r['status']}"]
                if a.max_chars and len(msg) > a.max_chars:
                    msg = msg[:a.max_chars]
                    meta.append("truncated=true")
                for k in ("session", "transcript"):
                    if r.get(k):
                        meta.append(f"{k}={r[k]}")
                if msg:
                    print(msg)
                print("[" + " ".join(meta) + "]", file=sys.stderr)
                if "truncated=true" in meta:
                    again = [sys.executable, os.path.abspath(__file__), "wait", s, "--timeout", "0", "--max-chars", "0"]
                    if a.lookback_hours != 48:
                        again += ["--lookback-hours", f"{a.lookback_hours:g}"]
                    print("full reply: " + shlex.join(again), file=sys.stderr)
                for o, *_ in parsed:
                    if o != s:
                        print(f"pending {o}", file=sys.stderr)
                return 0
        if time.monotonic() >= deadline:
            print("[status=still_running]", file=sys.stderr)
            for s, *_ in parsed:
                r = states.get(s, {"status": "not_found"})
                print(f"{r['status']} {s}" + (f" ({r['detail']})" if r.get("detail") else ""), file=sys.stderr)
            return EXIT_TIMEOUT
        time.sleep(max(0.05, min(a.interval, deadline - time.monotonic())))


def main():
    ap = argparse.ArgumentParser(prog="peer.py", description=__doc__.split("\n\nWhere mechanisms")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=f"peer-agents {skill_version()}")
    ap.add_argument("--no-update-check", action="store_true", help="skip the update check this time")
    sub = ap.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("agents", help="configured launchers and the agent CLIs an interactive login shell finds")
    g.add_argument("--config", help=f"config file (default {DEFAULT_CONFIG})")
    g.add_argument("--timeout", type=number(0, positive=True), default=20,
                   help="seconds to wait for the login shell (default 20)")
    g.set_defaults(func=cmd_agents)

    c = sub.add_parser("config", help="manage the user config")
    csub = c.add_subparsers(dest="action", required=True)
    ci = csub.add_parser("init", help="create the config from the bundled template; an existing file is kept")
    ci.add_argument("--config", help=f"config file (default {DEFAULT_CONFIG})")
    ci.set_defaults(func=cmd_config_init)

    o = sub.add_parser("open", help="new tmux session with a fresh login shell, then type the launch command",
                       description="Give --agent LAUNCHER (arguments after -- are appended to it) or the command "
                                   "after -- as argv. Shell syntax belongs in a launcher.")
    o.add_argument("name", help="session name, e.g. codex-review")
    o.add_argument("--agent", metavar="LAUNCHER", help="launcher name from the config")
    o.add_argument("--kind", choices=KINDS, help="agent kind for wait specs, when the launcher or program name does not say")
    o.add_argument("--config", help=f"config file (default {DEFAULT_CONFIG})")
    o.add_argument("--dir", default=".", help="working directory (default: current)")
    o.add_argument("-L", "--socket", help="tmux socket name (tmux -L)")
    o.add_argument("--size", default="200x50", help="COLSxROWS (default 200x50)")
    o.add_argument("--settle", type=number(0), default=1.0, help="seconds to let the shell start (default 1)")
    o.set_defaults(func=cmd_open)

    s = sub.add_parser("send", help="paste text into a tmux pane, press Enter, print the wait spec")
    s.add_argument("target", help="tmux target, e.g. the session name")
    s.add_argument("text", nargs="?", help="text to send; read stdin when omitted")
    s.add_argument("-L", "--socket", help="tmux socket name (tmux -L)")
    s.add_argument("--raw", action="store_true",
                   help="no [peer-xxxxxx] tag and no spec printed (answers, slash commands); ESC is still shown as ␛")
    s.add_argument("--no-enter", action="store_true", help="paste only, do not press Enter")
    s.add_argument("--delay", type=number(0), default=0.5, help="seconds between paste and Enter (default 0.5)")
    s.set_defaults(func=cmd_send)

    w = sub.add_parser("wait", help="wait until one SPEC reaches a final state",
                       description="exit 0: a SPEC reached a final state; stdout = its final reply (file: prints "
                                   "none, read the report), stderr = [finished=… status=done|blocked|aborted|superseded …], "
                                   "then `pending SPEC` for each spec this call did not report. "
                                   "exit 3: nothing reached a final state within --timeout. Not a failure: if the "
                                   "message was sent, do not resend; look at the screen. "
                                   "Transcripts are read from $CODEX_HOME (default ~/.codex), $CLAUDE_CONFIG_DIR "
                                   "(default ~/.claude) and ~/.gemini/antigravity-cli; set the same variables the "
                                   "agent was started with.")
    w.add_argument("specs", nargs="+", metavar="SPEC", help="codex:TAG | agy:TAG | claude:TAG | file:PATH")
    w.add_argument("--timeout", type=number(0), default=540, help="seconds (default 540; 0 = check once)")
    w.add_argument("--interval", type=number(0, positive=True), default=5, help="poll seconds (default 5)")
    w.add_argument("--lookback-hours", type=number(0, positive=True), default=48,
                   help="only scan session files modified within (default 48)")
    w.add_argument("--max-chars", type=number(0, integer=True), default=4000,
                   help="truncate the reply (default 4000; 0 = no limit)")
    w.set_defaults(func=cmd_wait)

    u = sub.add_parser("check-update", help="check for a newer version and notices now (exit 1 when the check failed)")
    u.add_argument("--config", help=f"config file (default {DEFAULT_CONFIG}), for disable_update_check")
    u.set_defaults(func=cmd_check_update)

    argv, command = sys.argv[1:], []
    # Everything after `open ... --` is the agent's argv, untouched by argparse.
    first = next((i for i, w in enumerate(argv) if not w.startswith("-")), None)
    if first is not None and argv[first] == "open" and "--" in argv[first:]:
        i = argv.index("--", first)
        argv, command = argv[:i], argv[i + 1:]
    a = ap.parse_args(argv)
    a.command = command
    if a.cmd == "check-update":
        sys.exit(a.func(a))
    try:
        code = a.func(a) or 0
    except SystemExit as e:  # fail() exits; the update check still runs after a failed command
        code = e.code
    auto_update_check(a)
    sys.exit(code)


if __name__ == "__main__":
    main()
