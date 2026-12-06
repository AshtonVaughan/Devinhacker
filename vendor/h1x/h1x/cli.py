"""h1x — the most detailed HackerOne program browser in the world."""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import typer
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn, TaskProgressColumn

from .api import ApiError, get_client, save_credentials, load_credentials
from .db import DB, DB_FILE, now as db_now
from . import display as dp

app = typer.Typer(
    name="h1x",
    help="Extreme-detail HackerOne program browser with local cache and scope-diffing.",
    no_args_is_help=True,
)


def _db() -> DB:
    return DB()


def _fail(msg: str):
    dp.console.print(f"[red]{msg}[/]")
    raise typer.Exit(1)


# ---------------------------------------------------------------------------

@app.command()
def auth(
    identifier: str = typer.Option(None, "--user", "-u", help="API identifier"),
    token: str = typer.Option(None, "--token", "-t", help="API token"),
):
    """Save your HackerOne API credentials (hackerone.com → Settings → API)."""
    identifier = identifier or typer.prompt("API identifier")
    token = token or typer.prompt("API token", hide_input=True)
    from .api import H1Client
    try:
        with H1Client(identifier, token) as c:
            c.auth_check()
    except ApiError as e:
        _fail(f"Auth check failed: {e}")
        return
    path = save_credentials(identifier, token)
    dp.console.print(f"[green]✓[/] Credentials valid. Saved to {path} (chmod 600).")


@app.command()
def me():
    """Show your account: balance, report stats, payouts, profile stats."""
    creds = load_credentials()
    with get_client() as c:
        try:
            balance = c.balance()
        except ApiError:
            balance = {}
        reports = []
        for i, r in enumerate(c.my_reports()):
            reports.append(r)
            if i >= 99:
                break
        try:
            payouts = [next(iter(c.my_payouts()), {})]
        except ApiError:
            payouts = []
        profile = {}
        if reports:
            try:
                d = c.report(reports[0]["id"])
                rep = ((d.get("relationships") or {}).get("reporter") or {}).get("data") or {}
                profile = rep.get("attributes") or {}
            except ApiError:
                pass
    dp.console.print(dp.me_panel(creds[0] if creds else "?", balance, reports,
                                 payouts, profile))


@app.command()
def sync(
    deep: bool = typer.Option(False, "--deep", "-d", help="Fetch scopes+weaknesses for every program"),
    program: str = typer.Option(None, "--program", "-p", help="Deep-sync a single program handle"),
    full: bool = typer.Option(False, "--full", help="Full re-fetch (catches removed assets); default is incremental"),
    workers: int = typer.Option(6, "--workers", "-w", help="Parallel fetch workers"),
):
    """Fetch programs into the local cache. --deep also grabs scopes (incremental by default)."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    db = _db()
    sid = db.begin_sync("deep" if (deep or program) else "programs")
    n_prog = n_scope = n_events = 0
    new_events = []
    try:
        with get_client() as c:
            if program:
                try:
                    objs = [c.program(program)]
                except ApiError as e:
                    _fail(str(e)); return
                db.upsert_program(objs[0])
                n_prog += 1
                pairs = [(program, objs[0].get("id"))]
            else:
                with Progress(SpinnerColumn(), TextColumn("{task.description}")) as p:
                    p.add_task("Fetching programs…", total=None)
                    objs = list(c.programs())
                for o in objs:
                    db.upsert_program(o)
                    n_prog += 1
                pairs = [(((o.get("attributes") or {}).get("handle")), o.get("id"))
                         for o in objs] if deep else []
            if pairs:
                def fetch(job):
                    h, pid, since = job
                    def safe(fn):
                        try:
                            return fn()
                        except ApiError:
                            return []
                    params = {"filter[updated_at__gt]": since} if since else None
                    # incremental: 1 call (scopes). weaknesses/exclusions only on
                    # first sync of a program or --full (they change rarely).
                    aux = since is None
                    return (safe(lambda: list(c.structured_scopes(h, params))),
                            safe(lambda: c.weaknesses(h)) if aux else [],
                            safe(lambda: c.scope_exclusions(h)) if aux else [],
                            since is not None)
                jobs = []
                for h, pid in pairs:
                    ts = None if full else db.get_kv(f"scope_ts:{h}")
                    jobs.append((h, pid, ts))
                with Progress(SpinnerColumn(), TextColumn("{task.description}"),
                              BarColumn(), TaskProgressColumn()) as p:
                    task = p.add_task("Fetching scopes…", total=len(jobs))
                    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
                        futs = {pool.submit(fetch, j): j for j in jobs}
                        for fut in as_completed(futs):
                            h, pid, since = futs[fut]
                            try:
                                scopes, w, ex, merged = fut.result()
                            except Exception:
                                p.advance(task); continue
                            if w:
                                db.upsert_weaknesses(h, pid, w)
                            if not merged:
                                db.upsert_exclusions(h, pid, ex)
                            ev = db.upsert_scopes(h, pid, scopes, merge=merged)
                            db.set_kv(f"scope_ts:{h}", db_now())
                            db.commit()  # per-program so readers aren't blocked
                            n_events += len(ev)
                            n_scope += len(scopes)
                            p.advance(task)
                            p.update(task, description=f"scopes [dim]{h}[/] ({len(scopes)})")
            db.end_sync(sid, n_prog, n_scope)
            db.commit()
            last = db.last_sync()
            new_events = db.scope_events(since=last["started_at"], limit=200) if last else []
    finally:
        db.close()
    if new_events:
        adds = sum(1 for e in new_events if e["event"] == "added")
        rems = sum(1 for e in new_events if e["event"] == "removed")
        chgs = sum(1 for e in new_events if e["event"] == "changed")
        dp.console.print(f"\n[green]✓[/] Synced {n_prog} programs, {n_scope} scope items — "
                         f"[green]+{adds}[/] [red]-{rems}[/] [yellow]~{chgs}[/]")
        shown = new_events[:30]
        dp.console.print(dp.events_table(shown))
        if len(new_events) > 30:
            dp.console.print(f"[dim]… {len(new_events) - 30} more — `h1x changes`[/]")
    else:
        dp.console.print(f"[green]✓[/] Synced {n_prog} programs, {n_scope} scope items.")


@app.command()
def programs(
    search: str = typer.Option(None, "--search", "-s"),
    bounty: bool = typer.Option(False, "--bounty", "-b", help="Only bounty-paying programs"),
    swag: bool = typer.Option(False, "--swag"),
    managed: bool = typer.Option(False, "--managed", "-m"),
    bookmarked: bool = typer.Option(False, "--bookmarked", help="Only bookmarked programs"),
    submitted: bool = typer.Option(False, "--submitted", help="Programs you've reported to"),
    state: str = typer.Option(None, "--state"),
    sort: str = typer.Option("name", "--sort", help="name|subs|earned|new|scopes"),
    limit: int = typer.Option(None, "--limit", "-n"),
    live: bool = typer.Option(False, "--live", help="Bypass cache, query API directly"),
    json_out: bool = typer.Option(False, "--json"),
):
    """List programs from the cache (run `h1x sync` first)."""
    if live:
        with get_client() as c:
            objs = list(c.programs())
        if json_out:
            typer.echo(json.dumps(objs, indent=2)); return
        db = _db()
        for o in objs:
            db.upsert_program(o)
        db.commit()
        rows = db.list_programs(search, bounty or None, swag or None, managed or None,
                                state, sort, limit, bookmarked or None, submitted or None)
        db.close()
    else:
        db = _db()
        rows = db.list_programs(search, bounty or None, swag or None, managed or None,
                                state, sort, limit, bookmarked or None, submitted or None)
        db.close()
        if json_out:
            typer.echo(json.dumps(rows, indent=2)); return
    if not rows:
        _fail("No cached programs — run `h1x sync` first.")
    dp.console.print(dp.program_table(rows))
    dp.console.print(f"[dim]{len(rows)} program(s)[/]")


@app.command()
def program(
    handle: str,
    cached: bool = typer.Option(False, "--cached", help="Render from cache only (no API calls)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Full detail for one program: stats, response targets, scopes, policy, weaknesses."""
    db = _db()
    try:
        if cached:
            row = db.get_program(handle)
            if not row:
                _fail(f"'{handle}' not in cache — run `h1x sync`.")
        else:
            with get_client() as c:
                try:
                    obj = c.program(handle)
                except ApiError as e:
                    if e.status == 404:
                        row0 = db.get_program(handle)
                        if row0:
                            try:
                                obj = c.program(row0["id"])
                            except ApiError as e2:
                                _fail(str(e2)); return
                        else:
                            _fail(f"Program '{handle}' not found."); return
                    else:
                        _fail(str(e)); return
                if json_out:
                    typer.echo(json.dumps(obj, indent=2)); return
                db.upsert_program(obj)
                pid = obj.get("id")
                try:
                    scopes = list(c.structured_scopes(handle))
                except ApiError:
                    scopes = []
                w = c.weaknesses(handle)
                if w:
                    db.upsert_weaknesses(handle, pid, w)
                db.upsert_exclusions(handle, pid, c.scope_exclusions(handle))
                db.upsert_scopes(handle, pid, scopes)
                db.set_kv(f"scope_ts:{handle}", db_now())
                db.commit()
                row = db.get_program(handle)
        scopes = db.get_scopes(handle)
        weaknesses = db.get_weaknesses(handle)
        excl = db.get_exclusions(handle)
        if json_out:
            typer.echo(json.dumps(
                {"program": {k: v for k, v in row.items() if k != "raw"},
                 "scopes": scopes, "weaknesses": weaknesses, "exclusions": excl},
                indent=2, default=str))
            return
        dp.console.print(dp.program_detail(row, scopes, weaknesses, excl))
    finally:
        db.close()


@app.command()
def scope(
    handle: str,
    bounty: bool = typer.Option(False, "--bounty", "-b"),
    in_scope: bool = typer.Option(False, "--in", help="Only eligible-for-submission assets"),
    asset_type: str = typer.Option(None, "--type", "-t", help="DOMAIN, URL, CIDR, HARDWARE, WILDCARD…"),
    refresh: bool = typer.Option(False, "--refresh", "-r", help="Pull fresh scopes from API first"),
    since: str = typer.Option(None, "--since", help="Only scopes updated after ISO date (e.g. 2026-01-01)"),
    plain: bool = typer.Option(False, "--plain", help="Bare asset list, one per line — pipe to recon tools"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Show structured scopes for a program."""
    db = _db()
    try:
        if refresh or since:
            with get_client() as c:
                pid = (db.get_program(handle) or {}).get("id", handle)
                params = {"filter[updated_at__gt]": since} if since else None
                scopes = list(c.structured_scopes(handle, params))
                ev = db.upsert_scopes(handle, pid, scopes, merge=bool(since))
                if not since:
                    db.set_kv(f"scope_ts:{handle}", db_now())
                db.commit()
                if ev:
                    dp.console.print(f"[yellow]{len(ev)} scope change(s) recorded[/]")
        rows = db.get_scopes(handle, bounty, in_scope, asset_type)
        if json_out:
            typer.echo(json.dumps(rows, indent=2)); return
        if plain:
            typer.echo("\n".join(dict.fromkeys(r["asset_identifier"] for r in rows)))
            return
        if not rows:
            _fail(f"No scopes cached for '{handle}' — try `h1x scope {handle} -r` or `h1x sync -d`.")
        dp.console.print(dp.scope_table(rows, f"{handle} scopes ({len(rows)})"))
    finally:
        db.close()


@app.command()
def assets(
    bounty: bool = typer.Option(False, "--bounty", "-b", help="Only bounty-eligible assets"),
    in_scope: bool = typer.Option(False, "--in", help="Only submission-eligible assets"),
    out_scope: bool = typer.Option(False, "--out", help="Only OUT-of-scope assets"),
    asset_type: str = typer.Option(None, "--type", "-t"),
    search: str = typer.Option(None, "--search", "-s"),
    plain: bool = typer.Option(False, "--plain", help="Bare asset list, one per line"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Every in-scope asset across ALL cached programs — your global attack surface."""
    db = _db()
    try:
        inv = None
        if in_scope:
            inv = True
        elif out_scope:
            inv = False
        rows = db.all_assets(bounty, asset_type, search, in_scope=inv)
        if json_out:
            typer.echo(json.dumps(rows, indent=2)); return
        if plain:
            typer.echo("\n".join(dict.fromkeys(r["asset_identifier"] for r in rows)))
            return
        if not rows:
            _fail("No cached scopes — run `h1x sync --deep` first.")
        dp.console.print(dp.scope_table(rows, f"All assets ({len(rows)})", show_program=True))
    finally:
        db.close()


@app.command()
def search(term: str):
    """Search cached programs and scope assets."""
    db = _db()
    try:
        res = db.search(term)
        if res["programs"]:
            dp.console.print(dp.program_table(res["programs"]))
        if res["scopes"]:
            dp.console.print(dp.scope_table(res["scopes"], f"Matching assets ({len(res['scopes'])})"))
        if not res["programs"] and not res["scopes"]:
            dp.console.print("[dim]No matches.[/]")
    finally:
        db.close()


@app.command()
def changes(
    handle: str = typer.Argument(None, help="Program handle (omit for all programs)"),
    limit: int = typer.Option(50, "--limit", "-n"),
    event: str = typer.Option(None, "--event", "-e", help="added|removed|changed"),
    since: str = typer.Option(None, "--since", help="ISO date — events detected after this"),
):
    """Scope changes detected between syncs — new assets, removals, edits."""
    db = _db()
    try:
        rows = db.scope_events(handle, limit, event, since)
        if not rows:
            dp.console.print("[dim]No changes recorded yet — sync scopes twice to see diffs.[/]")
            return
        dp.console.print(dp.events_table(rows))
    finally:
        db.close()


@app.command()
def hacktivity(
    limit: int = typer.Option(25, "--limit", "-n"),
    query: str = typer.Option(None, "--query", "-q",
                              help="Lucene query, e.g. 'severity_rating:critical AND team:gitlab'"),
    sort: str = typer.Option(None, "--sort", help="e.g. -disclosed_at, total_awarded_amount"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Public hacktivity feed — supports full Lucene filtering."""
    params = {}
    if query:
        params["queryString"] = query
    if sort:
        params["sort"] = sort
    with get_client() as c:
        items = []
        for it in c.hacktivity(params):
            items.append(it)
            if len(items) >= limit:
                break
    if json_out:
        typer.echo(json.dumps(items, indent=2)); return
    dp.console.print(dp.hacktivity_table(items))


@app.command()
def reports(
    limit: int = typer.Option(25, "--limit", "-n"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Your own submitted reports."""
    with get_client() as c:
        items = []
        for it in c.my_reports():
            items.append(it)
            if len(items) >= limit:
                break
    if json_out:
        typer.echo(json.dumps(items, indent=2)); return
    t = dp.Table(title="Your reports", header_style="bold cyan", box=None, pad_edge=False)
    for col in ("id", "title", "state", "severity", "bounty", "program"):
        t.add_column(col, overflow="fold" if col == "title" else "ellipsis")
    for it in items:
        a = it.get("attributes") or {}
        rel = (it.get("relationships") or {}).get("program", {}).get("data", {}) or {}
        t.add_row(str(it.get("id")), str(a.get("title") or "—")[:80],
                  str(a.get("state") or "—"), str(a.get("severity_rating") or "—"),
                  str(a.get("total_awarded_amount") or "—"),
                  str((rel.get("attributes") or {}).get("handle") or "—"))
    dp.console.print(t)


@app.command()
def report(
    report_id: int,
    json_out: bool = typer.Option(False, "--json"),
):
    """Fetch a single report by ID in full detail."""
    with get_client() as c:
        try:
            d = c.report(report_id)
        except ApiError as e:
            _fail(str(e)); return
    if json_out:
        typer.echo(json.dumps(d, indent=2)); return
    dp.console.print(dp.report_detail(d))


@app.command()
def drafts(
    limit: int = typer.Option(50, "--limit", "-n"),
    json_out: bool = typer.Option(False, "--json"),
):
    """List your draft reports (report intents)."""
    with get_client() as c:
        items = []
        for it in c.report_intents():
            items.append(it)
            if len(items) >= limit:
                break
    if json_out:
        typer.echo(json.dumps(items, indent=2)); return
    if not items:
        dp.console.print("[dim]No drafts.[/]"); return
    dp.console.print(dp.draft_table(items))


@app.command()
def draft(
    intent_id: str,
    json_out: bool = typer.Option(False, "--json"),
):
    """Full detail for one draft report."""
    with get_client() as c:
        try:
            d = c.report_intent(intent_id)
        except ApiError as e:
            _fail(str(e)); return
        if json_out:
            typer.echo(json.dumps(d, indent=2)); return
        a = d.get("attributes") or {}
        rel = d.get("relationships") or {}
        g = dp.Table.grid(padding=(0, 3))
        g.add_column(style="bold dim"); g.add_column()
        g.add_row("id", str(d.get("id")))
        g.add_row("title", str(a.get("title") or "—"))
        g.add_row("state", str(a.get("state") or "—"))
        prog = (rel.get("program") or {}).get("data") or {}
        g.add_row("program", str((prog.get("attributes") or {}).get("handle") or prog.get("id") or "—"))
        g.add_row("description", str(a.get("description") or "—")[:500])
        atts = (rel.get("attachments") or {}).get("data") or []
        g.add_row("attachments", str(len(atts)))
        dp.console.print(dp.Panel(g, title="[bold]Draft report[/]", border_style="cyan"))
        try:
            att_rows = list(c.report_intent_attachments(intent_id))
        except ApiError:
            att_rows = []
        if att_rows:
            t = dp.Table(show_lines=False)
            t.add_column("id", style="bold"); t.add_column("file"); t.add_column("size", justify="right")
            for at in att_rows:
                aa = at.get("attributes") or {}
                t.add_row(str(at.get("id")), str(aa.get("file_name")),
                          f"{int(aa.get('file_size') or 0)/1024:.0f}K")
            dp.console.print(dp.Panel(t, title="Attachments (id for draft-detach)", border_style="dim"))
        meta = a.get("metadata") or {}
        if meta:
            dp.console.print(dp.Panel(dp.Markdown("```json\n" + json.dumps(meta, indent=2) + "\n```"),
                                      title="Metadata", border_style="dim"))
        jobs = a.get("job_status_by_type") or {}
        if jobs:
            dp.console.print(dp.Panel(dp.Markdown("```json\n" + json.dumps(jobs, indent=2) + "\n```"),
                                      title="Job status", border_style="dim"))


def _read_body(text: str | None, file: Path | None) -> str:
    if file:
        return file.read_text() if str(file) != "-" else sys.stdin.read()
    if text:
        return text
    _fail("provide text or a file (-f FILE, or -f - for stdin)")
    return ""


@app.command()
def draft_create(
    program: str = typer.Option(..., "--program", "-p", help="team handle"),
    desc: str = typer.Option(None, "--desc", "-d", help="inline description text"),
    file: Path = typer.Option(None, "--file", "-f", help="markdown file with the report details (- for stdin)"),
    finding: Path = typer.Option(None, "--finding", help="finding JSON — builds the report body + attaches the PoC"),
    attach: list[Path] = typer.Option(None, "--attach", "-a", help="files to attach after creating"),
    weakness: str = typer.Option(None, "--weakness", "-w", help="weakness id or name — context note added"),
    scope: str = typer.Option(None, "--scope", "-s", help="asset identifier or scope id — context note added"),
    preflight_check: bool = typer.Option(True, "--preflight/--no-preflight"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Create a draft report (report intent). Program must have Report Assistant on.

    With --finding, builds the markdown body from the finding and uploads its
    PoC script as an attachment automatically.
    """
    from . import submission
    poc: Path | None = None
    if finding:
        f = submission.load_finding(finding)
        weakness = weakness or f.get("weakness_id") or f.get("vuln_class")
        scope = scope or f.get("structured_scope_id") or f.get("asset")
        if not (desc or file):
            body = submission.build_report_body(f)
            if f.get("severity"):
                body = f"**Severity (self-assessed): {f['severity']}**\n\n" + body
            desc = body
        if f.get("poc_script") and Path(f["poc_script"]).exists():
            poc = Path(f["poc_script"])
    description = _read_body(desc, file)
    if preflight_check:
        db = _db()
        try:
            verdict = submission.preflight(db, program, weakness=weakness, scope=scope,
                                           title=(submission.load_finding(finding) or {}).get("title", "")
                                           if finding else "", description=description)
        finally:
            db.close()
        if json_out:
            if not verdict.get("ok"):
                typer.echo(json.dumps({"error": "preflight_blocked", "verdict": verdict}))
                return
        else:
            _render_preflight(verdict)
            if not verdict.get("ok"):
                _fail("preflight has blockers — refusing to create the draft.")
        wname = (verdict.get("weakness") or {}).get("name")
        sident = (verdict.get("scope") or {}).get("asset_identifier")
        ctx = [x for x in [
            f"weakness: {wname}" if wname else "",
            f"asset: {sident}" if sident else ""] if x]
        if ctx:
            description += "\n\n---\n*Context: " + " · ".join(ctx) + "*"
    with get_client() as c:
        try:
            d = c.create_intent(program, description)
        except ApiError as e:
            _fail(str(e)); return
        iid = (d.get("data") or {}).get("id")
        uploads = [p for p in ([poc] if poc else []) + list(attach or []) if p]
        if uploads and iid:
            try:
                c.upload_intent_attachments(iid, uploads)
            except ApiError as e:
                dp.console.print(f"[yellow]attachment upload failed: {e}[/]")
    if json_out:
        typer.echo(json.dumps(d, indent=2)); return
    dp.console.print(f"[green]Draft created[/] — id [bold]{iid}[/] "
                     f"({len(uploads)} attachment(s)). "
                     f"Watch the assistant pipeline: `h1x draft-watch {iid}`")


@app.command()
def draft_say(
    intent_id: str,
    desc: str = typer.Option(None, "--desc", "-d"),
    file: Path = typer.Option(None, "--file", "-f"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Send a chat message to the assistant on this draft.

    NOTE (verified live): PATCH does NOT edit the draft text — it adds a message
    to the Report Assistant conversation. The assistant's reply is only visible
    in the web UI."""
    description = _read_body(desc, file)
    with get_client() as c:
        try:
            d = c.update_intent(intent_id, description)
        except ApiError as e:
            _fail(str(e)); return
    if json_out:
        typer.echo(json.dumps(d, indent=2)); return
    dp.console.print(f"[green]Sent {len(description)} chars to the assistant on {intent_id}[/] "
                     "(a chat message — the original text is not edited)")


# Backwards-compat alias: `draft_update` == `draft_say` (PATCH is a message).
draft_update = app.command(name="draft-update", hidden=True)(draft_say)


@app.command()
def draft_attach(
    intent_id: str,
    files: list[Path] = typer.Argument(..., help="files to upload as draft attachments"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Upload attachment(s) to a draft."""
    for f in files:
        if not f.is_file():
            _fail(f"not a file: {f}")
    with get_client() as c:
        try:
            d = c.upload_intent_attachments(intent_id, files)
        except ApiError as e:
            _fail(str(e)); return
    if json_out:
        typer.echo(json.dumps(d, indent=2)); return
    dp.console.print(f"[green]Uploaded {len(files)} attachment(s) to draft {intent_id}.[/]")


@app.command()
def draft_detach(
    intent_id: str,
    attachment_id: str = typer.Argument(..., help="attachment id (from `h1x draft ID`)"),
    yes: bool = typer.Option(False, "--yes", "-y"),
):
    """Remove an attachment from a draft."""
    if not yes and not typer.confirm(f"Delete attachment {attachment_id} from draft {intent_id}?"):
        raise typer.Abort()
    with get_client() as c:
        try:
            c.delete_intent_attachment(intent_id, attachment_id)
        except ApiError as e:
            _fail(str(e)); return
    dp.console.print("[green]Attachment removed.[/]")


@app.command()
def draft_submit(
    intent_id: str,
    yes: bool = typer.Option(False, "--yes", "-y"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Submit a ready draft as a real report — irreversible."""
    with get_client() as c:
        try:
            d = c.report_intent(intent_id)
        except ApiError as e:
            _fail(str(e)); return
        a = d.get("attributes") or {}
        state = a.get("state")
        if state != "ready_to_submit":
            dp.console.print(f"[yellow]Draft {intent_id} is '{state}', not ready_to_submit.[/] "
                             "The assistant pipeline may still be running — poll `h1x draft`.")
        meta = a.get("metadata") or {}
        sel = meta.get("selected_weakness") or {}
        if "fallback" in str(sel.get("selection_reasoning", "")).lower():
            dp.console.print("[yellow]warn: assistant picked its weakness as a FALLBACK — "
                             "check Vulnerability type in the web UI before filing[/]")
        dp.console.print(dp.Panel(
            (a.get("description") or "")[:1200],
            title="Assistant-rewritten text (this is what gets filed — may differ from what you sent)",
            border_style="dim"))
        if not yes and not typer.confirm(
                f"SUBMIT draft {intent_id} ({a.get('title')!r}) as a real report? This is public action."):
            raise typer.Abort()
        try:
            out = c.submit_intent(intent_id)
        except ApiError as e:
            _fail(str(e)); return
    if json_out:
        typer.echo(json.dumps(out, indent=2)); return
    dp.console.print(f"[bold green]Submitted.[/] Draft {intent_id} → state "
                     f"{((out.get('data') or {}).get('attributes') or {}).get('state')}.")


@app.command()
def draft_rm(
    intent_id: str,
    yes: bool = typer.Option(False, "--yes", "-y"),
):
    """Delete a draft — irreversible."""
    if not yes and not typer.confirm(f"DELETE draft {intent_id}?"):
        raise typer.Abort()
    with get_client() as c:
        try:
            c.delete_intent(intent_id)
        except ApiError as e:
            _fail(str(e)); return
    dp.console.print(f"[green]Draft {intent_id} deleted.[/]")


@app.command()
def draft_watch(
    intent_id: str,
    timeout_s: int = typer.Option(300, "--timeout", help="max seconds to poll"),
    interval: int = typer.Option(10, "--interval", help="seconds between polls"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Poll a draft until the assistant pipeline finishes (ready_to_submit)."""
    import time as _time
    deadline = _time.monotonic() + timeout_s
    with get_client() as c:
        while True:
            try:
                d = c.report_intent(intent_id)
            except ApiError as e:
                _fail(str(e)); return
            a = d.get("attributes") or {}
            state = a.get("state")
            jobs = a.get("job_status_by_type") or {}
            running = [k for k, v in jobs.items() if v in ("pending", "running", "enqueued")]
            if json_out:
                typer.echo(json.dumps(d, indent=2)); return
            if not running or state == "ready_to_submit":
                meta = a.get("metadata") or {}
                dp.console.print(
                    f"[bold green]ready[/] — state {state}. "
                    f"bug_class: {meta.get('bug_class') or '—'} · "
                    f"url: {meta.get('vulnerable_url') or '—'} · "
                    f"param: {meta.get('vulnerable_parameter') or '—'}")
                dp.console.print(f"submit with: [bold]h1x draft-submit {intent_id}[/]")
                return
            pending = ", ".join(running[:4])
            dp.console.print(f"[dim]state {state} — waiting on {pending}…[/]")
            if _time.monotonic() > deadline:
                _fail(f"still {state} after {timeout_s}s — poll later with `h1x draft {intent_id}`")
            _time.sleep(interval)


_SEVERITIES = ("none", "low", "medium", "high", "critical")


def _prepare_from_file(file: Path):
    """Parse + lint + cvss a front-matter report file.
    Returns (meta, body, impact, errors, warns, info)."""
    from . import reportfmt
    meta, body, impact = reportfmt.parse_report(str(file))
    body, cvss_info, cvss_errors, cvss_warns = reportfmt.apply_cvss(meta, body)
    errors, warns = reportfmt.lint(meta, body, impact)
    return meta, body, impact, cvss_errors + errors, cvss_warns + warns, cvss_info


def _write_receipt(path: Path, outcome: str, payload: dict, extra: dict | None = None) -> Path:
    """Audit trail next to the report file: FILE.h1-receipt.json"""
    from datetime import datetime, timezone
    receipt = Path(str(path)).with_suffix("").parent / (Path(str(path)).stem + ".h1-receipt.json")
    doc = {"outcome": outcome, "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "payload": payload, **(extra or {})}
    receipt.write_text(json.dumps(doc, indent=2))
    return receipt


@app.command()
def new(
    file: Path = typer.Argument(..., help="report file to create"),
    program: str = typer.Option(None, "--program", "-p"),
    title: str = typer.Option(None, "--title", "-t"),
    severity: str = typer.Option("medium", "--severity", "--sev"),
    weakness: str = typer.Option("", "--weakness", "-w"),
    scope: str = typer.Option("", "--scope", "-s"),
    force: bool = typer.Option(False, "--force"),
):
    """Write a report template (front-matter + H1 markdown skeleton)."""
    from .reportfmt import TEMPLATE
    if file.exists() and not force:
        _fail(f"{file} exists (pass --force)")
    file.write_text(TEMPLATE.format(
        program=program or "HANDLE",
        title=title or "[Bug class] in [feature/endpoint] leads to [impact]",
        severity=severity, weakness=weakness, scope=scope))
    dp.console.print(f"wrote {file.resolve()}\nfill it in, then: [bold]h1x check {file}[/]")


@app.command()
def cvss(vector: str):
    """Score a CVSS 3.0/3.1 vector → base score + rating."""
    from .reportfmt import cvss_score
    try:
        score, rating, canonical = cvss_score(vector)
    except ValueError as e:
        _fail(str(e)); return
    dp.console.print(f"{canonical}\nscore {score}   rating {rating}")


@app.command()
def check(
    file: Path = typer.Argument(..., help="front-matter report file"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Validate + lint + pre-flight a report file. Read-only — nothing is sent."""
    from . import reportfmt, submission
    try:
        meta, body, impact, errors, warns, info = _prepare_from_file(file)
    except reportfmt.ReportFileError as e:
        _fail(str(e)); return
    handle = meta.get("program") or ""
    verdict = {}
    if handle:
        db = _db()
        try:
            verdict = submission.preflight(
                db, handle, weakness=meta.get("weakness"), scope=meta.get("scope"),
                title=meta.get("title", ""), description=body + "\n" + impact,
                severity=meta.get("severity"))
        finally:
            db.close()
        errors += [f"preflight: {b}" for b in verdict.get("blockers", [])]
        warns += [f"preflight: {w}" for w in verdict.get("warnings", [])]
        wres = verdict.get("weakness") or {}
        sres = verdict.get("scope") or {}
        if wres.get("id"):
            info.append(f"weakness: {wres['id']} = {wres.get('name')}")
        if sres.get("id"):
            info.append(f"scope: {sres['id']} = {sres.get('asset_identifier')}")
    if json_out:
        typer.echo(json.dumps({"meta": meta, "impact": impact, "errors": errors,
                               "warnings": warns, "info": info, "preflight": verdict}, indent=2))
        raise SystemExit(2 if errors else 0)
    g = dp.Table.grid(padding=(0, 3)); g.add_column(style="bold dim"); g.add_column()
    for k, v in [("program", handle), ("title", meta.get("title", "")),
                 ("severity", meta.get("severity") or "(not sent)"),
                 ("weakness", meta.get("weakness") or "(not sent)"),
                 ("scope", meta.get("scope") or "(not sent)")]:
        g.add_row(k, str(v))
    dp.console.print(dp.Panel(g, title="[bold]Report plan[/]", border_style="cyan"))
    dp.console.print(dp.Markdown(body))
    if impact:
        dp.console.print(dp.Panel(impact, title="impact (separate API field)", border_style="dim"))
    for line in info:
        dp.console.print(f"  [dim]info[/] {line}")
    for w in warns:
        dp.console.print(f"  [yellow]warn[/] {w}")
    for e in errors:
        dp.console.print(f"  [red]error[/] {e}")
    if errors:
        _fail(f"{len(errors)} error(s): not submittable.")
    dp.console.print("\n[green]OK: valid. Nothing was sent.[/]")


@app.command()
def dupes(
    file: Path = typer.Argument(None, help="report file (or use --title)"),
    title: str = typer.Option(None, "--title", "-t"),
    program: str = typer.Option(None, "--program", "-p"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Find likely duplicates: your reports on the program + disclosed hacktivity."""
    from . import reportfmt, submission
    handle = program
    if file and file.exists():
        try:
            meta, _, _ = reportfmt.parse_report(str(file))
            title = title or meta.get("title")
            handle = handle or meta.get("program")
        except reportfmt.ReportFileError:
            pass
    if not title:
        _fail("need a report file or --title")
    with get_client() as c:
        data = submission.dupe_check(c, title, handle)
    if json_out:
        typer.echo(json.dumps(data, indent=2, default=str)); return
    dp.console.print(f"[dim]keywords: {', '.join(data['keywords'])}[/]")
    if data.get("exact_title_dup"):
        dp.console.print("[bold red]exact-title duplicate — you already filed this[/]")
    t = dp.Table(show_lines=False)
    t.add_column("id"); t.add_column("state"); t.add_column("score", justify="right"); t.add_column("title")
    for m in data["mine"]:
        t.add_row(str(m["id"]), m.get("state") or "-", str(m["score"]), (m.get("title") or "")[:70])
    dp.console.print(dp.Panel(t, title=f"Your similar reports ({len(data['mine'])})", border_style="cyan"))
    t2 = dp.Table(show_lines=False)
    t2.add_column("id"); t2.add_column("sev"); t2.add_column("disclosed"); t2.add_column("score", justify="right"); t2.add_column("title")
    for r in data["hacktivity"]:
        t2.add_row(str(r["id"]), str(r.get("severity") or "-"), str(r.get("disclosed") or "-"),
                   str(r["score"]), (r.get("title") or "")[:60])
    dp.console.print(dp.Panel(t2, title=f"Disclosed hacktivity candidates ({len(data['hacktivity'])})", border_style="dim"))
    dp.console.print("[dim]Only disclosed reports are searchable — an undisclosed dup cannot be found this way.[/]")


@app.command()
def preflight(
    program: str = typer.Option(..., "--program", "-p"),
    weakness: str = typer.Option(None, "--weakness", "-w", help="weakness id OR name"),
    scope: str = typer.Option(None, "--scope", "-s", help="scope id OR asset identifier"),
    title: str = typer.Option(None, "--title", "-t"),
    finding: Path = typer.Option(None, "--finding", help="finding JSON to evaluate"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Pre-flight a submission: scope eligibility, weakness acceptance,
    reward-exclusion overlap, bounty flags. Pure cache reads."""
    from . import submission
    desc = ""
    if finding:
        f = submission.load_finding(finding)
        title = title or f.get("title")
        desc = f.get("description") or ""
        weakness = weakness or f.get("weakness_id") or f.get("vuln_class")
        scope = scope or f.get("structured_scope_id") or f.get("asset")
    db = _db()
    try:
        verdict = submission.preflight(db, program, weakness=weakness, scope=scope,
                                       title=title or "", description=desc)
    finally:
        db.close()
    if json_out:
        typer.echo(json.dumps(verdict, indent=2, default=str)); return
    _render_preflight(verdict)


def _render_preflight(v: dict) -> None:
    if v.get("ok"):
        dp.console.print("[bold green]✓ preflight clean[/] — no blockers")
    else:
        dp.console.print("[bold red]✗ preflight BLOCKED[/]")
    for b in v.get("blockers") or []:
        dp.console.print(f"  [red]blocker:[/] {b}")
    for w in v.get("warnings") or []:
        dp.console.print(f"  [yellow]warn:[/] {w}")
    if v.get("weakness", {}).get("name"):
        w = v["weakness"]
        dp.console.print(f"  [dim]weakness:[/] {w['name']} (id {w['id']}, {w['confidence']})")
    if v.get("scope"):
        s = v["scope"]
        dp.console.print(f"  [dim]scope:[/] {s.get('asset_identifier')} "
                         f"— bounty {'yes' if s.get('eligible_for_bounty') else 'no'}"
                         + (f", max_severity {s['max_severity']}" if s.get("max_severity") else ""))


@app.command()
def submit(
    file: Path = typer.Argument(None, help="front-matter report file (from `h1x new`)"),
    program: str = typer.Option(None, "--program", "-p"),
    title: str = typer.Option(None, "--title", "-t"),
    info: str = typer.Option(None, "--info", help="vulnerability_information text"),
    info_file: Path = typer.Option(None, "--info-file", help="markdown file (- for stdin)"),
    impact: str = typer.Option(None, "--impact", help="impact statement text"),
    impact_file: Path = typer.Option(None, "--impact-file"),
    severity: str = typer.Option(None, "--severity", "--sev", help="none|low|medium|high|critical"),
    weakness: str = typer.Option(None, "--weakness", "-w", help="weakness id, cwe-NNN, or name"),
    scope: str = typer.Option(None, "--scope", "-s", help="scope id or asset identifier"),
    finding: Path = typer.Option(None, "--finding", help="finding JSON — fills title/info/severity/weakness/scope"),
    send: bool = typer.Option(False, "--send", help="actually POST (default: dry run)"),
    confirm: str = typer.Option(None, "--confirm", metavar="HANDLE",
                              help="program handle — required to submit non-interactively"),
    accept_warnings: bool = typer.Option(False, "--accept-warnings"),
    allow_duplicate: bool = typer.Option(False, "--allow-duplicate"),
    skip_dupes: bool = typer.Option(False, "--skip-dupes", help="skip the disclosed-dup search"),
    json_out: bool = typer.Option(False, "--json"),
):
    """File a report to HackerOne (POST /v1/hackers/reports).

    DRY RUN by default — `h1x submit report.md` prints the full plan;
    `--send --confirm HANDLE` actually files it. Front-matter report files get
    the full lint pipeline (see `h1x new`); flags work without a file.
    """
    from . import reportfmt, submission
    errors: list = []
    warns: list = []
    info_notes: list = []
    poc: Path | None = None
    if file:
        try:
            meta, body, impact_text, errors, warns, info_notes = _prepare_from_file(file)
        except reportfmt.ReportFileError as e:
            _fail(str(e)); return
        program = program or meta.get("program")
        title = title or meta.get("title")
        severity = severity or meta.get("severity")
        weakness = weakness or meta.get("weakness")
        scope = scope or meta.get("scope")
        vuln_info = body
    else:
        if finding:
            f = submission.load_finding(finding)
            title = title or f.get("title")
            severity = severity or f.get("severity")
            weakness = weakness or f.get("weakness_id") or f.get("vuln_class")
            scope = scope or f.get("structured_scope_id") or f.get("asset")
            if not (info or info_file):
                info = submission.build_report_body(f)
            if not (impact or impact_file):
                impact = f.get("impact") or f.get("description") or title or ""
            if f.get("poc_script") and Path(f["poc_script"]).exists():
                poc = Path(f["poc_script"])
        if not program:
            _fail("need --program (or a report file / --finding)")
        if not title:
            _fail("need --title (or a report file / --finding)")
        vuln_info = _read_body(info, info_file)
        impact_text = _read_body(impact, impact_file)
        errors += [e for e in reportfmt.lint(
            {"program": program, "title": title, "severity": severity},
            vuln_info, impact_text)[0]]
        warns += reportfmt.lint(
            {"program": program, "title": title, "severity": severity},
            vuln_info, impact_text)[1]
    if severity and severity not in _SEVERITIES:
        errors.append(f"severity must be one of {', '.join(_SEVERITIES)}")
    db = _db()
    try:
        verdict = submission.preflight(
            db, program, weakness=weakness, scope=scope,
            title=title or "", description=f"{vuln_info}\n{impact_text}",
            severity=severity)
        wres = verdict.get("weakness") or {}
        sres = verdict.get("scope") or {}
        weakness_id = wres.get("id")
        scope_id = sres.get("id") if str(sres.get("id") or "").isdigit() else None
    finally:
        db.close()
    errors += [f"preflight: {b}" for b in verdict.get("blockers", [])]
    warns += [f"preflight: {w}" for w in verdict.get("warnings", [])]
    g = dp.Table.grid(padding=(0, 3)); g.add_column(style="bold dim"); g.add_column()
    for k, v in [("program", program), ("title", title),
                 ("severity", severity or "—"),
                 ("weakness", f"{wres.get('name') or weakness or '—'}"
                              f" (id {weakness_id})" if weakness_id else f"{weakness or '—'}"),
                 ("scope", f"{sres.get('asset_identifier') or scope or '—'}"
                           f" (id {scope_id})" if scope_id else f"{scope or '—'}"),
                 ("vuln_info", (vuln_info or "")[:300] + ("…" if len(vuln_info or "") > 300 else "")),
                 ("impact", (impact_text or "")[:300] + ("…" if len(impact_text or "") > 300 else ""))]:
        g.add_row(k, str(v))
    dp.console.print(dp.Panel(g, title="[bold red]SUBMIT REPORT — review carefully[/]",
                            border_style="red"))
    for line in info_notes:
        dp.console.print(f"  [dim]info[/] {line}")
    for w in warns:
        dp.console.print(f"  [yellow]warn[/] {w}")
    for e in errors:
        dp.console.print(f"  [red]error[/] {e}")
    if errors:
        _fail(f"{len(errors)} error(s): not submitted.")
    if json_out and not send:
        typer.echo(json.dumps({"payload": {"program": program, "title": title,
                                          "severity": severity, "weakness_id": weakness_id,
                                          "structured_scope_id": scope_id,
                                          "vulnerability_information": vuln_info,
                                          "impact": impact_text},
                               "warnings": warns, "preflight": verdict}, indent=2, default=str))
        return
    if not send:
        dp.console.print("\n[dim]DRY RUN: nothing was sent. Re-run with --send --confirm "
                         f"{program} to file it.[/]")
        return
    if warns and not accept_warnings:
        _fail(f"{len(warns)} warning(s): fix them or pass --accept-warnings.")
    if not skip_dupes and not allow_duplicate:
        with get_client() as c:
            try:
                d = submission.dupe_check(c, title or "", program)
            except ApiError:
                d = {"exact_title_dup": False, "mine": [], "hacktivity": []}
        if d.get("exact_title_dup"):
            _fail("you already filed a report with this exact title to this program "
                  "(pass --allow-duplicate to override)")
        if (d.get("mine") or d.get("hacktivity")) and not accept_warnings:
            t = (d.get("mine") or d.get("hacktivity"))[0]
            _fail(f"possible duplicate: report {t.get('id')} {t.get('title')!r} — "
                  "run `h1x dupes` to review, then pass --skip-dupes or --allow-duplicate")
    if confirm is not None:
        if confirm != program:
            _fail(f"--confirm {confirm!r} does not match program {program!r}: not submitted")
    elif sys.stdin.isatty():
        dp.console.print(f"\nThis files a REAL report to '{program}'. It cannot be edited or withdrawn via the API.")
        if typer.prompt("Type the program handle to confirm") != program:
            _fail("Confirmation did not match: not submitted")
    else:
        _fail(f"refusing to submit non-interactively without --confirm {program}")
    with get_client() as c:
        try:
            out = c.create_report(program, title, vuln_info, impact_text,
                                  severity, weakness_id, scope_id)
        except ApiError as e:
            _fail(f"REJECTED, nothing was created: {e}"
                  + ("\n422 usually means a program requirement wasn't met (severity/custom fields)" if e.status == 422 else ""))
            return
        except Exception as e:
            from .api import OutcomeUnknown
            if isinstance(e, OutcomeUnknown):
                if file:
                    rc = _write_receipt(file, "unknown",
                                        {"program": program, "title": title},
                                        {"error": str(e)})
                    dp.console.print(f"[yellow]NO RESPONSE ({e}). May have been created — do NOT re-run. "
                                     f"Check `h1x reports -n 10`. Receipt: {rc}[/]")
                raise SystemExit(3)
            _fail(str(e)); return
    rid = (out.get("data") or {}).get("id")
    if file:
        rc = _write_receipt(file, "created",
                            {"program": program, "title": title},
                            {"report_id": rid, "url": f"https://hackerone.com/reports/{rid}"})
        dp.console.print(f"[dim]receipt: {rc}[/]")
    if json_out:
        typer.echo(json.dumps(out, indent=2)); return
    dp.console.print(f"[bold green]Report submitted[/] — id {rid}, "
                     f"https://hackerone.com/reports/{rid}")
    if poc:
        dp.console.print(f"[dim]PoC {poc} — attachments go via report UI comments "
                         "or the draft route (`h1x draft-create --finding`).[/]")


@app.command()
def earnings(
    limit: int = typer.Option(50, "--limit", "-n"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Your bounty earnings history."""
    with get_client() as c:
        items = []
        for it in c.my_earnings():
            items.append(it)
            if len(items) >= limit:
                break
    if json_out:
        typer.echo(json.dumps(items, indent=2)); return
    if not items:
        dp.console.print("[dim]No earnings yet.[/]"); return
    dp.console.print(dp.earnings_table(items))
    total = sum((i.get("attributes") or {}).get("amount") or 0 for i in items)
    dp.console.print(f"[green]Total shown: ${total:,.0f}[/]")


@app.command()
def payouts(
    limit: int = typer.Option(50, "--limit", "-n"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Your payout history (PayPal etc.)."""
    with get_client() as c:
        items = []
        for it in c.my_payouts():
            items.append(it)
            if len(items) >= limit:
                break
    if json_out:
        typer.echo(json.dumps(items, indent=2)); return
    if not items:
        dp.console.print("[dim]No payouts yet.[/]"); return
    dp.console.print(dp.payouts_table(items))


@app.command()
def download(
    report_id: int,
    out_dir: str = typer.Option(None, "--out", "-o", help="Directory (default ./report-<id>)"),
    all_reports: bool = typer.Option(False, "--all", help="Download attachments for ALL your reports"),
):
    """Download report attachments (uses the signed expiring_url)."""
    dest = Path(out_dir or f"report-{report_id}")
    dest.mkdir(parents=True, exist_ok=True)
    with get_client() as c:
        ids = []
        if all_reports:
            ids = [r["id"] for r in c.my_reports()]
        else:
            ids = [str(report_id)]
        n = 0
        for rid in ids:
            try:
                d = c.report(rid)
            except ApiError:
                continue
            atts = (((d.get("relationships") or {}).get("attachments") or {}).get("data")) or []
            sub = dest if not all_reports else dest / str(rid)
            if atts and all_reports:
                sub.mkdir(parents=True, exist_ok=True)
            for att in atts:
                aa = att.get("attributes") or {}
                url = aa.get("expiring_url")
                fname = aa.get("file_name") or f"attachment-{att.get('id')}"
                if not url:
                    continue
                try:
                    c.download(url, sub / fname)
                    n += 1
                    dp.console.print(f"[green]✓[/] {sub / fname}")
                except Exception as e:
                    dp.console.print(f"[red]✗ {fname}: {e}[/]")
        if not n:
            dp.console.print("[dim]No attachments found.[/]")


@app.command()
def hunt(
    limit: int = typer.Option(10, "--limit", "-n"),
    verify: bool = typer.Option(False, "--verify", "-v",
                                help="Check real payout history via hacktivity (1 call/program)"),
    json_out: bool = typer.Option(False, "--json"),
):
    """Rank the best programs to hunt: published low/med payouts × attack surface."""
    from .score import score_program, median_award
    db = _db()
    try:
        cands = db.hunt_candidates()
        scored = []
        for p in cands:
            w = db.weakness_names(p["handle"])
            s = score_program(p, p["bounty_assets"], w)
            scored.append({**s, "handle": p["handle"], "name": p["name"],
                           "user_bounty_earned": p.get("user_bounty_earned"),
                           "your_reports": p.get("user_reports")})
        scored.sort(key=lambda x: -x["score"])
        top = scored[:limit]
    finally:
        db.close()
    if verify and top:
        # team: filter is dead server-side — pull the global feed once and
        # bucket disclosed payouts per program handle
        with get_client() as c:
            feed = []
            for it in c.hacktivity({"queryString": "disclosed:true"}):
                feed.append(it)
                if len(feed) >= 400:
                    break
        by_prog: dict[str, list] = {}
        for it in feed:
            h = ((((it.get("relationships") or {}).get("program") or {})
                  .get("data") or {}).get("attributes") or {}).get("handle")
            if h:
                by_prog.setdefault(h, []).append(it)
        for s in top:
            n, med = median_award(by_prog.get(s["handle"], []))
            s["hacktivity_n"], s["median_award"] = n, med
    if json_out:
        typer.echo(json.dumps(top, indent=2)); return
    t = dp.Table(title="Best programs for low-medium payout volume",
                 header_style="bold cyan", box=None, pad_edge=False)
    cols = ["#", "handle", "est low", "est med", "assets", "weak", "score"]
    if verify:
        cols += ["disclosed", "median paid"]
    for col in cols:
        t.add_column(col, overflow="ellipsis")
    for i, s in enumerate(top, 1):
        row = [
            str(i), f"[cyan]{s['handle']}[/]",
            f"${s['low']:,.0f}" if s["low"] else ("—" if s["published"] else "[dim]?[/]"),
            f"${s['med']:,.0f}" if s["med"] else ("—" if s["published"] else "[dim]?[/]"),
            str(s["bounty_assets"]), str(s["weak_hits"]),
            f"{s['score']:,.0f}",
        ]
        if verify:
            row += [str(s.get("hacktivity_n") or "—"),
                    f"${s['median_award']:,.0f}" if s.get("median_award") else "—"]
        t.add_row(*row)
    dp.console.print(t)
    dp.console.print("[dim]est = median of published low/medium bounty-table amounts "
                     "(~50% of max). '?' = no published table. score = est payout "
                     "× log(assets) × weakness-coverage × flags[/]")


@app.command()
def fresh(
    days: int = typer.Option(90, "--days", "-d", help="Look-back window for new assets/programs"),
    bounty_only: bool = typer.Option(True, "--bounty/--all", help="Only bounty-paying programs"),
    limit: int = typer.Option(25, "--limit", "-n"),
    assets: bool = typer.Option(False, "--assets", "-a", help="Show the new assets themselves"),
):
    """Newest programs + programs that added assets recently — least-tested surface."""
    from datetime import datetime, timedelta, timezone
    cutoff = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    db = _db()
    try:
        rows = db.con.execute(
            "SELECT s.handle, COUNT(*) AS new_assets, p.name, p.offers_bounties,"
            " p.started_accepting_at, p.fast_payments, p.user_reports"
            " FROM structured_scopes s JOIN programs p ON p.handle = s.handle"
            " WHERE s.created_at >= ? AND s.eligible_for_submission = 1"
            + (" AND p.offers_bounties = 1" if bounty_only else "")
            + " GROUP BY s.handle ORDER BY new_assets DESC LIMIT ?",
            (cutoff, limit)).fetchall()
        rows = [dict(r) for r in rows]
        if not rows:
            dp.console.print("[dim]No new assets in window — widen --days.[/]"); return
        t = dp.Table(title=f"Programs with scopes added in last {days}d",
                     header_style="bold cyan", box=None, pad_edge=False)
        for col in ("handle", "new assets", "program age", "fast pay", "your subs"):
            t.add_column(col, overflow="ellipsis")
        for r in rows:
            age = str(r.get("started_accepting_at") or "—")[:10]
            t.add_row(f"[cyan]{r['handle']}[/]", str(r["new_assets"]), age,
                      dp.yn(r.get("fast_payments")), str(r.get("user_reports") or "—"))
        dp.console.print(t)
        if assets:
            ids = [dict(r) for r in db.con.execute(
                "SELECT s.* FROM structured_scopes s JOIN programs p ON p.handle = s.handle"
                " WHERE s.created_at >= ? AND s.eligible_for_submission = 1"
                + (" AND p.offers_bounties = 1" if bounty_only else "")
                + " ORDER BY s.created_at DESC LIMIT 60", (cutoff,))]
            t2 = dp.Table(header_style="bold cyan", box=None, pad_edge=False)
            for col in ("added", "program", "type", "asset", "bounty"):
                t2.add_column(col, overflow="fold" if col == "asset" else "ellipsis")
            for r in ids:
                t2.add_row(str(r["created_at"] or "—")[:10], str(r["handle"]),
                           str(r["asset_type"]), str(r["asset_identifier"]),
                           dp.yn(r["eligible_for_bounty"]))
            dp.console.print(t2)
    finally:
        db.close()


@app.command()
def stats():
    """Cache overview: program/scope counts, asset-type breakdown."""
    db = _db()
    try:
        s = db.stats()
        last = db.last_sync()
        g = dp.Table.grid(padding=(0, 3))
        g.add_column(style="bold dim"); g.add_column()
        g.add_row("programs cached", str(s["programs"]))
        g.add_row("bounty-paying", str(s["bounty_programs"]))
        g.add_row("scope items", str(s["scopes"]))
        g.add_row("bounty-eligible assets", str(s["bounty_assets"]))
        g.add_row("change events", str(s["events"]))
        g.add_row("last sync", (f"{last['kind']} @ {last['finished_at'] or 'in progress'}"
                              if last else "never"))
        g.add_row("db size", f"{DB_FILE.stat().st_size / 1e6:.1f} MB" if DB_FILE.exists() else "—")
        dp.console.print(dp.Panel(g, title="h1x cache", border_style="cyan"))
        if s["types"]:
            t = dp.Table(header_style="bold cyan", box=None, pad_edge=False)
            t.add_column("asset type"); t.add_column("count", justify="right")
            for r in s["types"]:
                t.add_row(str(r["asset_type"]), str(r["n"]))
            dp.console.print(t)
    finally:
        db.close()


@app.command(name="export")
def export_cmd(
    handle: str = typer.Argument(None, help="Program handle, or omit with --all"),
    all_programs: bool = typer.Option(False, "--all"),
    fmt: str = typer.Option("json", "--format", "-f", help="json|csv|md"),
    out: str = typer.Option(None, "--out", "-o"),
):
    """Export program/scope data to JSON, CSV, or Markdown."""
    db = _db()
    try:
        handles = ([r["handle"] for r in db.list_programs()] if all_programs
                   else [handle] if handle else [])
        if not handles:
            _fail("Give a handle or --all.")
        data = []
        for h in handles:
            row = db.get_program(h)
            if not row:
                dp.console.print(f"[yellow]skip {h} (not cached)[/]"); continue
            data.append({"program": row, "scopes": db.get_scopes(h),
                         "weaknesses": db.get_weaknesses(h)})
        if fmt == "json":
            text = json.dumps(data[0] if len(data) == 1 else data, indent=2, default=str)
        elif fmt == "csv":
            import io
            buf = io.StringIO()
            w = csv.writer(buf)
            w.writerow(["handle", "asset_type", "asset_identifier", "bounty",
                        "in_scope", "max_severity", "instruction"])
            for d in data:
                for s in d["scopes"]:
                    w.writerow([d["program"]["handle"], s["asset_type"], s["asset_identifier"],
                                s["eligible_for_bounty"], s["eligible_for_submission"],
                                s["max_severity"], s["instruction"]])
            text = buf.getvalue()
        else:  # md
            parts = []
            for d in data:
                p = d["program"]
                parts.append(f"# {p['name']} (@{p['handle']})\n")
                parts.append("| type | asset | bounty | max sev |")
                parts.append("|---|---|---|---|")
                for s in d["scopes"]:
                    if s["eligible_for_submission"]:
                        parts.append(f"| {s['asset_type']} | `{s['asset_identifier']}` | "
                                     f"{'✓' if s['eligible_for_bounty'] else '✗'} | "
                                     f"{s['max_severity'] or '—'} |")
                parts.append("")
            text = "\n".join(parts)
        if out:
            Path(out).write_text(text)
            dp.console.print(f"[green]✓[/] Wrote {out}")
        else:
            typer.echo(text)
    finally:
        db.close()


@app.command()
def mcp():
    """Run h1x as an MCP server over stdio (reads the local cache only)."""
    from .mcp_server import main as mcp_main
    mcp_main()


@app.command()
def doctor():
    """Verify credentials and API connectivity."""
    creds = load_credentials()
    if not creds:
        _fail("No credentials — run `h1x auth`.")
    dp.console.print(f"[green]✓[/] Credentials found (identifier: {creds[0]})")
    try:
        with get_client() as c:
            c.auth_check()
            progs = sum(1 for _ in c.programs())
        dp.console.print(f"[green]✓[/] API OK — {progs} programs visible to "
                         f"[cyan]{creds[0]}[/]")
    except ApiError as e:
        _fail(f"API error: {e}")


@app.callback()
def _main():
    pass


if __name__ == "__main__":
    app()
