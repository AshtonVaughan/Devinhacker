# F-NNN — <one-line title>

> Authorized engagement — <program> (hackerone), scope: <slug>/SCOPE.md

- **Status**: candidate | VERIFIED | refuted
- **Class**: <idor|sqli|xss|ssrf|logic|race|...>
- **Ledger refs**: L-####, L-####
- **Severity estimate**: <CVSS vector + score via h1x cvss>
- **Asset**: <in-scope endpoint/asset>

## Hypothesis

<what the vuln is, concretely: which endpoint, which input, which boundary>

## Oracle used

<the mechanical check that judged it — replay-diff / callback / timing / state>

## Reproduction

`REPRO/repro-F-NNN.sh` — self-contained, run by verifier lane unmodified.

```bash
# paste the key requests here too for human review
```

## Captured evidence

- `CAPTURES/cap-####.txt` — request + response showing the effect
- `CAPTURES/cap-####.txt` — baseline/control

## Impact

<what an attacker gains — stated via the marker-object demonstration, not
speculation>

## Scope + exclusions check

- In-scope per: <SCOPE.md line>
- Not in exclusions per: <SCOPE.md line>
- Dupe check (`h1x dupes`/`hacktivity`): <result>
- Preflight (`h1x preflight`): <result>

## Verification record

- Claimant session: <id> @ <ts>
- Verifier session: <id> @ <ts> — verdict: <re-executed, matched/failed>
