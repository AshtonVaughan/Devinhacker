# Devinhacker

An autonomous, evidence-only bug-bounty hunting harness that installs itself
into a fresh Devin cloud session (SWE-2.1 Max). The repo **is** the system:
doctrine, protocols, playbooks, tooling. You point a session at it and type one
command.

## Quickstart

**One-time setup (5 minutes):**

1. **The state repo already exists**: `AshtonVaughan/DevinHackerFindings`
   (private). Everything sessions produce — engagement scope, surface maps,
   trees, ledgers, captures, repros, findings, report drafts — lives there.
   `STATE_REPO` defaults to it; no setup needed unless you fork the system.
2. **In your Devin org, create secrets** (Settings → Secrets). These are
   injected into sessions as environment variables:

   | Secret name | Value | Required |
   |---|---|---|
   | `H1X_USER` | HackerOne API identifier (hackerone.com → Settings → API) | yes |
   | `H1X_TOKEN` | HackerOne API token | yes |
   | `GH_TOKEN` | GitHub PAT with push access to `DevinHackerFindings` | yes |
   | `DEVIN_PAT` | *Optional, unused by default* — sessions respawn via the Devin MCP (native session spawning); only set this if MCP spawning proves unavailable | optional |
   | `DEVIN_ORG_ID` | *Optional* — only needed alongside `DEVIN_PAT` | optional |
   | `OWNER_EMAIL` | Your email — receives VERIFIED findings alerts + pause requests via the connected Gmail MCP | recommended |

   Both accounts already have the **Gmail MCP connected** — sessions use it to
   email findings alerts and pause requests (see `protocol/EMAIL.md`). When a
   session emails you `PAUSE-REQUEST`, reply `continue` to keep it hunting.

   > ⚠️ **Rotate your H1 token if you ever committed it anywhere public** —
   > earlier versions of this repo had it in `deploy/`. It's in git history;
   > generate a fresh one at hackerone.com → Settings → API.

3. **Start a Devin cloud session** (SWE-2.1 Max, Ubuntu VM) with this repo
   connected — or just tell it to clone
   `https://github.com/AshtonVaughan/Devinhacker`.

4. Type:

   ```
   setup <hackerone-program-handle>
   ```

   That's it. The session installs its tooling, pulls the program's real scope
   and policy via `h1x`, scaffolds the engagement workspace, and starts hunting.

## Running a fleet

You have 8 concurrent sessions (2 accounts × 4). Point several at one program
or spread across programs. Roles:

```
setup acme              # hunter — the default
setup acme as verifier  # verification lane — re-executes candidate findings
resume acme             # continue after rotation
```

Sessions coordinate through the state repo automatically (see
`protocol/FLEET.md`). A useful steady state per program: **2 hunters + 1
verifier**. Findings reach you only after a verifier re-executes them in a
fresh session — that's the hallucination firewall.

## How it survives the context-compaction glitch

Sessions self-monitor and **rotate before they die**: at the threshold the
session flushes all state to the state repo, spawns a successor session (via
the Devin API using `DEVIN_PAT`) with the command `resume <slug>`, and stops.
If `DEVIN_PAT` is absent it instead prints you a one-line instruction to paste
into a new session. Details: `protocol/ROTATION.md`.

## The contract with you

- The system **never submits** reports. It produces triager-ready drafts in
  `reports/<slug>/` inside the state repo. You review, you submit.
- Every finding it shows you carries executed evidence — a repro script and its
  captured output. No confidence claims, no "appears vulnerable".
- It stays inside scope mechanically, rate-limits itself, and halts on the
  fence conditions in `doctrine/FENCE.md`. Real-user data sighting = immediate
  stop on that thread.

## Layout

```
AGENTS.md            — the operating contract every session reads first
BOOTSTRAP.md         — setup/resume/verifier runbook
doctrine/            — BRAIN (how hunting works), FENCE (authorization envelope)
protocol/            — STATE, EVIDENCE, ROTATION, FLEET
playbooks/           — RECON + per-class technique cards with oracle definitions
tools/h1x.md         — platform CLI reference
scripts/             — setup.sh, checkpoint.sh, ledger.py, respawn.sh
templates/           — engagement file templates
vendor/h1x/          — vendored h1x CLI source (not on PyPI — installed from here)
```
