# Reply and sequence watch excerpt

This data-free workflow excerpt preserves reusable stop and review rules. It does not connect to Gmail or contain account history.

## Reply handling

- Check the current tracked-thread status and stop on a reply, opt-out, wrong-person notice, or other terminal state.
- Do not send a follow-up unless the saved sequence says it is due, the thread is active, and the normal lint and connector gates pass.
- Keep each live campaign email's review and recipient rules separate from demo approval behavior. Sequence preferences or a single-email response do not lock or authorize a campaign sequence.

## Exact demo preview

For every new or revised exact demo email preview, show exactly “Approve and send” and “Leave it unsent”, bound to the latest exact copy and preview event. Only the selected, bound answer authorizes that unchanged email. `lint.approval` does not authorize free text: unlinked “send it” or “looks good”, quoted examples, content review, dismissal, and decline are not approval.
