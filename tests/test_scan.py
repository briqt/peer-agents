"""Fixture tests for peer.py: transcript scanners, file: reports and command-line helpers.

Run: python3 -I tests/test_scan.py [path/to/peer.py]
"""
import importlib.util
import json
import os
import sys
import tempfile

PEER = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "skills", "peer-agents", "scripts", "peer.py")
spec = importlib.util.spec_from_file_location("peer", PEER)
peer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(peer)

tmp = tempfile.mkdtemp()
fails = 0


def write(name, rows):
    p = os.path.join(tmp, name)
    with open(p, "w", encoding="utf-8") as f:
        for r in rows:
            f.write((r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)) + "\n")
    return p


def scan(kind, path, marker):
    fn = {"codex": peer.scan_codex, "agy": peer.scan_agy, "claude": peer.scan_claude}[kind]
    with open(path, "rb") as f:
        data = f.read()
    try:
        return fn(path, marker, peer.needles(marker), data)
    except TypeError:  # older signature without data
        return fn(path, marker, peer.needles(marker))


def expect(name, got, status, message=None):
    global fails
    st = got["status"] if got else None
    ok = st == status and (message is None or (got or {}).get("message") == message)
    if not ok:
        fails += 1
    print(("ok  " if ok else "FAIL"), name, "->", st, repr((got or {}).get("message", ""))[:60])


A, B = "peer-aaaaaa", "peer-bbbbbb"
agy_in = lambda tag, t: {"type": "USER_INPUT", "content": f"<USER_REQUEST>\n[{tag}] {t}\n</USER_REQUEST>"}
agy_done = lambda t: {"type": "PLANNER_RESPONSE", "source": "MODEL", "status": "DONE", "content": t}

# 1. cross-turn: A canceled, then B -> A must stay aborted, never get B's reply
p = write("agy1.jsonl", [agy_in(A, "a"), {"type": "GENERIC", "status": "CANCELED"}, agy_in(B, "b"), agy_done("B reply")])
expect("agy: A canceled then B -> A aborted", scan("agy", p, A), "aborted")
expect("agy: B done", scan("agy", p, B), "done", "B reply")
# 1b. A interrupted before first step (nothing recorded), then B -> A must not get B's reply
p = write("agy1b.jsonl", [agy_in(A, "a"), agy_in(B, "b"), agy_done("B reply")])
got = scan("agy", p, A)
expect("agy: A no terminal then B -> A not done", got, got["status"] if got and got["status"] != "done" else "superseded")
# 1c. untagged follow-up (a --raw answer) keeps the same turn
p = write("agy1c.jsonl", [agy_in(A, "a"), {"type": "USER_INPUT", "content": "<USER_REQUEST>\nyes\n</USER_REQUEST>"}, agy_done("A reply")])
expect("agy: untagged follow-up keeps turn", scan("agy", p, A), "done", "A reply")

# 2. quoted tag in a later prompt must not open a turn
cl_user = lambda t: {"type": "user", "message": {"content": t}, "sessionId": "s1"}
cl_asst = lambda t: {"type": "assistant", "message": {"content": [{"type": "text", "text": t}], "stop_reason": "end_turn"}}
cl_td = {"type": "system", "subtype": "turn_duration"}
p = write("cl2.jsonl", [cl_user(f"帮我查 {A} 的进度"), cl_asst("in progress"), cl_td])
expect("claude: quoted tag is not a dispatch", scan("claude", p, A), None)
p = write("cl2b.jsonl", [cl_user(f"[{A}] do x"), cl_asst("x done"), cl_td])
expect("claude: leading tag is a dispatch", scan("claude", p, A), "done", "x done")
# agy quoted
p = write("agy2.jsonl", [agy_in("peer-cccccc", f"看看 {A}"), agy_done("fine")])
expect("agy: quoted tag is not a dispatch", scan("agy", p, A), None)
# codex quoted
cx_user = lambda t: {"type": "event_msg", "payload": {"type": "item_completed", "item": {"type": "UserMessage", "content": [{"type": "text", "text": t}]}}}
cx_done = lambda t: {"type": "event_msg", "payload": {"type": "task_complete", "last_agent_message": t}}
meta = {"type": "session_meta", "payload": {"id": "sid"}}
p = write("cx2.jsonl", [meta, cx_user(f"status of {A}?"), cx_done("ok")])
expect("codex: quoted tag is not a dispatch", scan("codex", p, A), None)

# 12. claude: a follow-up quoting the interrupt text is not an interrupt
p = write("cl12.jsonl", [cl_user(f"[{A}] q"), cl_user("请解释 [Request interrupted by user] 的意思"), cl_asst("解释"), cl_td])
expect("claude: quoted interrupt text is not aborted", scan("claude", p, A), "done", "解释")
p = write("cl12b.jsonl", [cl_user(f"[{A}] q"), cl_user("[Request interrupted by user for tool use]")])
expect("claude: real interrupt", scan("claude", p, A), "aborted")
# 12b. codex: non-event record with payload.type task_complete is not an end
p = write("cx12.jsonl", [meta, cx_user(f"[{A}] q"), {"type": "other", "payload": {"type": "task_complete", "last_agent_message": "fake"}}])
expect("codex: only event_msg ends a turn", scan("codex", p, A), "running")
# codex cross-turn: A aborted, then B done
p = write("cx1.jsonl", [meta, cx_user(f"[{A}] q"), {"type": "event_msg", "payload": {"type": "turn_aborted", "reason": "interrupted"}}, cx_user(f"[{B}] r"), cx_done("B")])
expect("codex: A aborted stays aborted", scan("codex", p, A), "aborted")

# robustness: null text block, non-dict first line
p = write("cl_null.jsonl", [cl_user(f"[{A}] q"), {"type": "assistant", "message": {"content": [{"type": "text", "text": None}]}}, cl_asst("ok"), cl_td])
expect("claude: null text block tolerated", scan("claude", p, A), "done")
p = write("cx_bad.jsonl", ["[1]", cx_user(f"[{A}] q"), cx_done("ok")])
expect("codex: non-object first line tolerated", scan("codex", p, A), "done", "ok")

# 3. file: exact terminal words
for body, want in [("x\nDONE\n", "done"), ("x\nDONE?\n", "running"), ("x\nBLOCKED_BY=net\n", "running"), ("x\n  BLOCKED  \n", "blocked")]:
    p = write("r.md", [body.rstrip("\n")])
    got = peer.check("file:" + p, "file", p, 48, {})
    expect(f"file: {body.splitlines()[-1]!r}", got, want)


# agy: untagged follow-up after a cancel continues the turn; a half-written line is no verdict
p = write("agy4.jsonl", [agy_in(A, "a"), {"type": "GENERIC", "status": "CANCELED"}, {"type": "USER_INPUT", "content": "<USER_REQUEST>\ncontinue\n</USER_REQUEST>"}])
expect("agy: cancel then untagged follow-up -> running", scan("agy", p, A), "running")
p = os.path.join(tmp, "agy5.jsonl")
with open(p, "w") as f:
    f.write(json.dumps(agy_in(A, "a")) + "\n" + json.dumps({"type": "GENERIC", "status": "CANCELED"}) + "\n" + '{"type":"PLANNER_RES')
expect("agy: half-written line after cancel -> running", scan("agy", p, A), "running")
# claude: isMeta after the final text keeps the reply
p = write("cl6.jsonl", [cl_user(f"[{A}] q"), cl_asst("final"), {"type": "user", "isMeta": True, "message": {"content": "hook note"}}, cl_td])
expect("claude: meta record keeps reply", scan("claude", p, A), "done", "final")
# helpers
global_fails = 0
def eq(name, got, want):
    global fails
    ok = got == want
    if not ok: fails += 1
    print(("ok  " if ok else "FAIL"), name, "->", repr(got))
eq("join_argv assignment", peer.join_argv(["CODEX_HOME=/tmp/my dir", "codex", "-a", "x y"]), "CODEX_HOME='/tmp/my dir' codex -a 'x y'")
eq("join_argv single path", peer.join_argv(["/tmp/Agent Tools/codex"]), "'/tmp/Agent Tools/codex'")
eq("join_argv later = is not assignment", peer.join_argv(["codex", "-c", "a=b c"]), "codex -c 'a=b c'")
eq("exact_target name", peer.exact_target("codex-review"), "=codex-review:")
eq("exact_target pane id", peer.exact_target("%3"), "%3")
eq("exact_target explicit", peer.exact_target("s:1.0"), "s:1.0")
eq("session name with dot", bool(peer.session_name_problem("codex-v0.1")), True)
eq("session name ok", peer.session_name_problem("codex-review"), None)
eq("program_word path with =", peer.program_word("/tmp/a=b/codex -p dev"), "/tmp/a=b/codex")
eq("infer_kind env prefix", peer.infer_kind("CODEX_HOME=/x codex --no-daemon"), "codex")

eq("simple: plain", peer.is_simple_command("codex --no-daemon"), True)
eq("simple: env prefix", peer.is_simple_command("CODEX_HOME=/x codex"), True)
eq("simple: quoted semicolon", peer.is_simple_command("codex -c 'x;y'"), True)
eq("simple: compound ;", peer.is_simple_command("codex; echo finished"), False)
eq("simple: pipe", peer.is_simple_command("codex | tee log"), False)
eq("simple: and", peer.is_simple_command("cd x && codex"), False)
eq("simple: subst", peer.is_simple_command("codex $(cat flags)"), False)

print("FAILURES:", fails)
sys.exit(1 if fails else 0)
