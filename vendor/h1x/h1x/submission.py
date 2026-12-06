"""Submission engine: resolution, pre-flight validation, report building.

Shared by the CLI (submit/draft-*), the MCP server (h1_check_submission),
and BountyHound (via `h1x preflight --json`). Pure cache reads — no API calls.
"""

from __future__ import annotations

import json
import re
from difflib import SequenceMatcher
from pathlib import Path

SEVERITIES = ("none", "low", "medium", "high", "critical")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def resolve_weakness(db, handle: str, query: str | int | None) -> dict:
    """Resolve a weakness by id, cwe-NNN, or fuzzy name against the accepted list.

    Returns {id, name, confidence, alternatives[]}. id=None → no match.
    """
    if query is None or str(query).strip() == "":
        return {"id": None, "name": None, "confidence": "unspecified", "alternatives": []}
    wkns = db.get_weaknesses(handle)
    if not wkns:
        return {"id": None, "name": None, "confidence": "no_data", "alternatives": []}
    if isinstance(query, int) or str(query).isdigit():
        wid = int(query)
        for w in wkns:
            if str(w.get("weakness_id")) == str(wid):
                return {"id": wid, "name": w.get("name"), "confidence": "exact", "alternatives": []}
        return {"id": wid, "name": None, "confidence": "unlisted",
                "alternatives": [w.get("name") for w in wkns[:10]]}
    cwe = re.fullmatch(r"cwe[-_ ]?(\d+)", str(query).strip(), re.I)
    if cwe:
        hits = [w for w in wkns
                if (w.get("external_id") or "").lower() == f"cwe-{cwe.group(1)}"]
        if len(hits) == 1:
            w = hits[0]
            return {"id": int(w["weakness_id"]), "name": w.get("name"),
                    "confidence": "exact", "alternatives": []}
        return {"id": None, "name": None,
                "confidence": "ambiguous" if hits else "no_match",
                "alternatives": [w.get("name") for w in (hits or wkns)[:10]]}
    q = _norm(str(query))
    def _score(w) -> float:
        name = _norm(w.get("name") or "")
        if not name:
            return 0.0
        if q in name or (len(q) > 3 and q in name.replace(" ", "")):
            return max(0.9, SequenceMatcher(None, q, name).ratio())
        if q.split() and all(t in name.split() for t in q.split()):
            return 0.85
        return SequenceMatcher(None, q, name).ratio()
    scored = sorted(((_score(w), w) for w in wkns), key=lambda t: -t[0])
    if not scored or scored[0][0] < 0.45:
        return {"id": None, "name": None, "confidence": "no_match",
                "alternatives": [w.get("name") for w in wkns[:10]]}
    if len(scored) > 1 and scored[1][0] >= scored[0][0] - 0.02 and scored[0][0] < 0.9:
        return {"id": None, "name": None, "confidence": "ambiguous",
                "alternatives": [w.get("name") for _, w in scored[:6]]}
    best = scored[0][1]
    return {"id": int(best["weakness_id"]) if str(best.get("weakness_id", "")).isdigit() else best.get("weakness_id"),
            "name": best.get("name"),
            "confidence": "exact" if scored[0][0] > 0.95 else "fuzzy",
            "alternatives": [w.get("name") for _, w in scored[1:4]]}


def resolve_scope(db, handle: str, query: str | int | None) -> dict:
    """Resolve a structured scope by row id or asset identifier (exact→suffix→substr).

    Returns the cached scope row + match quality, or {} when unmatched.
    """
    if query is None or str(query).strip() == "":
        return {}
    scopes = db.get_scopes(handle)
    q = str(query).strip().lower()
    if str(query).isdigit():
        for s in scopes:
            if str(s.get("id")) == q:
                return {**s, "match": "id"}
    for s in scopes:
        if (s.get("asset_identifier") or "").lower() == q:
            return {**s, "match": "exact"}
    for s in scopes:
        ident = (s.get("asset_identifier") or "").lower()
        if q in ident or ident in q:
            return {**s, "match": "partial"}
    return {}


_STOPWORDS = {"issue", "issues", "vulnerability", "vulnerabilities", "information",
              "disclosure", "bug", "bugs", "other", "miscellaneous", "from", "with",
              "that", "this", "into", "when", "user", "users", "functionality"}


def _exclusion_hits(exclusions: list[dict], title: str, description: str) -> list[str]:
    """Flag reward-exclusion categories sharing signal tokens with the report."""
    hay = set(_norm(f"{title} {description[:600]}").split()) - _STOPWORDS
    hits = []
    for e in exclusions:
        cat = (e.get("attributes") or {}).get("category") or ""
        toks = set(_norm(cat).split()) - _STOPWORDS
        shared = {t for t in toks & hay if len(t) > 3}
        if len(shared) >= 2:
            hits.append(cat)
    return hits


def preflight(db, handle: str, *, weakness=None, scope=None,
              title: str = "", description: str = "", severity: str | None = None) -> dict:
    """Everything checkable before a submission, cache-only.

    Returns a structured verdict: ok (no blockers), warnings[], blockers[].
    """
    result: dict = {"handle": handle, "ok": True, "blockers": [], "warnings": []}
    prog = db.get_program(handle)
    if not prog:
        result["blockers"].append(f"program '{handle}' not in cache — run `h1x sync`")
        result["ok"] = False
        return result
    result["program"] = {k: prog.get(k) for k in
                         ("handle", "name", "state", "offers_bounties", "triage_active")}
    sub_state = prog.get("submission_state")
    if sub_state and sub_state != "open":
        result["blockers"].append(
            f"program submission_state is '{sub_state}', not open — reports will be rejected")
    elif not prog.get("triage_active"):
        result["warnings"].append("program is not marked triage_active")

    w = resolve_weakness(db, handle, weakness)
    result["weakness"] = w
    if weakness is not None:
        if w["confidence"] == "unlisted":
            result["warnings"].append(
                f"weakness_id {weakness} not in {handle}'s accepted list")
        elif w["confidence"] == "ambiguous":
            result["warnings"].append(
                f"weakness '{weakness}' is ambiguous — pick one: {w['alternatives'][:4]}")
        elif w["confidence"] == "no_match":
            result["warnings"].append(
                f"weakness '{weakness}' matched nothing — alternatives: {w['alternatives'][:3]}")

    s = resolve_scope(db, handle, scope)
    if scope is not None:
        if not s:
            result["blockers"].append(f"scope '{scope}' not found in {handle}'s cached scopes")
        elif not s.get("eligible_for_submission"):
            result["blockers"].append(
                f"scope '{s.get('asset_identifier')}' is OUT OF SCOPE — submissions on it violate policy")
        else:
            result["scope"] = {k: s.get(k) for k in
                               ("id", "asset_type", "asset_identifier", "eligible_for_bounty",
                                "max_severity", "instruction")}
            if not s.get("eligible_for_bounty"):
                result["warnings"].append(
                    f"'{s.get('asset_identifier')}' is in-scope but NOT bounty-eligible")
            mx = (s.get("max_severity") or "").lower()
            if mx and mx in SEVERITIES:
                result["scope"]["max_severity_note"] = f"program caps severity at '{mx}' for this asset"
            if description:
                from .reportfmt import scope_mismatch
                mismatch = scope_mismatch(s, f"{title}\n{description}")
                if mismatch:
                    result["warnings"].append(mismatch)
    sev = (severity or "").lower()
    if sev in SEVERITIES and result.get("scope", {}).get("max_severity") in SEVERITIES:
        if SEVERITIES.index(sev) > SEVERITIES.index(result["scope"]["max_severity"]):
            result["warnings"].append(
                f"severity {sev} exceeds this asset's max_severity "
                f"{result['scope']['max_severity']}")
    result["exclusion_hits"] = _exclusion_hits(
        db.get_exclusions(handle), title, description)
    if result["exclusion_hits"]:
        result["warnings"].append(
            f"possible reward-exclusion overlap: {', '.join(result['exclusion_hits'][:3])}")
    if result["blockers"]:
        result["ok"] = False
    return result


def build_report_body(finding: dict) -> str:
    """Finding dict (BountyHound-style or ad-hoc) → H1 vulnerability_information."""
    title = finding.get("title") or "Vulnerability report"
    desc = finding.get("description") or ""
    steps = finding.get("reproduction_steps") or finding.get("steps") or ""
    refs = finding.get("evidence_ids") or finding.get("references") or []
    parts = [f"## Summary\n\n{desc or title}"]
    if steps:
        parts.append(f"## Steps To Reproduce\n\n{steps}")
    if refs:
        items = "\n".join(f"- `{r}`" for r in refs)
        parts.append(f"## Supporting Material/References\n\n{items}")
    return "\n\n".join(parts)


def dupe_check(client, title: str, handle: str | None = None,
               limit: int = 10) -> dict:
    """Live duplicate research: your reports on the program, then disclosed
    hacktivity keyword candidates. Needs an API client (not cache-only)."""
    from .reportfmt import title_keywords
    keys = title_keywords(title)
    if not keys:
        return {"keywords": [], "mine": [], "hacktivity": []}
    want = set(keys)
    mine = []
    for r in client.my_reports():
        a = r.get("attributes") or {}
        prog = ((r.get("relationships") or {}).get("program", {}).get("data") or {}
                ).get("attributes", {}).get("handle")
        if handle and prog and prog.lower() != handle.lower():
            continue
        overlap = want & set(title_keywords(a.get("title") or "", 30))
        if len(overlap) >= max(2, len(want) // 2):
            mine.append({"score": len(overlap), "id": r.get("id"),
                         "title": a.get("title"), "state": a.get("state"),
                         "created": (a.get("created_at") or "")[:10],
                         "program": prog})
    mine.sort(key=lambda x: -x["score"])
    if mine and any(_norm_title(m["title"] or "") == _norm_title(title)
                    and (m.get("program") or "").lower() == (handle or "").lower()
                    for m in mine):
        exact = True
    else:
        exact = False
    found, seen = [], set()
    queries = [" AND ".join(keys[:3])] + [f"{keys[0]} AND {k}" for k in keys[1:4]] + [keys[0]]
    for q in dict.fromkeys(queries):
        lucene = f"({q}) AND disclosed:true"
        try:
            rows = list(_limit(client.hacktivity({"queryString": lucene, "sort": "-disclosed_at"}), limit))
        except Exception:
            continue
        for r in rows:
            rid = str(r.get("id"))
            if rid in seen:
                continue
            seen.add(rid)
            a = r.get("attributes") or {}
            prog = ((r.get("relationships") or {}).get("program", {}).get("data") or {}
                    ).get("attributes", {})
            if handle and (prog.get("handle") or "").lower() != handle.lower():
                continue
            found.append({"score": len(want & set(title_keywords(a.get("title") or "", 30))),
                          "id": r.get("id"), "title": a.get("title"),
                          "severity": a.get("severity_rating"),
                          "disclosed": (a.get("disclosed_at") or "")[:10]})
        if len(found) >= limit:
            break
    found.sort(key=lambda x: -x["score"])
    return {"keywords": keys, "exact_title_dup": exact,
            "mine": mine[:limit], "hacktivity": found[:limit]}


def _limit(it, n):
    for i, x in enumerate(it):
        if i >= n:
            return
        yield x


def _norm_title(t: str) -> str:
    return re.sub(r"\W+", " ", (t or "").lower()).strip()


def load_finding(path: str | Path) -> dict:
    """Load a finding JSON (BountyHound finding, h1x export, or hand-written)."""
    data = json.loads(Path(path).expanduser().read_text())
    if isinstance(data, list):
        if not data:
            raise ValueError("finding file is an empty list")
        data = data[0]
    if not isinstance(data, dict):
        raise ValueError("finding file must be a JSON object (or list with one)")
    return data


def title_for(vuln_class: str, asset: str, impact: str = "") -> str:
    """Compose an H1-style title: '[class] at [asset] leading to [impact]'."""
    t = f"{vuln_class} at {asset}".strip()
    if impact:
        t += f" leading to {impact}"
    return t[:200]
