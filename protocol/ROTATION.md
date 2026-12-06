# ROTATION — surviving the context wall, mechanically

Devin cloud sessions glitch out and die when compaction hits the context
limit. But you can see your own context fill — which means **there is no
excuse for ever hitting the wall**. The wall is never reached in this system
because rotation is triggered by the reading, not by vibes. This protocol is
mandatory and mechanical: the thresholds are fixed numbers, the verdict comes
from a script, and overriding it is a protocol violation you log.

## The gauge discipline

At the **end of every cycle** (after checkpoint), read your own context
fill and write it into `HANDOFF.json.est_context`. Then run:

```bash
bash scripts/rotate-check.sh <pct>
```

The script prints exactly one verdict: `CONTINUE`, `FINISH-NODE`, `ROTATE`,
or `EMERGENCY`. You obey it. This is deliberately not a judgment call —
the failure mode it prevents is you rationalizing "one more probe" as the
context silently passes the point of no return.

## The thresholds — fixed, conservative

| Reading | Verdict | Required behavior |
|---|---|---|
| `< 55%` | CONTINUE | normal operation |
| `55–65%` | FINISH-NODE | complete the current node atomically; start **no new branches**; discovery stops expanding |
| `65–75%` | ROTATE | execute the rotation sequence **now** — nothing else first |
| `> 75%` | EMERGENCY | mid-probe abandonment: flush ledger/HANDOFF, push, respawn immediately even if the current probe is unfinished |

Why so conservative: a single deep cycle can consume 5–15% of context
(large responses, captures, tool output). The gap between ROTATE at 65% and
death is the margin for the rotation sequence itself — checkpoint + respawn
costs context too. If you wait for 85%, you will die mid-handoff and destroy
exactly the state rotation exists to protect.

## The rotation sequence — exact order

1. If mid-probe: complete the classification of whatever is in flight
   (EMERGENCY: abandon it, write `INCONCLUSIVE: rotated mid-probe` instead).
2. Write `HANDOFF.json` — the contract for your successor:

   ```json
   {
     "node": "tree path of current position",
     "mode": "discovery|depth",
     "next": ["exact next 1-3 actions, executable cold"],
     "open_questions": ["ambiguities the successor must not re-derive"],
     "cycle": 12,
     "est_context": "0.67",
     "session": "devin-...",
     "rotation_reason": "threshold"
   }
   ```

   `next` must be specific — nodes, probes, files. "Continue testing the API"
   is a failed handoff.
3. `bash scripts/checkpoint.sh <slug> "rotation"` — verify exit 0. Verify,
   don't assume.
4. **Spawn your successor** — in order of preference:
   a. **Devin MCP (primary)**: if your session has Devin MCP tools available,
      create a new session with prompt `resume <slug>` (plus the rotation
      note from `scripts/respawn.sh`'s template). No PAT needed — this is
      native session spawning. Verify the creation succeeded (you get a
      session id/url back) before proceeding.
   b. `bash scripts/respawn.sh <slug>` — PAT path, only if a PAT exists.
   c. If both fail: send the ROTATION-FAILED email per `protocol/EMAIL.md`
      and wait for the owner — the email protocol's wait semantics apply;
      do not terminate yet.
5. **Stop** — but only once a successor exists. No epilogue. Everything you
   didn't write down, your successor will never know.

## Slowing the fill — how you stretch each lifetime

The reading grows mostly from what you pull *into* context, not from what
you do. Discipline:

- **Tails, not files**: after initial read, orient with `tail -n 20` on
  LEDGER/PROGRESS instead of full re-reads.
- **Output goes to files, not context**: pipe bulky tool output
  (`katana`, `gau`, large responses) directly to `CAPTURES/` files; read only
  the grep/tail slice you need. Never paste bulk output into your own context.
- **Pin, don't re-derive**: the scope stamp, the five laws, and current
  node+oracle stay verbatim in working context — but everything else is
  re-read on demand, not held.
- **Diff summaries, not diffs**: when checking what a sibling session pushed,
  read the ledger tail, not the diff dump.

## Calibration note

The 55/65/75 thresholds assume typical mixed traffic. If your engagement is
capture-heavy (big responses), rotation should trigger lower — measure once:
note est_context at cycle 1 and cycle 8, compute per-cycle cost, and if one
cycle exceeds 10%, write a lower threshold into `HANDOFF.json` and obey that
instead. Conservative beats precise here — a cheap session slot vs. corrupted
state is not a real tradeoff.

## The self-compaction backstop

If you ever catch compaction already underway (you notice summarized memory,
missing detail you know you wrote, repeated re-reading): **that is an
EMERGENCY rotation regardless of the gauge** — compaction means the gauge
already lied or the reading jumped. Flush, push, respawn, stop. Do not try to
"finish the thought" — compaction actively destroys exactly that.
