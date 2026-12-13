# Review checklist (host agent, direct)

Treat the result as a PR from a confident but unreliable junior: plausible, possibly hollow.

1. **Report first.** Does the touched-file list match the spec scope? Does "WHAT I COULD NOT VERIFY" exist and is it honest? Claude ran with full permissions in --cwd but may still lack DB access or credentials: anything it could not run is unverified until you run it.
2. **Diff vs contract**, item by item:
   - missing or partial requirements; stubs, TODOs, `pass`, hardcoded values, fake/mock data
   - hallucinated imports, APIs, flags, config keys (grep them in the repo/deps)
   - edge cases and error paths from the spec actually handled
   - convention breaks vs the file you pointed at; files touched outside scope (revert)
   - swallowed errors, broad `except`/catch, silenced types (`any`, `# type: ignore`), disabled lint/tests
3. **Approach.** On critical logic, if the design is wrong, redesign and rewrite yourself; don't patch a wrong architecture.
4. **Run it yourself** in this session: build, tests, lint, type-check, migrations/DB queries, real behavior. Observe results. Ask whether the new tests could ever fail (mutate the code to check).
5. **Fix** each finding with the smallest correct change: fake -> make real or remove and tell the user; broken; off-spec; architecture; scope -> revert. Keep acceptable work; don't rewrite for taste. Re-run verification.
