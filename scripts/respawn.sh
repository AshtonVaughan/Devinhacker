#!/usr/bin/env bash
# respawn.sh <slug> — spawn the successor session. With DEVIN_PAT set, creates
# a new Devin session whose first prompt is "resume <slug>". Without it,
# prints the manual instruction for the human. Either way this is the LAST
# action of a rotating session — call it after a verified checkpoint push.
set -uo pipefail

SLUG="${1:?usage: respawn.sh <slug>}"
REPO_URL="https://github.com/AshtonVaughan/Devinhacker"
PROMPT="resume $SLUG

(Automated rotation successor. Read AGENTS.md then BOOTSTRAP.md section resume. The prior session rotated at its context threshold; its final state is pushed in the state repo.)"

if [[ -n "${DEVIN_PAT:-}" ]]; then
  body=$(cat <<EOF
{"prompt": $(python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$PROMPT"),
 "title": "devinhacker: $SLUG (rotation successor)",
 "tags": ["devinhacker", "rotation", "$SLUG"],
 "unlisted": true}
EOF
)
  # try v3 org endpoint first, fall back to legacy v1
  for url in \
    "https://api.devin.ai/v3/organizations/${DEVIN_ORG_ID:-x}/sessions" \
    "https://api.devin.ai/v1/sessions"; do
    [[ "$url" == *"/x/"* && -z "${DEVIN_ORG_ID:-}" ]] && continue
    resp=$(curl -sS -m 30 -w '\n%{http_code}' -X POST "$url" \
      -H "Authorization: Bearer $DEVIN_PAT" \
      -H "Content-Type: application/json" \
      -d "$body" 2>/dev/null || echo -e '\n000')
    code=$(echo "$resp" | tail -1)
    if [[ "$code" =~ ^2 ]]; then
      echo "$resp" | head -n -1
      echo "[respawn] successor session created for 'resume $SLUG' (HTTP $code)"
      echo "[respawn] STOP NOW. rotation complete."
      exit 0
    fi
  done
  echo "[respawn] API spawn failed — falling back to manual instruction"
fi

cat <<EOF
=====================================================================
ROTATION — manual step needed.

Start a new Devin cloud session (SWE-2.1 Max, Ubuntu) connected to
$REPO_URL and type exactly:

    resume $SLUG

All state is pushed. This session must now stop.
=====================================================================
EOF
exit 0
