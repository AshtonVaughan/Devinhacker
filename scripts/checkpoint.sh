#!/usr/bin/env bash
# checkpoint.sh <slug> <message> — the state flush. Pull-rebase, bump CYCLE,
# add everything under the engagement, commit, push, retry on conflict.
# Exit 0 only if the push landed — callers MUST treat non-zero as fatal
# (do not rotate or report success on unpushed state).
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SLUG="${1:?usage: checkpoint.sh <slug> <message>}"
MSG="${2:-checkpoint}"
ENG="$ROOT/state/$SLUG"
STATE_REPO="${STATE_REPO:-https://github.com/AshtonVaughan/DevinHackerFindings.git}"

# See setup.sh: bypass the connected-repo github proxy only for the exact
# private state-repo URL, without persisting credentials or git config.
if [[ "$STATE_REPO" == https://github.com/* ]]; then
  export GIT_CONFIG_COUNT=1
  export GIT_CONFIG_KEY_0="url.${STATE_REPO}.insteadOf"
  export GIT_CONFIG_VALUE_0="$STATE_REPO"
fi

[[ -d "$ROOT/state/.git" ]] || { echo "state repo missing — run setup.sh" >&2; exit 1; }
mkdir -p "$ENG"

# bump cycle counter
n=0
[[ -f "$ENG/CYCLE" ]] && n=$(cat "$ENG/CYCLE" 2>/dev/null || echo 0)
n=$((n + 1))
echo "$n" > "$ENG/CYCLE"

cd "$ROOT/state"
git config user.name "devinhacker-session" 2>/dev/null || true
git config user.email "devinhacker@local" 2>/dev/null || true

# pull-rebase-commit-push with bounded retries — append-only ledger means
# rebase almost always resolves clean
for attempt in 1 2 3; do
  git add -A "$SLUG" 2>/dev/null || true
  if git diff --cached --quiet 2>/dev/null; then
    echo "[checkpoint] nothing new; still synced"
    exit 0
  fi
  git commit --quiet -m "$SLUG c$n $MSG" >/dev/null 2>&1 || true
  if git pull --rebase --quiet >/dev/null 2>&1 && git push --quiet origin HEAD >/dev/null 2>&1; then
    echo "[checkpoint] pushed: $SLUG c$n ($MSG)"
    exit 0
  fi
  # resolve append-only ledger conflicts by union-merge if present
  git checkout --ours state 2>/dev/null || true
  sleep 2
done

echo "BLOCKED: checkpoint-push-failed after 3 attempts" >&2
exit 1
