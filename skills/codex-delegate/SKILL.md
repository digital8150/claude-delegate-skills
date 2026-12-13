---
name: codex-delegate
description: Delegate backend/script/refactor/test implementation to Codex CLI (`codex exec`, model gpt-5.6-luna, effort xhigh) after Claude writes a short contract spec; Claude then reviews directly (no sub-agent) and fixes defects itself. Explicit-invocation only (/codex-delegate).
disable-model-invocation: true
---

# codex-delegate

Claude defines the contract, Codex builds, **Claude (this session) reviews and fixes.** Same pattern as `antigravity-delegate` / `opencode-delegate`, worker = Codex CLI.

Run only when the user invokes this skill. Never start a Codex run on your own initiative.

**Host-agnostic.** This skill also runs from other agents' skill folders (Antigravity, Codex). There, "Claude" in this file means you, the agent running the skill, and `<skill-dir>` is the folder containing this SKILL.md.

## Rules

- **Spec = contract, not implementation.** Interfaces, behaviors, edge cases, constraints, real file paths. Never paste the code you want. If specifying a part means writing it, write that part yourself.
- **Review is yours.** Do not re-delegate review to a sub-agent. Read the diff and run verification in this session's environment. Codex's self-report is not proof: its sandbox blocks DB/network, and it has reported "done" without finishing verification.
- **Fixes are yours.** Once Codex has delivered, apply surgical fixes directly. Minimal scope per defect; no rewriting surrounding code. Do not send Codex back to fix its own mistakes.
- **Only a cut-off run goes back to Codex** (error, timeout, crash, stall): resume that same session (below). Don't start fresh and don't take over silently.
- Frontend design is not delegated. Do it yourself.
- Run serially when files could collide. Parallel runs only on disjoint files.

## Workflow

1. **Decide.** Delegate well-defined, mostly mechanical work: modules from a clear interface, boilerplate, test suites, ports, repetitive edits, wiring. Do it yourself for few-line changes, root-cause/design work (that comes *before* delegating), or delicate correctness you don't want to hand off (auth, crypto, money, concurrency).
2. **Explore** enough to name real paths, real APIs, the file to imitate.
3. **Write the spec** to a file in the scratchpad (not the project), using `references/spec-template.md`. It must end with: **Start here** (3-6 files), **Decided** (third-party API choices), **Off limits** (vendored dirs), and the **verification command(s)**.
4. **Run:**
   ```bash
   python "<skill-dir>/scripts/delegate.py" --spec <spec.md> --cwd <project-dir>
   ```
   Defaults: model `gpt-5.6-luna`, `--effort xhigh`, sandbox `workspace-write`. `<skill-dir>` is the folder containing this SKILL.md (`~/.claude/skills/codex-delegate` in Claude Code); use `python3` where that is the interpreter name. Override with `--model`, `--effort`, `--sandbox` only if the user says so. Use `run_in_background: true` (runs often exceed 2 minutes). `--cwd` must be exactly the project the spec is about. The spec and files Codex reads go to OpenAI: no secrets in the spec.
   The script snapshots the project, runs `codex exec`, then writes a run folder (path printed) with `report.md` (touched files, exit status, Codex's final message, session id), `changes.patch`, `final.md`, `events.jsonl`.
   `--mode investigate` runs read-only (`--sandbox read-only`): Codex reports root cause with evidence, modifies nothing; spot-check 2-3 cited files yourself, then deliver the judgment as yours.
5. **Interrupted run?** Cut off = non-zero exit, timeout, error, or the final message stopped mid-task. Write a short follow-up note (what interrupted, your decisions, what not to redo), then: `delegate.py --session <ID> --spec <note.md> --cwd <same dir>`. Review both runs' patches afterwards. Resume at most twice, then tell the user.
6. **Review adversarially** per `references/review-checklist.md`: `report.md` first, then the actual diff against your contract (missing, stubbed, hardcoded, hallucinated APIs, wrong edge cases, files outside scope), then run build/tests/lint/type-check yourself and check results by observation.
7. **Fix directly**, smallest correct change; re-run verification.
8. **Report** briefly and bluntly: what was delegated, what review found (fakes/bugs named concretely), claims the diff didn't support, what you fixed, how you verified, anything unverified.

## UI / visuals

If a delegated change touches UI, don't launch a browser to screenshot it. Start the dev server and hand the URL to the user; you stay responsible for code-side checks (build, types, lint).
