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

---

# The extended kill-list — 100 blockers and their bypasses

Condensed reference. Format: wall → bypass. When the top-10 doesn't cover
what stopped you, find it here. A blocker not in either list is a doctrine
gap — record it in PROGRESS.md before proceeding.

## A. Status-code illusions

1. **403 Forbidden** → layer-probe matrix (edge/framework/app/plugin); the wall is one layer, other layers answer differently
2. **404 on object endpoints** → path aliases, `.json` suffix, `/api/` variants, trailing-slash/case mutation
3. **405 Method Not Allowed** → verb inventory from OPTIONS, docs, JS client; UI action ≠ API verb
4. **500 on probe input** → not failure — depth signal; refine shape inside the crash boundary
5. **302 → login** → API variants and token-in-header paths bypass browser redirect logic entirely
6. **Blank/empty 200** → schema mismatch signal; diff against a known-good request byte-level
7. **Uniform error pages** → fingerprint by timing/size/headers even when body is constant
8. **"Not found" for real and fake IDs alike** → that uniformity is itself the wrong oracle; re-derive who answers via baseline probes
9. **429 throttled** → scheduler input, not refusal; redistribute probes in time, never evade
10. **401 vs 403 ambiguity** → token-type matrix (no token/empty/expired/wrong-role) disambiguates what the gate actually checks

## B. Parser & filter differentials

11. **WAF keyword filter** → encoding ladder: URL → double-URL → unicode → HTML entity
12. **Payload stripped silently** → comment/whitespace insertion inside payload tokens (`SEL/**/ECT`)
13. **JSON body rejected** → content-type confusion: send as form, xml, or text with same semantics
14. **Form body rejected** → reverse: same params as JSON; different parsers, different rules
15. **Duplicate parameters filtered** → HPP: duplicate keys, `a=1&a=2` — front-end/back-end disagree on which counts
16. **Array notation blocked** → `a[]` vs `a[0]` vs `a.b` vs `a[b]` — framework-specific coercion differences
17. **Path traversal blocked** → normalization games: `//`, `/;/`, `..;/`, `%2e%2e`, mixed encoding
18. **Case-sensitive rules** → case mutation of keys, methods, schemes, file extensions
19. **Length limits** → fragmentation across duplicate keys, nested objects, chunked transfer encoding
20. **Charset assumptions** → utf-7/utf-16/ibm500 content-type charset manipulation against ascii-expecting filters

## C. Auth & provisioning walls

21. **"Login required"** → self-signup via Gmail MCP — read verification mail, complete the flow yourself
22. **Email domain restrictions** → plus-addressing and org-invite flows often bypass domain checks inconsistently
23. **Paid-only features** → trial tiers, sandbox/demo modes, downgrade-post-activation states
24. **Role-gated surface** → org/team creation gives you admin roles legitimately in multi-tenant products
25. **CAPTCHA on signup** → stop — provision manually via owner email; never brute; meanwhile OAuth auto-provision paths often skip it
26. **Phone/SMS verification** → owner provisions once, stores `CREDS_<SLUG>_*` secrets; not repeatable by session
27. **KYC walls** → out of automation scope — pre-auth surface + owner escalation; do not attempt to bypass identity verification
28. **Second account needed** → register `ashtonvaughan+<slug>-b` the same way — two roles is the authz baseline
29. **"No unauth surface"** → registration, reset, invite, OAuth-callback, and docs endpoints are themselves pre-auth attack surface
30. **Session/token confusion** → cookie↔bearer↔header variants; same identity through different transports hits different middleware

## D. Identifier opacity

31. **UUIDs everywhere** → harvest via list endpoints — listing is the intended feature, IDOR is its abuse
32. **No IDs in responses** → exports, print/render/share endpoints over-disclose relative to UI
33. **IDs absent from URLs** → error messages, notification payloads, emails include them
34. **Random slug namespaces** → search/autocomplete endpoints leak sibling objects
35. **Hashed/encoded refs** → encoding ≠ encryption; base64/hex decode first, structure usually sequential inside
36. **UUIDv1/v2 timestamps** → time-ordered guessability within windows — harvest confirmation first
37. **Object access only via primary GET** → secondary actions (export/share/duplicate/preview/render) skip authz more often
38. **Cross-tenant IDs unknowable** → org-switcher, tenant-enumeration via invite flows, public team directories
39. **One-way references** → reverse lookups: parent object embeds child ids; children reference parents
40. **"IDs rotate/expire"** → that's the intended defense — test whether rotation invalidates concurrent sessions (usually not)

## E. Schema & validation

41. **400 on any probe** → schema-first: introspect errors, OpenAPI/Swagger endpoints, GraphQL SDL
42. **Unknown request shape** → extract exact shapes from the JS client's own calls
43. **Type enforcement** → type juggling: int↔string↔bool↔float, scientific notation, negative bounds
44. **Field whitelist filtering** → null vs empty vs missing vs duplicate — validation order bugs live there
45. **Mass-assignment unknown fields** → diff GET-object fields vs accepted PUT body — fields in GET but not forms are seeds
46. **Regex input filters** → newline injection (`%0a`), case, unicode confusables — regex rarely anchors the full string
47. **Nested JSON depth limits** → flatten equivalents: dotted keys, bracket notation, flattened query params
48. **GraphQL strictness** → introspection first; aliases, batching, fragments — query-cost and field-suggestion abuse
49. **"Server validates everything"** → validation happens at edge OR app OR model — find which layer is missing it via differential probes
50. **Multipart parsers** → boundary manipulation, nested multiparts, filename charset tricks

## F. Blindness & silence

51. **Blind injection, no output** → OOB DNS/HTTP callback via your own listener (interactsh-style)
52. **No callback infra** → Devin VM can host one: `ncat`/python http listener on the VM, or interactsh-client install
53. **Timing-only channel** → ≥5 samples per arm, variance stats, effect 10× over noise floor before any claim
54. **Boolean-only channel** → minimal paired probes (true/false) — content-diff oracle with byte-saved baselines
55. **Error-only channel** → force distinct error classes per condition; error content IS output
56. **Async execution** → job/status/notifications endpoints render results later — poll them as the oracle
57. **Write visible nowhere** → read-back through a different path (write here, read there) — search, export, audit-log endpoints
58. **Email side-effects** → trigger mail-sending actions; read the mailbox via Gmail MCP as the out-of-band oracle
59. **Webhooks** → register your listener as webhook target — the platform delivers the oracle to you
60. **Silent drops** → absence of response is data too: compare against wire-checked positive control before concluding

## G. Scale & budget walls

61. **Too many endpoints** → coverage ordering: oracle-quality × bounty-weight × freshness; never random
62. **Fuzzing volume infeasible** → information-per-request maximization — one probe discriminating three hypotheses
63. **Can't re-run probes** → cache every response in CAPTURES/; re-reads are free, re-probes are waste
64. **Cooldown dead time** → fill with no-traffic work: chain design, repro hardening, source reading
65. **Huge response bodies** → stream to files, grep slices — never pull bulk into context
66. **Massive JS bundles** → targeted regex extraction (routes/secrets/urls), not full-file reading
67. **Subdomain count explodes** → tech/behavior fingerprint clustering — test one of each kind, not each
68. **Parametric explosion** → canonicalize: same endpoint shape across objects = one node with examples
69. **Version sprawl** → oldest responding version first — least-patched is empirically highest yield
70. **Session lifetime pressure** → rotation protocol exists precisely so this never blocks — rotate, don't compress

## H. Crypto & integrity walls

71. **JWT signature** → alg=none and alg-confusion (RS256→HS256 with public key) — the two highest-yield tests
72. **kid-protected JWT** → kid path traversal and SQLi — kid is user-controlled input to a key lookup
73. **jku/x5u headers** → header injection pointing at attacker-hosted key sets
74. **Strong HMAC secrets** → usually weak in practice — small dictionary brute against captured tokens
75. **Signed URLs** → replay cross-user/cross-object; signatures rarely bind to user AND object AND action simultaneously
76. **Encrypted params** → swap whole ciphertext blobs between roles — confusion attacks need no decryption
77. **Signature stripping** → remove the signature parameter entirely — some verifiers pass on absent
78. **Nonce/timestamp validation** → test actual enforcement: replay, mutate, omit — validation is often cosmetic
79. **Encrypted cookies** → padding-oracle and bit-flipping where CBC; test error differentials first
80. **"Military-grade" claims in docs** → documentation is not implementation; the verifier is code, test the code

## I. Opacity & complexity walls

81. **"It's all client-side"** → JS bundles are server-capability maps — extract routes/params/secrets/feature-flags
82. **Minified bundles** → regex extraction works regardless: `/api/[a-z0-9/_-]+`, key patterns, internal hosts
83. **Sourcemaps missing** → try `.map` anyway; check older asset versions in wayback
84. **GraphQL opacity** → introspection query first; if disabled, field-suggestion brute via error messages
85. **WebSocket channels** → frame analysis shows message types the UI never sends — same authz questions, new transport
86. **Mobile-only features** → the API behind them is the same API; traffic shapes visible in webviews/desktop-resize
87. **Feature-flagged endpoints** → client config/bootstrap responses leak flag states and hidden routes
88. **Microservice sprawl** → internal hostnames in responses/errors/bundles — each new host is fresh surface, often under-guarded
89. **Legacy/framework unknown** → fingerprint from error pages/headers/behaviors; every framework has known parsing quirks
90. **"Never seen this tech"** → playbooks transfer: oracle construction is class-shaped, not tech-shaped — reason from the input/output contract

## J. Psychology & process walls

91. **"Famous program = exhausted"** → scope changes weekly; `h1x changes` fresh assets are systematically under-tested
92. **"That's intended behavior"** → measure deviation from invariants, not vendor labels — "intended" is how logic bugs hide
93. **"Primitive too small to matter"** → chains.md composition — two mediocre primitives beat one perfect bug
94. **"Probably a dup"** → `h1x dupes`/`hacktivity` takes minutes — check, don't assume; novel angles survive
95. **"Needs Burp/sqlmap/pro tooling"** → curl + python reproduce everything; install what exists, build what doesn't
96. **"Not enough time in this session"** → rotation lineage IS the time — hand off and continue; no deadline exists
97. **"Experts would have found it"** → experts test what their harness points at; fresh scope + fresh chains are unowned territory
98. **"Tried everything"** → enumerate "everything": classes × encodings × layers — usually fewer than half actually attempted; write it down
99. **"Target too hardened/enterprise"** → hardening is uneven by construction: newest endpoints and oldest versions are the soft spots in hardened orgs
100. **"I'm not sure it's allowed"** → that's what SCOPE.md is for — re-read it; if genuinely ambiguous, log and email the owner, but never silently skip in-scope surface
