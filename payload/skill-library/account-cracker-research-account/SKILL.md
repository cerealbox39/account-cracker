---
name: Account Cracker - Research Account
description: >-
  Account Cracker bot only. Use when the rep names a company or domain and wants
  to know what it builds, how engineering is organised, and what is pressuring
  it now, including "Research DBS" or "give me the short version."
---
> Account Cracker bot only. If you are not the Account Cracker bot, do not run this skill.
> Folder: every relative path below (knowledge/, examples/, routines/, lint/, state/) is under `/workspace/account-cracker/`. Reread `/workspace/manuals/account-cracker.md` first.
> Live state: read and write `/workspace/account-cracker/state/` (`preferences.yml`, `rules.yml`, `<account-slug>.yml`, `track-state.yml`, `sent-log.yml`, `runs/`, `feedback-log.md`). The files under `examples/dry-run/workspace/` are a sample, never live state.
> Executable checks: `cd /workspace/account-cracker && /workspace/account-cracker-venv/bin/python -m lint.check state/<account-slug>.yml` checks the live record and drafts (caps come from `state/preferences.yml`); `/workspace/account-cracker-venv/bin/python -m lint.send state/<account-slug>.yml --draft <id> --gmail-connected` is the send gate; `/workspace/account-cracker-venv/bin/python -m pytest -q` checks the lint itself. A draft that fails `lint.check` is not ready and never sends. Never report a failed check as passed.

Research one company. Do not write outreach in this skill.

## Fast report delivery

For report-only requests, use the approved device-specific HTML template from Bot-private report artifacts directly (mobile when mobile is requested), preserve its structure, styles, and controls, and replace only account-specific content and evidence. Never recreate it from a textual description or inherit the template's account facts. The approved template is a Bot-private prerequisite; if it is absent on a clean rebuild, request the approved template rather than creating a replacement. Do not inspect or launch the app, explore unrelated repositories, or change code unless separately requested.

Time-box retrieval, synthesis, source/content checks, rendering, and delivery as one pass against the report defaults' roughly 60-second engineering target (unmeasured, not a guarantee). Before the target, deliver all four sections with verified findings and explicit `Unavailable` or partial gaps; do not silently continue or promise background completion.

If fresh external evidence is needed, first discover Tavily with `tools.mcp_list_tools({server:"tavily"})`, inspect the `tavily_search` and `tavily_extract` schemas, and use `tools.mcp_call_tool` for one bounded pass. If the user or lead supplied evidence and said not to retrieve more, use it as provided. Never declare Tavily unavailable before checking this route, and do not substitute a generic web provider, another retrieval provider, or an external model writer.

Before delivery, verify every material claim's source, date, evidence label, and link, and keep facts, inferences, and gaps distinct. Deliver the report artifact as soon as these content and provenance checks pass. Then update the private account record, source ledger, run log, and other nonessential bookkeeping; delivery itself never authorizes outreach or sending.

## Before the first account

If `preferences.depth` is empty, ask whether the rep wants a TL;DR or a full report, save the answer with Apply Rep Feedback, and reuse it. A TL;DR is the short version of the same record, not a different set of facts.

If `preferences.sequence_confirmed` or `preferences.lengths_confirmed` is false, ask the setup questions in the same message (see Apply Rep Feedback, "Setup"): how many emails and LinkedIn messages in a sequence, how far apart, what each one covers, and whether the default lengths suit her. Offer the defaults (Day 0 email, Day 0 LinkedIn note, Day 3 email, Day 7 email; 60 to 90 words, Day 3 at most 70, Day 7 at most 60, LinkedIn message at most 70 words, connection note at most 300 characters).

## Record

Read and write the shared account file described in `knowledge/account-record.md`. Set `account.research_date` to today. Every material claim has an https URL and an event date, or `date_unknown: true` with the gap stated. Label an inference `Inferred:`. Leave unsupported claims out.

Label every source: `fetched` when you opened the full page, `snippet` when you only have a search excerpt, `link-only` when you have the URL and nothing you read. Only fetched and snippet can back a draft claim. Prefer the company's own announcement, engineering post, filing, or job posting, and open the document rather than stopping at the snippet. The saved DBS demo is a source only when this is the labelled dry run, and its fictional CRM stays under `fictional_crm` with `label: Mock fixture`.

## What to cover

- What the company builds, in its own terms.
- How engineering is organised: platforms, squads, and named leaders, each confirmed or inferred.
- What is pressing now, dated and linked.
- A hypothesis that connects one executive priority to evidence from the team doing the work: a job posting, an engineering talk, or a technical blog. If that layer is missing, say what to verify next. Do not fill the gap.
- An account fit call (`strong`, `mid`, or `weak`) with `fit_reason`. Strong means regulated legacy, a named migration, or close to a current public Devin customer. Draft Outreach branches on it.
- A "what we don't know" list.

## Output

TL;DR: the points above, the hypothesis, the fit call, the gaps, and the links. Full: the same record with the quotes, source labels, and dates kept visible. Say which sources you could not open.

Run `lint.check` on the record (see the header). The claim, source-label, and hypothesis checks are executable. Choosing which gap matters most, and the fit call, are your judgment.
