# ACCOUNTS — <slug>

> Researcher-controlled accounts only. Record what exists, never credentials —
> credentials live in Devin secrets, referenced here by env name only.

## Secret convention

The session reads creds from env vars named `CREDS_<SLUG>_<ROLE>` in the form
`user:pass` (SLUG = engagement slug, uppercase, `-`→`_`). Plus-addressing for
self-registered identities: `ashtonvaughan+<slug>-a@<domain>`,
`ashtonvaughan+<slug>-b@<domain>`.

| Role | Env var | Status | Notes |
|---|---|---|---|
| member-a | `CREDS_<SLUG>_A` | active / pending / missing | primary test identity |
| member-b | `CREDS_<SLUG>_B` | active / pending / missing | second tenant — required for IDOR/authz |
| admin/org-owner | `CREDS_<SLUG>_ADMIN` | — | if the product has role tiers |
| unauth | — | n/a | always available |

## Provisioning log

- <ts> attempted self-signup <flow> → <result: verified / captcha-wall / kyc-wall / domain-restricted>
- <ts> requested from owner via PAUSE-REQUEST email → <result>
