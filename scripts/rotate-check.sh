#!/usr/bin/env bash
# rotate-check.sh <pct> — the mechanical rotation verdict. Input: your current
# context fill as a percent (0-100, decimal ok). Output: exactly one verdict
# line you must obey. No judgment calls — the threshold table lives here.
set -euo pipefail

pct="${1:?usage: rotate-check.sh <context-pct>}"
# strip trailing % if passed
pct="${pct%\%}"

verdict=$(python3 - "$pct" <<'EOF'
import sys
p = float(sys.argv[1])
if p < 55:
    print("CONTINUE")
elif p < 65:
    print("FINISH-NODE")
elif p <= 75:
    print("ROTATE")
else:
    print("EMERGENCY")
EOF
)

case "$verdict" in
  CONTINUE)
    echo "CONTINUE — context ${pct}% (<55). Normal operation." ;;
  FINISH-NODE)
    echo "FINISH-NODE — context ${pct}% (55-65). Complete current node atomically. Start NO new branches or discovery expansion." ;;
  ROTATE)
    echo "ROTATE — context ${pct}% (65-75). Execute protocol/ROTATION.md sequence NOW: handoff.json -> checkpoint.sh -> respawn.sh -> STOP." ;;
  EMERGENCY)
    echo "EMERGENCY — context ${pct}% (>75). Abandon probe mid-flight. Write INCONCLUSIVE, flush handoff, push, respawn IMMEDIATELY." ;;
esac
