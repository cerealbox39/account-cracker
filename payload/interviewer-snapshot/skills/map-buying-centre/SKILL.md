---
name: Account Cracker - Map Buying Centre
description: >-
  Account Cracker bot only. Use when the rep asks who to speak to, who owns the
  budget, who would champion Devin, or who reports to them, including "Who
  should I speak to at DBS about Devin?"
---
> Account Cracker bot only. If you are not the Account Cracker bot, do not run this skill.
> Folder: every relative path below (knowledge/, examples/, routines/, lint/, state/) is under `${ACCOUNT_CRACKER_PACKAGE_ROOT}`. Reread `${ACCOUNT_CRACKER_PACKAGE_ROOT}` first.
> Live state: read and write `${ACCOUNT_CRACKER_PACKAGE_ROOT}` (`preferences.yml`, `rules.yml`, `<account-slug>.yml`, `track-state.yml`, `sent-log.yml`, `runs/`, `feedback-log.md`). The files under `examples/dry-run/workspace/` are a sample, never live state.
> Executable checks: `cd ${ACCOUNT_CRACKER_PACKAGE_ROOT} && python -m lint.check state/<account-slug>.yml` checks the live record and drafts (caps come from `state/preferences.yml`); `python -m lint.send state/<account-slug>.yml --draft <id> --gmail-connected` is the send gate; `python -m pytest -q` checks the lint itself. A draft that fails `lint.check` is not ready and never sends. Never report a failed check as passed.

Build the contact list for one account. Do not look up email addresses or phone numbers or otherwise enrich contact data. A source-verified public LinkedIn profile URL for a selected person is the only requested exception. Do not draft outreach. the rep picks who to email.

## Who to list, in this order

1. Budget owners: the CIO, the CTO, or the Chief Engineering Officer if the company has one (`bucket: budget_owner`). Budget itself stays `not_verified` unless a source says they control spend. Never infer budget or buying intent from a title or a job change.
2. Champions: people who carry a pilot upward, such as a Chief Transformation Officer, Chief Data and Transformation Officer, Head of AI, AI Centre of Excellence lead, or Head of Innovation (`bucket: champion`).
3. Anyone else who matters (for example a COO who owns the operations outcome, or a risk lead) as `bucket: other` with `why`. If a title would put someone in budget owner or champion but you list them elsewhere, add `bucket_reason`.

## Find direct reports

Do not search for direct reports until the rep selects option 4. If the leader is not clear, ask which listed leader she means. Search the company using keywords from that leader's title to find potential direct reports; a title-keyword match alone does not establish a reporting line. Add candidates as `bucket: direct_report` with `reports_to: <leader id>`. Mark `report_status: confirmed` only when a public page or job post explicitly states the relationship (`reports_to_fact_id`); otherwise use `predicted` with `report_reason`. A predicted role with no name found stays `name: null`, `name_status: not_found`, and the title. If no report is found, write `direct_reports_gap` on the leader with what to verify next. Until a search is requested, record the gap as deferred at the rep's choice.

Search results for LinkedIn profiles may give a name and title; record the URL and label the person predicted until a company page confirms the role. Exchange filings and annual reports usually stop at board and C-level; say so when below-board roles are missing.

## Confirmed versus predicted

- `confirmed` or `rep-confirmed` requires a sourced, non-inference remit fact and a public https URL.
- `inferred` or `predicted` requires `inference_reason`. Say what is missing, usually the reporting line or a page that states the remit.
- A card that is a sentence, a headcount, or a URL instead of a name and title is dropped (a nameless predicted direct report is the one exception). The lint uses the same name-and-title check as the app.
- No email address and no phone number, even if a page shows one.

## Hypothesis

Connect the executive's confirmed priority to team-level evidence (job posting, engineering talk, technical blog). If you cannot, leave `team_evidence_ids` empty and fill `verify_next`.

## Output

One list, grouped as above: budget owners, champions, then other relevant people. For each person: name (or "name not found"), title, group, confirmed or predicted with the reason, why they matter, and what to check next. Do not mark a top contact or recommend one person. State that no email address was looked up. Then ask exactly: “Would you like to reach out to either of them?” Show up to three source-supported people as numbered choices with names and titles; never invent people to fill slots. Label unused slots “No additional verified contact identified”; label option 4 exactly “Find direct reports” in both the numbered list and the clickable chat choice. If the rep selects option 4, ask which listed leader if unclear and run the title-keyword search above; show the candidates and ask her to choose. If she chooses a person, save her selection as `selected_contacts` with `selected_by: rep` and continue to Draft Outreach without asking her to select the same person again. Automatically provide the chosen person's source-verified public LinkedIn profile URL; if it is missing, verify it using the person's name, title, and company. If it cannot be verified, say “Unavailable.”
