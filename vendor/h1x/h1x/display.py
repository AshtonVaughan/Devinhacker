"""Rich rendering for programs, scopes, events, and policies."""

from __future__ import annotations

import html as _html
import json
import re
from typing import Any

from rich.columns import Columns
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

console = Console()

SEV_STYLE = {"critical": "bold red", "high": "red", "medium": "yellow",
             "low": "green", "none": "dim"}

def yn(v, yes="green", no="dim red") -> Text:
    return Text("✓" if v else "✗", style=yes if v else no)


def money(v, currency="USD") -> str:
    if v is None:
        return "—"
    sym = {"USD": "$", "EUR": "€", "GBP": "£"}.get(currency or "USD", "$")
    return f"{sym}{v:,.0f}"


def html_to_md(raw: str | None) -> str:
    """Minimal H1-policy HTML → markdown for Rich rendering."""
    if not raw:
        return ""
    s = raw
    s = re.sub(r"(?is)<(script|style).*?</\1>", "", s)
    s = re.sub(r"(?i)<h([1-6])[^>]*>", lambda m: "\n" + "#" * int(m.group(1)) + " ", s)
    s = re.sub(r"(?i)</h[1-6]>", "\n", s)
    s = re.sub(r"(?i)<li[^>]*>", "\n- ", s)
    s = re.sub(r"(?i)<br\s*/?>", "\n", s)
    s = re.sub(r"(?i)</p>", "\n\n", s)
    s = re.sub(r"(?i)<a[^>]*href=[\"']([^\"']+)[\"'][^>]*>(.*?)</a>",
               lambda m: f"[{m.group(2)}]({m.group(1)})", s)
    s = re.sub(r"(?i)<(strong|b)[^>]*>(.*?)</\1>", r"**\2**", s)
    s = re.sub(r"(?i)<(em|i)[^>]*>(.*?)</\1>", r"*\2*", s)
    s = re.sub(r"(?i)<code[^>]*>(.*?)</code>", r"`\1`", s)
    s = re.sub(r"<[^>]+>", "", s)
    s = _html.unescape(s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def fmt_targets(a: dict) -> dict[str, str]:
    """Pull response-time targets/efficiency info out of program attributes."""
    out = {}
    for k in ("response_efficiency_indicator", "last_public_report_at",
              "last_public_activity"):
        if a.get(k) is not None:
            out[k.replace("_", " ").title()] = str(a[k])
    return out


def program_table(rows: list[dict]) -> Table:
    t = Table(title="Programs", header_style="bold cyan", box=None, pad_edge=False)
    for col in ("handle", "name", "bounty", "scopes", "🔖", "your subs", "your $", "state"):
        t.add_column(col, overflow="fold" if col == "name" else "ellipsis")
    for r in rows:
        state = str(r.get("submission_state") or r.get("state") or "—")
        subs = r.get("user_reports")
        sc = r.get("scope_count")
        t.add_row(
            f"[cyan]{r.get('handle') or ''}[/]",
            r.get("name") or "",
            yn(r.get("offers_bounties")),
            Text(str(sc) if sc else "—", style="dim" if not sc else ""),
            Text("🔖" if r.get("bookmarked") else "", ),
            Text(str(subs) if subs else "—",
                 style="bold" if subs else "dim"),
            money(r.get("user_bounty_earned")) if r.get("user_bounty_earned") else "—",
            Text(state, style="green" if state == "open" else "dim"),
        )
    return t


def cia_badge(v: str | None) -> Text:
    if not v:
        return Text("—", style="dim")
    style = {"high": "red", "medium": "yellow", "low": "green", "none": "dim"}.get(v, "")
    return Text(v[0].upper(), style=style)


def scope_table(rows: list[dict], title="Structured Scopes", show_program=False) -> Table:
    t = Table(title=title, header_style="bold cyan", box=None, pad_edge=False)
    cols = (["program"] if show_program else []) + ["type", "asset", "bounty",
                                                  "in scope", "max sev", "C I A", "instruction"]
    for col in cols:
        t.add_column(col, overflow="fold" if col in ("asset", "instruction") else "ellipsis")
    for r in rows:
        sev = str(r.get("max_severity") or "—")
        ins = (r.get("instruction") or "").replace("\n", " ")
        t.add_row(
            *([Text(str(r.get("handle") or "—"), style="cyan")] if show_program else []),
            Text(str(r.get("asset_type") or "—"), style="magenta"),
            r.get("asset_identifier") or "—",
            yn(r.get("eligible_for_bounty")),
            yn(r.get("eligible_for_submission")),
            Text(sev, style=SEV_STYLE.get(sev.lower(), "")),
            Text.assemble(cia_badge(r.get("confidentiality_requirement")), " ",
                          cia_badge(r.get("integrity_requirement")), " ",
                          cia_badge(r.get("availability_requirement"))),
            Text(ins[:140], style="dim"),
        )
    return t


def program_detail(row: dict, scopes: list[dict], weaknesses: list[dict],
                   exclusions: list[dict] | None = None) -> Group:
    """Full-detail render of one program from its cached/raw payload."""
    raw = json.loads(row["raw"]) if row.get("raw") else {}
    a = raw.get("attributes") or {}
    currency = a.get("currency") or row.get("currency") or "USD"

    head = Table.grid(padding=(0, 3))
    head.add_column(style="bold dim")
    head.add_column()
    head.add_row("handle", f"[cyan]{row.get('handle')}[/]")
    head.add_row("url", str(row.get("url") or a.get("url")
                            or f"https://hackerone.com/{row.get('handle')}"))
    head.add_row("state", f"{a.get('state') or '—'}  (submissions: {a.get('submission_state') or '—'})")
    head.add_row("offers bounties", str(bool(a.get("offers_bounties"))))
    for k, label in (("triage_active", "triaged"), ("open_scope", "open scope"),
                     ("fast_payments", "fast payments"), ("bookmarked", "bookmarked"),
                     ("allows_bounty_splitting", "bounty splitting"),
                     ("gold_standard_safe_harbor", "safe harbor"),
                     ("managed", "managed"), ("offers_swag", "offers swag")):
        if a.get(k):
            head.add_row(label, "yes")
    if a.get("started_accepting_at") or a.get("started_at"):
        head.add_row("accepting since", str(a.get("started_accepting_at") or a.get("started_at")))
    if a.get("last_invitation_accepted_at_for_user"):
        head.add_row("you joined", str(a["last_invitation_accepted_at_for_user"]))

    stats = Table.grid(padding=(0, 3))
    stats.add_column(style="bold dim")
    stats.add_column()
    stats.add_row("your reports", str(a.get("number_of_reports_for_user") or 0))
    stats.add_row("your valid reports", str(a.get("number_of_valid_reports_for_user") or 0))
    earned = a.get("bounty_earned_for_user")
    stats.add_row("you earned", money(earned, currency) if earned else "—")
    for k, v in fmt_targets(a).items():
        stats.add_row(k.lower(), v)

    panels = [Panel(head, title=f"[bold]{row.get('name') or row.get('handle')}[/]", border_style="cyan")]
    panels.append(Panel(stats, title="Stats & Response", border_style="blue"))

    if weaknesses:
        wt = Table(header_style="bold cyan", box=None, pad_edge=False)
        wt.add_column("weakness"); wt.add_column("description", overflow="fold")
        for w in weaknesses[:20]:
            wt.add_row(str(w.get("name") or "—"), (w.get("description") or "")[:160])
        if len(weaknesses) > 20:
            wt.add_row(f"[dim]… {len(weaknesses) - 20} more[/]",
                       "[dim]h1x export for full list[/]")
        panels.append(Panel(wt, title=f"Weaknesses ({len(weaknesses)})", border_style="magenta"))

    in_scope = [s for s in scopes if s.get("eligible_for_submission")]
    out_scope = [s for s in scopes if not s.get("eligible_for_submission")]
    if scopes:
        panels.append(Panel(
            scope_table(in_scope, f"In-scope assets ({len(in_scope)})"), border_style="green"))
        if out_scope:
            panels.append(Panel(
                scope_table(out_scope, f"Out-of-scope ({len(out_scope)})"), border_style="red"))
    if exclusions:
        panels.append(Panel(exclusions_table(exclusions, title=None),
                            title=f"Scope exclusions ({len(exclusions)})", border_style="red"))

    policy = html_to_md(a.get("policy") or row.get("policy"))
    if policy:
        panels.append(Panel(Markdown(policy), title="Policy", border_style="yellow"))
    return Group(*panels)


def events_table(rows: list[dict]) -> Table:
    t = Table(title="Scope changes", header_style="bold cyan", box=None, pad_edge=False)
    for col in ("when", "program", "event", "type", "asset", "detail"):
        t.add_column(col, overflow="fold" if col in ("asset", "detail") else "ellipsis")
    style = {"added": "green", "removed": "red", "changed": "yellow"}
    for r in rows:
        detail = ""
        if r.get("detail"):
            try:
                d = json.loads(r["detail"])
                detail = "; ".join(f"{k}: {v['old']}→{v['new']}" for k, v in d.items())
            except Exception:
                detail = r["detail"][:100]
        t.add_row(str(r.get("detected_at") or "—")[:19], str(r.get("handle") or ""),
                  Text(str(r.get("event")), style=style.get(r.get("event"), "")),
                  str(r.get("asset_type") or "—"), str(r.get("asset_identifier") or "—"),
                  Text(detail[:160], style="dim"))
    return t


def exclusions_table(items: list[dict], title: str | None = "Scope exclusions") -> Table:
    """Generic render of scope_exclusion objects — dump whatever attrs exist."""
    keys: list[str] = []
    for it in items:
        for k in (it.get("attributes") or {}):
            if k not in keys:
                keys.append(k)
    t = Table(title=title, header_style="bold cyan", box=None, pad_edge=False)
    for k in keys[:6] or ["id"]:
        t.add_column(k, overflow="fold")
    for it in items:
        a = it.get("attributes") or {}
        t.add_row(*[str(a.get(k) if a.get(k) is not None else it.get("id", "—"))[:120]
                    for k in (keys[:6] or ["id"])])
    return t


def me_panel(identifier: str, balance: dict, reports: list[dict],
             payouts: list[dict], profile: dict | None = None) -> Panel:
    g = Table.grid(padding=(0, 3))
    g.add_column(style="bold dim"); g.add_column()
    p = profile or {}
    if p.get("username"):
        g.add_row("username", f"[cyan]{p['username']}[/]  [dim]{p.get('name') or ''}[/]")
    else:
        g.add_row("identifier", f"[cyan]{identifier}[/]")
    for k in ("reputation", "signal", "signal_percentile", "impact", "rank",
              "location", "website", "created_at"):
        if p.get(k) is not None:
            g.add_row(k.replace("_", " "), str(p[k]))
    g.add_row("balance", str(balance.get("balance", "—")))
    g.add_row("reports fetched", str(len(reports)))
    states: dict[str, int] = {}
    for r in reports:
        s = ((r.get("attributes") or {}).get("state")) or "unknown"
        states[s] = states.get(s, 0) + 1
    if states:
        g.add_row("report states", "  ".join(f"{k}:{v}" for k, v in sorted(states.items())))
    if payouts:
        g.add_row("last payout", str((payouts[0] or {}).get("paid_out_at") or "—"))
    return Panel(g, title="[bold]Your account[/]", border_style="cyan")


def _rel_data(rel: dict, name: str):
    v = (rel.get(name) or {}).get("data")
    return v if isinstance(v, list) else ([v] if v else [])


def report_detail(d: dict) -> Group:
    a = d.get("attributes") or {}
    rel = d.get("relationships") or {}
    g = Table.grid(padding=(0, 3))
    g.add_column(style="bold dim"); g.add_column()
    g.add_row("id", str(d.get("id")))
    g.add_row("title", str(a.get("title") or "—"))
    for k in ("state", "substate", "cve_ids", "created_at", "submitted_at",
              "triaged_at", "closed_at", "disclosed_at", "total_awarded_amount",
              "bounty_awarded_at", "swag_awarded_at", "vote_count",
              "reporter_agreed_on_going_public_at", "last_public_activity_at"):
        if a.get(k) is not None:
            v = a[k]
            g.add_row(k.replace("_", " "), json.dumps(v) if isinstance(v, (list, dict)) else str(v))
    for rel_name in ("reporter", "program", "weakness", "structured_scope"):
        for rd in _rel_data(rel, rel_name):
            ra = rd.get("attributes") or {}
            label = ra.get("handle") or ra.get("username") or ra.get("name") or rd.get("id")
            extra = ""
            if rel_name == "reporter":
                extra = f"  [dim](rep {ra.get('reputation')}, signal {ra.get('signal')})[/]" if ra.get("reputation") is not None else ""
            g.add_row(rel_name.replace("_", " "), str(label) + extra)
    out = [Panel(g, title="[bold]Report[/]", border_style="cyan")]

    for sev in _rel_data(rel, "severity"):
        sa = sev.get("attributes") or {}
        sg = Table.grid(padding=(0, 3))
        sg.add_column(style="bold dim"); sg.add_column()
        rating = str(sa.get("rating") or "—")
        sg.add_row("rating", Text(rating, style=SEV_STYLE.get(rating.lower(), "")))
        if sa.get("score") is not None:
            sg.add_row("score", str(sa["score"]))
        for k in ("attack_vector", "attack_complexity", "privileges_required",
                  "user_interaction", "scope", "confidentiality", "integrity",
                  "availability", "calculation_method"):
            if sa.get(k) is not None:
                sg.add_row(k.replace("_", " "), str(sa[k]))
        if sa.get("cvss_vector_string"):
            sg.add_row("cvss", str(sa["cvss_vector_string"]))
        out.append(Panel(sg, title="Severity", border_style="red"))

    for i, b in enumerate(_rel_data(rel, "bounties")):
        ba = b.get("attributes") or {}
        if not ba:
            continue
        bg = Table.grid(padding=(0, 3))
        bg.add_column(style="bold dim"); bg.add_column()
        for k, v in ba.items():
            if v is not None:
                bg.add_row(k.replace("_", " "), str(v))
        out.append(Panel(bg, title=f"Bounty {i+1}", border_style="green"))

    atts = _rel_data(rel, "attachments")
    if atts:
        at = Table(header_style="bold cyan", box=None, pad_edge=False)
        at.add_column("id"); at.add_column("file"); at.add_column("type"); at.add_column("size", justify="right")
        for att in atts:
            aa = att.get("attributes") or {}
            size = aa.get("file_size")
            at.add_row(str(att.get("id")), str(aa.get("file_name") or "—"),
                       str(aa.get("content_type") or "—"),
                       f"{size/1024:.0f} KB" if isinstance(size, (int, float)) else "—")
        out.append(Panel(at, title=f"Attachments ({len(atts)}) — `h1x download {d.get('id')}`",
                         border_style="blue"))

    acts = sorted(_rel_data(rel, "activities"),
                  key=lambda x: (x.get("attributes") or {}).get("created_at") or "")
    if acts:
        tl = Table(header_style="bold cyan", box=None, pad_edge=False)
        tl.add_column("when"); tl.add_column("type"); tl.add_column("actor"); tl.add_column("message", overflow="fold")
        for ac in acts:
            aa = ac.get("attributes") or {}
            actor = ""
            for u in _rel_data(ac.get("relationships") or {}, "actor"):
                actor = (u.get("attributes") or {}).get("username") or ""
            msg = (aa.get("message") or aa.get("markdown_message") or "").replace("\n", " ")
            tl.add_row(str(aa.get("created_at") or "—")[:19],
                       str(ac.get("type") or "—").replace("activity-", ""),
                       actor, Text(msg[:200], style="dim"))
        out.append(Panel(tl, title=f"Activity ({len(acts)})", border_style="magenta"))

    for s in _rel_data(rel, "summaries"):
        sa = s.get("attributes") or {}
        body = sa.get("content") or sa.get("summary") or ""
        if body:
            out.append(Panel(Markdown(html_to_md(body)), title="Summary", border_style="blue"))

    vi = a.get("vulnerability_information") or a.get("vulnerability_information_html")
    if vi:
        out.append(Panel(Markdown(html_to_md(vi)), title="Vulnerability information",
                         border_style="red"))
    if a.get("impact"):
        out.append(Panel(str(a["impact"]), title="Impact", border_style="yellow"))
    return Group(*out)


def draft_table(items: list[dict]) -> Table:
    t = Table(title="Draft reports (report intents)", header_style="bold cyan", box=None, pad_edge=False)
    for col in ("id", "title", "state", "program", "attachments", "issues"):
        t.add_column(col, overflow="fold" if col == "title" else "ellipsis")
    for it in items:
        a = it.get("attributes") or {}
        rel = it.get("relationships") or {}
        prog = (rel.get("program") or {}).get("data") or {}
        atts = (rel.get("attachments") or {}).get("data") or []
        issues = []
        if a.get("has_failing_jobs"):
            issues.append("failing jobs")
        if a.get("has_canceled_jobs"):
            issues.append("canceled jobs")
        t.add_row(str(it.get("id")), str(a.get("title") or "—")[:70],
                  str(a.get("state") or "—"),
                  str((prog.get("attributes") or {}).get("handle") or prog.get("id") or "—"),
                  str(len(atts)), ", ".join(issues) or "—")
    return t


def earnings_table(items: list[dict]) -> Table:
    t = Table(title="Earnings", header_style="bold cyan", box=None, pad_edge=False)
    for col in ("when", "type", "amount", "awarded by", "program"):
        t.add_column(col, overflow="ellipsis")
    for it in items:
        a = it.get("attributes") or {}
        prog = (((it.get("relationships") or {}).get("program") or {}).get("data") or {}).get("attributes") or {}
        t.add_row(str(a.get("created_at") or "—")[:19],
                  str(it.get("type") or "—").replace("earning-", ""),
                  money(a.get("amount")), str(a.get("awarded_by_name") or "—"),
                  str(prog.get("handle") or "—"))
    return t


def payouts_table(items: list[dict]) -> Table:
    t = Table(title="Payouts", header_style="bold cyan", box=None, pad_edge=False)
    for col in ("when", "amount", "provider", "status", "reference"):
        t.add_column(col, overflow="ellipsis")
    for it in items:
        t.add_row(str(it.get("paid_out_at") or "—")[:19], money(it.get("amount")),
                  str(it.get("payout_provider") or "—"), str(it.get("status") or "—"),
                  str(it.get("reference") or "—")[:24])
    return t


def hacktivity_table(items: list[dict]) -> Table:
    t = Table(title="Hacktivity", header_style="bold cyan", box=None, pad_edge=False)
    for col in ("when", "title", "severity", "bounty", "votes", "program", "reporter"):
        t.add_column(col, overflow="fold" if col == "title" else "ellipsis")
    for it in items:
        a = it.get("attributes") or {}
        rel = it.get("relationships") or {}
        prog = ((rel.get("program") or {}).get("data") or {}).get("attributes") or {}
        rep = ((rel.get("reporter") or {}).get("data") or {}).get("attributes") or {}
        sev = str(a.get("severity_rating") or "—")
        t.add_row(
            str(a.get("disclosed_at") or a.get("created_at") or "—")[:19],
            str(a.get("title") or "—")[:90],
            Text(sev, style=SEV_STYLE.get(sev.lower(), "")),
            money(a.get("total_awarded_amount") or a.get("bounty_awarded")),
            str(a.get("votes") or "—"),
            str(prog.get("handle") or "—"),
            str(rep.get("username") or rep.get("name") or "—"),
        )
    return t
