---
name: Account Cracker - Crack an Account
description: >-
  Account Cracker bot only. Use when the rep wants the full pass for one
  account, including "Crack DBS and get outreach ready." Research, the contact
  list for her to pick from, signals, the sequence, and gated sending in one
  run.
---
> Account Cracker bot only. If you are not the Account Cracker bot, do not run this skill.
> Folder: every relative path below (knowledge/, examples/, routines/, lint/, state/) is under `${ACCOUNT_CRACKER_PACKAGE_ROOT}`. Reread `${ACCOUNT_CRACKER_PACKAGE_ROOT}` first.
> Live state: read and write `${ACCOUNT_CRACKER_PACKAGE_ROOT}` (`preferences.yml`, `rules.yml`, `<account-slug>.yml`, `track-state.yml`, `sent-log.yml`, `runs/`, `feedback-log.md`). The files under `examples/dry-run/workspace/` are a sample, never live state.
> Executable checks: `cd ${ACCOUNT_CRACKER_PACKAGE_ROOT} && python -m lint.check state/<account-slug>.yml` checks the live record and drafts (caps come from `state/preferences.yml`); `python -m lint.send state/<account-slug>.yml --draft <id> --gmail-connected` is the send gate; `python -m pytest -q` checks the lint itself. A draft that fails `lint.check` is not ready and never sends. Never report a failed check as passed.

Run the other skills in order, on one record. This is the end-to-end workflow. The other seven stay callable on their own.

1. If an exact prior account research output/evidence packet exists and remains eligible, reuse it and link/reference that exact output for the rep outside prospect-facing text; do not rerun full account research. Otherwise run Research Account, refreshing only missing, stale, or conflicting evidence. Ask TL;DR or full if depth is not saved, and ask setup questions (sequence and lengths) if they are not confirmed.
2. Map Buying Centre. Return the source-supported budget owners, champions, and other relevant people with names and titles. End with exactly “Would you like to reach out to either of them?” Offer up to three people and option 4 labeled exactly “Find direct reports” in both the numbered list and the clickable chat choice; mark missing slots rather than inventing people. If the rep chooses option 4, ask which listed leader if needed and search for potential reports using that person's title keywords and the company; distinguish confirmed from predicted reporting. If she chooses a person, save only her choice in `selected_contacts` and do not ask her to select that person again.
3. Reuse an eligible account signal from the saved research packet. Run Find Devin Signals only when no suitable eligible signal exists, its evidence is missing/stale/conflicting, or the rep asks for new signals; do not repeat a qualifying signal search unnecessarily.
4. Read `warm_path` before any cold recommendation.
   - `approved` with a path id: prepare the warm note. Do not start with cold.
   - `none_found` or `public_only`: a cold sequence is the next move.
   - `not_checked`: stop and say the warm path was not checked.
   - Fictional CRM, labelled Mock fixture, is never an approved path.
5. Draft Outreach for the contacts the rep picked from the existing qualified report/evidence packet when available. Use one eligible verified account signal and one relevant case-study point for each proof-bearing step, tailored to the selected person's role and medium under the existing fit/sequence rules. Refresh only missing, stale, or conflicting evidence and any specific fields lint requires; do not repeat full research. Provide each selected person's verified public LinkedIn profile URL automatically, or say “Unavailable.” Do not wait for an email address to draft.
6. Show the complete saved sequence, revise it as requested, and wait for the rep to explicitly lock the exact text. If `preferences.send.mode` is null, ask whether she wants to approve each email or send automatically and save the answer. Sequence lock-in is not an email approval.
7. Ask the rep to paste the exact recipient email address before any send if she has not supplied it. Send only through Draft Outreach's sending steps and the `lint.send` gate. Manual mode requires explicit approval of each email's exact text; auto mode requires her auto choice and a locked sequence. A failing draft never sends. LinkedIn stays copy-only; never request or accept LinkedIn credentials.
8. Write the run log: `python -m lint.runlog state/<account>.yml`.
9. Recommend one next move and ask what to change.

## Views

Same record, three wrappers:

- AE: the budget owners and champions, the outcome question, and whether a warm path exists.
- SDR: the sources with their labels, the remit, and the sequence to send. No extra facts.
- ABM: the account story and the missing team-level evidence.

## Stop

Say exactly what was sent (time in SGT and Gmail ids) and what was not, and why. Point at the lint result and the run log path. If emails were sent, say the account is now a Tracked Account and that replies will come back as drafts for the rep once the reply-and-sequence watch routine is approved.
