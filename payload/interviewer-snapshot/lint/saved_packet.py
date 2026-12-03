"""Build a versioned drafting packet from explicitly linked saved research artifacts."""
from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
from pathlib import Path
import sys

import yaml

ROOT = Path(__file__).resolve().parent.parent
REPORTS_ROOT = ROOT / "state" / "reports"
PACKET_SCHEMA = "account-cracker.saved-research-packet.v1"
SOURCE_LABELS = {"fetched", "snippet"}


class SavedPacketError(ValueError):
    pass


def _record(value):
    if isinstance(value, dict):
        return value
    try:
        loaded = yaml.safe_load(Path(value).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        raise SavedPacketError(f"Cannot read source record: {value}") from exc
    if not isinstance(loaded, dict):
        raise SavedPacketError("Source record must be a mapping.")
    return loaded


def _artifact(value, label, allowed_roots):
    if not isinstance(value, str) or not value.strip():
        raise SavedPacketError(f"Missing exact saved {label} path in research_basis.")
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    try:
        path = path.resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise SavedPacketError(f"Exact saved {label} is missing or unreadable: {value}") from exc
    if not path.is_file():
        raise SavedPacketError(f"Exact saved {label} is not a file: {value}")
    roots = tuple(Path(root).resolve() for root in allowed_roots)
    if not any(path.is_relative_to(root) for root in roots):
        raise SavedPacketError(f"Saved {label} must be under a permitted reports root.")
    try:
        content = path.read_bytes()
    except OSError as exc:
        raise SavedPacketError(f"Exact saved {label} is unreadable: {value}") from exc
    if not content:
        raise SavedPacketError(f"Exact saved {label} is empty: {value}")
    return path, content, hashlib.sha256(content).hexdigest()


def _date(value, label):
    if not isinstance(value, str):
        raise SavedPacketError(f"Saved research packet is missing {label}.")
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise SavedPacketError(f"Saved research packet has an invalid {label}: {value}") from exc


def _packet_version(report_sha, rendered_sha):
    version_data = json.dumps(
        {
            "schema": PACKET_SCHEMA,
            "report_json_sha256": report_sha,
            "rendered_output_sha256": rendered_sha,
        },
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return "sha256:" + hashlib.sha256(version_data).hexdigest()


def verify_packet_artifact_hashes(packet, *, expected_version, allowed_roots=None):
    if not isinstance(packet, dict) or not expected_version:
        raise SavedPacketError("A bound packet and expected version are required.")
    roots = allowed_roots if allowed_roots is not None else (REPORTS_ROOT,)
    artifacts = []
    for key, label in (
        ("report_json", "report JSON"),
        ("rendered_output", "rendered output"),
    ):
        artifact = packet.get(key)
        if not isinstance(artifact, dict):
            raise SavedPacketError(f"Bound saved {label} metadata is missing.")
        path, _, digest = _artifact(artifact.get("path"), label, roots)
        expected_hash = artifact.get("sha256")
        if expected_hash and expected_hash != digest:
            raise SavedPacketError(
                f"Bound saved {label} hash changed: expected {expected_hash}, found {digest}."
            )
        artifacts.append({"path": str(path), "sha256": digest})
    version = _packet_version(artifacts[0]["sha256"], artifacts[1]["sha256"])
    if expected_version != version:
        raise SavedPacketError(
            f"Saved research packet version mismatch: expected {expected_version}, found {version}."
        )
    return {
        "packet_version": version,
        "report_json": artifacts[0],
        "rendered_output": artifacts[1],
    }


def load_saved_packet(record_or_path, *, expected_version=None, as_of=None, allowed_roots=None):
    record = _record(record_or_path)
    basis = record.get("research_basis")
    if not isinstance(basis, dict):
        raise SavedPacketError("Source record has no research_basis for a saved report pair.")
    roots = allowed_roots if allowed_roots is not None else (REPORTS_ROOT,)
    report_path, report_bytes, report_sha = _artifact(
        basis.get("use_case_match"), "report JSON", roots
    )
    rendered_path, rendered_bytes, rendered_sha = _artifact(
        basis.get("html_report"), "rendered output", roots
    )
    packet_version = _packet_version(report_sha, rendered_sha)
    expected_version = expected_version or basis.get("packet_version")
    if expected_version and expected_version != packet_version:
        raise SavedPacketError(
            f"Saved research packet version mismatch: expected {expected_version}, "
            f"found {packet_version}."
        )
    for basis_key, actual, label in (
        ("report_json_sha256", report_sha, "report JSON"),
        ("rendered_output_sha256", rendered_sha, "rendered output"),
    ):
        expected = basis.get(basis_key)
        if expected and expected != actual:
            raise SavedPacketError(
                f"Saved research {label} hash mismatch: expected {expected}, found {actual}."
            )
    try:
        report = json.loads(report_bytes)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise SavedPacketError(f"Exact saved report JSON is invalid: {report_path}") from exc
    if not isinstance(report, dict):
        raise SavedPacketError("Exact saved report JSON must be an object.")
    checked = _date(report.get("date_checked"), "date_checked")
    as_of = as_of or date.today()
    if isinstance(as_of, str):
        as_of = _date(as_of, "as_of")
    if checked > as_of:
        raise SavedPacketError(
            f"Saved report date {checked.isoformat()} is after the current check date "
            f"{as_of.isoformat()}."
        )
    signal = report.get("signal")
    if not isinstance(signal, dict) or signal.get("status") != "accepted":
        raise SavedPacketError("Saved report's account signal is missing or no longer accepted.")
    if signal.get("source_label") not in SOURCE_LABELS or not signal.get("url") or not signal.get("quote"):
        raise SavedPacketError("Saved report's accepted signal is missing draftable source provenance.")
    event_date = _date(signal.get("event_date"), "signal event_date")
    recheck_date = signal.get("recheck_date")
    expiry = signal.get("expiry")
    if recheck_date and _date(recheck_date, "signal recheck_date") < as_of:
        raise SavedPacketError(
            f"Saved report's signal is due for a targeted recheck since {recheck_date}."
        )
    if expiry and _date(expiry, "signal expiry") < as_of:
        raise SavedPacketError(
            f"Saved report's signal expired on {expiry}; refresh that evidence only."
        )
    compared_cases = [
        row for row in report.get("compared_cases") or []
        if isinstance(row, dict)
    ]
    selected_cases = [
        row for row in compared_cases
        if row.get("status") == "accepted"
        or (
            not row.get("status")
            and isinstance(row.get("selection"), str)
            and row["selection"].strip()
            and not row["selection"].casefold().startswith("not chosen")
        )
    ]
    if not selected_cases:
        raise SavedPacketError(
            "Saved report has no explicitly approved customer case in compared_cases."
        )
    evidence = [
        {
            "ref": "report_json#/signal",
            "kind": "account_signal",
            "status": signal["status"],
            "source_label": signal["source_label"],
            "source_url": signal["url"],
            "event_date": event_date.isoformat(),
            "recheck_date": recheck_date,
            "expiry": expiry,
            "signal_type": signal.get("type"),
            "workflow": signal.get("workflow"),
            "quote": signal["quote"],
        }
    ]
    for case in selected_cases:
        if (
            case.get("source_label") not in SOURCE_LABELS
            or not case.get("url")
            or not case.get("quote")
        ):
            raise SavedPacketError(
                f"Saved report's {case.get('company') or 'selected'} case is missing draftable source provenance."
            )
        if case.get("status") and case.get("status") != "accepted":
            raise SavedPacketError(
                f"Saved report's {case.get('company') or 'selected'} case is not research-approved."
            )
        evidence.append({
            "ref": f"report_json#/compared_cases[company={case.get('company')}]",
            "kind": "customer_case",
            "company": case.get("company"),
            "source_label": case["source_label"],
            "source_url": case["url"],
            "date_unknown": bool(case.get("date_unknown")),
            "workflow": case.get("workflow"),
            "quote": case["quote"],
            "scope": case.get("scope"),
            "selection": case.get("selection"),
        })
    packet = {
        "schema": PACKET_SCHEMA,
        "packet_version": packet_version,
        "report_date": checked.isoformat(),
        "report_json": {"path": str(report_path), "sha256": report_sha},
        "rendered_output": {"path": str(rendered_path), "sha256": rendered_sha},
        "evidence": evidence,
    }
    if len(rendered_bytes) == 0:
        raise SavedPacketError("Exact saved rendered output is empty.")
    return packet


def build_review_context(
    record_or_path, contact_id, *, mode, channel="email", expected_version=None,
    as_of=None, allowed_roots=None,
):
    if mode not in {"live", "demo"}:
        raise SavedPacketError("Drafting mode must be live or demo.")
    if channel not in {"email", "linkedin"}:
        raise SavedPacketError("Drafting channel must be email or linkedin.")
    record = _record(record_or_path)
    packet = load_saved_packet(
        record,
        expected_version=expected_version,
        as_of=as_of,
        allowed_roots=allowed_roots,
    )
    matches = [
        person for person in record.get("people") or []
        if person.get("id") == contact_id
    ]
    if len(matches) != 1:
        raise SavedPacketError(
            f"Selected contact must match exactly one saved people[].id; found {len(matches)}."
        )
    person = matches[0]
    if not person.get("name"):
        raise SavedPacketError("Selected saved contact has no name.")
    return {
        "mode": mode,
        "channel": channel,
        "selected_contact": {
            "id": person["id"],
            "name": person["name"],
            "title": person.get("title") or person.get("role") or person.get("position"),
            "centre": person.get("centre"),
        },
        "research_packet": packet,
    }


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("record")
    parser.add_argument("--contact", required=True)
    parser.add_argument("--mode", choices=("live", "demo"), required=True)
    parser.add_argument("--channel", choices=("email", "linkedin"), default="email")
    parser.add_argument("--expected-version")
    args = parser.parse_args(argv)
    try:
        context = build_review_context(
            args.record,
            args.contact,
            mode=args.mode,
            channel=args.channel,
            expected_version=args.expected_version,
        )
    except SavedPacketError as exc:
        print(f"Saved research packet failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(context, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
