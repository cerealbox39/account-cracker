# Changelog and cutoff status

## Included in this review package

- Preserved the allowlisted lint implementation and original suite; added an exact two-choice preview API and an offline synthetic Airwallex walkthrough.
- Changed exported demo authorization to require the exact selected `Approve and send` answer bound to the current preview. `Leave it unsent`, dismissal, stale/mismatched answers, and typed messages do not authorize. The existing unchanged-copy and one-use send gates are retained.
- Sanitized `lint.demo` to use package-local synthetic paths, identity, source fixture, and data-free preference/rule defaults. Updated the Airwallex skill with the two-choice flow and portable package paths.
- Added data-free brief/full report templates, setup instructions, source-to-export manifest, selected prompt/routine excerpts, and a synthetic Airwallex new/revised preview fixture.

## User-supplied private-demo evidence (not run in this export)

- A dismissed single-choice question followed by an unlinked typed approval stopped before Gmail; the package does not treat arbitrary unlinked text as approval.
- A two-choice question (“Approve and send” / “Leave it unsent”) produced a preview-linked approval.
- The user reports that a private live Day 1 test after that approval returned a Gmail message ID and a matching `SENT` readback. This is sender-side acceptance only; inbox delivery and standalone connector behavior in this export are not verified. No identifiers, addresses, receipts, or correspondence are included.

## Pending at cutoff; not implemented or verified in this export

- The separately requested Crack-mode demo with global preferences and one exact-email/test-address consent prompt.
- The analogous combined-recipient approval change for single live emails (never sequences).
- Authenticated Bot/connector deployment and inbox delivery. Do not replay the confirmed private Gmail demo.

Public visibility of this sanitized package was explicitly approved for `cerealbox39/account-cracker`. This session will push a feature branch only; the lead will open the PR. No merge, connector action, or private Gmail replay is authorized.
