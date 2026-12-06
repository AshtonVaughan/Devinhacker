"""Report-file format + markdown linter + CVSS 3.x — ported from exo-h1-submit.

A report file is markdown with a front-matter header:

    ---
    program: security          # required
    title: Stored XSS in ...   # required
    severity: high             # none|low|medium|high|critical
    weakness: cwe-79           # id, cwe-NNN, or a name fragment
    scope: hackerone.com       # structured scope id or asset identifier
    cvss: CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:N   # optional
    ---
    ## Summary:
    ...
    ## Impact                  # the LAST top-level Impact section becomes
    What an attacker gains.    # the API's separate `impact` field
"""

from __future__ import annotations

import re

SEVERITIES = ("none", "low", "medium", "high", "critical")
FM_KEYS = {"program", "title", "severity", "weakness", "scope", "cvss"}


class ReportFileError(Exception):
    pass


def parse_report(path: str) -> tuple[dict, str, str]:
    """Returns (meta, body, impact)."""
    with open(path, encoding="utf-8-sig") as f:
        raw = f.read().replace("\r\n", "\n")
    m = re.match(r"\A---\n(.*?)\n---\n?(.*)\Z", raw, re.S)
    if not m:
        raise ReportFileError(f"{path}: missing front-matter header (--- ... ---)")
    meta = {}
    for n, line in enumerate(m.group(1).split("\n"), 2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if ":" not in line:
            raise ReportFileError(f"{path}:{n}: expected 'key: value', got {line!r}")
        k, v = line.split(":", 1)
        k = k.strip().lower()
        v = re.sub(r"\s+#.*$", "", v).strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        if k not in FM_KEYS:
            raise ReportFileError(f"{path}:{n}: unknown key {k!r} (allowed: {', '.join(sorted(FM_KEYS))})")
        meta[k] = v
    body, impact = split_impact(m.group(2))
    return meta, body.strip(), impact.strip()


def fence_mask(lines: list[str]) -> list[bool]:
    """True for lines inside (or delimiting) a fenced code block."""
    mask, fence = [], None
    for line in lines:
        s = line.lstrip()
        if fence is None:
            fm = re.match(r"(`{3,}|~{3,})", s)
            if fm:
                fence = fm.group(1)[0] * 3
                mask.append(True)
                continue
            mask.append(False)
        else:
            mask.append(True)
            if s.startswith(fence) and s.strip(fence[0]).strip() == "":
                fence = None
    return mask


def split_impact(text: str) -> tuple[str, str]:
    """Pull the last top-level 'Impact' section out of the body."""
    lines = text.split("\n")
    mask = fence_mask(lines)
    heads = [(i, re.match(r"(#{1,6})\s+(.*?)\s*#*\s*$", l)) for i, l in enumerate(lines) if not mask[i]]
    heads = [(i, len(h.group(1)), h.group(2)) for i, h in heads if h]
    if not heads:
        return text, ""
    top = min(level for _, level, _ in heads)
    idx = None
    for i, level, title in heads:
        if level == top and re.fullmatch(r"impact:?", title.strip(), re.I):
            idx = i
    if idx is None:
        return text, ""
    end = len(lines)
    for i, level, _ in heads:
        if i > idx and level <= top:
            end = i
            break
    impact = "\n".join(lines[idx + 1:end])
    body = "\n".join(lines[:idx] + lines[end:])
    return body, impact


# --------------------------------------------------------------- CVSS 3.x

CVSS_WEIGHTS = {
    "AV": {"N": 0.85, "A": 0.62, "L": 0.55, "P": 0.2}, "AC": {"L": 0.77, "H": 0.44},
    "UI": {"N": 0.85, "R": 0.62}, "S": {"U": None, "C": None},
    "C": {"H": 0.56, "L": 0.22, "N": 0.0}, "I": {"H": 0.56, "L": 0.22, "N": 0.0},
    "A": {"H": 0.56, "L": 0.22, "N": 0.0},
    "PR": {"N": 0.85, "L": 0.62, "H": 0.27},
}
CVSS_PR_CHANGED = {"N": 0.85, "L": 0.68, "H": 0.5}


def _roundup(x: float) -> float:
    i = int(round(x * 100000))
    return i / 100000.0 if i % 10000 == 0 else (i // 10000 + 1) / 10.0


def cvss_score(vector: str) -> tuple[float, str, str]:
    """Base score, rating and canonical vector for a CVSS 3.0/3.1 vector."""
    m = re.fullmatch(r"(?:CVSS:(3\.[01])/)?(.+)", vector.strip(), re.I)
    if not m:
        raise ValueError(f"bad vector {vector!r}")
    metrics: dict = {}
    for part in m.group(2).split("/"):
        if ":" not in part:
            raise ValueError(f"bad metric {part!r}")
        k, v = part.upper().split(":", 1)
        if k not in CVSS_WEIGHTS or v not in CVSS_WEIGHTS[k]:
            raise ValueError(f"bad metric {part!r}")
        if k in metrics:
            raise ValueError(f"metric {k} given twice")
        metrics[k] = v
    missing = [k for k in ("AV", "AC", "PR", "UI", "S", "C", "I", "A") if k not in metrics]
    if missing:
        raise ValueError("missing metric(s): " + ", ".join(missing))
    changed = metrics["S"] == "C"
    w = CVSS_WEIGHTS
    pr = (CVSS_PR_CHANGED if changed else w["PR"])[metrics["PR"]]
    iss = 1 - (1 - w["C"][metrics["C"]]) * (1 - w["I"][metrics["I"]]) * (1 - w["A"][metrics["A"]])
    impact = 7.52 * (iss - 0.029) - 3.25 * (iss - 0.02) ** 15 if changed else 6.42 * iss
    expl = 8.22 * w["AV"][metrics["AV"]] * w["AC"][metrics["AC"]] * pr * w["UI"][metrics["UI"]]
    score = 0.0 if impact <= 0 else _roundup(min((1.08 if changed else 1.0) * (impact + expl), 10))
    rating = "none" if score == 0 else "low" if score < 4 else "medium" if score < 7 else "high" if score < 9 else "critical"
    canonical = f"CVSS:{m.group(1) or '3.1'}/" + "/".join(f"{k}:{metrics[k]}" for k in ("AV", "AC", "PR", "UI", "S", "C", "I", "A"))
    return score, rating, canonical


# --------------------------------------------------------------- lint

VIDEO_HOSTS = r"(youtube\.com|youtu\.be|loom\.com|vimeo\.com|drive\.google\.com|dropbox\.com|streamable\.com)"
PLACEHOLDER_RE = re.compile(
    r"\[(?:first step|second step|what you observe|request that demonstrates the issue"
    r"|attached file or reference, described by name|none recorded[^\]]*|Describe the impact[^\]]*"
    r"|What the vulnerability is[^\]]*|What an attacker gains[^\]]*|Bug class|add step|add details[^\]]*)\]",
    re.I)
LOCAL_PATH_RE = re.compile(r"(?:[A-Za-z]:\\Users\\[^\\\s`\"]+|/(?:home|Users)/[^/\s`\"]+)")
TEMPLATE = """---
program: {program}
title: {title}
severity: {severity}
# cvss: CVSS:3.1/AV:N/AC:L/PR:N/UI:N/S:U/C:H/I:H/A:N   (optional: derives severity)
weakness: {weakness}
scope: {scope}
---
## Summary:
[What the vulnerability is, where it is, and what it lets an attacker do. Two or three sentences.]

## Steps To Reproduce:
1. [first step]
1. [second step]
1. [what you observe]

```http
[request that demonstrates the issue]
```

## Supporting Material/References:
* [attached file or reference, described by name]

## Impact
[What an attacker gains, against whom, and under what preconditions.]
"""


def strip_code(text: str) -> str:
    lines = text.split("\n")
    mask = fence_mask(lines)
    kept = "\n".join("" if mask[i] else l for i, l in enumerate(lines))
    return re.sub(r"`[^`\n]*`", "", kept)


def lint(meta: dict, body: str, impact: str) -> tuple[list, list]:
    """H1-rendering-aware report linter. Returns (errors, warnings)."""
    errors, warns = [], []
    for k in ("program", "title"):
        if not meta.get(k):
            errors.append(f"front matter: '{k}' is required")
    if not body:
        errors.append("report body is empty")
    if not impact:
        errors.append("no top-level 'Impact' section found (the API requires a separate impact field)")
    sev = (meta.get("severity") or "").lower()
    if not sev:
        warns.append("no severity set: many programs reject this with 422")
    elif sev not in SEVERITIES:
        errors.append(f"severity must be one of {', '.join(SEVERITIES)} (got {sev!r})")
    title = meta.get("title", "")
    if len(title) > 150:
        warns.append(f"title is {len(title)} chars; keep it under ~150")
    if title and len(title) < 15:
        warns.append("title is very short; say what the bug is, where, and what it leads to")
    if title and re.fullmatch(
            r"(?i)\W*(xss|sqli|sql injection|idor|ssrf|csrf|rce|bug|vulnerability|security issue|open redirect)\W*", title):
        warns.append("title is only a bug class; add the affected feature or endpoint and the impact")

    prose = strip_code(body + "\n" + impact)
    for ref in sorted(set(re.findall(r"\{F\d+\}", prose))):
        warns.append(f"{ref}: attachment embed — only resolves if that attachment id exists on the report/draft")
    for ref in sorted(set(re.findall(r"(?<![\w{/#-])F\d{1,9}\b(?!\})", prose))):
        warns.append(f"bare token {ref} will be auto-linked as an attachment; wrap it in backticks if it is not one")
    for host in sorted(set(re.findall(VIDEO_HOSTS, prose, re.I))):
        warns.append(f"link to {host}: H1 requires videos/PoCs as attached files, not external links")
    if re.search(r"(?<![\w`])@[A-Za-z][\w-]{2,}", prose):
        warns.append("'@name' outside code will render as a HackerOne user mention")
    if re.search(r"(?<![\w&/`])#\d{4,}\b", prose):
        warns.append("'#12345' outside code will render as a link to that report id")

    lines = body.split("\n")
    mask = fence_mask(lines)
    if mask and mask[-1] and sum(1 for l, m in zip(lines, mask) if m and re.match(r"\s*(`{3,}|~{3,})", l)) % 2:
        errors.append("unclosed code fence in the body")
    for i, line in enumerate(lines):
        if mask[i] or not re.match(r"\s*\|?[\s:]*-{3,}[\s:|-]*$", line) or "|" not in line:
            continue
        if i >= 2 and lines[i - 2].strip() and "|" in lines[i - 1]:
            warns.append(f"table starting {lines[i - 1].strip()[:40]!r}: needs a blank line before it or it will not render")
    if not re.search(r"^#{1,6}\s+.*(steps|reproduc|proof of concept|poc)", body, re.I | re.M):
        warns.append("no 'Steps To Reproduce' style heading found")
    if re.search(r"^#{1,6}\s+impact:?\s*$", strip_code(body), re.I | re.M):
        warns.append("body still contains an Impact heading; H1 appends its own '## Impact' — it will appear twice")
    placeholders = sorted(set(PLACEHOLDER_RE.findall(body + "\n" + impact + "\n" + title)))
    if placeholders:
        warns.append(f"{len(placeholders)} unfilled template placeholder(s), e.g. {placeholders[0]}")
    local = sorted(set(LOCAL_PATH_RE.findall(body + "\n" + impact)))
    if local:
        warns.append(f"local file path in the report ({local[0]}...): exposes your username and means nothing to triage")
    if re.search(r"<(script|img|iframe|svg|a)\b", prose, re.I):
        warns.append("raw HTML outside code will not render; put payloads in backticks or a code block")
    return errors, warns


def apply_cvss(meta: dict, body: str) -> tuple[str, list, list, list]:
    """cvss: front-matter → derive/cross-check severity + record vector in body.
    Returns (body, info, errors, warns)."""
    info, errors, warns = [], [], []
    vector = meta.get("cvss")
    if not vector:
        return body, info, errors, warns
    try:
        score, rating, canonical = cvss_score(vector)
    except ValueError as e:
        errors.append(f"cvss: {e}")
        return body, info, errors, warns
    info.append(f"cvss: {canonical} = {score} ({rating})")
    given = (meta.get("severity") or "").lower()
    if not given:
        meta["severity"] = rating
        info.append(f"severity: {rating} (derived from the CVSS vector)")
    elif given in SEVERITIES and given != rating:
        warns.append(f"severity {given} does not match the CVSS vector, which scores {score} ({rating})")
    if canonical not in body:
        body = body.rstrip() + f"\n\n**CVSS:** `{canonical}` ({score} {rating.capitalize()})"
    return body, info, errors, warns


def scope_mismatch(scope_attrs: dict, text: str) -> str | None:
    """Warn when the report's URLs never touch the chosen asset."""
    asset = (scope_attrs.get("asset_identifier") or "").lower()
    kind = (scope_attrs.get("asset_type") or "").upper()
    if kind not in ("URL", "WILDCARD", "DOMAIN", "API") or not asset:
        return None
    host = re.sub(r"^[a-z]+://", "", asset).split("/")[0].lstrip("*.")
    hosts = {h.lower() for h in re.findall(r"https?://([A-Za-z0-9.-]+)", text)}
    if not host or not hosts:
        return None
    if any(h == host or h.endswith("." + host) for h in hosts):
        return None
    return f"none of the URLs in the report ({', '.join(sorted(hosts)[:4])}) are on the chosen asset {asset}"


STOPWORDS = set("a an and are as at be by for from has have in into is it its of on or that the this to via with without allows "
                "allow leads lead can could when which user users attacker any all not no due through using use".split())


def title_keywords(title: str, limit: int = 6) -> list[str]:
    words = [w for w in re.findall(r"[A-Za-z0-9][A-Za-z0-9_.\-/]{2,}", title.lower()) if w not in STOPWORDS]
    seen, out = set(), []
    for w in sorted(words, key=len, reverse=True):
        if w not in seen:
            seen.add(w)
            out.append(w)
    return out[:limit]


def safe_name(name: str) -> str:
    """Attachment filename hardening: strip traversal + Windows reserved names."""
    import os
    name = os.path.basename(str(name or "").replace("\\", "/"))
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if not name or re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        name = "file_" + name
    return name[:150]


def report_id(value: str) -> str:
    """Accept '1234', '#1234', or a report URL."""
    rid = re.sub(r"^.*/reports/", "", str(value)).lstrip("#").split("?")[0].strip("/")
    if not rid.isdigit():
        raise ReportFileError(f"not a report id or URL: {value}")
    return rid
