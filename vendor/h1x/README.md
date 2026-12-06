# h1x

The most detailed HackerOne program browser in the world. Python + Rich CLI with a
local SQLite cache — browse 600+ programs, their full structured scopes, weakness
policies, bounty exclusions, and **diff scope changes between syncs**.

## Setup

```sh
h1x auth              # paste API identifier + token (hackerone.com → Settings → API)
h1x sync --deep       # fetch all programs + every scope/weakness/exclusion (~10 min)
```

Credentials live at `~/.config/h1x/config.json` (chmod 600); the cache is
`~/.config/h1x/h1x.db`. Env vars `H1X_USER`/`H1X_TOKEN` also work.

## Commands

| command | what it does |
|---|---|
| `h1x me` | balance, reputation/signal, your report states, last payout |
| `h1x sync [-d] [-p HANDLE] [-w N] [--full]` | cache programs; `-d` fetches scopes **incrementally** (`updated_at__gt` per program); `--full` re-fetches everything incl. removals + weaknesses + exclusions |
| `h1x programs` | list programs — `--bounty --bookmarked --submitted --search --sort name\|subs\|earned\|new\|scopes --live --json` |
| `h1x program HANDLE` | everything about one program: state, flags, your stats, weaknesses, full scopes, exclusions, rendered policy |
| `h1x scope HANDLE` | structured scopes — `--bounty --in --type --refresh --since ISO --plain` |
| `h1x assets` | every asset across ALL programs — `--bounty --in/--out --type --search --plain` |
| `h1x search TERM` | programs + assets matching a term |
| `h1x changes [HANDLE]` | scope diff events — `--event added\|removed\|changed --since ISO` |
| `h1x hacktivity` | public activity — `-q` takes Lucene, e.g. `'severity_rating:critical AND team:gitlab'` |
| `h1x report ID` | full report: CVSS severity, bounties, attachments, activity timeline, summaries, vulnerability info |
| `h1x reports` | your own submitted reports |
| `h1x drafts` / `h1x draft ID` | your draft reports (report intents) |
| `h1x download ID [-o DIR] [--all]` | download report attachments via signed URLs |
| `h1x earnings` / `h1x payouts` | bounty earnings + payout history |
| `h1x stats` | cache overview + asset-type breakdown |
| `h1x export HANDLE\|--all -f json\|csv\|md -o FILE` | export scope data |
| `h1x doctor` | verify credentials + connectivity |
| `h1x new FILE -p H -t TITLE` | write a front-matter report template |
| `h1x check FILE` | parse + lint + pre-flight a report file — nothing sent |
| `h1x dupes FILE` | find likely duplicates (your reports + disclosed hacktivity) |
| `h1x cvss "CVSS:3.1/…"` | score a CVSS vector → base score + rating |
| `h1x draft-create -p HANDLE -f FILE` | create a draft report (report intent) — kicks off the AI assistant pipeline |
| `h1x draft-say ID -f FILE` | message the Report Assistant (PATCH = chat message, NOT an edit) |
| `h1x draft-attach ID file…` | upload attachments to a draft |
| `h1x draft-detach ID ATT_ID` | remove a draft attachment |
| `h1x draft-watch ID` | poll the assistant pipeline until `ready_to_submit` |
| `h1x draft-submit ID` | submit a `ready_to_submit` draft → real report (shows assistant-rewritten text first, confirms) |
| `h1x draft-rm ID` | delete a draft (confirmed) |
| `h1x submit FILE` | file-mode submit: lint + preflight + dry-run plan |
| `h1x submit FILE --send --confirm H` | actually file it (also `-p H -t T --info-file F …` flag mode) |
| `h1x mcp` | run an MCP server over stdio exposing the cache |

## MCP server

`h1x mcp` speaks MCP over stdio — every read tool runs against the local
SQLite cache only (no API calls, no credentials needed). Register it with any
MCP client:

```json
{ "h1x": { "command": "h1x", "args": ["mcp"] } }
```

Tools: `h1_stats`, `h1_programs`, `h1_program`, `h1_scopes`, `h1_assets`,
`h1_changes`, `h1_fresh`, `h1_hunt`, `h1_search`, `h1_weaknesses`,
`h1_exclusions`, plus draft tools — `h1_drafts`, `h1_draft`, `h1_draft_create`,
`h1_draft_update`, `h1_draft_attach`. Submission is deliberately NOT exposed
over MCP: agents can draft, a human runs `h1x draft-submit` to file.

BountyHound consumes the same cache via `hound run --program HANDLE` (scope-gate
allowlist + program-brief facts) and an `h1_query` worker tool — no MCP client
needed there.

## Workflow

```sh
h1x sync --deep --full       # baseline: every scope/weakness/exclusion (~40 min)
# … daily cron …
h1x sync --deep              # incremental: only scopes updated since last sync (~15 min)
h1x changes -e added         # new assets = fresh attack surface
h1x assets -b --plain | httpx -silent   # pipe your whole attack surface to recon tools
h1x programs --sort scopes   # biggest programs first (CBRE: 8,688 assets)
h1x program gitlab           # deep-dive a single program
```

## Notes

- Rate limits: H1 throttles to ~60 req/min; 429s auto-backoff via Retry-After.
  Deep sync is floored by this — incremental (~1 call/program) beats `--full`.
- Scope diffs compare each sync against the previous cache — events land in
  `scope_events` with old→new field diffs.
- `h1x scope HANDLE --since 2026-01-01` uses `filter[updated_at__gt]` and **merges**
  (never deletes). `--full` syncs are what catch removed assets.
- `--json` on most commands emits raw payloads for scripting; `--plain` emits
  one bare asset per line.

## API coverage

Every read endpoint of the Hacker API is wired: programs, structured scopes
(+ `updated_at__gt`/`id__gt`/`created_at__gt` filters), weaknesses (with
`external_id` for `cwe-NNN` lookups), scope exclusions, hacktivity (Lucene
`queryString`, with the irregular >50-row paging handled), own reports, single
report (with severity, activities, bounties, attachments, summaries), report
intents + attachments, payments balance/earnings/payouts.

Writes are wired too, conservatively: report-intent create/message/attach/
submit/delete and direct `POST /v1/hackers/reports` — always behind explicit
confirmation, dry-run by default, no-retry on sends, `outcome:
created|unknown` receipts next to report files.
