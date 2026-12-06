# FLEET — multiple sessions on one engagement

Sessions coordinate through the state repo. There is no central orchestrator —
the git history is the coordination layer. This is deliberately simple:
claim-by-write, pull-before-work, push-after-cycle.

## Roles

| Role | Command | Job |
|---|---|---|
| Hunter | `setup <handle>` / `resume <slug>` | Recon, hypothesis generation, probing, candidate production |
| Verifier | `setup <handle> as verifier` | Re-execution of candidates in a fresh context; promotion/demotion; report assembly |

Steady state per program: 1–3 hunters + 1 verifier. Two engagements can run in
parallel across the fleet — but *never* two hunters on the same tree node.

## Claiming nodes — the only locking mechanism

Before probing a node, write your claim in TREE.md in-place:

```
- [~] api/orders/{id} idor — claimed devin-abc123 @ 2026-12-06T14:00Z
```

Then `bash scripts/checkpoint.sh <slug> "claim"` immediately, before sending
any probe. If the pull shows another live session already claimed it, pick
another node. `[~]` is the in-progress mark; it becomes `[ ]`, `[-]`, `[*]` or
`[x]` when you finish.

A claim is stale after **2 hours** without a ledger entry from the claiming
session — the session probably died unrotated. Reclaiming a stale node: mark it
`[ ]` again with note `reclaimed-stale`. Sessions that die without pushing are
expected; the protocol absorbs them.

## Pull-before-work

Every cycle begins with `cd state && git pull --rebase` (checkpoint.sh does
this). Never assume the tree is as you left it: a sibling may have refuted
your branch or found the signal you were chasing. Duplicate probes waste the
fleet's scarcest resource — in-scope request budget.

## Conflict handling

Push conflicts on LEDGER.jsonl resolve almost always by rebase (append-only =
no true conflicts). For TREE.md/HANDOFF.json conflicts: **both edits survive**
— merge manually, never drop the sibling's marks. If genuinely incompatible,
keep theirs and record yours as a new ledger note.

## Division of surface — the sane default split

When 2+ hunters share an engagement, split by surface at setup time, not by
time-sharing nodes:

- Hunter-A: web app endpoints (map in SURFACE.md section A)
- Hunter-B: API surface + authz matrix
- Hunter-C: recon expansion + second-order classes (SSRF, file handling,
  webhooks, integrations)

Write the split in TREE.md's header. Overlap is waste; gaps are worse — the
split must cover the enumerated space completely.

## The verifier lane rhythm

Verifier pulls every cycle; if VERIFY_QUEUE.md is empty, do no-traffic work:
dedup sweep of findings (same root cause, different endpoint?), repro-script
hardening, report assembly for VERIFIED items. Verifiers never generate new
hypotheses or send exploratory probes — fresh-context eyes are the fleet's
most expensive resource; spend them only on judging.

## Cross-engagement contamination

Working multiple programs? Scope stamps make contamination visible — never run
a probe templated from one engagement against another's scope without re-tracing
it to that program's SCOPE.md. Playbooks transfer; targets don't.
