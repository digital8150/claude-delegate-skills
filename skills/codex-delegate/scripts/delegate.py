#!/usr/bin/env python3
"""Run a spec through `codex exec`, snapshot before/after, write a run folder.

Usage:
  delegate.py --spec spec.md --cwd PROJECT [--mode implement|investigate]
              [--model M] [--effort E] [--sandbox S] [--timeout MIN]
  delegate.py --session ID --spec note.md --cwd PROJECT     # resume cut-off run
"""
import argparse, difflib, json, os, re, subprocess, sys, tempfile, time
from datetime import datetime
from pathlib import Path

DEFAULT_MODEL = "gpt-5.6-luna"
DEFAULT_EFFORT = "xhigh"
SKIP_DIRS = {".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build",
             ".next", "target", ".gradle", "Library", "Pods", ".idea", ".cache"}
MAX_FILE = 1_000_000

PREAMBLE = """You are the implementation worker. A reviewer (Claude) will inspect your diff and run verification itself.
- Implement exactly the spec below. Do not widen scope; do not refactor outside the listed files.
- Start editing early. Do not read vendored/third-party directories listed as off limits.
- Do not fake or stub anything. If something cannot be done or verified in your sandbox (DB, network), say so explicitly.
- End your final message with: FILES CHANGED / WHAT I DID / WHAT I COULD NOT VERIFY / OPEN QUESTIONS.
"""
INVESTIGATE = "\nINVESTIGATE MODE: read-only. Do not modify any file. Report root cause with file:line evidence and remaining uncertainty.\n"


def snapshot(root: Path):
    snap = {}
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in SKIP_DIRS]
        for fn in fns:
            p = Path(dp) / fn
            try:
                if p.is_symlink() or p.stat().st_size > MAX_FILE:
                    continue
                snap[str(p.relative_to(root))] = p.read_bytes()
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
            al = (a or b"").decode().splitlines(keepends=True)
            bl = (b or b"").decode().splitlines(keepends=True)
        except UnicodeDecodeError:
            out.append(f"Binary file changed: {k}\n")
            continue
        out.extend(difflib.unified_diff(al, bl, f"a/{k}", f"b/{k}"))
    return "".join(out), touched


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--spec", required=True)
    ap.add_argument("--cwd", required=True)
    ap.add_argument("--mode", choices=["implement", "investigate"], default="implement")
    ap.add_argument("--model", default=os.environ.get("CODEX_DELEGATE_MODEL", DEFAULT_MODEL))
    ap.add_argument("--effort", default=DEFAULT_EFFORT)
    ap.add_argument("--sandbox", default=None)
    ap.add_argument("--session", default=None, help="resume this Codex session id")
    ap.add_argument("--timeout", type=int, default=45, help="minutes")
    a = ap.parse_args()

    root = Path(a.cwd).resolve()
    if not root.is_dir():
        sys.exit(f"--cwd not a directory: {root}")
    sandbox = a.sandbox or ("read-only" if a.mode == "investigate" else "workspace-write")
    spec = Path(a.spec).read_text(encoding="utf-8")
    prompt = PREAMBLE + (INVESTIGATE if a.mode == "investigate" else "") + "\n--- SPEC ---\n" + spec

    run = Path(tempfile.gettempdir()) / f"codex-delegate-{datetime.now():%Y%m%d-%H%M%S}"
    run.mkdir(parents=True)
    final = run / "final.md"
    print(f"run folder: {run}", flush=True)

    base = ["codex", "exec"]
    tail = ["--json", "-o", str(final), "-m", a.model,
            "-c", f'model_reasoning_effort="{a.effort}"',
            "-s", sandbox, "--skip-git-repo-check", "-C", str(root)]
    cmd = base + (["resume", a.session] if a.session else []) + tail + ["-"]
    if a.session:
        # resume subcommand may not accept every option; drop -C/-s (session keeps its own)
        cmd = base + ["resume", a.session, "--json", "-o", str(final), "-m", a.model,
                      "-c", f'model_reasoning_effort="{a.effort}"', "--skip-git-repo-check", "-"]

    before = snapshot(root)
    t0 = time.time()
    status, code = "OK", 0
    try:
        with open(run / "events.jsonl", "w", encoding="utf-8") as ev:
            r = subprocess.run(cmd, input=prompt, text=True, encoding="utf-8", errors="replace", stdout=ev, stderr=subprocess.PIPE,
                               cwd=root, timeout=a.timeout * 60)
        code = r.returncode
        (run / "stderr.log").write_text(r.stderr or "", encoding="utf-8")
        if code != 0:
            status = "ERROR"
    except subprocess.TimeoutExpired:
        status, code = "TIMED OUT", -1
    except FileNotFoundError:
        sys.exit("codex CLI not found on PATH")
    after = snapshot(root)

    patch, touched = make_patch(before, after)
    (run / "changes.patch").write_text(patch, encoding="utf-8")

    sid = a.session
    for line in (run / "events.jsonl").read_text(encoding="utf-8", errors="replace").splitlines():
        m = re.search(r'"(?:thread_id|session_id|conversation_id)"\s*:\s*"([0-9a-f-]{16,})"', line)
        if m:
            sid = sid or m.group(1)
            break
    last = final.read_text(encoding="utf-8", errors="replace") if final.exists() else "(no final message: run was cut off)"
    if not final.exists() and status == "OK":
        status = "ERROR"

    rep = [f"# Codex run report", f"status: {status} (exit {code})", f"model: {a.model} effort: {a.effort} sandbox: {sandbox} mode: {a.mode}",
           f"elapsed: {int(time.time()-t0)}s", f"session: {sid}", f"project: {root}", "",
           "## Files changed (snapshot diff)"] + (touched or ["(none)"]) + ["", "## Codex final message", last]
    if status != "OK":
        rep += ["", f"## CUT OFF - resume, don't take over:",
                f'python3 {Path(__file__).resolve()} --session {sid} --spec <note.md> --cwd {root}']
    (run / "report.md").write_text("\n".join(rep), encoding="utf-8")
    print(f"status: {status}\nreport: {run/'report.md'}\npatch: {run/'changes.patch'}\nsession: {sid}")
    sys.exit(0 if status == "OK" else 1)


if __name__ == "__main__":
    main()
