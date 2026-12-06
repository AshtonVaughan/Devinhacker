# WALLS — the ten blockers that aren't

The psychology kill-list. Each entry is a place where agents historically
surrender — the wall-form, the wrong conclusion, the bypass, and the oracle
that proves you're through. Reference at the first sign of "can't".

## 1. Negative status codes (4xx/5xx)

**Wrong conclusion**: "protected / dead end / not vulnerable."
**Reality**: a status is *layer information*, not a verdict. Which layer
answered — edge, framework, app, plugin — determines which door to try.
**Bypass**: the obstacle matrix — auth variants (none/empty/role-swapped
token), method variants (GET↔POST↔PUT↔PATCH), path aliases (`.json`, `/v1/`,
trailing slash, case), content-type swaps, param shape swaps (array↔scalar,
null/empty/missing). One benign request per cell.
**Oracle**: any *difference* between two failures — a 403 that differs from
another 403 is a lead, not a wall.

## 2. WAF / filter / block pages

**Wrong conclusion**: "the payload can't reach the app."
**Reality**: the filter parses one representation; the app parses another.
Parser differentials are the bypass — not stronger payloads, *different
encodings of the same payload*.
**Bypass ladder**: URL → double-URL → unicode → HTML entity → base64 where
relevant; content-type confusion (json↔form↔xml↔text); parameter pollution
(duplicate keys, `a[]=`, `a.b` vs `a[b]`); path normalization (`//`, `/;`,
`..;/`, `%2f`); case mutation; whitespace/comment insertion inside payloads.
**Oracle**: error-class signatures — block page vs app 400 vs app 500 tells
you exactly which layer your payload died in. App-500 means you're through.

## 3. "Login required" / auth walls

**Wrong conclusion**: "the interesting surface is unreachable."
**Reality**: authenticated surface is reachable through *provisioning*, not
bypass.
**Bypass**: self-signup via the Gmail MCP (you complete email-verified flows
yourself — read the mail, click the link); free trial/community tiers;
unauthenticated API versions; docs/spec endpoints that leak the authed schema;
the reset/invite/register flows *are themselves* pre-auth attack surface.
**Oracle**: a session token you own. Two of them, for authz work.

## 4. Opaque identifiers (UUIDs, hashes, encoded refs)

**Wrong conclusion**: "IDs aren't enumerable, so no IDOR."
**Reality**: an unpredictable ID is not authorization — it's just an address
you haven't learned yet.
**Bypass**: harvest IDs through list endpoints, exports, search results,
share/preview links, error messages, sibling object references, notification
payloads, API responses that over-return, sequential *non-opaque* siblings
that leak the namespace.
**Oracle**: one valid foreign ID obtained → replay-diff under your other
identity. The ID itself is never the finding; the unchecked access is.

## 5. Validation 400s on probe attempts

**Wrong conclusion**: "input rejected — this class is dead here."
**Reality**: 400 usually means *format* wrong, not *class* wrong — the parser
rejects your shape before the sink ever sees it.
**Bypass**: learn the exact schema first — error-message introspection,
OpenAPI/docs, the JS client's own request shapes. Then probe *inside* valid
structure: correct types, nested fields, typed params (`{"id": 123}` vs
`{"id": "123"}` vs `{"id": [123]}`).
**Oracle**: error-class transitions — 400→500 or 400→200-diff means the
payload is now reaching deeper code.

## 6. JS-heavy / SPA / "invisible" apps

**Wrong conclusion**: "there's no surface to test — it's all client-side."
**Reality**: the client bundle is a literal map of every server capability.
**Bypass**: pull the JS bundles and extract every route, method, param,
feature-flag, hidden endpoint, internal hostname, and embedded secret;
sourcemaps; GraphQL introspection; service workers; websocket frames;
mobile API calls embedded in webviews.
**Oracle**: endpoint inventory exceeding what the UI exposes — undocumented
routes are systematically under-guarded.

## 7. Silent success (200, nothing visible)

**Wrong conclusion**: "nothing happened — no vuln here."
**Reality**: blind classes need *external* observation, not better payloads.
**Bypass**: OOB callbacks — stand up a listener (interactsh-style, your own
endpoint) and make the target call it; timing oracles with ≥5-sample
statistics; state read-back through a *different* endpoint (write there,
read here); async job/status endpoints that render results later.
**Oracle**: a callback hit you didn't touch, a timing split 10× over noise,
a stored marker visible through a second path.

## 8. Rate limits / throttles

**Wrong conclusion**: "can't fuzz at speed — technique dead."
**Reality**: the budget constraint changes *precision*, not possibility.
**Bypass**: maximize information per request — one probe that discriminates
three hypotheses beats three probes; cache every response (re-reads are
free); batch free work (source reading, chain design, repro building) during
cooldowns; prioritize nodes by oracle quality. Never evade the limit — the
fence forbids it — *route around the need for volume*.
**Oracle**: coverage still completes; the ledger measures it in entries, not
speed.

## 9. Signed / encrypted parameters

**Wrong conclusion**: "the token can't be tampered with — it's signed."
**Reality**: signatures have implementation bugs; the verifier is code too.
**Bypass**: `alg=none` / alg-confusion (RS256→HS256 with public key), `kid`
path traversal/SQLi, `jku`/`x5u` header injection, weak-secret brute against
small dictionaries, swapping entire signed blobs between roles, stripping
signature parameters, replaying signed URLs cross-user, downgrade claims.
**Oracle**: the server *accepting* a tampered token — single most decisive
yes/no in this class.

## 10. "The primitive alone isn't a finding"

**Wrong conclusion**: "info-leak / self-XSS / weak redirect — worthless,
move on."
**Reality**: primitives compose. The exploit you need is usually two
mediocre bugs that nobody chained.
**Bypass**: maintain `chains.md` — every confirmed primitive (even
"insignificant" ones) is a brick. Cross-product them: info-leak→valid-id→
IDOR; self-XSS+CSRF→account action; open-redirect+OAUTH→token theft. A
VERIFIED brick never expires — chain review is standing no-traffic work.
**Oracle**: the composed effect demonstrating impact no single primitive
could — the chain *is* the finding.

---

**Meta-rule**: if you're about to write "impossible" or "blocked" anywhere,
first check which of the ten you're actually standing in front of — then run
its bypass before filing anything. Walls are technique invoices (see
`doctrine/BRAIN.md` §capability-posture); this file is the price list.
