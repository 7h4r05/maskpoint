#!/bin/bash
# Runs the linter and the tests after an approved plan has been implemented.
#   approved  (PostToolUse on ExitPlanMode)  remember the code as it was at approval
#   verify    (Stop)                         if the code changed since then, check it
# With Docker running, the tests also get a temporary Postgres; without it those tests are skipped.
# After the first green run of a plan that changed src/, asks Claude to run code-reviewer.
# Exit code 2 sends the output back to Claude, which then has to fix the problem.
set -u
cd "${CLAUDE_PROJECT_DIR:-$(dirname "$0")/../..}" || exit 1

state=.claude/.state
baseline=$state/verified   # fingerprint of the code at approval or at the last green run
attempts=$state/attempts
review=$state/review       # fingerprint of src/ at approval; exists until a review is requested
max_attempts=3

fingerprint() {
  find "$@" -type f \( -name '*.py' -o -name '*.toml' \) -print0 |
    xargs -0 shasum | sort | shasum
}

code="src tests examples pyproject.toml"

case "${1:-}" in
  approved)
    mkdir -p "$state"
    fingerprint $code > "$baseline"
    fingerprint src > "$review"
    rm -f "$attempts"
    exit 0
    ;;
  verify) ;;
  *) echo "usage: $0 approved|verify" >&2; exit 1 ;;
esac

input=$(cat)
[ -f "$baseline" ] || exit 0                 # no approved plan yet
current=$(fingerprint $code)
[ "$current" = "$(cat "$baseline")" ] && exit 0

# stop_hook_active is true only when Claude is already working on a failure we reported.
printf '%s' "$input" | grep -Eq '"stop_hook_active" *: *true' || rm -f "$attempts"
n=$(( $(cat "$attempts" 2>/dev/null || echo 0) + 1 ))

fail() {
  if [ "$n" -gt "$max_attempts" ]; then
    rm -f "$attempts"
    echo "{\"systemMessage\": \"Plan checks still fail ($1) after $max_attempts attempts to fix them.\"}"
    exit 0
  fi
  echo "$n" > "$attempts"
  { echo "Plan checks failed: $1"; printf '%s\n' "$2" | tail -n 80; } >&2
  exit 2
}

bin=.venv/bin
[ -x "$bin/ruff" ] && [ -x "$bin/pytest" ] ||
  fail "no .venv" "Create .venv and install the dev group, see Commands in CLAUDE.md."

# Editors started from the Dock may not have Docker on their PATH.
PATH="$PATH:/usr/local/bin:/opt/homebrew/bin:$HOME/.docker/bin"
container=""
trap '[ -z "$container" ] || docker rm -f "$container" >/dev/null 2>&1' EXIT

# Sets MASKPOINT_POSTGRES_URI to a new, empty database, unless the user has set their own.
# Never fails the checks: $postgres says in the final message what happened.
start_postgres() {
  if [ -n "${MASKPOINT_POSTGRES_URI:-}" ]; then
    postgres="Postgres from MASKPOINT_POSTGRES_URI"; return
  fi
  postgres="without Postgres: Docker is not installed"
  command -v docker >/dev/null || return
  postgres="without Postgres: Docker is not running"
  docker info >/dev/null 2>&1 || return
  postgres="without Postgres: the container did not start"
  # The first run downloads the image. A random local port avoids clashes with other databases.
  # The container stops by itself after 15 minutes, even if this script is killed.
  container=$(docker run -d --rm -p 127.0.0.1::5432 -e POSTGRES_PASSWORD=postgres \
    --tmpfs /var/lib/postgresql/data postgres:16 \
    timeout 900 docker-entrypoint.sh postgres 2>/dev/null) || { container=""; return; }
  port=$(docker port "$container" 5432/tcp 2>/dev/null | head -n 1 | sed 's/.*://')
  [ -n "$port" ] || return
  for _ in $(seq 60); do
    # Over TCP, because during setup Postgres listens only on its socket and then restarts.
    if docker exec "$container" pg_isready -q -h 127.0.0.1 -U postgres 2>/dev/null; then
      export MASKPOINT_POSTGRES_URI="postgresql://postgres:postgres@127.0.0.1:$port/postgres"
      postgres="with Postgres in Docker"
      return
    fi
    sleep 0.5
  done
}

# The same checks as in .github/workflows/ci.yml.
out=$("$bin/ruff" check . 2>&1) || fail "ruff check" "$out"
out=$("$bin/ruff" format --check . 2>&1) || fail "ruff format --check" "$out"
start_postgres
out=$("$bin/pytest" -q 2>&1) || fail "pytest" "$out"

printf '%s\n' "$current" > "$baseline"
rm -f "$attempts"
summary=$(printf '%s\n' "$out" | tail -n 1 | tr -d '"\\=')
message="Plan checks passed: ruff, pytest $postgres ($summary)"

if [ -f "$review" ] && [ "$(fingerprint src)" != "$(cat "$review")" ]; then
  rm -f "$review"   # once per plan, so that fixes after the review do not start a loop
  reason="$message. Now run the code-reviewer agent with the approved plan and the list of changed files, then handle its findings as described in the plan-feature skill. If the plan is not fully implemented yet, run the agent once it is and the tests pass."
  echo "{\"decision\": \"block\", \"reason\": \"$reason\", \"systemMessage\": \"$message. Starting code review.\"}"
  exit 0
fi
echo "{\"systemMessage\": \"$message\"}"
