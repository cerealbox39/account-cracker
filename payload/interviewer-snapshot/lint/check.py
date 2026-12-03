"""Check a live account record: python -m lint.check state/<account>.yml [--rules state/rules.yml] [--prefs state/preferences.yml]

Runs the same executable gates the dry run uses, on the bot's own working files.
Exit 0 means every executable check passed. Exit 1 lists what failed.
Caps (word counts, LinkedIn length) come from preferences, not constants.
"""
import argparse
import sys
from pathlib import Path

import yaml

from .drafting import lint_draft, lint_followups, lint_swap
from .packet import lint_record, warm_recommendation
from .dry_run import catalog
from .hashes import draft_hash
from .prefs import merged
from .saved_packet import (
    SavedPacketError,
    load_saved_packet,
    verify_packet_artifact_hashes,
)

ROOT = Path(__file__).resolve().parent.parent


def load(path):
    path = Path(path)
    if not path.exists():
        return {}
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def rep_approved_draft_ids(record):
    drafts = {draft.get("id"): draft for draft in record.get("drafts") or [] if draft.get("id")}
    approved = set()
    for row in record.get("send_queue") or []:
        draft_id = row.get("draft_id")
        draft = drafts.get(draft_id)
        if (
            draft
            and row.get("approved_by") == "rep"
            and row.get("approved_hash") == draft_hash(draft)
        ):
            approved.add(draft_id)
    for row in record.get("editorial_approvals") or []:
        draft_id = row.get("draft_id")
        draft = drafts.get(draft_id)
        event = row.get("approval_event") or {}
        if (
            draft
            and row.get("approved_by") == "rep"
            and row.get("approved_hash") == draft_hash(draft)
            and row.get("scope") == "editorial_copy_only"
            and all(event.get(key) for key in ("event_id", "session_id", "user_id", "captured_at"))
        ):
            approved.add(draft_id)
    return approved


def check_record(record, rules, preferences):
    signals = record.get("signals") or []
    account = record.get("account") or {}
    people = record.get("people") or []
    claims = record.get("claims") or []
    drafts = record.get("drafts") or []
    rep_approved = rep_approved_draft_ids(record)
    errors = list(lint_record(record, signals) or [])
    examples = catalog()
    for d in drafts:
        errors.extend(
            f"{d.get('id')}: {e}"
            for e in lint_draft(
                d, facts=claims, signals=signals, people=people, rules=rules, catalog=examples,
                account=account, use_cases=d.get("use_cases") or [], context=d.get("context") or "",
                preferences=preferences,
                allow_unqualified_opener=d.get("id") in rep_approved,
            )
        )
    if drafts:
        errors.extend(lint_swap(drafts))
        errors.extend(lint_followups(drafts, examples))
    return errors


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("record")
    ap.add_argument("--rules", default=str(ROOT / "state" / "rules.yml"))
    ap.add_argument("--prefs", default=str(ROOT / "state" / "preferences.yml"))
    ap.add_argument("--saved-packet-version")
    args = ap.parse_args(argv)
    record = load(args.record)
    rules = load(args.rules).get("rules") or []
    preferences = merged(load(args.prefs))
    saved_packet = None
    saved_packet_error = None
    if record.get("research_basis"):
        try:
            if args.saved_packet_version:
                basis = record["research_basis"]
                saved_packet = verify_packet_artifact_hashes(
                    {
                        "report_json": {
                            "path": basis.get("use_case_match"),
                            "sha256": basis.get("report_json_sha256"),
                        },
                        "rendered_output": {
                            "path": basis.get("html_report"),
                            "sha256": basis.get("rendered_output_sha256"),
                        },
                    },
                    expected_version=args.saved_packet_version,
                )
            else:
                saved_packet = load_saved_packet(record)
        except SavedPacketError as exc:
            saved_packet_error = str(exc)
    errors = check_record(record, rules, preferences)
    warm = warm_recommendation(record.get("account") or {})
    print(f"Warm path: {warm['next']} - {warm['detail']}")
    if saved_packet:
        print(
            f"Saved research packet: {saved_packet['packet_version']} "
            + (
                f"(report date {saved_packet['report_date']})."
                if saved_packet.get("report_date")
                else "(bound artifact hashes match; evidence not requalified)."
            )
        )
        print(
            f"Report JSON: {saved_packet['report_json']['path']} "
            f"sha256={saved_packet['report_json']['sha256']}"
        )
        print(
            f"Rendered output: {saved_packet['rendered_output']['path']} "
            f"sha256={saved_packet['rendered_output']['sha256']}"
        )
        if saved_packet.get("evidence"):
            evidence_refs = ", ".join(row["ref"] for row in saved_packet["evidence"])
            print(f"Evidence refs: {evidence_refs}.")
        else:
            print("Evidence refs: bound packet version; no repeated evidence qualification.")
    if saved_packet_error:
        print(f"Saved research packet FAILED: {saved_packet_error}")
    print(f"Checked {len(record.get('claims') or [])} claims, {len(record.get('people') or [])} people, "
          f"{len(record.get('signals') or [])} signals, {len(record.get('drafts') or [])} drafts against {len(rules)} rules "
          f"and preference revision {preferences.get('revision')}.")
    if errors or saved_packet_error:
        print("FAILED:")
        if saved_packet_error:
            print(f"- Saved research packet: {saved_packet_error}")
        for e in errors:
            print(f"- {e}")
        return 1
    print("PASSED: every executable check.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
