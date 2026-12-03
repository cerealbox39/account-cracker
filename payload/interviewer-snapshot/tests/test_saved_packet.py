import json
from datetime import date

import pytest

from lint.saved_packet import (
    SavedPacketError,
    load_saved_packet,
    verify_packet_artifact_hashes,
)


def _saved_report_pair(tmp_path):
    report_path = tmp_path / "report.json"
    rendered_path = tmp_path / "report.html"
    report_path.write_text(json.dumps({
        "date_checked": "2026-12-03",
        "signal": {
            "status": "accepted",
            "source_label": "fetched",
            "url": "https://careers.airwallex.com/blog/airwallex-ai-agents-software-development/",
            "event_date": "2026-06-09",
            "recheck_date": "2027-01-02",
            "expiry": "2027-06-09",
            "workflow": "Endpoint implementation and unit tests",
            "quote": "AirDev engineering signal.",
        },
        "compared_cases": [{
            "company": "EBANX",
            "source_label": "fetched",
            "url": "https://devin.ai/customers/ebanx",
            "selection": "closest workflow and fintech-domain match; endpoint implementation and tests are explicitly documented workloads",
            "date_unknown": True,
            "workflow": "Provider integration and unit tests",
            "quote": "The project, scoped for six weeks, was delivered in about twelve hours.",
            "scope": "One integration project.",
        }, {
            "company": "Nubank",
            "source_label": "fetched",
            "url": "https://devin.ai/customers/nubank",
            "selection": "not chosen: no matching workflow.",
            "quote": "Other customer case.",
        }, {
            "company": "Unmarked Co",
            "source_label": "fetched",
            "url": "https://devin.ai/customers/unmarked",
            "quote": "Unmarked case must not be selected.",
        }],
    }), encoding="utf-8")
    rendered_path.write_text(
        "<html><title>Saved research</title><p>AirDev EBANX</p></html>",
        encoding="utf-8",
    )
    record = {
        "research_basis": {
            "use_case_match": str(report_path),
            "html_report": str(rendered_path),
        },
        "people": [{"id": "contact-1", "name": "Alex Example", "title": "Head of Data"}],
    }
    return record, report_path, rendered_path


def test_saved_packet_rejects_report_pair_version_mismatch(tmp_path):
    record, _, rendered_path = _saved_report_pair(tmp_path)
    packet = load_saved_packet(
        record, as_of=date(2026, 12, 3), allowed_roots=(tmp_path,)
    )
    binding = verify_packet_artifact_hashes(
        {
            "report_json": packet["report_json"],
            "rendered_output": packet["rendered_output"],
        },
        expected_version=packet["packet_version"],
        allowed_roots=(tmp_path,),
    )
    assert binding["packet_version"] == packet["packet_version"]
    rendered_path.write_text("<html>replaced output</html>", encoding="utf-8")

    with pytest.raises(SavedPacketError, match="hash changed"):
        verify_packet_artifact_hashes(
            binding,
            expected_version=packet["packet_version"],
            allowed_roots=(tmp_path,),
        )
    with pytest.raises(SavedPacketError, match="version mismatch"):
        load_saved_packet(
            record,
            expected_version=packet["packet_version"],
            as_of=date(2026, 12, 3),
            allowed_roots=(tmp_path,),
        )


def test_explicit_report_pair_wins_over_older_runlog_shadow(tmp_path):
    record, _, _ = _saved_report_pair(tmp_path)
    old_runlog = tmp_path / "old-runlog.json"
    old_runlog.write_text(json.dumps({
        "signal": {"status": "rejected", "quote": "old signal only"},
        "compared_cases": [],
    }), encoding="utf-8")
    record["runlog_path"] = str(old_runlog)

    packet = load_saved_packet(
        record, as_of=date(2026, 12, 3), allowed_roots=(tmp_path,)
    )

    assert [row["ref"] for row in packet["evidence"]] == [
        "report_json#/signal",
        "report_json#/compared_cases[company=EBANX]",
    ]
    assert packet["evidence"][0]["quote"] == "AirDev engineering signal."
    assert packet["evidence"][1]["company"] == "EBANX"
    assert packet["evidence"][1]["selection"] == (
        "closest workflow and fintech-domain match; endpoint implementation and tests "
        "are explicitly documented workloads"
    )
    assert len(packet["evidence"]) == 2
    assert packet["evidence"][1]["date_unknown"] is True
    assert packet["report_json"]["path"].endswith("report.json")
    assert packet["rendered_output"]["path"].endswith("report.html")
