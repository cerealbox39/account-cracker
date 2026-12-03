"""the rep's 3 Dec decisions: caps from preferences, banned words, source labels, ICP branch,
leader decay, contact list, live proof, and the send gate (no send if lint fails)."""
from copy import deepcopy

import pytest
import yaml

from lint.approval import approval_intent
from lint.check import check_record
from lint.drafting import _unverified_figures, lint_draft
from lint.dry_run import ACCOUNT, PEOPLE, catalog, run_dry_run
from lint.feedback import apply_feedback
from lint.packet import lint_claims
from lint.people import bucket_for_title, contact_list, lint_people
from lint.prefs import fresh_preferences
from lint.qualify import leader_weight, qualify_candidate
from lint.runlog import render
from lint.send import draft_hash, main as send_main, record_sent, send_gate
from lint.sequence import apply_reply, classify_reply, due_steps

REPORT = run_dry_run()


def _lint(draft, *, account=ACCOUNT, prefs=None, facts=None, rules=None, people=None):
    return lint_draft(
        draft, facts=facts or REPORT["claims"], signals=REPORT["signals"], people=people or PEOPLE, rules=rules or [],
        catalog=catalog(), account=account, use_cases=draft.get("use_cases") or ["integration", "software delivery"],
        context=draft.get("context") or "payment agentic", preferences=prefs,
    )


def _final(draft_id):
    return deepcopy(next(row for row in REPORT["final_drafts"] if row["id"] == draft_id))


def _qualitative_angelist_draft():
    draft = _final("d_eugene")
    signal = draft["personalised_line"]
    pilot = "If your platform teams own that integration work, Devin could review one scoped integration ticket as a short pilot."
    case = "AngelList’s customer story describes using Devin to retarget and validate its Metabase reporting layer for a Snowflake cutover that finished faster than its team expected."
    question = "Which platform outcome matters most, and would fifteen minutes this week be useful to compare options?"
    draft["text"] = "\n".join(("Hi Synthetic Contact D,", "", signal, "", pilot, "", case, "", question, "", "Best,"))
    draft["fact_ids"] = ["c_stripe", "c_eugene", "test_angelist_proof"]
    facts = deepcopy(REPORT["claims"])
    facts.append({
        "id": "test_angelist_proof",
        "section": "customer_proof",
        "claim": "AngelList said its Snowflake cutover in the BI/Metabase layer was 5.2× faster than the team estimated without Devin.",
        "quote": "With Devin, AngelList cut over to Snowflake on March 23, 2026 — 5.2× faster than the team estimated without Devin.",
        "url": "https://devin.ai/customers/angellist",
        "date_checked": ACCOUNT["research_date"],
        "source_label": "fetched",
        "status": "eligible",
    })
    return draft, facts, signal, pilot, case, question


def _record():
    claims = deepcopy(REPORT["claims"])
    drafts = [deepcopy(row) for row in REPORT["final_drafts"]]
    account = deepcopy(ACCOUNT)
    account["email_domains"] = ["example.invalid"]
    for row in drafts:  # a live record carries each draft's use cases and context
        row.setdefault("use_cases", ["integration", "software delivery"])
        row.setdefault("context", "payment agentic")
    return {
        "schema_version": 2,
        "account": account,
        "claims": claims,
        "people": deepcopy(PEOPLE),
        "signals": deepcopy(REPORT["signals"]),
        "hypotheses": [{"id": "h", "ownership": "confirmed", "remit_fact_id": "c_derrick", "team_evidence_ids": [], "verify_next": "Open a Group Technology job post."}],
        "selected_contacts": [{"id": "p_contact_a", "selected_by": "rep"}, {"id": "p_contact_d", "selected_by": "rep"}],
        "proof_search": [
            {"source": "devin_customers", "url": "https://devin.ai/customers", "date": "2026-12-03", "status": "ok"},
            {"source": "web_search", "query": "Devin DBS", "date": "2026-12-03", "status": "empty"},
        ],
        "drafts": drafts,
        "send_queue": [],
    }


PREFS = REPORT["preferences"]
RULES = REPORT["rules"]


# Length caps come from preferences

def test_first_email_floor_and_cap_come_from_preferences():
    draft = REPORT["draft_v3"]
    assert _lint(draft, prefs=PREFS) == []
    tight = deepcopy(PREFS)
    tight["lengths"] = {**tight["lengths"], "first_email_max_words": 50}
    assert any("standing cap is 50" in e for e in _lint(draft, prefs=tight))
    high_floor = deepcopy(PREFS)
    high_floor["lengths"] = {**high_floor["lengths"], "first_email_min_words": 75}
    assert any("minimum is 75" in e for e in _lint(draft, prefs=high_floor))


def test_fifteen_minute_meeting_ask_is_not_an_unverified_customer_figure():
    phrase = "Let’s catch up for 15 minutes this week to speak more."
    draft = deepcopy(REPORT["draft_v3"])
    draft["text"] += "\n\n" + phrase
    assert not any(error.startswith("Unverified figures:") for error in _lint(draft, prefs=PREFS))

    same_number_claim = phrase + " A customer reported a 15% improvement."
    assert _unverified_figures("", same_number_claim, "") == {"15%"}
    assert _unverified_figures(
        "", "Would you believe a customer saved 15 minutes this week?", "",
    ) == {"15"}

    customer_metric = deepcopy(REPORT["draft_v3"])
    customer_metric["text"] += "\n\nA customer reported a 999% improvement."
    assert any(
        error.startswith("Unverified figures:") and "999" in error
        for error in _lint(customer_metric, prefs=PREFS)
    )


def test_day3_day7_linkedin_caps_come_from_preferences():
    prefs = deepcopy(PREFS)
    prefs["lengths"] = {**prefs["lengths"], "day3_max_words": 20, "day7_max_words": 10, "connection_note_max_chars": 100}
    assert any("Day 3 body" in e for e in _lint(_final("d_day3"), prefs=prefs))
    assert any("Day 7 body" in e for e in _lint(_final("d_day7"), prefs=prefs))
    assert any("LinkedIn note is" in e for e in _lint(_final("d_li"), prefs=prefs))
    message = {**_final("d_li"), "id": "d_msg", "kind": "linkedin_message", "text": _final("d_li")["text"] + " extra" * 40}
    assert any("LinkedIn message is" in e and "cap is 70" in e for e in _lint(message, prefs=PREFS))


def test_a_raised_cap_from_setup_supersedes_an_old_cap_rule():
    prefs, rules, claims, _ = apply_feedback(PREFS, RULES, REPORT["claims"], {
        "id": "fb_len", "kind": "preference", "text": "First emails can go to 120 words.",
        "set": {"lengths": {"first_email_max_words": 120}},
    })
    assert prefs["lengths"]["first_email_max_words"] == 120
    assert all(not row["enabled"] for row in rules if row["text"] == "first emails under 80 words")
    long = deepcopy(REPORT["draft_v2"])  # 80 words, failed the 79 cap
    assert not any("standing cap" in e for e in _lint(long, prefs=prefs, rules=rules))


# Banned words and exclamation marks

@pytest.mark.parametrize("phrase", ["leveraging", "Unlock", "seamlessly", "circling back", "hop on a call", "I noticed you’re hiring"])
def test_banned_words_fail_with_inflections(phrase):
    draft = deepcopy(REPORT["draft_v3"])
    draft["text"] = draft["text"].replace("Devin could help free up", f"{phrase} Devin could help free up")
    assert any(e.startswith("Banned phrase") for e in _lint(draft, prefs=PREFS))


def test_no_exclamation_marks_in_text_or_subject():
    draft = deepcopy(REPORT["draft_v3"])
    draft["text"] = draft["text"].replace("engineering capacity.", "engineering capacity!")
    assert "No exclamation marks." in _lint(draft, prefs=PREFS)
    draft = deepcopy(REPORT["draft_v3"])
    draft["subject"] = "Capacity at DBS!"
    assert "No exclamation marks." in _lint(draft, prefs=PREFS)


# Source labels

def test_link_only_cannot_back_a_claim_and_labels_are_required():
    facts = deepcopy(REPORT["claims"])
    next(row for row in facts if row["id"] == "c_stripe")["source_label"] = "link-only"
    errors = _lint(REPORT["draft_v3"], prefs=PREFS, facts=facts)
    assert any("c_stripe is labelled link-only" in e for e in errors)
    unlabelled = [{**facts[0], "source_label": None}]
    assert any("source_label" in e for e in lint_claims(unlabelled))


# ICP branch

def test_mid_fit_drops_the_figure_and_names_a_pilot_task():
    mid = {**ACCOUNT, "fit": "mid", "fit_reason": "Bank, but no named migration and no close public customer."}
    assert any("no case-study figure" in e for e in _lint(REPORT["draft_v3"], account=mid, prefs=PREFS))
    contact_d = deepcopy(next(row for row in REPORT["final_drafts"] if row["id"] == "d_eugene"))
    contact_d["text"] = "\n".join((
        "Hi Synthetic Contact D,", "",
        "I see that DBS and Stripe are exploring agentic AI capabilities for customers.", "",
        "If the platform teams you run take that integration work, Devin could take one scoped integration ticket "
        "as a short pilot, and your engineers review every pull request before anything merges.", "",
        "Teams usually start with a single service so the result is easy to judge against the current plan.", "",
        "Which platform change would you want reviewed first?", "", "Best,",
    ))
    contact_d["fact_ids"] = ["c_stripe", "c_eugene"]
    assert _lint(contact_d, account=mid, prefs=PREFS) == []
    no_task = deepcopy(contact_d)
    no_task["text"] = no_task["text"].replace("Devin could take one scoped integration ticket as a short pilot", "Devin could help the team").replace("start with a single service so the result is easy", "start small so results are easy")
    assert any("Name a pilot task" in e for e in _lint(no_task, account=mid, prefs=PREFS))


def test_mid_fit_allows_qualitative_case_after_focus_and_pilot_without_metrics():
    mid = {**ACCOUNT, "fit": "mid", "fit_reason": "Possible fit; no verified purchase intent."}
    draft, facts, _, _, case, _ = _qualitative_angelist_draft()
    assert _lint(draft, account=mid, prefs=PREFS, facts=facts) == []

    with_metric = deepcopy(draft)
    with_metric["text"] = with_metric["text"].replace(
        "faster than its team expected", "5.2x faster than its team expected"
    )
    assert any("no case-study figure" in e for e in _lint(with_metric, account=mid, prefs=PREFS, facts=facts))


def test_mid_fit_case_example_must_follow_focus_and_required_pilot():
    mid = {**ACCOUNT, "fit": "mid", "fit_reason": "Possible fit; no verified purchase intent."}
    draft, facts, signal, pilot, case, question = _qualitative_angelist_draft()
    before_signal = deepcopy(draft)
    before_signal["text"] = "\n".join(("Hi Synthetic Contact D,", "", case, "", signal, "", pilot, "", question, "", "Best,"))
    assert any(
        "after the focus signal" in e
        for e in _lint(before_signal, account=mid, prefs=PREFS, facts=facts)
    )

    after_case = deepcopy(draft)
    after_case["text"] = "\n".join(("Hi Synthetic Contact D,", "", signal, "", case, "", pilot, "", question, "", "Best,"))
    assert any(
        "after the focus signal" in e
        for e in _lint(after_case, account=mid, prefs=PREFS, facts=facts)
    )


def test_mid_fit_sponsor_can_use_qualitative_case_without_pilot():
    mid = {**ACCOUNT, "fit": "mid", "fit_reason": "Possible fit; no verified purchase intent."}
    draft, facts, signal, _, case, _ = _qualitative_angelist_draft()
    people = deepcopy(PEOPLE)
    next(row for row in people if row["id"] == draft["recipient_id"])["centre"] = "executive_sponsor"
    draft["text"] = "\n".join((
        "Hi Synthetic Contact D,", "",
        signal, "",
        case, "",
        "Which AI delivery outcome is highest priority for your organization this year, and would fifteen minutes this week be useful to compare where Devin might fit?",
        "", "Best,",
    ))
    assert _lint(draft, account=mid, prefs=PREFS, facts=facts, people=people) == []


def test_mid_fit_qualitative_case_requires_same_run_fetched_proof():
    mid = {**ACCOUNT, "fit": "mid", "fit_reason": "Possible fit; no verified purchase intent."}
    draft, facts, _, _, _, _ = _qualitative_angelist_draft()

    stale_facts = deepcopy(facts)
    next(row for row in stale_facts if row["id"] == "test_angelist_proof")["date_checked"] = "2026-12-02"
    assert any(
        "not checked in this run" in e
        for e in _lint(draft, account=mid, prefs=PREFS, facts=stale_facts)
    )

    link_only_facts = deepcopy(facts)
    next(row for row in link_only_facts if row["id"] == "test_angelist_proof")["source_label"] = "link-only"
    assert any(
        "Only fetched or snippet sources can back a draft claim" in e
        for e in _lint(draft, account=mid, prefs=PREFS, facts=link_only_facts)
    )

    uncited = deepcopy(draft)
    uncited["fact_ids"] = ["c_stripe", "c_eugene"]
    assert any(
        "same-run fetched customer proof" in e
        for e in _lint(uncited, account=mid, prefs=PREFS, facts=facts)
    )


def test_weak_fit_still_rejects_qualitative_customer_case():
    weak = {**ACCOUNT, "fit": "weak", "fit_reason": "Weak fit; no verified project or buying intent."}
    draft, facts, _, _, _, _ = _qualitative_angelist_draft()
    assert any(
        "Account fit is weak" in e
        for e in _lint(draft, account=weak, prefs=PREFS, facts=facts)
    )


def test_missing_fit_blocks_an_opener():
    no_fit = {k: v for k, v in ACCOUNT.items() if k not in {"fit", "fit_reason"}}
    assert any("Set account.fit" in e for e in _lint(REPORT["draft_v3"], account=no_fit, prefs=PREFS))


# Live proof every run

def test_proof_must_be_fetched_in_this_run():
    facts = deepcopy(REPORT["claims"])
    next(row for row in facts if row["id"] == "c_ebanx")["date_checked"] = "2026-11-20"
    assert any("not checked in this run" in e for e in _lint(REPORT["draft_v3"], prefs=PREFS, facts=facts))
    draft = deepcopy(REPORT["draft_v3"])
    draft["fact_ids"] = [f for f in draft["fact_ids"] if f != "c_ebanx"]
    assert any("verify before use" in e for e in _lint(draft, prefs=PREFS))


def test_record_needs_the_devin_customers_fetch_and_the_web_search():
    record = _record()
    assert check_record(record, RULES, PREFS) == []
    record["proof_search"] = [row for row in record["proof_search"] if row["source"] != "web_search"]
    assert any("Devin <company>" in e for e in check_record(record, RULES, PREFS))


# Leader decay and CISO

def test_leader_decay_matches_the_spec():
    assert [leader_weight(d) for d in (0, 60, 61, 90, 91, 120, 150, 180, 181)] == [1.0, 1.0, 0.5, 0.5, 0.25, 0.25, 0.125, 0.0625, 0.0]
    base = {"id": "l", "kind": "timing_trigger", "company_name": "DBS", "title": "Chief Information Security Officer",
            "claim": "DBS named a CISO.", "quote": "DBS named a CISO.", "url": "https://www.dbs.com/x", "date_checked": "2026-12-03"}
    acct = {"name": "DBS", "domain": "dbs.com"}
    from datetime import date
    fresh = qualify_candidate({**base, "effective_start": "2026-11-01"}, acct, reference=date(2026, 12, 3))
    assert fresh["status"] == "accepted" and fresh["weight"] == 1.0 and fresh["budget"] == "not_verified"
    late = qualify_candidate({**base, "effective_start": "2026-07-01"}, acct, reference=date(2026, 12, 3))
    assert late["status"] == "accepted" and late["weight"] == 0.0625
    stale = qualify_candidate({**base, "effective_start": "2026-05-01"}, acct, reference=date(2026, 12, 3))
    assert stale["status"] == "rejected" and "180" in stale["reject_reason"]


# Contact list

def test_contact_list_groups_without_a_top_pick():
    rows = contact_list(PEOPLE)
    groups = [row["group"] for row in rows]
    assert groups[:2] == ["budget_owner", "champion"]
    assert all(g.startswith("direct_report of p_contact_d") for g in groups[2:4])
    assert rows[2]["status"] == "predicted" and rows[2]["reason"]
    assert bucket_for_title("Chief Engineering Officer") == "budget_owner"
    assert bucket_for_title("Head of AI") == "champion"
    record = _record()
    record["top_contact"] = "p_contact_a"
    assert any("let the rep pick" in e for e in check_record(record, RULES, PREFS))
    record = _record()
    record["selected_contacts"] = [{"id": "p_contact_a", "selected_by": "bot"}]
    assert any("not picked by the rep" in e for e in check_record(record, RULES, PREFS))


def test_predicted_direct_report_needs_a_reason_and_a_named_parent():
    people = deepcopy(PEOPLE)
    report = next(row for row in people if row["id"] == "p_contact_d_report_1")
    report["report_reason"] = ""
    report["reports_to"] = "p_contact_c"
    errors = lint_people(people, REPORT["claims"])
    assert any("report_reason" in e for e in errors) and any("reports_to" in e for e in errors)


# Send gate

def _gate(record, draft_id, *, prefs=None, gmail=True, track=None, sent=None, today="2026-12-03"):
    return send_gate(record, draft_id, rules=RULES, preferences=prefs or PREFS, gmail_connected=gmail,
                     track_state=track or {}, sent_log=sent or {}, today=today, account_slug="dbs")


def _queued(record, draft_id, *, approved=False, to="synthetic-address-10@example.invalid"):
    draft = next(row for row in record["drafts"] if row["id"] == draft_id)
    row = {"draft_id": draft_id, "to": to, "to_supplied_by": "rep"}
    if approved:
        row.update({"approved_by": "rep", "approved_hash": draft_hash(draft)})
    record["send_queue"].append(row)
    return record


def _editorially_approved(record, draft_id, *, event_id="test-event"):
    draft = next(row for row in record["drafts"] if row["id"] == draft_id)
    record.setdefault("editorial_approvals", []).append({
        "draft_id": draft_id,
        "approved_by": "rep",
        "approved_hash": draft_hash(draft),
        "scope": "editorial_copy_only",
        "approval_event": {
            "event_id": event_id,
            "session_id": "test-session",
            "user_id": "test-user",
            "captured_at": "2026-12-03T08:59:14.123229+00:00",
        },
    })
    return record


@pytest.mark.parametrize("can_lead", [False, "missing"])
def test_exact_rep_approval_bypasses_only_opening_eligibility(can_lead):
    draft_id = "d_v3"
    opener_error = f"{draft_id}: The opener is not an accepted signal that is allowed to lead."

    def record_with_signal():
        record = _record()
        draft = next(row for row in record["drafts"] if row["id"] == draft_id)
        signal = next(row for row in record["signals"] if row["id"] == draft["signal_id"])
        if can_lead == "missing":
            signal.pop("can_lead")
        else:
            signal["can_lead"] = False
        return record

    def queue_opening_siblings(record, approved_target):
        target = next(row for row in record["drafts"] if row["id"] == draft_id)
        for row in record["drafts"]:
            if (
                row.get("signal_id") == target.get("signal_id")
                and row.get("kind") in {"first_email", "linkedin_note"}
                and row.get("personalised_line")
            ):
                _queued(record, row["id"], approved=(row["id"] != draft_id or approved_target))

    unapproved_record = record_with_signal()
    queue_opening_siblings(unapproved_record, False)
    assert opener_error in check_record(unapproved_record, RULES, PREFS)
    unapproved = _gate(unapproved_record, draft_id, prefs=_mode("manual"))
    assert unapproved["allowed"] is False
    assert any("A failing draft never sends" in reason for reason in unapproved["reasons"])
    assert any("not approved" in reason for reason in unapproved["reasons"])

    approved_record = record_with_signal()
    queue_opening_siblings(approved_record, True)
    assert opener_error not in check_record(approved_record, RULES, PREFS)
    assert _gate(approved_record, draft_id, prefs=_mode("manual"))["allowed"] is True

    edited_record = deepcopy(approved_record)
    edited_draft = next(row for row in edited_record["drafts"] if row["id"] == draft_id)
    edited_draft["text"] += " Edited after approval."
    assert opener_error in check_record(edited_record, RULES, PREFS)
    edited = _gate(edited_record, draft_id, prefs=_mode("manual"))
    assert edited["allowed"] is False
    assert any("A failing draft never sends" in reason for reason in edited["reasons"])


def test_rep_approval_does_not_bypass_source_provenance():
    record = _record()
    draft = next(row for row in record["drafts"] if row["id"] == "d_v3")
    signal = next(row for row in record["signals"] if row["id"] == draft["signal_id"])
    signal["can_lead"] = False
    cited_id = draft["fact_ids"][0]
    next(row for row in record["claims"] if row["id"] == cited_id)["source_label"] = "link-only"
    _queued(record, draft["id"], approved=True)

    assert any(
        "Only fetched or snippet sources can back a draft claim" in error
        for error in check_record(record, RULES, PREFS)
    )


def test_rep_approval_does_not_bypass_rejected_signal_handling():
    record = _record()
    draft = next(row for row in record["drafts"] if row["id"] == "d_v3")
    signal = next(row for row in record["signals"] if row["id"] == draft["signal_id"])
    signal["status"] = "rejected"
    signal["can_lead"] = False
    _queued(record, draft["id"], approved=True)

    errors = check_record(record, RULES, PREFS)
    opener_error = f"{draft['id']}: The opener is not an accepted signal that is allowed to lead."
    assert opener_error in errors


def test_editorial_approval_requires_exact_copy_and_event_provenance():
    draft_id = "d_v3"
    opener_error = f"{draft_id}: The opener is not an accepted signal that is allowed to lead."
    record = _record()
    draft = next(row for row in record["drafts"] if row["id"] == draft_id)
    signal = next(row for row in record["signals"] if row["id"] == draft["signal_id"])
    signal["can_lead"] = False
    _editorially_approved(record, draft_id)

    errors = check_record(record, RULES, PREFS)
    assert opener_error not in errors
    assert "d_li: The opener is not an accepted signal that is allowed to lead." in errors
    assert record["send_queue"] == []
    result = _gate(record, draft_id, prefs=_mode("manual"))
    assert result["allowed"] is False
    assert any("Manual mode: the rep has not approved this email." in reason for reason in result["reasons"])

    send_record = _record()
    target = next(row for row in send_record["drafts"] if row["id"] == draft_id)
    signal = next(row for row in send_record["signals"] if row["id"] == target["signal_id"])
    signal["can_lead"] = False
    for row in send_record["drafts"]:
        if (
            row.get("signal_id") == target.get("signal_id")
            and row.get("kind") in {"first_email", "linkedin_note"}
            and row.get("personalised_line")
        ):
            _editorially_approved(send_record, row["id"], event_id=f"test-{row['id']}")
    assert check_record(send_record, RULES, PREFS) == []
    send_gate_result = _gate(send_record, draft_id, prefs=_mode("manual"))
    assert send_gate_result["allowed"] is False
    assert any("No recipient address from the rep." in reason for reason in send_gate_result["reasons"])
    assert any("Manual mode: the rep has not approved this email." in reason for reason in send_gate_result["reasons"])
    assert send_record["send_queue"] == []

    missing_event = deepcopy(record)
    missing_event["editorial_approvals"][0]["approval_event"].pop("event_id")
    assert opener_error in check_record(missing_event, RULES, PREFS)

    edited = deepcopy(record)
    next(row for row in edited["drafts"] if row["id"] == draft_id)["text"] += " Edited after approval."
    assert opener_error in check_record(edited, RULES, PREFS)


def test_editorial_approval_keeps_rejected_and_source_provenance_gates():
    rejected = _record()
    draft = next(row for row in rejected["drafts"] if row["id"] == "d_v3")
    signal = next(row for row in rejected["signals"] if row["id"] == draft["signal_id"])
    signal["status"] = "rejected"
    signal["can_lead"] = False
    _editorially_approved(rejected, draft["id"])
    opener_error = f"{draft['id']}: The opener is not an accepted signal that is allowed to lead."
    assert opener_error in check_record(rejected, RULES, PREFS)

    link_only = _record()
    draft = next(row for row in link_only["drafts"] if row["id"] == "d_v3")
    signal = next(row for row in link_only["signals"] if row["id"] == draft["signal_id"])
    signal["can_lead"] = False
    cited_id = draft["fact_ids"][0]
    next(row for row in link_only["claims"] if row["id"] == cited_id)["source_label"] = "link-only"
    _editorially_approved(link_only, draft["id"])
    assert any(
        "Only fetched or snippet sources can back a draft claim" in error
        for error in check_record(link_only, RULES, PREFS)
    )


def _mode(mode):
    prefs = deepcopy(PREFS)
    prefs["send"] = {**prefs.get("send", {}), "mode": mode}
    return prefs


def test_no_send_if_lint_fails():
    record = _queued(_record(), "d_v3", approved=True)
    next(row for row in record["drafts"] if row["id"] == "d_v3")["text"] += " Seamless!"
    record["send_queue"][0]["approved_hash"] = draft_hash(next(row for row in record["drafts"] if row["id"] == "d_v3"))
    result = _gate(record, "d_v3", prefs=_mode("auto"))
    assert result["allowed"] is False and any("A failing draft never sends" in r for r in result["reasons"])


def test_send_mode_must_be_chosen_first():
    record = _queued(_record(), "d_v3")
    result = _gate(record, "d_v3", prefs=_mode(None))
    assert not result["allowed"] and any("Send mode is not set" in r for r in result["reasons"])


def test_manual_mode_needs_approval_of_the_exact_text():
    record = _queued(_record(), "d_v3")
    assert any("not approved" in r for r in _gate(record, "d_v3", prefs=_mode("manual"))["reasons"])
    record = _queued(_record(), "d_v3", approved=True)
    assert _gate(record, "d_v3", prefs=_mode("manual"))["allowed"] is True
    draft = next(row for row in record["drafts"] if row["id"] == "d_v3")
    draft["subject"] = "Capacity at DBS"
    assert any("changed after the rep approved" in r for r in _gate(record, "d_v3", prefs=_mode("manual"))["reasons"])


@pytest.mark.parametrize("reply", ["approve", "send it", "looks good", "Approve and send"])
def test_live_manual_approval_aliases_keep_the_exact_hash_gate(reply):
    record = _record()
    if approval_intent(reply):
        _queued(record, "d_v3", approved=True)
    else:
        _queued(record, "d_v3")
    assert _gate(record, "d_v3", prefs=_mode("manual"))["allowed"] is True

    record["send_queue"][0]["approved_hash"] = "not-the-reviewed-draft"
    blocked = _gate(record, "d_v3", prefs=_mode("manual"))
    assert blocked["allowed"] is False
    assert any("changed after the rep approved" in reason for reason in blocked["reasons"])


@pytest.mark.parametrize("reply", [
    "The rule should accept 'approve'.",
    "looks good, but change the opener",
    "send it if the copy looks good",
    "Do not send it",
])
def test_live_manual_gate_does_not_record_discussion_as_approval(reply):
    record = _record()
    if approval_intent(reply):
        _queued(record, "d_v3", approved=True)
    else:
        _queued(record, "d_v3")
    result = _gate(record, "d_v3", prefs=_mode("manual"))
    assert result["allowed"] is False
    assert any("not approved" in reason for reason in result["reasons"])


def test_send_cli_prints_draft_hash_without_authorizing_unapproved_email(tmp_path, capsys):
    record_path = tmp_path / "account.yml"
    record = _queued(_record(), "d_v3", to="recipient@example.invalid")
    record["account"]["domain"] = "example.invalid"
    record_path.write_text(yaml.safe_dump(record), encoding="utf-8")
    (tmp_path / "preferences.yml").write_text(yaml.safe_dump(_mode("manual")), encoding="utf-8")
    (tmp_path / "rules.yml").write_text(yaml.safe_dump({"rules": RULES}), encoding="utf-8")

    assert send_main([str(record_path), "--draft", "d_v3", "--gmail-connected", "--state", str(tmp_path)]) == 1
    output = capsys.readouterr().out
    assert output.startswith("BLOCKED: d_v3 must not be sent.")
    assert f"Draft hash: {draft_hash(_final('d_v3'))}" in output
    assert "the rep has not approved this email." in output
    assert "ALLOWED:" not in output


def test_auto_mode_sends_a_passing_email_and_blocks_the_rest():
    record = _queued(_record(), "d_v3")
    assert _gate(record, "d_v3", prefs=_mode("auto"))["allowed"] is True
    assert not _gate(record, "d_v3", prefs=_mode("auto"), gmail=False)["allowed"]
    assert any("copy-only" in r for r in _gate(_queued(_record(), "d_li"), "d_li", prefs=_mode("auto"))["reasons"])
    assert any("domain" in r for r in _gate(_queued(_record(), "d_v3", to="synthetic-address-11@other.invalid"), "d_v3", prefs=_mode("auto"))["reasons"])
    unsupplied = _record()
    unsupplied["send_queue"] = [{"draft_id": "d_v3", "to": "synthetic-address-10@example.invalid", "to_supplied_by": "bot"}]
    assert any("Never look one up" in r for r in _gate(unsupplied, "d_v3", prefs=_mode("auto"))["reasons"])


def test_sent_email_makes_a_tracked_account_and_follow_ups_wait():
    prefs = _mode("auto")
    record = _queued(_record(), "d_v3")
    track, sent = record_sent(record, "d_v3", track_state={}, sent_log={}, account_slug="dbs",
                              message_id="m1", thread_id="t1", sent_at="2026-12-03", preferences=prefs)
    thread = track["tracked_accounts"]["dbs"]["threads"][0]
    assert thread["thread_id"] == "t1" and thread["due"]["day3"] == "2026-12-06"
    assert any("Already sent" in r for r in _gate(record, "d_v3", prefs=prefs, track=track, sent=sent)["reasons"])
    record = _queued(record, "d_day3")
    assert any("not due until 2026-12-06" in r for r in _gate(record, "d_day3", prefs=prefs, track=track, sent=sent)["reasons"])
    assert _gate(record, "d_day3", prefs=prefs, track=track, sent=sent, today="2026-12-06")["allowed"] is True
    assert due_steps(track, prefs, "2026-12-06")[0]["route"] == "send_after_gate"
    assert due_steps(track, _mode("manual"), "2026-12-06")[0]["route"] == "queue_for_approval"


def test_custom_sequence_uses_opening_day_and_does_not_block_on_linkedin_copy():
    prefs = _mode(None)
    opening, note, final, _ = prefs["sequence"]
    prefs["sequence"] = [
        {**opening, "step": "day1_email", "day": 1},
        {**note, "step": "day2_linkedin", "day": 2},
        final,
    ]
    record = _record()
    record["account"]["domain"] = "example.invalid"
    for draft_id in ("d_v3", "d_day3", "d_day7"):
        _queued(record, draft_id, approved=True, to="recipient@example.invalid")
    track, sent = record_sent(record, "d_v3", track_state={}, sent_log={}, account_slug="dbs",
                              message_id="fake-message", thread_id="fake-thread", sent_at="2026-12-03", preferences=prefs)
    thread = track["tracked_accounts"]["dbs"]["threads"][0]
    assert thread["steps_sent"] == ["day1_email"]
    assert sent["sends"][0]["step"] == "day1_email"
    assert thread["due"] == {"day1_email": "2026-12-03", "day2_linkedin": "2026-12-04", "day3": "2026-12-05"}
    assert due_steps(track, prefs, "2026-12-03") == []
    assert [(row["step"], row["route"]) for row in due_steps(track, prefs, "2026-12-04")] == [
        ("day2_linkedin", "copy_for_brie"),
    ]
    assert [(row["step"], row["route"]) for row in due_steps(track, prefs, "2026-12-05")] == [
        ("day2_linkedin", "copy_for_brie"), ("day3", "queue_for_approval"),
    ]
    manual = {**prefs, "send": {**prefs["send"], "mode": "manual"}}
    assert any("not due" in reason for reason in
               _gate(record, "d_day3", prefs=manual, track=track, today="2026-12-04")["reasons"])
    assert _gate(record, "d_day3", prefs=manual, track=track, today="2026-12-05")["allowed"]
    assert any("not a step in the saved sequence" in reason for reason in
               _gate(record, "d_day7", prefs=manual, track=track, today="2026-12-10")["reasons"])


def test_replies_pause_and_stop_or_wrong_person_ask_for_a_referral_as_a_draft():
    thread = {"contact_id": "p_contact_a", "thread_id": "t1", "status": "active", "steps_sent": ["day0_email"], "due": {"day3": "2026-12-06"}}
    assert classify_reply("Please stop emailing me") == "stop"
    assert classify_reply("I'm not the right person, try Synthetic Contact D instead") == "wrong_person"
    replied, action = apply_reply(thread, classify_reply("Thanks, tell me more"), received_at="2026-12-04")
    assert replied["status"] == "replied" and action["do"] == "draft_for_brie"
    stopped, action = apply_reply(thread, "stop", received_at="2026-12-04")
    assert stopped["status"] == "stopped" and action["what"] == "referral_ask" and action["do"] == "draft_for_brie"
    track = {"tracked_accounts": {"dbs": {"threads": [stopped]}}}
    assert due_steps(track, _mode("auto"), "2026-12-10") == []
    record = _queued(_record(), "d_day3")
    assert any("Sequence is stopped" in r for r in _gate(record, "d_day3", prefs=_mode("auto"), track=track, today="2026-12-10")["reasons"])


def test_run_log_has_every_section_and_a_replay_snapshot():
    text = render(_record(), rules=RULES, preferences=_mode("manual"), sent_log={}, slug="dbs", run_day="2026-12-03")
    for heading in ("## Inputs", "## Sources", "## Signals", "## Contact list (the rep picks)", "## Drafts", "## Lint", "## Sent", "## Replay"):
        assert heading in text
    assert "[fetched]" in text and "PASSED" in text and "Nothing sent." in text
