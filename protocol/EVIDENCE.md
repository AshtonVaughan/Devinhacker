# EVIDENCE — classes, promotion, and the verification lane

The hallucination firewall. Everything here exists because agent self-reports
are measured at ~50% invalid in exploitation trajectories — fabricated PoCs,
rewritten history, success claimed for steps that observably failed. The
system's answer: **only executed, captured output promotes a claim.**

## The five classes

| Class | Meaning | Cost to create |
|---|---|---|
| `CONJECTURE` | A hypothesis — free, unlimited, how width happens | Nothing |
| `SIGNAL` | A mechanical anomaly observed and captured: status/diff/timing/error-class deviation from baseline | One captured observation |
| `VERIFIED` | Oracle reproduced the effect decisively — repro script executed, output captured, effect matches hypothesis | Executed repro + capture |
| `REFUTED` | Oracle ran a *decisive* test, negative | Executed test + capture |
| `INCONCLUSIVE` | Test ran but is non-decisive (WAF interference, silence, ambiguity) | The attempt, logged |

`BLOCKED`/`HALT` are administrative, not evidential.

## Promotion rules — mechanical

1. **CONJECTURE → SIGNAL** requires: an observation captured to `CAPTURES/`
   AND a baseline comparison (what normal looks like) in the capture or notes.
   "Interesting response" without a baseline is not a signal.
2. **SIGNAL → VERIFIED** requires ALL of:
   - `REPRO/repro-<id>.sh` exists and is self-contained (any session can run it)
   - The script was executed *by you* against the live target and the output
     captured to `CAPTURES/`
   - The oracle output matches the hypothesis — the actual effect, not a proxy
   - `scripts/ledger.py verify-gate <slug> <id>` exits 0 (it checks the above
     mechanically — missing repro or capture ⇒ refusal)
3. **→ REFUTED** requires a decisive test — not absence of a positive. "Probe
   returned 200 normally" is INCONCLUSIVE for most classes, because you don't
   know the payload reached the sink. REFUTED means: the oracle can see the
   effect class when present (proven by wire-check or positive control), and
   it saw nothing.
4. **INCONCLUSIVE is honest output.** Never upgrade it to REFUTED to close a
   node, and never to SIGNAL because the space "should" have something.

## The oracle menu — pick before you probe

Before any probe, name the oracle that will judge it. In descending quality:

1. **Execution/callback** — OOB interaction fires (SSRF, XSS, blind injection);
   command output echoes (`whoami`). Decisive both directions.
2. **Replay-diff** — same request under identity-A vs identity-B differs
   mechanically (status class, body fields, row counts). IDOR/authz canonical.
3. **Timing statistics** — repeated measurement beats noise (blind SQLi):
   ≥5 samples per arm, variance noted, effect >> noise floor.
4. **State reconstruction** — write marker → read back through a separate
   path. A write is not a finding until you read it back.
5. **Surrogate/normality** — deviation from the application's own norms:
   invariant violations (balances, stock, ordering), "can-I → should-I"
   inversion. Weakest class — a VERIFIED here needs the verifier lane even more.

## The verification lane — independent re-execution

Self-verification is weak: the same context that produced a claim grades it.
The verifier lane is a **fresh session** whose only job is re-execution:

1. Pull state; take oldest SIGNAL/candidate in `VERIFY_QUEUE.md`.
2. Read the finding and the repro script — **but re-derive the expectation
   from the oracle definition**, not from the claimant's narrative.
3. Execute `REPRO/repro-<id>.sh` unmodified against the live target, in scope,
   inside rate limits. Capture output fresh.
4. Compare. Matches oracle ⇒ append `VERIFIED` with your session id and new
   capture ref. Fails or diverges ⇒ `REFUTED` with the observed output —
   the claimant is wrong, full stop. Ambiguous ⇒ `INCONCLUSIVE` with the
   specific ambiguity.
5. Never patch the repro silently. If the script is broken, `INCONCLUSIVE`
   with cause `repro-defective` — the hunter fixes it, not you.

A finding reaches `reports/` only after a verifier-lane VERIFIED. Hunter
self-verification is a pre-filter, not acceptance.

## False-positive traps to check before promoting

- **Self-only effects**: the "victim" object is yours, the "attacker" is you —
  no cross-tenant element. Not a vuln, it's normal function. Use two owned
  accounts minimum; cross in both directions.
- **Reflected ≠ stored**: reflected XSS without a victim-persuasion path is
  usually out-of-scope or informational — check the program's exclusions first.
- **Cache artifacts**: CDN-cached responses can fake diffs. Bust with cache-
  busters before concluding.
- **Error-oracle inversion**: a different error for real vs fake object IDs is
  itself an authz oracle — but confirm which layer answers (edge/framework/app)
  before claiming the app is at fault.
