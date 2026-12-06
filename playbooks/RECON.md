# RECON — building the surface map

Recon exists to make the hypothesis space enumerable. Output:
`state/<slug>/SURFACE.md` plus the open nodes in `TREE.md`. Recon is mechanical
work — crawl, enumerate, diff — not reasoning. Spend width here; the returns
compound downstream.

## Inputs

- `SCOPE.md` — every in-scope asset verbatim. Wildcards get expanded, not
  skipped.
- `h1x program <handle>` — bounty table (what pays = what to prioritize),
  weakness exclusions (what NOT to spend probes on), historical response
  stats.
- `h1x hacktivity --program <handle>` / `h1x changes` — what's been found
  before (dupes to avoid), what scope changed recently (least-tested surface —
  highest prior).

## The enumeration pass

Tools live in the VM; install what's missing (apt/pip, they're standard):
`subfinder`, `httpx`, `katana`, `gau`/`waybackurls`, `ffuf`. If a tool is
uninstallable, note it in PROGRESS.md and continue — gaps are recorded, never
invisible.

1. **Subdomain/host expansion** for wildcard scope:
   `subfinder -d target.com -silent | httpx -silent -title -tech-detect`
   → live hosts with titles + tech. Save raw output to CAPTURES/.
2. **Historical URLs**: `gau` / wayback per host — params, dead endpoints,
   forgotten paths, legacy API versions. Dead endpoints that still respond
   are prime nodes.
3. **Crawl the live app**: `katana` authenticated where you hold accounts —
   capture forms, JS-discovered endpoints, API calls in bundles.
   Client bundles are maps of server capabilities — extract every route and
   method name; ones missing from docs are prime nodes.
4. **Role matrix**: for each account role you control (default: unauth +
   member), note what the role can legitimately see — this is the authz
   oracle baseline for later.

## SURFACE.md format

```markdown
# Surface — <slug>
## api.target.com (tech: rails+json, cdn: cloudflare)
- POST /v1/orders             [roles: member]  inputs: {items[], coupon}
- GET  /v1/orders/{id}        [roles: member]  inputs: id=uuid
- GET  /v1/exports/orders.csv [roles: member]  inputs: period, format  ← undocumented, from bundle
...
```

Every row is a hypothesis-space address: `endpoint × input × class × encoding`.
From it, seed TREE.md with CONJECTURE nodes — one per `(endpoint, class)`
pair that a playbook in `CLASSES.md` marks as plausible for that endpoint's
shape. Typical orders of magnitude: hundreds of nodes. That's the point —
coverage accounting only works if the space is enumerated.

## Recon is also where cheap wins hide

Before closing recon, run the mechanical checks with known-decisive oracles:

- **Exposed files**: `.git/`, `.env`, backups, `/.well-known/` oddities on each
  host — content-presence oracle, one request each.
- **CORS**: `Origin: https://evil.example` reflected with credentials allowed —
  mechanical header check.
- **TLS/host headers**: host-header injection points (password reset links,
  redirects) — diff oracle.
- **Public buckets/registries** referenced in scope assets or JS — listing
  oracle.

Each is a ledger entry with a capture. Then mark recon complete in TREE.md
header: `RECON: <n> hosts, <m> endpoints, <k> nodes seeded`.
