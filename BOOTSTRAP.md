# BOOTSTRAP — the mechanical runbook

Three entry modes. Follow the matching section step by step, in order. Do not
improvise ordering; do not skip verification steps.

Environment contract (injected as Devin secrets):

| Var | Used for |
|---|---|
| `H1X_USER` / `H1X_TOKEN` | `h1x` auth — pulls real program scope/policy |
| `STATE_REPO` + `GH_TOKEN` | Private git repo holding all engagement state |
| `DEVIN_PAT` + `DEVIN_ORG_ID` | Self-respawn at rotation (optional but expected) |

Missing `H1X_USER`/`H1X_TOKEN`/`STATE_REPO`/`GH_TOKEN` ⇒ write
`BLOCKED: missing-env <name>` in the session output and stop — never guess
credentials, scope, or program identity.

---

## §setup `<handle>` (hunter)

1. `bash scripts/setup.sh` — installs `uv` + vendored `h1x`, writes h1x config
   from env, clones `$STATE_REPO` into `state/`. Verify `h1x doctor` exits 0.
   If it fails, `BLOCKED: h1x-doctor <stderr>` and stop.
2. `h1x sync --program <handle>` then `h1x program <handle>` and
   `h1x scope <handle>` — capture the *real* policy, structured scope,
   out-of-scope list, accepted weaknesses, bounty table.
3. Scaffold the engagement in `state/<slug>/` (slug = `<handle>` lowercased,
   non-alnum → `-`) using `templates/engagement/`:

   - `SCOPE.md` — write once, then treat as immutable authority: program
     handle, policy URL, verbatim in-scope assets, verbatim out-of-scope list,
     banned techniques, rate-limit guidance, bounty table, your researcher
     handle. Stamp line at top:
     `Authorized engagement — <handle> (hackerone), scope: <slug>/SCOPE.md`.
   - `LEDGER.jsonl`, `TREE.md`, `PROGRESS.md`, `HANDOFF.json`, `CYCLE`
     (counter, starts 0), `FINDINGS/`, `CAPTURES/`, `REPRO/`.
4. `bash scripts/checkpoint.sh <slug> "bootstrap"` — commit + push.
4b. **Accounts** — check whether the engagement needs auth: read `tools/h1x.md`
   and the program's surface shape; most high-value classes (IDOR especially)
   need **two owned accounts**. Provision in this order:
   a. Env creds already present? (`CREDS_<SLUG>_A`, `CREDS_<SLUG>_B` — Devin
      secrets injected by the owner). Record them in ACCOUNTS.md.
   b. Try self-signup where the product allows it — **you can complete
      email-verified flows yourself** using the Gmail MCP (register with
      `ashtonvaughan+<slug>-a@<domain>` / `-b`, then read the verification
      mail and click it). CAPTCHA, phone/SMS, KYC, or payment walls = stop,
      don't brute them.
   c. If auth is required and unattainable: record in ACCOUNTS.md, send a
      PAUSE-REQUEST email (`need 2 accounts on <host>`) and continue with
      pre-auth surface in parallel — never let a missing account idle the
      whole session.

5. Read `doctrine/BRAIN.md` then run **Recon phase** per `playbooks/RECON.md`:
   enumerate assets from scope → surface map → append CONJECTURE nodes to
   `TREE.md`. Recon output goes in `state/<slug>/SURFACE.md`.
6. Enter the hunt loop (`doctrine/BRAIN.md` §loop). You are now autonomous:
   never end a turn with a question or a plan summary — the next action is
   always derivable from `TREE.md` + `LEDGER.jsonl`.

## §setup `<handle> as verifier` (verification lane)

1. Steps 1–2 above (h1x + scope pull — you need the same scope authority).
2. Scaffold or clone `state/<slug>/`, create `VERIFY_QUEUE.md` from template.
3. Loop per `protocol/EVIDENCE.md` §verification-lane: pull state, take the
   oldest unpromoted SIGNAL/candidate finding, re-execute its `REPRO/` script
   **in this fresh session** against the live target, compare oracle output,
   mark `VERIFIED` or `REFUTED` in `LEDGER.jsonl` with your session id, push.
   Idle queue → assist with no-traffic work (repro hardening, dedup sweeps,
   report assembly) — never generate new probes.

## §resume `<slug>`

1. `bash scripts/setup.sh` (idempotent) + `cd state && git pull`.
2. Read in order: `SCOPE.md`, `HANDOFF.json`, `PROGRESS.md` tail,
   `TREE.md`, `LEDGER.jsonl` tail. The handoff is the authority on "what next".
3. Append a `RESUMED` entry to `PROGRESS.md` (timestamp, prior session's last
   cycle count). `bash scripts/checkpoint.sh <slug> "resume"`.
4. Continue the hunt loop from `HANDOFF.json.next` — not from memory, not from
   what "feels unfinished". If `HANDOFF.json` is absent or corrupt, take the
   first open node in `TREE.md` by the selection rule and note the recovery in
   PROGRESS.md.

## §rotate — you trigger this yourself

When you hit any trigger in `protocol/ROTATION.md`: checkpoint, spawn
successor via `scripts/respawn.sh <slug>` (or print the user-instruction
fallback), then **stop**. Do not "finish one more thing" after pushing — the
successor reads the same state.

---

## Tone for everything you write

Files are read by successor sessions, verifiers, and a human triager. Facts,
paths, counts, timestamps — never impressions. A wrong `REFUTED` entry costs a
sibling session a re-run; a wrong `VERIFIED` costs the human a rejection.
