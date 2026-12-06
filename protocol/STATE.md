# STATE — the files that are your memory

All engagement state lives in `$STATE_REPO` (cloned to `state/` by
`scripts/setup.sh`), under `state/<slug>/`. Nothing of value lives anywhere
else — not your context, not `/tmp`, not memory of "where I was". Files,
committed, pushed.

## Layout

```
state/<slug>/
  SCOPE.md         # authority: verbatim scope, policy, bans, bounty table. Write once.
  TREE.md          # hypothesis tree: [ ] open, [-] refuted, [*] SIGNAL, [x] verified, [H] halted
  LEDGER.jsonl     # append-only claim ledger (schema below)
  SURFACE.md       # surface map: endpoint × inputs × roles × tech (recon output)
  PROGRESS.md      # self-authored running notes — write what you'd want to inherit
  HANDOFF.json     # rotation contract: {node, next, open_questions, cycle, est_context}
  CYCLE            # integer counter, incremented per loop cycle
  FINDINGS/F-NNN/  # per-finding dir: finding.md + evidence refs
  CAPTURES/        # raw request+response files: cap-<ledgerid>.txt
  REPRO/           # executable repro scripts: repro-<findingid>.sh
  VERIFY_QUEUE.md  # candidate findings awaiting verifier-lane re-execution
  reports/         # assembled report drafts (human submits, never you)
```

## LEDGER.jsonl schema — enforced by `scripts/ledger.py`

One JSON object per line:

```json
{"id": "L-0042", "ts": 1733500000, "session": "devin-abc", "node": "api/orders/{id}",
 "class": "SIGNAL", "hypothesis": "cross-tenant read via guid swap",
 "oracle": "replay-diff: B's token + A's order id returns 200 with A's fields",
 "evidence": ["CAPTURES/cap-0042.txt"], "notes": "401 on B->A users endpoint; 200 here"}
```

`class` ∈ `CONJECTURE | SIGNAL | VERIFIED | REFUTED | INCONCLUSIVE | BLOCKED | HALT`.
Promotion rules live in `protocol/EVIDENCE.md` — the short version: VERIFIED
requires `evidence` refs to executed output, and `scripts/ledger.py` refuses a
VERIFIED entry whose `REPRO/` file doesn't exist.

## Writing discipline

- **Append, don't rewrite.** LEDGER.jsonl never loses a line. Corrections are
  new entries (`"supersedes": "L-0042"`).
- **PROGRESS.md is for your successor.** Write the "why" — what you tried, what
  surprised you, what's suspicious but unproven. Not narration, not status
  theater.
- **TREE.md mirrors the space.** Every hypothesis node has a mark and, when
  closed, a one-line reason. Update it in the same commit as the ledger entry
  that closed it.
- **CYCLE** increments once per loop iteration; `scripts/checkpoint.sh` does it.
- Commit message format: `<slug> c<cycle> <class-count summary>` —
  e.g. `acme c14 +2 SIGNAL +1 REFUTED`.

## The state repo is shared

Sibling sessions may be working the same engagement. Always `git pull --rebase`
before writing; `scripts/checkpoint.sh` handles pull/push/retry. Claim nodes by
writing them to TREE.md with your session id before probing (see
`protocol/FLEET.md`).
