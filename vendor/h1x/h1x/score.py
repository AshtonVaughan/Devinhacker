"""Program scoring — rank targets for payout volume and quality."""

from __future__ import annotations

import math
import re
import statistics
from typing import Any

# severity-tagged dollar amounts found in policy bounty tables
SEV_RE = re.compile(r"\b(exceptional|critical|high|medium|moderate|low)\b", re.I)
AMT_RE = re.compile(r"\$\s*(\d[\d,]*(?:\.\d+)?)\s*([kKmM])?")

# weakness classes that produce high volumes of low/medium-severity findings
EASY_WEAKNESSES = (
    "cross-site scripting", "xss", "csrf", "cross-site request forgery",
    "idor", "insecure direct object", "information disclosure",
    "sensitive data", "open redirect", "business logic", "rate limit",
    "improper authentication", "ssrf", "server-side request forgery",
    "missing authorization", "improper authorization", "privilege escalation",
    "deserialization", "path traversal", "command injection", "sql injection",
)


def _amounts(line: str) -> list[float]:
    out = []
    for m in AMT_RE.finditer(line):
        v = float(m.group(1).replace(",", ""))
        mult = (m.group(2) or "").lower()
        if mult == "k":
            v *= 1_000
        elif mult == "m":
            v *= 1_000_000
        out.append(v)
    return out


# sane ceilings — "low" bounties never exceed ~$3k, "medium" ~$20k; bigger
# numbers on those lines are impact examples, not tier payouts
TIER_CAPS = {"low": 3_000, "medium": 20_000, "high": 100_000, "critical": 10**9}


def _severity_kws(line: str) -> set[str]:
    """Severity keywords, skipping hyphenated compounds like 'low-interaction'."""
    out = set()
    for m in SEV_RE.finditer(line):
        if line[m.end():].startswith("-"):
            continue
        out.add(m.group(1).lower())
    return out


def payout_tiers(policy_text: str) -> dict[str, list[float]]:
    """Extract severity-tiered dollar amounts from a policy's bounty table text."""
    tiers = {"critical": [], "high": [], "medium": [], "low": []}
    generic = []
    for raw_line in (policy_text or "").splitlines():
        line = raw_line.lower()
        if "up to $" in line:      # exceptional/bonus payouts, not tier rates
            continue
        amts = _amounts(line)
        if not amts:
            continue
        kws = _severity_kws(line)
        hit = False
        for tier, keys in (("critical", {"exceptional", "critical"}),
                           ("high", {"high"}),
                           ("medium", {"medium", "moderate"}),
                           ("low", {"low"})):
            if kws & keys:
                tiers[tier] += [a for a in amts if a <= TIER_CAPS[tier]]
                hit = True
        if not hit:
            generic += amts
    # programs that publish flat tables without tier words — treat small
    # amounts as medium/low candidates
    if not any(tiers.values()) and generic:
        small = [a for a in generic if a <= 5000]
        if small:
            tiers["medium"] = small
    return tiers


def low_med_payout(policy_text: str) -> tuple[float | None, float | None, bool]:
    """(typical low payout, typical medium payout, published_table?)."""
    t = payout_tiers(policy_text)
    low = statistics.median(t["low"]) if t["low"] else None
    med = statistics.median(t["medium"]) if t["medium"] else None
    # fallback: only amounts plausible as low/med payouts — never exceptional
    # tier values (a "$25,000 critical" is not a medium payout)
    if low is None and med is None:
        plausible = sorted(a for v in t.values() for a in v if a <= 20_000)
        if len(plausible) >= 2:
            med = plausible[len(plausible) // 2]
            low = plausible[0]
    published = low is not None or med is not None
    return low, med, published


def weakness_hits(weakness_names: list[str]) -> int:
    names = " | ".join(weakness_names).lower()
    return sum(1 for w in EASY_WEAKNESSES if w in names)


def score_program(p: dict, bounty_assets: int, weakness_names: list[str]) -> dict:
    """Score a program for 'lots of low-medium payouts that pay well'."""
    low, med, published = low_med_payout(p.get("policy") or "")
    wh = weakness_hits(weakness_names)

    # payout quality: favor programs publishing decent low/medium tiers
    pay_q = ((low or 0) * 0.4 + (med or 0) * 0.6)
    if not published:
        pay_q = 150.0  # unknown: neutral floor, flag in output

    # volume: bounty-eligible in-scope assets (diminishing returns, log-scaled)
    vol = math.log10(bounty_assets + 1)

    # coverage of easy bug classes (caps at 4 — huge weakness lists saturate)
    weak = 1.0 + min(wh, 4) * 0.15

    mult = 1.0
    if p.get("fast_payments"):
        mult *= 1.15
    if p.get("open_scope"):
        mult *= 1.10
    if p.get("gold_standard_safe_harbor"):
        mult *= 1.05
    if p.get("triage_active"):
        mult *= 1.05

    score = pay_q * vol * weak * mult
    return {
        "score": score, "low": low, "med": med, "published": published,
        "weak_hits": wh, "bounty_assets": bounty_assets,
    }


def median_award(hacktivity_items: list[dict]) -> tuple[int, float | None]:
    """(n reports, median awarded amount) from hacktivity items."""
    amts = [
        (i.get("attributes") or {}).get("total_awarded_amount")
        for i in hacktivity_items
    ]
    amts = [a for a in amts if isinstance(a, (int, float)) and a > 0]
    return len(hacktivity_items), (statistics.median(amts) if amts else None)
