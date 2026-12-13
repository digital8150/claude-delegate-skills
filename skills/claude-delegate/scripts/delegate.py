#!/usr/bin/env python3
"""Run a spec through Claude Code (`claude -p`), snapshot before/after, write a run folder.

The host agent (Codex, Antigravity/Gemini, ...) writes the spec and reviews the result;
Claude Code is the worker.

Usage:
  delegate.py --spec spec.md --cwd PROJECT [--mode implement|investigate]
              [--model M] [--effort E] [--timeout MIN] [--idle-timeout SEC]
              [--max-budget-usd N]
  delegate.py --session ID --spec note.md --cwd PROJECT     # resume a cut-off run
"""
import argparse, difflib, json, os, queue, re, shutil, subprocess, sys, tempfile, threading, time
from datetime import datetime
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parent.parent
CONFIG_FILE = SKILL_DIR / "config.json"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build",
             ".next", "target", ".gradle", "Library", "Pods", ".idea", ".cache"}
MAX_FILE = 1_000_000
ENC = {"encoding": "utf-8", "errors": "replace"}

PREAMBLE = """You are the implementation worker, running non-interactively. A reviewer (another coding agent) will
inspect your diff and run verification itself.
- Implement exactly the spec below. Do not widen scope; do not refactor outside the listed files.
- Nobody can answer questions during this run. Make the most reasonable decision, apply it, and list it under OPEN QUESTIONS.
- Start editing early. Do not read vendored/third-party directories listed as off limits.
- Do not fake or stub anything. If something cannot be done or verified here, say so explicitly.
- Do not commit, push, or create branches. Leave changes in the working tree.
- End your final message with: FILES CHANGED / WHAT I DID / WHAT I COULD NOT VERIFY / OPEN QUESTIONS.
"""
INVESTIGATE = """
INVESTIGATE MODE: read-only. Do not modify any file (editing and shell tools are disabled).
Report the root cause with file:line evidence and your remaining uncertainty.
"""
RESUME = """You were interrupted. The note below comes from the reviewer: continue the same task from where you stopped,
do not redo finished work, and end with the same report format.
"""


def load_config():
    try:
        return json.loads(CONFIG_FILE.read_text(**ENC))
    except (OSError, ValueError):
        return {}


def snapshot(root: Path):
    snap = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            p = Path(dp) / fn
            try:
                if p.is_symlink() or p.stat().st_size > MAX_FILE:
                    continue
                snap[p.relative_to(root).as_posix()] = p.read_bytes()
            except OSError:
                pass
    return snap


def make_patch(before, after):
    out, touched = [], []
    for k in sorted(set(before) | set(after)):
        a, b = before.get(k), after.get(k)
        if a == b:
            continue
        touched.append(("A " if a is None else "D " if b is None else "M ") + k)
        try:
            al = (a or b"").decode("utf-8").splitlines(keepends=True)
            bl = (b or b"").decode("utf-8").splitlines(keepends=True)
        except UnicodeDecodeError:
            out.append(f"Binary file changed: {k}\n")
            continue
        out.extend(difflib.unified_diff(al, bl, f"a/{k}", f"b/{k}"))
    return "".join(out), touched


def kill_tree(proc):
    if proc.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        try:
            os.killpg(proc.pid, 9)
        except OSError:
            proc.kill()


def short(s, n=160):
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[: n - 3] + "..."


def tool_summary(name, inp):
    if not isinstance(inp, dict):
        return ""
    for key in ("file_path", "path", "command", "pattern", "url", "description", "prompt"):
        if inp.get(key):
            return short(inp[key], 140)
    return short(json.dumps(inp, ensure_ascii=False), 140)


def main():
    cfg = load_config()
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True, help="spec (or follow-up note when resuming)")
    ap.add_argument("--cwd", required=True, help="the project the spec is about")
    ap.add_argument("--mode", choices=["implement", "investigate"], default="implement")
    ap.add_argument("--model", default=os.environ.get("CLAUDE_DELEGATE_MODEL") or cfg.get("model"),
                    help="default: $CLAUDE_DELEGATE_MODEL, then config.json, then Claude Code's own default")
    ap.add_argument("--effort", default=os.environ.get("CLAUDE_DELEGATE_EFFORT") or cfg.get("effort"),
                    help="low|medium|high|xhigh|max; default: env, config.json, then Claude Code's own default")
    ap.add_argument("--session", default=None, help="resume this Claude Code session id")
    ap.add_argument("--timeout", type=int, default=45, help="minutes (default 45)")
    ap.add_argument("--idle-timeout", type=int, default=600,
                    help="kill the worker after this many silent seconds (default 600, 0 disables)")
    ap.add_argument("--max-budget-usd", default=None, help="optional spend cap passed to claude")
    a = ap.parse_args()

    root = Path(a.cwd).resolve()
    if not root.is_dir():
        sys.exit(f"--cwd not a directory: {root}")
    exe = shutil.which("claude")
    if not exe:
        sys.exit("claude CLI not found on PATH (install Claude Code and log in first)")

    spec = Path(a.spec).read_text(**ENC)
    head = (RESUME if a.session else PREAMBLE) + (INVESTIGATE if a.mode == "investigate" else "")
    prompt = head + ("\n--- NOTE ---\n" if a.session else "\n--- SPEC ---\n") + spec

    run = Path(tempfile.gettempdir()) / f"claude-delegate-{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
    run.mkdir(parents=True)
    (run / "prompt.md").write_text(prompt, **ENC)
    final, live, status_f = run / "final.md", run / "live.log", run / "status.json"
    print(f"run folder: {run}\nlive log: {live}", flush=True)

    cmd = [exe, "-p", "--output-format", "stream-json", "--verbose"]
    if a.mode == "investigate":
        # read-only: --restricted drops shell/code tools, dontAsk denies anything not allowed here
        cmd += ["--restricted", "--permission-mode", "dontAsk",
                "--allowedTools", "Read,Grep,Glob,LS",
                "--disallowedTools", "Edit,Write,NotebookEdit,MultiEdit"]
    else:
        cmd += ["--permission-mode", "bypassPermissions"]
    if a.session:
        cmd += ["--resume", a.session]
    if a.model:
        cmd += ["--model", a.model]
    if a.effort:
        cmd += ["--effort", a.effort]
    if a.max_budget_usd:
        cmd += ["--max-budget-usd", str(a.max_budget_usd)]

    env = {k: v for k, v in os.environ.items()
           if k != "CLAUDECODE" and not k.startswith("CLAUDE_CODE_")}

    before = snapshot(root)
    t0 = time.time()
    status, code = "OK", 0
    sid, model_used, result, tools = a.session, a.model, None, 0
    last_event = time.time()

    popen_kw = {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP} if os.name == "nt" else {"start_new_session": True}
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            cwd=root, env=env, text=True, **ENC, **popen_kw)
    proc.stdin.write(prompt)
    proc.stdin.close()

    lines = queue.Queue()
    threading.Thread(target=lambda: [lines.put(l) for l in proc.stdout] + [lines.put(None)], daemon=True).start()
    err_chunks = []
    threading.Thread(target=lambda: err_chunks.extend(proc.stderr), daemon=True).start()

    def log(msg):
        with open(live, "a", **ENC) as f:
            f.write(f"[{datetime.now():%H:%M:%S}] {msg}\n")

    def write_status(state):
        status_f.write_text(json.dumps({
            "state": state, "elapsed_s": int(time.time() - t0), "tool_calls": tools,
            "idle_s": int(time.time() - last_event), "session": sid, "model": model_used,
        }), **ENC)

    log(f"START claude worker (mode {a.mode}, model {a.model or 'default'}) in {root}")
    with open(run / "events.jsonl", "w", **ENC) as ev:
        while True:
            try:
                line = lines.get(timeout=2)
            except queue.Empty:
                line = ""
            now = time.time()
            if line is None:
                break
            if line:
                last_event = now
                ev.write(line)
                ev.flush()
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                t = e.get("type")
                if t == "system" and e.get("subtype") == "init":
                    sid = e.get("session_id") or sid
                    model_used = e.get("model") or model_used
                    log(f"INIT session {sid} model {model_used}")
                elif t == "assistant":
                    for c in (e.get("message") or {}).get("content") or []:
                        if c.get("type") == "tool_use":
                            tools += 1
                            log(f"TOOL {c.get('name')}  {tool_summary(c.get('name'), c.get('input'))}")
                        elif c.get("type") == "text" and c.get("text", "").strip():
                            log(f"SAY  {short(c['text'])}")
                elif t == "user":
                    for c in (e.get("message") or {}).get("content") or []:
                        if isinstance(c, dict) and c.get("type") == "tool_result" and c.get("is_error"):
                            log(f"err  {short(c.get('content'))}")
                elif t == "result":
                    result = e
                    sid = e.get("session_id") or sid
                    log(f"END  {e.get('subtype')} turns={e.get('num_turns')} cost=${round(e.get('total_cost_usd') or 0, 4)}")
            if now - t0 > a.timeout * 60:
                status = "TIMED OUT"
            elif a.idle_timeout and now - last_event > a.idle_timeout and proc.poll() is None:
                status = "STALLED"
            if status != "OK":
                log(f"KILL {status}")
                kill_tree(proc)
                break
            if not line:
                write_status("running")
    try:
        code = proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        kill_tree(proc)
        code = -1
    time.sleep(0.2)
    (run / "stderr.log").write_text("".join(err_chunks), **ENC)
    after = snapshot(root)

    patch, touched = make_patch(before, after)
    (run / "changes.patch").write_text(patch, **ENC)

    last = (result or {}).get("result") or ""
    if last:
        final.write_text(last, **ENC)
    if status == "OK":
        if result is None or code != 0 or result.get("is_error") or result.get("subtype") != "success":
            status = "ERROR"
    if a.mode == "investigate" and touched:
        status += " (investigate run modified files!)"
    write_status(status)

    rep = ["# Claude Code run report", f"status: {status} (exit {code})",
           f"model: {model_used or 'default'}  effort: {a.effort or 'default'}  mode: {a.mode}",
           f"elapsed: {int(time.time() - t0)}s  tool calls: {tools}  turns: {(result or {}).get('num_turns')}"
           f"  cost: ${round((result or {}).get('total_cost_usd') or 0, 4)}",
           f"session: {sid}", f"project: {root}", f"result subtype: {(result or {}).get('subtype')}", "",
           "## Files changed (snapshot diff)"] + (touched or ["(none)"]) + \
          ["", "## Claude final message", last or "(no final message: run was cut off)"]
    if not status.startswith("OK"):
        rep += ["", "## CUT OFF - resume, don't take over:",
                f'python "{Path(__file__).resolve()}" --session {sid} --spec <note.md> --cwd "{root}"']
        tail = "".join(err_chunks)[-1500:].strip()
        if tail:
            rep += ["", "## stderr (tail)", tail]
    (run / "report.md").write_text("\n".join(rep), **ENC)
    print(f"status: {status}\nreport: {run / 'report.md'}\npatch: {run / 'changes.patch'}\nsession: {sid}")
    sys.exit(0 if status == "OK" else 1)


if __name__ == "__main__":
    main()
