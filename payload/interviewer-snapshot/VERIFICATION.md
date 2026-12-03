# Verification notes

## Offline package checks

Results below are from validating this exact export. The offline CLI and test suite do not invoke Gmail or any other connector. `lint.demo` is not a standalone authenticated Bot/connector deployment.

- `python -m pytest -q` — `223 passed in 11.40s`. The exact exported suite ran under the existing Python 3.12.16 / pytest 9.2.0 environment; no dependencies were installed. This count includes seven added preview-choice tests; it is not a claim that the canonical source's previously collected 216 tests were run unchanged.
- Synthetic offline source fixture validation — `offline demo fixture lint errors: 0`.
- `python -m lint.offline_demo` — exit `0`; both new and revised previews display exactly `['Approve and send', 'Leave it unsent']`; decline is classified as `decline`, dismissal and unlinked typed approval as `None`, selected bound approval as `approve`; connector is not configured or invoked and `send_attempted` is `False`.

## User-supplied private-demo facts

The user reports that a dismissed single-choice question followed by an unlinked typed approval stopped before Gmail; a two-choice question (“Approve and send” / “Leave it unsent”) produced a preview-linked approval; and, after that approval, one private Day 1 test received sender-side Gmail acceptance with a matching `SENT` readback. This does not establish inbox delivery or standalone live connector behavior in the exported package. These are generic owner-reported facts only; private identifiers, addresses, receipts, and correspondence are excluded.

## Not verified / pending

- No live Gmail/connector action was run from this export, and the private live demo was not replayed.
- Public visibility of the sanitized package is explicitly approved. This session is limited to a feature-branch push; no merge or PR creation is included here.
- The separate Crack-mode/global-preferences consent change and combined-recipient approval for single live emails (never sequences) were underway elsewhere and are not verified here; see [CHANGELOG.md](CHANGELOG.md).
- No rendered UI or visual verification was performed. The two-choice behavior is checked offline in code/tests only.
