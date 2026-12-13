---
name: claude-delegate
description: Delegate implementation (backend, scripts, refactors, tests, ports, UI) to Claude Code (`claude -p`) after you, the host agent (Codex, Antigravity/Gemini, ...), write a short contract spec; you then review the diff and fix defects yourself. Explicit-invocation only (/claude-delegate, "claude한테 시켜", "delegate to claude").
disable-model-invocation: true
---

# claude-delegate

You (the host agent: Codex, Antigravity/Gemini or any other) define the contract, **Claude Code builds**, **you review and fix.** Same pattern as `codex-delegate` / `opencode-delegate` / `antigravity-delegate`, with the roles turned around: the worker is Claude Code in headless print mode.

Run only when the user invokes this skill. Never start a Claude run on your own initiative.

`<skill-dir>` below is the folder that contains this SKILL.md (for example `~/.gemini/antigravity-cli/skills/claude-delegate` for Antigravity, `~/.agents/skills/claude-delegate` or `~/.codex/skills/claude-delegate` for Codex). Use its absolute path.

## Rules

- **Spec = contract, not implementation.** Interfaces, behaviors, edge cases, constraints, real file paths. Never paste the code you want. If specifying a part means writing it, write that part yourself.
- **Review is yours.** Read the diff and run verification yourself. Claude's self-report is a claim, not proof.
- **Fixes are yours.** Once Claude has delivered, apply surgical fixes directly. Do not send Claude back to fix its own mistakes.
- **Only a cut-off run goes back to Claude** (error, timeout, stall, crash): resume that same session (below). Don't start fresh and don't take over silently.
- Run serially when files could collide. Parallel runs only on disjoint files.

## Workflow

1. **Decide.** Delegate well-defined work: modules from a clear interface, boilerplate, test suites, ports, repetitive edits, wiring, UI screens. Do it yourself for few-line changes and for the root-cause/design work that comes *before* delegating.
2. **Explore** enough to name real paths, real APIs, the file to imitate.
3. **Write the spec** to a temp file outside the project, using `references/spec-template.md`. It must end with **Start here** (3-6 files), **Decided**, **Off limits**, and the **verification command(s)**.
4. **Run** (long: run it in the background or with a long command timeout, 45 min max by default):
   ```bash
   python "<skill-dir>/scripts/delegate.py" --spec <spec.md> --cwd <project-dir>
   ```
   Use `python3` instead of `python` where that is the interpreter's name (macOS/Linux).
   - **Sandbox:** the command starts `claude`, which needs network access and its login under the user's home folder. In Codex, run it with escalated permissions (outside the sandbox); in Antigravity, approve the terminal command (and don't use `--sandbox`).
   - Claude runs with `bypassPermissions` inside `--cwd`, so `--cwd` must be exactly the project the spec is about, never a parent folder. The spec and the files Claude reads go to Anthropic: no secrets in the spec.
   - Model: `--model` (aliases `opus`, `sonnet`, `fable` or a full id) and `--effort low|medium|high|xhigh|max`, only when the user names them. Otherwise `$CLAUDE_DELEGATE_MODEL` / `$CLAUDE_DELEGATE_EFFORT`, then `"model"`/`"effort"` in `<skill-dir>/config.json`, then Claude Code's own default.
   - Other flags: `--timeout MIN` (45), `--idle-timeout SEC` (600: a silent worker is killed and reported STALLED), `--max-budget-usd N`.
   - The script snapshots the project, runs `claude -p --output-format stream-json`, and writes a run folder (path printed first) with `report.md` (status, touched files, cost, session id, Claude's final message), `changes.patch`, `final.md`, `live.log` (one line per tool call), `status.json`, `events.jsonl`.
   - When the user asks how the worker is doing, read the tail of `live.log` and `status.json` instead of guessing.
   - `--mode investigate` runs read-only (no shell, no edit tools): Claude reports a root cause with file:line evidence and modifies nothing. Spot-check 2-3 cited files yourself, then deliver the judgment as yours.
5. **Interrupted run?** Cut off = status other than OK: ERROR, TIMED OUT, STALLED, or the final message stopped mid-task. Write a short follow-up note (what interrupted, your decisions, what not to redo), then:
   `python "<skill-dir>/scripts/delegate.py" --session <ID> --spec <note.md> --cwd <same dir>`. Review both runs' patches afterwards. Resume at most twice, then tell the user.
6. **Review adversarially** per `references/review-checklist.md`: `report.md` first, then the actual diff against your contract, then run build/tests/lint/type-check yourself.
7. **Fix directly**, smallest correct change; re-run verification.
8. **Report** briefly: what was delegated, what review found (named concretely), claims the diff didn't support, what you fixed, how you verified, anything unverified, and the run's cost from `report.md`.

## UI / visuals

If the change touches UI, start the dev server and give the user the URL; you stay responsible for the code-side checks (build, types, lint).
