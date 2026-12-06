# h1x — the platform CLI (reference card)

Vendored at `vendor/h1x/` — **not on PyPI**; `scripts/setup.sh` installs it
from the vendored source via `uv`. Health check: `h1x doctor` and `h1x me`.

## Auth

Non-interactive: `h1x auth -u "$H1X_USER" -t "$H1X_TOKEN"` — or the setup
script writes `~/.config/h1x/config.json` from env directly. Supports
Intigriti/Bugcrowd sections too (only H1 creds are required here).

## Commands that matter to the hunt

| Command | Use in the loop |
|---|---|
| `h1x sync --program <handle>` | Pull the program into local cache — run at setup and weekly |
| `h1x program <handle>` | Stats, response targets, policy URL, bounty table |
| `h1x scope <handle>` | **The scope authority** — structured in/out-of-scope with eligibility |
| `h1x search <term> [--platform all]` | Find programs/assets across H1+Intigriti+Bugcrowd cache |
| `h1x assets [--platform all]` | Global attack surface across cached programs |
| `h1x changes [--platform all]` | Scope diffs between syncs — newest = least-tested surface |
| `h1x hacktivity --program <handle>` | Public disclosed reports — the dupes/novelty check |
| `h1x dupes --program <handle>` | Likely-duplicate check before report assembly |
| `h1x preflight --program <handle>` | Pre-flight: scope eligibility, weakness acceptance, exclusions |
| `h1x new` / `h1x check <file>` | Report template + lint/pre-flight validation (read-only) |
| `h1x draft-create` / `h1x drafts` | Draft report intents — **only when the human explicitly asks** |
| `h1x cvss <vector>` | Score a CVSS vector for report drafts |

## Hard rules

- **Never** run `h1x submit` or `h1x draft-submit`. Reports are assembled as
  drafts in `state/<slug>/reports/` for the human. `h1x check`/`preflight`/
  `dupes` are read-only and encouraged.
- `h1x` calls the HackerOne API — treat it as in-band traffic: don't loop it
  in tight cycles; the cache exists to make repeated reads free.
- If `h1x scope` output and the program page disagree, SCOPE.md records both
  and the more restrictive reading wins until the human resolves it.
