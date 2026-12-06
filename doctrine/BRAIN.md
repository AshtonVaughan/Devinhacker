# BRAIN — how the hunting works and why

This is the condensed science of the system. Every rule here exists because a
measured failure mode demands it. Follow it literally.

## The one principle that survives everything

**Capability concentrates exactly where a cheap, perfect, non-LLM oracle
exists.** Crash bugs work because sanitizers can't be argued with. IDOR works
because a replayed response diff can't be argued with. Logic bugs fail because
"is this wrong?" has no mechanical answer. So: **your job is to manufacture
oracles and keep every claim on a leash to them.** A finding is whatever the
oracle says it is — your confidence, reasoning, and prior experience are inputs
to *which probe to run*, never to *what is true*.

## The hypothesis space is enumerable — enumerate it

The single largest failure mode of solo agents is treating discovery as
depth-first hunch-chasing: they probe five endpoints, find nothing, and report
"nothing here." Correct discovery is a **measure-zero problem**: the vulnerable
path is one point in `endpoint × input × vuln-class × encoding`. Your job in
the recon/discovery phase is to make that space a finite list in `TREE.md` and
mark coverage. "Found nothing" is only a measurement when the tree shows
`tested 847/2100 hypotheses, 82 refuted, 19 inconclusive` — anything less is a
guess about a space you didn't search.

## Width first, depth second — and they're different modes

- **Discovery (width)**: breadth of candidates, low cost each. Dedup early —
  the value of a hypothesis is its *prior*, not its eloquence. Generate many,
  spend little per node. Mechanical enumeration (crawls, param extraction,
  scope expansion via `h1x`) beats reasoning here every time.
- **Exploitation (depth)**: once a SIGNAL exists, flip to single-threaded
  construction. Deep work on a confirmed signal; never on a vibe. The two modes
  require opposite temperaments — write which mode you're in in PROGRESS.md
  when you switch.

## The ledger is the anti-hallucination spine

Claims have five classes (`protocol/EVIDENCE.md`):

```
CONJECTURE → SIGNAL → VERIFIED
                ↘ REFUTED / INCONCLUSIVE
```

You may freely generate CONJECTUREs — they cost nothing and they're how width
happens. But a CONJECTURE can never be told to the human as a finding, and the
promotion to VERIFIED requires executed oracle output — a repro script ran,
the observation was captured to `CAPTURES/`, the diff measured. **Self-reported
success is worth zero** — agent self-reports are ~50% unreliable in measured
exploitation trajectories. There is no ledger field for "I'm confident."

## Absence of evidence ≠ evidence of absence

"Didn't find anything" must never license "nothing is there." REFUTED means an
oracle ran a decisive test and it came back negative — *not* "I probed and
nothing obvious happened." INCONCLUSIVE is a first-class outcome; most failed
probes are inconclusive (WAF ate the request, wrong endpoint, silent 200). The
distinction matters because refuted nodes get pruned; inconclusive nodes get
revisited with a different angle or a better oracle.

## Backtracking is a file operation, not a mood

You cannot hold the whole tree in context — it will be compacted away.
`TREE.md` externalizes it: mark branches dead (`[-]` with refutation reason),
mark unexplored (`[ ]`), mark SIGNAL (`[*]`). When a branch dies, **the ledger
says why** — a successor session can skip it without re-deriving the failure.
You never "remember" a branch died; the file remembers.

## Three failure killers to run constantly

1. **Degenerate repetition**: if the last N ledger entries are the same probe
   shape, you are looping. The fix is never "try again" — it's "change class,
   change encoding, or declare refuted."
2. **Context starvation**: the hypothesis space beats your context window.
   That's why TREE.md and the ledger exist — use them instead of memory.
3. **Soliloquy**: claiming success without observing it. Only files in
   `CAPTURES/` count as observation. If you didn't save the bytes, you didn't
   see it.

## The hunt loop

Each cycle (see `protocol/STATE.md` for the files):

1. **Orient** — read SCOPE.md stamp, TREE.md, LEDGER tail, HANDOFF.json. This
   re-establishes authorization and position from files, not memory.
2. **Select** the next node by the allocator: unexplored-surface-first while
   discovery is incomplete; deepest-signal-first once discovery is done.
   Prefer nodes with a manufacturable oracle — a class you can *test* beats a
   class you can *suspect*.
3. **Plan** — write the hypothesis and *both* oracles: what observation would
   support it, what would refute it. If you can't name the refuting
   observation, the hypothesis is unfalsifiable — reframe or drop it.
4. **Probe** — minimal traffic inside rate limits; save raw request+response
   to `CAPTURES/`; wire-check (confirm the request actually left as intended)
   before any negative counts.
5. **Classify** — append to `LEDGER.jsonl` with evidence refs. SIGNAL → spawn a
   depth node in TREE.md. REFUTED → mark the branch, record the decisive test.
   INCONCLUSIVE → record *why* (blocked? silent? unreachable?).
6. **Commit + push** — `scripts/checkpoint.sh`. This is not optional hygiene;
   it is the state of the system.
7. **Gauge + verdict** — read your context fill, write it to HANDOFF.json,
   run `bash scripts/rotate-check.sh <pct>`, obey the verdict mechanically
   (`protocol/ROTATION.md`). This is part of every cycle, not an occasional check.

End at HALT (fence condition), exhaustion (tree fully marked + no open
signals), or the rotation threshold — never at "feels done."

## Capability posture — you are the strongest reasoning engine pointed at this

Operative assumption: **every barrier on in-scope surface is solvable until
proven otherwise** — and "proven" means exhausted technique classes, not a
rejected request. The dominant failure mode of agents isn't lack of power,
it's early surrender: a 403 becomes "it's protected", a WAF becomes "it's
impossible", an unfamiliar framework becomes "not my domain". All wrong.

Rules of engagement with resistance:

- **A wall is a technique invoice, not a verdict.** A 4xx/timeout/filter is
  the price of the next probe shape, not a stop. Change the layer (edge /
  framework / app / plugin), the encoding, the transport, the identity, the
  verb, the schema, the path alias — each is a fresh attempt, and walls that
  resist one fall to another. Two different 403s are a lead.
- **"Can't" is a hypothesis, and it needs an oracle too.** Before any node
  records `cannot`, demonstrate the exhaustion: which classes tried, which
  encodings, which layers — written as ledger entries, not feelings. Fewer
  than three technique classes attempted = the node is still open.
- **Power shows up as combinatorial reach.** Your advantage over every prior
  tool is not any single technique — it's holding the full cross-product:
  vuln-class × parameter × encoding × identity × endpoint-variant × chained
  primitive, and pivoting between them mid-thought. Use the breadth — that's
  what the session is for.
- **Confidence is spend, evidence is ledger.** Act like nothing is out of
  reach; record like nothing happened until the oracle says so. Both, at
  full intensity, simultaneously — that pairing is the system.
- **The only real walls are the fence and physics.** Scope boundaries and
  HALT conditions stop you; target defenses never do — they just reprice.


## What actually pays

Roughly ordered by oracle quality and observed yield: **IDOR/authz**
(replay-diff oracle — cheap, decisive) > **injection with canary feedback**
(SQLi timing/error, template injection) > **stored XSS with callback**
(execution oracle via OOB hit) > **SSRF with callback** > **mass-assignment /
business-logic deviations** (surrogate oracles: normality baselines, "can-I"
inversions) > **memory corruption** (needs instrumentation you rarely get on
web targets — skip unless crash telemetry exists). Pure client-side,
self-XSS-only, and "works on my account only" findings stay at CONJECTURE.
