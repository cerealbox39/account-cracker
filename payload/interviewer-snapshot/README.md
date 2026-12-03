# Account Cracker interviewer snapshot

Sanitized, local-review package for the reusable Account Cracker lint implementation, skills, offline fixtures, and tests. This is not a standalone authenticated Devin Bot or Gmail connector deployment. `lint.demo` defines a trusted-host receipt boundary; this package does not provide that host or invoke Gmail, Devin tools, or any other connector.

## Quick start

See [SETUP.md](SETUP.md) for Python setup and the exact commands. The offline preview walkthrough is `python -m lint.offline_demo`; the offline suite is `python -m pytest -q`.

The synthetic Airwallex fixture contains two different exact copies (new and revised). The walkthrough renders both required choices for each copy and locally classifies decline, dismissal, unlinked text, and selected bound approval. It does not send, save approval history, access a connector, or use live account evidence.

## Package inventory

- `lint/`: the reusable lint implementation plus the portable, synthetic offline demo entry point.
- `tests/`: the six original test modules, sanitized, plus offline preview-choice coverage.
- `skills/`: all nine reusable skill workflows; the Airwallex workflow is sanitized and uses the synthetic fixture.
- `BOT_PROMPT.md` and `routines/`: selected, data-free prompt and workflow excerpts; the full private prompt is not exported.
- `knowledge/`: eight reusable rules/default files and the public customer-example catalog.
- `examples/`: six public-source dry-run workspace fixtures, a sanitized offline linter source fixture, and a synthetic Airwallex preview run.
- `templates/`: data-free brief and full research-report templates.
- `EXPORT_MANIFEST.md`: source-to-export inventory and exact transformations.
- `CHANGELOG.md` and `VERIFICATION.md`: verified, owner-reported, and pending behavior are separated.

## Approval behavior

Every new or revised exact send preview offers exactly “Approve and send” and “Leave it unsent”. Only the selected, current-preview-bound “Approve and send” answer can authorize the unchanged email. Decline, dismissal, stale or mismatched choices, and typed `platform_message` replies do not authorize. The existing one-use reservation and exact-copy/Gmail-draft checks remain in the exported gate.

Public visibility of this sanitized package was explicitly approved for `cerealbox39/account-cracker`. After final checks, this session will push only a feature branch; the lead will open any PR. No merge or connector action is included. See [CHANGELOG.md](CHANGELOG.md) for the separate changes that remain pending and [VERIFICATION.md](VERIFICATION.md) for the distinction between offline checks and user-supplied private-demo evidence.
