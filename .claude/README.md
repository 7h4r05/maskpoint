# Claude Code setup

| Path | What goes there |
|---|---|
| `skills/<name>/SKILL.md` | Skills. `plan-feature` and `plan-detector` prepare a plan for approval. |
| `hooks/` | Scripts run by hooks. They are registered in `settings.json`. |
| `agents/<name>.md` | Subagents. `code-reviewer` reviews changes and reports problems, read-only. |
| `settings.json` | Shared settings, in git. |
| `settings.local.json`, `.state/` | Local only, not in git. |

## Workflow

1. **Plan**: `/plan-feature <what>` or `/plan-detector <what>`. The plan lists every file that
   will change.
2. **Approve**: no project file changes before this.
3. **Implement**: Claude makes the changes from the plan.
4. **Check**: `hooks/plan-checks.sh` runs `ruff check`, `ruff format --check` and `pytest` when
   Claude finishes. Failures go back to Claude, at most 3 times in a row. If Docker is running,
   the hook starts a temporary Postgres for the tests and removes it afterwards; the first run
   downloads the image. Without Docker the Postgres tests are skipped, and the message says so.
   Set `MASKPOINT_POSTGRES_URI` to use your own test database instead.
5. **Review**: once the checks pass and `src/` changed, the hook asks Claude to run the
   `code-reviewer` agent, once per plan. Claude fixes the serious findings and the checks run
   again.

The check runs only if Python files or `pyproject.toml` changed since the approval or the last
green run. It needs `.venv`. To turn it off, delete `.state/`; the next approved plan turns it
on again.
