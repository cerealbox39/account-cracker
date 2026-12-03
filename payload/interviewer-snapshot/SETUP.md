# Setup and offline checks

Requires Python 3.10 or newer. The package uses only Python's standard library at runtime, plus PyYAML for records and pytest for the test suite.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m lint.offline_demo
python -m pytest -q
```

`lint.offline_demo` reads only `examples/synthetic-airwallex-run.json`. It prints the two choices for each exact preview and decision classifications for decline, dismissal, unlinked typed approval, and selected bound approval. It never sends or accesses a connector.

`lint.demo` is a local gate for trusted host receipts, not an authenticated Bot or connector deployment. The export has no trusted host, credentials, Gmail integration, or live state; do not fabricate host receipts or replay a live demo. Its only portable source is `examples/offline-demo-source.yml`, and all demo runtime files are confined to `.demo-runtime/`.
