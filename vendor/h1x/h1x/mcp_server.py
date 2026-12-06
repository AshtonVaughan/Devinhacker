"""h1x MCP server — exposes the local HackerOne cache as MCP tools.

Run:  h1x mcp            (stdio transport)
Register with any MCP client, e.g.:
  { "h1x": { "command": "h1x", "args": ["mcp"] } }

All tools read the local SQLite cache (run `h1x sync --deep` to fill it).
No API credentials are touched by the server — it never hits the network.
"""

from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from .db import DB

mcp = FastMCP(
    "h1x",
    instructions=(
        "Local cache of HackerOne program data: 600+ programs, ~40k scope "
        "assets with bounty eligibility, weakness policies, reward exclusions, "
        "and scope-change diffs. Use these tools to pick targets, enumerate "
        "attack surface, and check what is in/out of scope."
    ),
)


def _rows(fn) -> str:
    db = DB()
    try:
        return json.dumps(fn(db), indent=2, default=str)
    finally:
        db.close()


@mcp.tool()
def h1_stats() -> str:
    """Cache overview: program/scope/event counts and asset-type breakdown."""
    return _rows(lambda db: db.stats())


@mcp.tool()
def h1_programs(search: str | None = None, bounty: bool = False,
                submitted: bool = False, bookmarked: bool = False,
                sort: str = "name", limit: int = 50) -> str:
    """List cached programs. sort: name|subs|earned|new|scopes.
    bounty=True → only bounty-paying. submitted → programs you reported to."""
    return _rows(lambda db: db.list_programs(
        search=search, bounty=bounty or None, submitted=submitted or None,
        bookmarked=bookmarked or None, sort=sort, limit=limit))


@mcp.tool()
def h1_program(handle: str) -> str:
    """Everything cached about one program: attrs, policy, per-user stats.
    Combine with h1_scopes + h1_weaknesses + h1_exclusions for the full brief."""
    db = DB()
    try:
        row = db.get_program(handle)
        if not row:
            return json.dumps({"error": f"program '{handle}' not in cache — run h1x sync"})
        return json.dumps({**{k: v for k, v in row.items() if k != "raw"},
                           "weaknesses": db.get_weaknesses(handle),
                           "exclusions": db.get_exclusions(handle)},
                          indent=2, default=str)
    finally:
        db.close()


@mcp.tool()
def h1_scopes(handle: str, bounty_only: bool = False, in_scope_only: bool = False,
              asset_type: str | None = None) -> str:
    """Structured scopes for a program. asset_type: URL|WILDCARD|DOMAIN|CIDR|
    SOURCE_CODE|HARDWARE|GOOGLE_PLAY_APP_ID|APPLE_STORE_APP_ID|OTHER|AI_MODEL…"""
    return _rows(lambda db: db.get_scopes(handle, bounty_only, in_scope_only, asset_type))


@mcp.tool()
def h1_assets(bounty_only: bool = False, asset_type: str | None = None,
              search: str | None = None, in_scope: bool | None = None) -> str:
    """Every scope asset across ALL programs — the global attack surface."""
    return _rows(lambda db: db.all_assets(bounty_only, asset_type, search, in_scope))


@mcp.tool()
def h1_changes(handle: str | None = None, event: str | None = None,
               since: str | None = None, limit: int = 50) -> str:
    """Scope diff events between syncs: added/removed/changed assets.
    event: 'added'|'removed'|'changed'. since: ISO timestamp."""
    return _rows(lambda db: db.scope_events(handle, limit, event, since))


@mcp.tool()
def h1_fresh(days: int = 90, limit: int = 25) -> str:
    """Programs that added in-scope assets in the last N days — least-tested surface."""
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    def q(db):
        return [dict(r) for r in db.con.execute(
            "SELECT s.handle, COUNT(*) AS new_assets, p.name, p.offers_bounties,"
            " p.started_accepting_at, p.fast_payments FROM structured_scopes s"
            " JOIN programs p ON p.handle = s.handle"
            " WHERE s.created_at >= ? AND s.eligible_for_submission = 1"
            " AND p.offers_bounties = 1 GROUP BY s.handle"
            " ORDER BY new_assets DESC LIMIT ?", (cutoff, limit))]
    return _rows(q)


@mcp.tool()
def h1_hunt(limit: int = 10) -> str:
    """Rank bounty programs for low/medium payout volume: published bounty-table
    rates × bounty-eligible asset count × weakness coverage × flags."""
    from .score import score_program
    db = DB()
    try:
        out = []
        for p in db.hunt_candidates():
            s = score_program(p, p["bounty_assets"], db.weakness_names(p["handle"]))
            out.append({**s, "handle": p["handle"], "name": p["name"],
                        "your_reports": p.get("user_reports")})
        out.sort(key=lambda x: -x["score"])
        return json.dumps(out[:limit], indent=2, default=str)
    finally:
        db.close()


@mcp.tool()
def h1_search(term: str) -> str:
    """Search program names/handles and scope asset identifiers."""
    return _rows(lambda db: db.search(term))


@mcp.tool()
def h1_weaknesses(handle: str) -> str:
    """Weakness classes a program accepts (CWE-style list)."""
    return _rows(lambda db: db.get_weaknesses(handle))


@mcp.tool()
def h1_exclusions(handle: str) -> str:
    """Report categories excluded from rewards for a program."""
    return _rows(lambda db: db.get_exclusions(handle))


# ---- draft tools (write to report intents only — never submit) -------------
# Drafts are harmless: they sit as intents until a human runs `h1x draft-submit`.
# Submission is deliberately NOT exposed over MCP.


def _client_call(fn) -> str:
    from .api import get_client
    try:
        with get_client() as c:
            return json.dumps(fn(c), indent=2, default=str)
    except SystemExit as e:
        return json.dumps({"error": str(e)})
    except Exception as e:
        return json.dumps({"error": f"{type(e).__name__}: {e}"})


@mcp.tool()
def h1_drafts() -> str:
    """List draft reports (report intents) with assistant-pipeline status."""
    return _client_call(lambda c: list(c.report_intents()))


@mcp.tool()
def h1_draft(intent_id: str) -> str:
    """Get one draft incl. AI metadata (bug_class, vulnerable_url/param) and job status."""
    return _client_call(lambda c: c.report_intent(intent_id))


@mcp.tool()
def h1_draft_create(team_handle: str, description: str) -> str:
    """Create a draft report for a program (markdown description: summary, steps,
    impact, references). Only creates a DRAFT — submission is a separate human step.
    The program must have HackerOne Report Assistant enabled."""
    return _client_call(lambda c: c.create_intent(team_handle, description))


@mcp.tool()
def h1_draft_update(intent_id: str, description: str) -> str:
    """Replace a draft's description (full markdown body)."""
    return _client_call(lambda c: c.update_intent(intent_id, description))


@mcp.tool()
def h1_draft_attach(intent_id: str, file_paths: list[str]) -> str:
    """Upload local files as attachments on a draft (PoC scripts, screenshots, logs)."""
    from pathlib import Path
    paths = [Path(p).expanduser() for p in file_paths]
    missing = [str(p) for p in paths if not p.is_file()]
    if missing:
        return json.dumps({"error": f"files not found: {missing}"})
    return _client_call(lambda c: c.upload_intent_attachments(intent_id, paths))


@mcp.tool()
def h1_check_submission(handle: str, weakness: str | None = None,
                        scope: str | None = None, title: str = "",
                        description: str = "") -> str:
    """Pre-flight a report BEFORE drafting/submitting (cache-only, instant).
    weakness accepts an id or fuzzy name; scope accepts an id or asset identifier.
    Returns blockers (out-of-scope, unknown scope), warnings (non-bounty asset,
    exclusion overlap, unlisted weakness) and resolved ids for the API call."""
    from . import submission
    def q(db):
        return submission.preflight(db, handle, weakness=weakness, scope=scope,
                                    title=title, description=description)
    return _rows(q)


def main():
    mcp.run()


if __name__ == "__main__":
    main()
