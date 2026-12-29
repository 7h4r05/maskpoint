---
name: plan-feature
description: Plan a new feature or behaviour change in maskpoint before any code is written. Use whenever the user asks to add, extend, change or redesign something in the library, even if they do not say "plan". For a new or changed PII detector use plan-detector instead. Not for questions, typo fixes or docs-only edits.
---

# Plan a feature

No project file changes before the user approves the plan.

1. If plan mode is not active, call `EnterPlanMode`.
2. Read the modules the feature touches and their tests. Check the request against "Rules that
   are easy to break" in `CLAUDE.md` and against Limits in `README.md`.
3. Ask the user only about decisions that change the plan, such as public API or a new
   dependency. Settle the rest yourself and state it in the plan.
4. Write the plan in the format below, in the user's language, and submit it with `ExitPlanMode`.
   If the user asks for changes, revise it and submit it again.
5. After approval, implement only what the plan lists. If it turns out to be wrong, stop, say
   what changed and get the new version approved.

## Plan format

The plan must make sense without the conversation: the context may be cleared on approval.

- **Goal**: what the user can do afterwards, with a short usage example if the API changes.
- **Changes**: a table with one row per file: path, new / edit / delete, and what changes in
  which function. Include tests and docs. For the key change, show the code before and after.
- **Leak check**: how raw data could get past the new code through checkpoints, metadata,
  pending writes, each stream mode, sync and async. Say what masks it or raises an error.
- **Tests**: each new test and what it proves. For a bug fix, the failing test comes first.
- **Compatibility**: effect on existing users, on Python 3.11 and on LangGraph 1.1.
- **Out of scope**: what is deliberately left out.

Leave out a section only if it does not apply, and say so in one line.

## After approval

Write the tests, then the code. Update `README.md` (including Limits) and `CHANGELOG.md` if
behaviour changes.

When you finish, a Stop hook runs ruff and pytest and sends failures back to you. Fix the cause;
do not weaken or skip a test to make it pass.

Once they pass and `src/` changed, the hook asks you to run the `code-reviewer` agent. Do not run
it before the tests are green. Give it the approved plan and the changed files with a note on
each. Check its findings yourself, then fix the blockers and important ones; the hook runs the
tests again. If a fix goes beyond the plan, ask the user first. Run the agent a second time only
if you fixed a blocker, again after the tests pass. Tell the user what it found and what you did
not fix.

If `checkpoint.py` changed, the Postgres tests matter. The hook runs them if Docker is running;
its message says whether it did. Tell the user if they did not run.
