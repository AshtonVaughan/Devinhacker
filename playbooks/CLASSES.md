# CLASSES — per-class technique cards

Each card: when the class is plausible, the first probes, the oracle that
judges it, and the trap that produces false positives. Cards are starting
points, not scripts — adapt to the target's shape.

## IDOR / broken object-level authorization ★ highest oracle quality

- **Plausible on**: any object fetch by id — `{id}`, `?user=`, `account`,
  `guid`, `slug`; both numeric and UUID ids (UUIDs aren't authorization).
- **First probes**: create marker objects on account A and B (both yours —
  register two). Replay A's object requests under B's token, both directions.
  Then the auth matrix: no token, empty token, expired token, role-swapped
  token, GET↔POST, `.json` aliases, `/api/` vs `/v1/` path variants.
- **Oracle**: replay-diff. B's request returns A's private fields → SIGNAL.
  Status-class *and* body-shape diffs both count — a `200` with `{}` vs `200`
  with data is still an oracle reading.
- **Trap**: objects that are *supposed* to be shared (public profiles, org
  resources). A diff is only a vuln if SCOPE/threat-model says the object is
  private. Same-role≠same-tenant: verify object ownership before claiming.
- **Also sweep**: secondary actions on objects — export, share, duplicate,
  preview, render — these skip authz far more often than primary GETs.

## Authn/session weaknesses

- **Plausible on**: login, reset, MFA, invite, session-migration flows.
- **First probes**: reset-token predictability (collect several, diff);
  reset-link host-header poisoning; session fixation on login
  (cookie pre/post-auth diff); invite-flow role escalation; JWT `alg=none`
  /kid-confusion where applicable.
- **Oracle**: replay-diff on account state; token cryptanalysis (structure,
  entropy) is mechanical too.
- **Trap**: "weak" but non-exploitable properties (long expiry on low-value
  app). Impact needs the *use* of the weakness, not its existence.

## SQLi / injection with feedback

- **Plausible on**: params echoed into queries — filters, sorts, `order=`,
  search, report generators, `filter_*`, JSON bodies.
- **First probes**: error elicitation (`'`, `"`, `)`), then boolean diff
  (`AND 1=1` vs `AND 1=2`), then time-based (SLEEP/BENCHMARK — ≥5 samples per
  arm with variance stats).
- **Oracle**: error content (decisive), boolean content-diff, timing stats
  crossing noise floor by ≥10×. Time-oracle needs repetitions — one slow
  response is network noise.
- **Trap**: ORM parameterization producing 500s on malformed input ≠
  injection — a 500 on a quote alone is often just an unhandled exception.
  Need differential response to *semantically distinct* payloads.

## XSS — stored > reflected > DOM

- **Plausible on**: any stored user content rendered for others — profiles,
  comments, filenames, support tickets, import fields.
- **First probes**: unique-marker probes to map reflection contexts first
  (`bh<rand>`), then context-appropriate payloads. For blind/stored: a
  callback tag (your OOB endpoint or `//xss.report`-style collector you own).
- **Oracle**: for stored — callback execution hits your listener (decisive).
  For reflected — payload echoes unencoded in an executable context (needs
  context analysis, not just "it reflected").
- **Trap**: self-XSS (only fires for the submitter) is typically excluded —
  check program exclusions before investing. Also CSP-blocked execution:
  payload present but can't execute is INCONCLUSIVE, not VERIFIED.

## SSRF

- **Plausible on**: URL fetchers — webhooks, importers, preview/proxy/
  screenshot/oembed endpoints, `url=`, `callback`, `webhook`, file-fetch
  params.
- **First probes**: point at your own listener first (wire-check), then
  internal landmarks (`169.254.169.254`, `localhost`, RFC1918), then
  redirect-following behavior, then scheme/gopher/file where relevant.
- **Oracle**: callback hit on your listener = decisive. Internal-vs-external
  response diff = strong. Response-time/profile diff = usable.
- **Trap**: the endpoint fetches but *renders* the response nowhere — blind
  only, impact limited to port-scanning unless callback/data exfil shows.
  Don't claim "full SSRF" on a timing blip.

## Mass assignment / business logic

- **Plausible on**: update/create endpoints accepting JSON bodies — profile
  updates, checkout, settings, role fields leaking into client-editable
  shapes.
- **First probes**: diff a GET'd object vs the PUT body — fields present in
  GET but absent in client forms are mass-assignment seeds (`role`, `admin`,
  `balance`, `verified`, `plan`). Send them; read back.
- **Oracle**: state reconstruction — write the field, re-GET, observe it
  stuck AND functional (e.g., `role` actually changes what you can do —
  otherwise it's a stored-field, not a privesc).
- **Trap**: field stored but inert (UI ignores it) = INCONCLUSIVE for impact,
  not VERIFIED.
- **Business-logic subclass**: invariant violations — negative quantity,
  price manipulation, workflow skips. Oracle = surrogate: conservation of
  money/stock/order violated. These need normality baselines — map expected
  flow first, then measure deviation.

## Race conditions

- **Plausible on**: single-use operations — coupon/invite redemption,
  transfers, withdrawals, vote/like toggles, password-change finalization.
- **First probes**: burst the idempotent operation N times in parallel
  (single-packet if h2), check whether effect applied >1 time.
- **Oracle**: counter/conservation diff — the effect happened twice where the
  design says once. Mechanical.
- **Trap**: duplicates that are just retries (same idempotency key honored
  correctly) or eventual-consistency noise. Need the *committed* effect
  doubled, not two queued rows.

## File handling / path classes

- **Plausible on**: uploads, importers, archive extractors, renderers,
  `path`/`file`/`template` params, download endpoints.
- **First probes**: traversal in download/fetch paths (`../`, absolute,
  url-encoded, `..;/`), extension+content-type mismatches on upload, SVG/XML
  payloads, symlink-in-archive, polyglot files.
- **Oracle**: read-back of a known file (`/etc/passwd` fragment or canary
  upload), stored-content execution callback.
- **Trap**: traversal that only reads app-managed files = limited impact;
  target a file that proves system-level read.

## Cross-cutting probes — run on every endpoint regardless of class

The obstacle matrix from FENCE doctrine: a 4xx is never a verdict until the
matrix ran — auth inputs (no/empty/role-swapped token), scope inputs (id
swaps both directions), dispatch inputs (aliases, case, API-vs-UI action,
methods from the API's own metadata), shape inputs (repeated keys, arrays
for scalars, null/empty/missing, content-type swaps). One benign request per
cell, everything captured. Two different 403s are a lead, not a wall.
