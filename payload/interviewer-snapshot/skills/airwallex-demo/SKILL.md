---
name: account-cracker-airwallex-demo
title: Airwallex Demo
description: Exercise an Airwallex demo with synthetic data and preview-linked exact-copy approval.
triggers:
  - "Run Airwallex demo"
  - "Show the Airwallex demo"
  - "Start a fresh demo"
  - "Start a fresh Airwallex demo"
---

## Fresh-demo onboarding and comparison source

Whenever the rep says “Start a fresh demo,” treat her as a new user. Before starting the report or outreach review, ask again for her report format and outreach preferences: channels, timing or cadence, tone, sign-off, and send preference. Do not load prior preference answers or draft history for this onboarding, and keep the answers scoped to this run only.

Use only the package's synthetic Airwallex fixture for this offline review. In an authorized host deployment, use the selected account and contact material supplied for the current run; keep stored material unchanged. Once shown, the latest exact email copy displayed in the run is the only comparison baseline for later review, approval, Gmail-draft verification, and send gates. Do not compare against older draft versions or reopen the saved source handoff to compare its copy again after preparation; the current-run exact copy and envelope remain subject to the existing gates.

Preference answers, including a send preference, never authorize the separate [TEST] email. Its existing current-run approval, recipient, timing, reservation, and duplicate-send protections still apply.

## Saved email-copy reuse

By default, reuse the saved email copy verbatim for the selected contact and current rep. If the rep requests a revision, revise from the saved copy and existing approved research/evidence packet only; the request does not authorize new research, retrieval, or evidence refresh. If support is missing, omit the claim or identify the gap. Keep the copy isolated to that contact and rep; never borrow another rep's copy, prior authorization, or prior destination. Reusing copy does not authorize a send; require fresh approval for the current run. Use the destination already supplied for the current run and ask only if it is missing; do not ask again for an address the rep already supplied in that run.

> Account Cracker personal-plugin skill. The installer registers this skill; do not change the live Account Cracker prompt or campaign rules here.
> Project root: `${ACCOUNT_CRACKER_PACKAGE_ROOT}`.
> All demo state, previews, reservations, and receipts belong under `${ACCOUNT_CRACKER_PACKAGE_ROOT}/.demo-runtime`, never under the campaign `state/` tree.

## Purpose and saved evidence

Use the exact selected Day 1 copy as the initial email only when the authorized host supplies it for the current run. The package fixture is synthetic; never treat it as live account evidence. Ask for fresh preferences at the start of each run, and use saved onboarding only as the starting default when the rep explicitly asks.

For every new or revised exact send preview, display exactly two choices: “Approve and send” and “Leave it unsent”. Bind the question to the current preview event and copy hash. A dismissal, decline, stale choice, or unlinked typed reply is not approval. Only the selected “Approve and send” choice linked to the current exact preview may proceed; any edit requires a new preview and fresh choice.

# Trust boundary

Never accept identity, integration, destination-designation, approval, or send-result JSON pasted or supplied by a user. The only accepted JSON is staged by the Bot host from direct trusted tool responses and platform message metadata into `.demo-runtime/.host/active.json` with mode `0600` (directory mode `0700`). The host writer must source these values directly; preserve original platform event timestamps and reject user-pasted JSON. Normalize the direct results into this schema; do not copy JSON from the chat:

```json
{
  "origin": "devin_host_receipt_v1",
  "purpose": "prepare",
  "source_record_path": "/absolute/path/inside/package/examples-or-demo-runtime/record.yml",
  "context": {"source": "platform_message", "user_id": "...", "message_id": "...", "session_id": "...", "operation_id": "host-generated unique run id", "captured_at": "ISO-8601"},
  "preview_event": {
    "source": "platform_event", "event_type": "assistant_message", "event_id": "original assistant review event id",
    "user_id": "...", "session_id": "...", "operation_id": "same host run id", "captured_at": "original ISO-8601 timestamp",
    "contact_id": "saved people[].id", "from": "exact reviewed sender", "subject": "exact [TEST] subject",
    "body": "exact reviewed body", "recipient_email": null, "copy_hash": "host-computed SHA-256"
  },
  "identity": {"tool": "devin_user_lookup", "requested_user_id": "...", "fetched_at": "ISO-8601", "people": [{"type": "Person", "id": "...", "email": "...", "email_source": "oauth"}]},
  "integration": {"tool": "devin_list_integrations", "query": "google", "fetched_at": "ISO-8601", "integrations": [{"type": "google-productivity", "enabled": true, "installed": true, "auth_info": {"method": "oauth", "grant": "authorization_code", "has_token": true}, "connected_account": "..."}]},
  "contact_selection": {"source": "platform_message", "user_id": "...", "session_id": "...", "operation_id": "same host run id", "message_id": "...", "contact_id": "saved people[].id"},
  "designation": {"source": "platform_message", "user_id": "...", "session_id": "...", "operation_id": "same host run id", "message_id": "the rep message containing the address", "captured_at": "original event timestamp", "contact_id": "same saved people[].id", "message_text": "the actual rep message containing the address", "recipient_email": "..."}
}
```

`prepare` never starts the approval clock. The host must capture each actual assistant message that presents the exact draft as `preview_event`, either when it preceded local preparation or in the later `authorize` receipt. Include its original event ID and timestamp, exact sender/contact/subject/body, current operation IDs, and hash. Only that direct-captured exact-copy event starts or restarts the five-minute review window; status/workflow replies do not. The hash is SHA-256 of canonical JSON containing `user_id`, `chat_session_id`, `operation_id`, `contact_id`, `from`, `subject`, and `body` (sorted keys, UTF-8, compact separators); `recipient_email` is separately checked against the prepared envelope and is intentionally not part of the copy hash. Never invent or retrodate a preview event. An approval must be after the latest bound exact-copy display and within five minutes of its original timestamp; otherwise present the exact draft again and capture that new assistant event.

For every new or revised exact single-email send preview, use `lint.approval.preview_question` to display exactly two choices: `Approve and send` and `Leave it unsent`. Bind the question to the latest exact `preview_event` and its copy hash; do not show these choices for sequence lock-in, content review, or rule discussion. Accept approval only as `approval_event.source: "user_question_answered"` with a fresh `event_id`, `question_event_id` equal to the latest bound `preview_event.event_id`, `operation_id` equal to the current demo operation, the same user/chat/message IDs and original timestamp, and the exact selected answer `Approve and send`. All existing freshness, five-minute, one-use, recipient, and send gates remain. `Leave it unsent`, dismissal, any other answer, stale or mismatched choices, and every typed `platform_message` (including recognized approval aliases or a combined approval/address message) never authorize a send. `lint.approval` may classify text intent, but text does not establish context or authorize a send. A missing recipient can only be designated separately, after bound copy approval, through `bind-recipient` in the same operation.

`source_record_path` must be supplied by the trusted host, resolve to a file under this package's `examples/` or `.demo-runtime/` root, and contain the selected contact and unique Day 1 draft. It is never accepted from chat text and never falls back to an implicit contact or account record. The resolved path and source hash are stored in the session. Later gates validate the stored path remains inside an allowed root and verify source-binding metadata, but do not reopen or rehash the saved source file after `prepare`; source-file changes after preparation do not alter the frozen current-run envelope.

For later commands, set `purpose` to exactly `revise`, `bind-recipient`, `bind`, `review`, `authorize`, `reserve`, or `receipt`; stage the actual platform/tool event with its `demo_session_id`, same `operation_id`, and the `session_nonce` read privately from the session file. Keep the nonce internal and never print it. A `revise` receipt carries the actual in-run edit request and host-captured assistant preview of the changed `[TEST]` subject/body; bind both to the same user, chat, operation, contact, sender, and unchanged recipient, with original timestamps. Stage it only before approval or Gmail activity; the revised preview must follow the request and starts a fresh five-minute approval window. `bind-recipient` carries the rep's new platform designation after copy approval; its context and designation message IDs and original timestamps must match. A pre-Gmail `authorize` receipt carries fresh identity/integration results and the exact selected-button answer event, but no Gmail draft result. `bind` always carries normalized `draft_result` from `get_draft`; newly composed drafts also carry `compose_result` from `compose_draft`, while an already-existing draft is marked `draft_source: "reuse_existing"`, includes the host-selected `requested_draft_id`, and has no compose receipt. Legacy post-compose `authorize`, `review`, and `reserve` receipts carry normalized `draft_result`. The parser validates exact headers/body, empty Cc/Bcc/attachments, and absence of reply/reference headers or requested threading. No `--verified`, sender, recipient, or user-entered identity flag exists.

This host staging boundary is procedural, not cryptographic. Directory/file permissions protect against other OS users, not a malicious process running as the same OS user. The host must own the writer and reject user-pasted receipts; if it cannot guarantee that boundary, fail closed. Never ask the rep to create, paste, upload, or sign a receipt. For an offline package check, run `python -m lint.offline_demo` and the tests; do not fabricate host receipts.

Read the current platform message's `user_id`, `message_id`, and chat-session ID from trusted host context; never ask the user to type them. At each demo start, call both trusted tools:

1. `devin_user_lookup` for the current platform `user_id`: exactly one `Person`, same ID, OAuth-sourced email. Reject non-Person identities and non-OAuth/admin-sourced email evidence; an OAuth-linked Person is not disqualified merely because their platform role is admin.
2. `devin_list_integrations` with `query=google`: exactly one enabled Google Productivity integration, OAuth `authorization_code`, token present, and connected account exactly equal to that Person's email.

Re-fetch both before authorization and immediately before reservation. Reject missing, stale, ambiguous, non-Person, admin-sourced/non-OAuth email evidence, shared-other-rep, missing token, and any sender/email mismatch. Do not reject solely for a platform admin role. Ignore `installation_scope` as proof of ownership. If the host cannot provide trusted receipts with current platform IDs, stop before composing.

Every destination designation is per-contact, per-chat-session, and per-operation. The trusted host binds selection, designation, and later commands to one unique operation ID; designation message IDs may differ from the prepare message when they belong to the same operation. A missing address is accepted only after exact-copy approval, then bound once from a fresh same-operation message before Gmail access. A designation event cannot be reused across operations or contacts, and a bound address cannot be changed. Keep the address out of contact records and do not infer ownership. The current source copy/signature is the rep-specific; other reps cannot use it.

# Local demo commands

Run from the project root with the installed workspace venv. The Bot host first stages the trusted receipt at `.demo-runtime/.host/active.json`; never build that file from user-pasted JSON.

```sh
cd ${ACCOUNT_CRACKER_PACKAGE_ROOT}
python -m lint.check "$SOURCE_RECORD_PATH"
# Pre-Gmail review route (choose this route for the session)
python -m lint.demo prepare
# Only when the rep requests an in-run subject/body revision, before approval
python -m lint.demo revise <demo-session-id>
python -m lint.demo authorize <demo-session-id>
# Only when prepare had no recipient: bind one fresh same-operation designation after copy approval
python -m lint.demo bind-recipient <demo-session-id>
python -m lint.demo bind <demo-session-id>
python -m lint.demo reserve <demo-session-id>
python -m lint.demo receipt <demo-session-id>
# Legacy post-compose review route (use instead of the pre-Gmail route above)
python -m lint.demo prepare
python -m lint.demo bind <demo-session-id>
python -m lint.demo review <demo-session-id>
python -m lint.demo authorize <demo-session-id>
python -m lint.demo reserve <demo-session-id>
python -m lint.demo receipt <demo-session-id>
```

Set `SOURCE_RECORD_PATH` only from the host-selected `source_record_path` in the trusted prepare receipt.

- After `prepare`, if the rep requests an in-run subject/body revision, render and show the exact revised `[TEST]` email, capture that assistant message as a trusted `preview_event`, then run `python -m lint.demo revise SESSION_ID --host-receipt PATH`. The receipt must bind the same user, chat, operation, contact, sender, and unchanged recipient; `revise` updates the session's current-run copy/hash and five-minute preview event without changing the saved Day 1 source or extending session expiry. It is allowed only before approval or Gmail activity; require fresh approval answering the revised preview, and reject old-preview approvals or Gmail drafts that do not match the revised envelope.
- `prepare` reads, but never edits, the host-selected source record. It validates fresh host receipts and a unique host-generated `operation_id`, binds the selected contact and unique saved Day 1 draft, accepts an optional same-operation recipient designation, runs the existing saved-record lint before preview, and writes an expiring user/session-bound preview under `.demo-runtime/sessions/`. Authorization and reservation do not rerun evidence lint: they verify the selected-contact/source binding metadata, current-run exact copy and completed envelope, current sender, and actual Gmail draft. They do not reopen, require, or compare against the saved source record after preparation; the current-run exact copy and envelope are the comparison source. A failed or missing pre-review lint result is never made send-ready.
- Before showing the preview, render from the prepared session's frozen envelope. When a destination is bound, generate the compose payload with `lint.demo.build_compose_request(session)` and run `lint.demo.preflight_compose_request(session, request)`; use the returned payload verbatim rather than retyping the body. If the destination is supplied later, build and preflight immediately after `bind-recipient` and before any compose action. The same narrow text comparison is used for the assistant preview, compose receipt, and Gmail readback: normalize CRLF/CR to LF and allow at most one optional terminal LF. It does not trim spaces, remove blank lines, or edit the saved envelope or its hashes.
- The `prepare` output shows the exact `[TEST]` subject/body and sender/contact/run binding; if a recipient was supplied in the operation, it also shows that address. The host then captures the actual assistant message that presented this exact draft as `preview_event`; its clock begins at that event's timestamp, not at preparation. A trusted preview may instead predate local `prepare`; preserve its original timestamp. Every new or revised exact preview gets the two choices `Approve and send` and `Leave it unsent`. Only the selected `Approve and send` answer bound to the latest preview event and copy hash, captured after it and within its five-minute window, can authorize the unchanged email. A dismissal, `Leave it unsent`, arbitrary button, any typed text, combined approval/address text, stale preview, or approval captured before the exact preview is not authorization. When the destination is absent, bind it separately with a fresh same-operation designation after copy approval and before Gmail access. Preserve original IDs and timestamps.
- `authorize` re-fetches identity/integration and consumes that genuine approval message against the exact copy hash and, when already present, the full envelope hash; it does not require a Gmail draft result. For copy-only approval, accept one fresh destination message bound to the same user, chat, selected contact, and `operation_id` with `bind-recipient`, then update the complete envelope before any Gmail access. This initial destination binding needs no second approval. Existing post-compose sessions remain supported: after `review`, the same exact approval phrases authorize one use as before. In either route, do not ask for another confirmation after authorization. Expired reviewed sessions may renew only under the existing no-prior-activity rules; pre-Gmail approvals never renew. Keep the nonce private and never accept user-pasted receipts.
- Reuse an existing Gmail draft; never compose a replacement while the intended draft exists. After pre-Gmail copy approval and any required `bind-recipient`, call `get_draft` for the trusted existing draft ID and bind it with `draft_source: "reuse_existing"`, `requested_draft_id` equal to the target, and a fresh `draft_result`; do not include `compose_result`. If no target draft exists and the rep explicitly requested a new test draft, call `compose_draft` once only after both approval and destination binding, then `get_draft`. Newly composed receipts require `compose_result={tool:"compose_draft",draft_id,received_at,request:{from,to:[recipient],cc:[],bcc:[],subject,body}}`; all binds require `draft_result={tool:"get_draft",draft_id,received_at,headers:{from,to,cc,bcc,subject},body,attachments,thread_id,in_reply_to,references}`. The existing-draft get and new-draft compose/get must occur after approval and destination binding. Preserve Gmail’s actual threadId; never fabricate absent fields. Compose requests must match the completed envelope and have no threading or attachments.
- `bind` checks the real Gmail draft ID and exact From/To/subject/body, empty Cc/Bcc and attachments, and no reply/threading headers; it binds the Gmail draft and its actual thread ID once. A preapproved session remains approved after bind; it proceeds directly to reservation without another review or approval. A legacy session without a current-preview pointer can migrate only when trusted user/chat context matches and exactly one valid session exists; migration writes a separate pointer, never `session.json`, and ambiguity fails closed.
- The legacy `review` command remains available for the post-compose route. It rechecks the actual draft and prints exact From, To, [TEST] subject, body, and envelope SHA-256. State plainly that the recipient is not OAuth-verified; any later approval must preserve the original trusted platform timestamp and occur after this review.
- Immediately before send, re-fetch both identity tools, call `get_draft` for this draft only, and run `reserve`. It revalidates the exact draft and identity before creating a one-use reservation and printing `ALLOWED`. The original approval event and timestamp must be preserved; changed current-run copy, destination, sender, session, source-binding metadata, or replayed approval fails closed. If any check fails, stop with one clear reason. Do not call the live `lint.send` or `record_sent`.
- `receipt` records only a host `send_draft` result for the bound Gmail draft ID. A success requires the connector's success flag and message ID; missing/ambiguous result is terminal/uncertain. Never retry. Report that Gmail accepted the send; do not imply that the destination received it.

# Gmail connector workflow

This workflow is the only permitted email path for the demo. Do not use Gmail search, read unrelated mail, inspect inbox contents, or call any Gmail action during implementation/development.

1. Show the exact saved-evidence report and contact options. Ask the rep to select a contact. If a destination is already supplied in the same trusted operation, use it; otherwise prepare and display the exact `[TEST]` sender/contact/subject/body with destination marked as pending. No email is sent or scheduled.
2. Capture the real exact-copy assistant preview event and later user authorization from trusted host results, preserving original timestamps even when the preview preceded local `prepare`. The five-minute window starts only at each exact displayed draft event; status/workflow replies do not reset it. Every new or revised exact preview gets the `Approve and send` button. `authorize` accepts that exact button answer or a direct, unquoted “approve,” “send it,” or “looks good” reply only when its `question_event_id` references the latest preview event and its `operation_id` matches the current demo operation; preserve the existing user/chat/message/timestamp and five-minute checks. Use `python -m lint.approval` to classify exact text replies; the parser does not establish context or authorize a send. An explicit approval message that also names the destination may bind both in one event; otherwise, if the destination was missing, bind one fresh same-operation designation after copy approval and before Gmail access. No second approval is needed for that first destination. Never treat workflow discussion, dismissal/Done, or arbitrary buttons/text as approval, and do not allow later copy or destination changes under the same approval.
3. Reuse the existing intended Gmail draft; do not call `compose_draft` or create a replacement. Only after both approval and destination exist, call `get_draft` for that exact trusted draft, then bind it with `draft_source: "reuse_existing"` and `requested_draft_id` equal to the selected target. If no draft exists and the rep explicitly requested creation, call `compose_draft` exactly once only after pre-Gmail authorization and destination binding, then `get_draft` and bind both actual receipts. In either case, verify exact From/To/subject/body, empty Cc/Bcc/attachments, and no reply/threading headers. A mismatch blocks the operation.
4. Immediately before sending, re-fetch both identity tools, call `get_draft` again for this draft only, stage fresh host receipts, and run `reserve` using the original approval message ID and timestamp. It revalidates the exact envelope and identity. If any expiry or freshness check fails, stop; do not prompt for a second approval or reuse approval on a changed envelope. The legacy post-compose review/authorize route remains compatible for sessions that use it.
5. Call `send_draft({draftId})` exactly once only after `reserve` prints `ALLOWED`. Never retry an uncertain result. Pass the tool result to `receipt`; report only that Gmail accepted the send after a successful connector result with a message ID, not that the recipient received it.

The normal `lint.send` live-account gate and `record_sent` remain untouched and are never used for this demo. Never edit `send_queue`, account/contact records, preferences, live runlogs, `track-state.yml`, or `sent-log.yml`. No follow-up, sequence, tracking, or LinkedIn send is created; LinkedIn stays copy-only.
