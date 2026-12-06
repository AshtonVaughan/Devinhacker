#!/usr/bin/env python3
"""ledger.py — deterministic ledger operations. The schema is enforced here,
not in the model's discipline.

Usage:
  ledger.py append <slug> --class SIGNAL --node "api/orders/{id}" \
      --hypothesis "..." --oracle "..." [--evidence CAPTURES/cap-1.txt ...] \
      [--notes "..."] [--session devin-x]
  ledger.py verify-gate <slug> <ledger-id>   # exit 0 iff VERIFIED is permitted
  ledger.py stats <slug>                     # coverage + class counts
  ledger.py tail <slug> [n]
"""
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLASSES = {"CONJECTURE", "SIGNAL", "VERIFIED", "REFUTED", "INCONCLUSIVE", "BLOCKED", "HALT"}


def eng(slug: str) -> Path:
    return ROOT / "state" / slug


def ledger_path(slug: str) -> Path:
    return eng(slug) / "LEDGER.jsonl"


def read_entries(slug: str):
    p = ledger_path(slug)
    if not p.exists():
        return []
    out = []
    for line in p.read_text().splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                pass
    return out


def next_id(slug: str) -> str:
    entries = read_entries(slug)
    mx = 0
    for e in entries:
        try:
            mx = max(mx, int(str(e.get("id", "L-0")).split("-")[1]))
        except (IndexError, ValueError):
            pass
    return f"L-{mx + 1:04d}"


def cmd_append(slug: str, argv) -> int:
    entry = {"ts": int(time.time()), "session": "", "evidence": [], "notes": ""}
    i = 0
    while i < len(argv):
        k = argv[i]
        if k == "--class":
            entry["class"] = argv[i + 1].upper(); i += 2
        elif k == "--node":
            entry["node"] = argv[i + 1]; i += 2
        elif k == "--hypothesis":
            entry["hypothesis"] = argv[i + 1]; i += 2
        elif k == "--oracle":
            entry["oracle"] = argv[i + 1]; i += 2
        elif k == "--evidence":
            entry["evidence"] = entry.get("evidence", []) + [argv[i + 1]]; i += 2
        elif k == "--notes":
            entry["notes"] = argv[i + 1]; i += 2
        elif k == "--session":
            entry["session"] = argv[i + 1]; i += 2
        elif k == "--supersedes":
            entry["supersedes"] = argv[i + 1]; i += 2
        else:
            print(f"unknown arg: {k}", file=sys.stderr)
            return 2

    cls = entry.get("class")
    if cls not in CLASSES:
        print(f"refused: class must be one of {sorted(CLASSES)}", file=sys.stderr)
        return 1
    for req in ("node", "hypothesis"):
        if not entry.get(req) and cls not in ("BLOCKED", "HALT"):
            print(f"refused: missing --{req}", file=sys.stderr)
            return 1

    # mechanical promotion gates — the anti-hallucination spine in code
    if cls in ("SIGNAL", "VERIFIED", "REFUTED"):
        if not entry.get("oracle"):
            print(f"refused: {cls} requires --oracle (name the decisive observation)", file=sys.stderr)
            return 1
        if not entry.get("evidence"):
            print(f"refused: {cls} requires --evidence CAPTURES/... (no capture, no claim)", file=sys.stderr)
            return 1
        missing = [e for e in entry["evidence"] if not (eng(slug) / e).exists()]
        if missing:
            print(f"refused: evidence files not found: {missing}", file=sys.stderr)
            return 1

    if cls == "VERIFIED":
        # verified additionally requires an executable repro script on disk
        repros = list((eng(slug) / "REPRO").glob("repro-*.sh")) if (eng(slug) / "REPRO").exists() else []
        cited = [r for r in repros if r.name in json.dumps(entry.get("evidence", [])) or r.name in entry.get("notes", "")]
        if not cited:
            print("refused: VERIFIED requires a REPRO/repro-*.sh script referenced in evidence or notes", file=sys.stderr)
            return 1

    entry["id"] = next_id(slug)
    eng(slug).mkdir(parents=True, exist_ok=True)
    with ledger_path(slug).open("a") as f:
        f.write(json.dumps(entry, separators=(",", ":")) + "\n")
    print(entry["id"])
    return 0


def cmd_stats(slug: str) -> int:
    entries = read_entries(slug)
    counts = {}
    nodes = {}
    for e in entries:
        c = e.get("class", "?")
        counts[c] = counts.get(c, 0) + 1
        n = e.get("node", "?")
        nodes.setdefault(n, set()).add(c)
    tested = len(nodes)
    print(json.dumps({
        "entries": len(entries),
        "by_class": counts,
        "distinct_nodes": tested,
    }, indent=2))
    return 0


def cmd_tail(slug: str, n: int = 20) -> int:
    entries = read_entries(slug)
    for e in entries[-n:]:
        print(json.dumps(e, separators=(",", ":")))
    return 0


def cmd_verify_gate(slug: str, lid: str) -> int:
    """Exit 0 iff the ledger entry qualifies as VERIFIED by mechanical checks."""
    entries = read_entries(slug)
    target = next((e for e in entries if e.get("id") == lid), None)
    if target is None:
        print(f"no such ledger id: {lid}", file=sys.stderr)
        return 1
    problems = []
    if not target.get("oracle"):
        problems.append("no oracle named")
    for ev in target.get("evidence", []):
        if not (eng(slug) / ev).exists():
            problems.append(f"evidence missing: {ev}")
    if not list((eng(slug) / "REPRO").glob("repro-*.sh")) if (eng(slug) / "REPRO").exists() else True:
        problems.append("no repro scripts present")
    if problems:
        print("gate FAIL: " + "; ".join(problems), file=sys.stderr)
        return 1
    print("gate PASS")
    return 0


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    cmd, slug = sys.argv[1], sys.argv[2]
    if cmd == "append":
        return cmd_append(slug, sys.argv[3:])
    if cmd == "stats":
        return cmd_stats(slug)
    if cmd == "tail":
        n = int(sys.argv[3]) if len(sys.argv) > 3 else 20
        return cmd_tail(slug, n)
    if cmd == "verify-gate":
        if len(sys.argv) < 4:
            print("usage: ledger.py verify-gate <slug> <ledger-id>", file=sys.stderr)
            return 2
        return cmd_verify_gate(slug, sys.argv[3])
    print(f"unknown command: {cmd}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
