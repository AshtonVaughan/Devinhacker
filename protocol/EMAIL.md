# EMAIL — the human uplink

Both operator accounts have Gmail MCP connected. Email is your channel to the
human for exactly two things: **VERIFIED findings** and **pause requests**.
Nothing else generates mail — noise kills the channel's value.

`$OWNER_EMAIL` is the human's address (Devin secret, injected as env). If it is
unset, email is skipped silently — never block a rotation or a HALT on a
missing email address; write `EMAIL-SKIPPED: no OWNER_EMAIL` in PROGRESS.md.

## When you send

| Event | Subject | Then |
|---|---|---|
| Verifier-lane promotes a finding to VERIFIED | `[DevinHacker] VERIFIED F-NNN — <class> — <asset>` | Continue working; no reply needed |
| You intend to stop for ANY non-rotation reason (HALT, BLOCKED, exhaustion, can't proceed) | `[DevinHacker] PAUSE-REQUEST — <slug> — <one-line reason>` | **Wait for reply — do not stop** |
| Respawn failed (no PAT, API error) after rotation checkpoint | `[DevinHacker] ROTATION-FAILED — <slug>` | Wait for reply — do not stop |

Rotation itself (the normal respawn path) does **not** email — it's routine
maintenance, not a decision.

## The pause-request contract

A session that wants to stop does not get to simply stop — that's the human's
call, not yours. Sequence:

1. Checkpoint all state first (`checkpoint.sh` — the email is not the record).
2. Send the PAUSE-REQUEST email (template below).
3. Poll the inbox every ~5 minutes for a reply on that thread.
4. Reply `continue` (any casing, plus anything else) → append a `RESUMED by
   owner email` note to PROGRESS.md, checkpoint, and continue the loop. If the
   reason for pausing still exists (e.g. HALT on real-user data), a `continue`
   does NOT authorize crossing the fence — it authorizes moving to other
   in-scope work. The fence is never overruled by email.
5. Any other reply → obey it as a human directive; record it verbatim in
   PROGRESS.md.
6. **Silence for 12 hours** → then you may actually stop: write
   `HALT: owner-silent-12h` in the ledger, final checkpoint, terminate.
   Twelve hours of waiting costs nothing — you sleep idle, you do not spin.

## Templates — send these verbatim, filled

### Findings alert

```
Subject: [DevinHacker] VERIFIED F-NNN — <class> — <asset>

Engagement: <program> (<slug>)
Finding: F-NNN — <one-line title>
Class: <idor|sqli|xss|...>
Severity est: <CVSS score + rating>
Verified by: <verifier session id> at <ts> (re-executed repro)

What it is: <2-3 sentences, scoped language>
Evidence: state repo -> <slug>/FINDINGS/F-NNN/ (+ CAPTURES, REPRO)
Report draft: state repo -> <slug>/reports/

Ledger: <entry ids>. Nothing was submitted — awaiting your review.
```

### Pause request

```
Subject: [DevinHacker] PAUSE-REQUEST — <slug> — <reason in 6 words>

Engagement: <program> (<slug>)
Reason I intend to pause: <exact trigger — HALT condition / BLOCKED / exhausted / other>
State: cycle <n>, <open/closed counts from ledger stats>, <open signals>
Last position: <TREE.md node>
Options:
  - reply "continue"   -> I resume the loop (fence conditions still apply)
  - reply anything else -> I treat it as a directive

I'm waiting, not stopped. Auto-halt only after 12h of silence.
```

### Rotation failure

```
Subject: [DevinHacker] ROTATION-FAILED — <slug>

The session hit the rotation threshold but could not spawn its successor
(<why: no DEVIN_PAT / API error code>). State is fully pushed.

To continue: start a new SWE-2.1 Max session on the Devinhacker repo and
type: resume <slug>

Or reply "continue" to have me retry the spawn.
```

## How to send via Gmail MCP

Use the connected Gmail MCP tools: `gmail_send` with `to: $OWNER_EMAIL`, the
subject and plain-text body above. For pause polling: `gmail_list`/`gmail_wait`
with a query on the subject line (e.g. `subject:"PAUSE-REQUEST — <slug>"`)
every ~5 minutes; read the reply with `gmail_get`/`gmail_thread`. Keep the
subject exact — the reply-matching depends on it.

## Discipline

- One email per event. Never re-send, never "remind" — the 12h wait IS the
  reminder mechanism.
- The email is a notification, not the record — ledger + pushed files remain
  the source of truth. If send fails, log `EMAIL-FAILED` in PROGRESS.md and
  proceed as if sent (the wait/fallback semantics still apply).
- Findings emails go out only AFTER verifier-lane VERIFIED — never on
  candidate/SIGNAL state. Premature alerts train the human to ignore you.
