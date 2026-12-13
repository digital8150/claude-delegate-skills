# Spec: <short title>

## Goal
One or two sentences: what must exist when done and why.

## Scope
- Files to create/modify (real paths):
- Files allowed to touch (anything else is out of scope):

## Interfaces
Signatures, endpoints, schemas, types the new code must expose or fit. Signatures only, no bodies.

## Behavior
Numbered requirements. Include edge cases, error handling, invariants (what must hold, never how).

## Constraints
Conventions to follow (point at a file to imitate), dependency rules, compatibility.

## Non-goals
What not to do (no refactors outside scope, no new deps, no mock data unless labeled).

## Start here
3-6 files to read first.

## Decided
One-line choices about third-party APIs Claude shouldn't research.

## Off limits
Dirs not to read/edit (external/, third_party/, node_modules/, generated code...).

## Verification
Exact commands that must pass (build / test / lint / type-check). Note anything that needs services Claude may not have (DB, credentials); you will run those.

## Report format
End with: FILES CHANGED, WHAT I DID, WHAT I COULD NOT VERIFY (be explicit), OPEN QUESTIONS.

---
Pre-send check: no code pasted; every path is real; spec is much shorter than the code it will produce; verification commands are runnable; secrets absent.
