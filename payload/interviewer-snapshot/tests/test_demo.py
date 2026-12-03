from datetime import datetime, timedelta, timezone
import json
from uuid import uuid4

import pytest

from lint import demo
from lint.check import load
from lint.send import send_gate


NOW = datetime(2026, 12, 3, 12, 0, tzinfo=timezone.utc)
GMAIL_DRAFT_ID = "gmail-draft-123"
TEST_RECIPIENT = "synthetic-address-1@example.invalid"


def _stamp(value=NOW):
    return value.isoformat()


def _time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _bundle(
    *, user_id=None, sender=None, recipient=TEST_RECIPIENT, contact_id="p_contact_a",
    designated_contact_id=None, source_record_path=None, operation_id="operation-1",
    designation_message_id="message-recipient", now=NOW,
):
    user_id = user_id or demo.DEMO_USER_ID
    sender = sender or demo.DEMO_SENDER
    bundle = {
        "origin": demo.HOST_ORIGIN,
        "purpose": "prepare",
        "source_record_path": str(source_record_path or demo.SOURCE_RECORD),
        "context": {
            "source": "platform_message",
            "user_id": user_id,
            "message_id": "message-prepare",
            "session_id": "chat-session-1",
            "operation_id": operation_id,
            "captured_at": _stamp(now),
        },
        "identity": {
            "tool": "devin_user_lookup",
            "requested_user_id": user_id,
            "fetched_at": _stamp(now),
            "people": [{
                "type": "Person", "id": user_id, "email": sender,
                "email_source": "oauth", "is_admin": False,
            }],
        },
        "integration": {
            "tool": "devin_list_integrations", "query": "google",
            "fetched_at": _stamp(now),
            "integrations": [{
                "type": "google-productivity", "enabled": True, "installed": True,
                "installation_scope": "user",
                "auth_info": {"method": "oauth", "grant": "authorization_code", "has_token": True},
                "connected_account": sender,
            }],
        },
        "contact_selection": {
            "source": "platform_message", "user_id": user_id,
            "session_id": "chat-session-1", "message_id": "message-contact-selection",
            "operation_id": operation_id,
            "contact_id": contact_id,
        },
    }
    if recipient is not None:
        bundle["designation"] = {
            "source": "platform_message", "user_id": user_id,
            "session_id": "chat-session-1", "message_id": designation_message_id,
            "operation_id": operation_id, "captured_at": _stamp(now),
            "contact_id": designated_contact_id or contact_id,
            "message_text": f"Use {recipient} as the demo destination for this contact.",
            "recipient_email": recipient,
        }
    return bundle


def _add_preview_event(bundle, *, event_id="assistant-preview-1", captured_at=NOW - timedelta(seconds=3)):
    record = load(bundle["source_record_path"])
    contact_id = bundle["contact_selection"]["contact_id"]
    sender = bundle["identity"]["people"][0]["email"]
    designation = bundle.get("designation") or {}
    envelope, _, _ = demo._envelope(
        record, sender, designation.get("recipient_email"), contact_id,
    )
    context = bundle["context"]
    bundle["preview_event"] = {
        "source": "platform_event",
        "event_type": "assistant_message",
        "event_id": event_id,
        "user_id": context["user_id"],
        "session_id": context["session_id"],
        "operation_id": context["operation_id"],
        "captured_at": _stamp(captured_at),
        "contact_id": contact_id,
        "from": envelope["from"],
        "subject": envelope["subject"],
        "body": envelope["body"],
        "recipient_email": envelope["to"],
        "copy_hash": demo._review_event_hash(
            envelope,
            user_id=context["user_id"],
            chat_session_id=context["session_id"],
            operation_id=context["operation_id"],
            contact_id=contact_id,
        ),
    }
    return bundle


def _prepared(tmp_path, *, bundle=None):
    if bundle is None:
        marker_dir = tmp_path / "used-destinations" / demo.DEMO_USER_ID
        sequence = len(list(marker_dir.glob("*.json"))) + 1
        bundle = _bundle(
            operation_id=f"operation-{sequence}",
            designation_message_id=f"message-recipient-{sequence}",
        )
        bundle["context"]["message_id"] = f"message-prepare-{sequence}"
        bundle["contact_selection"]["message_id"] = f"message-contact-selection-{sequence}"
    if "preview_event" not in bundle:
        _add_preview_event(bundle, event_id=f"assistant-review-{uuid4().hex}", captured_at=NOW)
    return demo.prepare(bundle, root=tmp_path, now=NOW)


def _revision_bundle(
    session, *, request_at=NOW + timedelta(seconds=1),
    preview_at=NOW + timedelta(seconds=2), event_id=None, subject=None, body=None,
):
    context = {
        "source": "platform_message",
        "user_id": session["requester_user_id"],
        "message_id": f"message-revision-{session['session_id']}",
        "session_id": session["chat_session_id"],
        "operation_id": session["operation_id"],
        "captured_at": _stamp(request_at),
    }
    envelope = dict(session["envelope"])
    if subject is not None:
        envelope["subject"] = subject
    if body is not None:
        envelope["body"] = body
    else:
        envelope["body"] += "\n\nRevised during this run."
    event = {
        "source": "platform_event",
        "event_type": "assistant_message",
        "event_id": event_id or f"assistant-revision-{session['session_id']}",
        "user_id": context["user_id"],
        "session_id": context["session_id"],
        "operation_id": context["operation_id"],
        "captured_at": _stamp(preview_at),
        "contact_id": session["selected_contact_id"],
        "from": envelope["from"],
        "subject": envelope["subject"],
        "body": envelope["body"],
        "recipient_email": envelope["to"],
        "copy_hash": demo._review_event_hash(
            envelope,
            user_id=context["user_id"],
            chat_session_id=context["session_id"],
            operation_id=context["operation_id"],
            contact_id=session["selected_contact_id"],
        ),
    }
    return {
        "origin": demo.HOST_ORIGIN,
        "purpose": "revise",
        "demo_session_id": session["session_id"],
        "session_nonce": session["session_nonce"],
        "context": context,
        "preview_event": event,
    }


def _draft_result(session, *, now=NOW, mutate=None):
    headers = {
        "from": session["envelope"]["from"],
        "to": session["envelope"]["to"],
        "cc": "",
        "bcc": "",
        "subject": session["envelope"]["subject"],
    }
    result = {
        "tool": "get_draft",
        "draft_id": session.get("gmail_draft_id") or GMAIL_DRAFT_ID,
        "received_at": _stamp(now),
        "headers": headers,
        "body": session["envelope"]["body"],
        "attachments": [],
        "thread_id": "new-standalone-gmail-thread",
    }
    if mutate:
        mutate(result)
    return result


def _draft_bundle(session, purpose, *, now=NOW, compose=False, reuse_existing=False, mutate=None):
    context = {
        "source": "platform_message",
        "user_id": session["requester_user_id"],
        "message_id": f"message-{purpose}",
        "session_id": session["chat_session_id"],
        "operation_id": session.get("operation_id", "operation-1"),
        "captured_at": _stamp(now),
    }
    bundle = {
        "origin": demo.HOST_ORIGIN,
        "purpose": purpose,
        "demo_session_id": session["session_id"],
        "session_nonce": session["session_nonce"],
        "context": context,
        "draft_result": _draft_result(session, now=now, mutate=mutate),
    }
    if reuse_existing:
        bundle["draft_source"] = "reuse_existing"
        bundle["requested_draft_id"] = GMAIL_DRAFT_ID
    if compose:
        bundle["compose_result"] = {
            "tool": "compose_draft", "draft_id": GMAIL_DRAFT_ID, "received_at": _stamp(now),
            "request": {**session["envelope"], "to": [session["envelope"]["to"]]},
        }
    return bundle


def _bound_and_reviewed(session, root, *, now=NOW):
    bound = demo.bind(
        session["session_id"],
        _draft_bundle(session, "bind", now=now, compose=True),
        root=root, now=now,
    )
    reviewed = demo.review(
        bound["session_id"],
        _draft_bundle(bound, "review", now=now),
        root=root, now=now,
    )
    return reviewed


def _approval_bundle(
    session, *, now=NOW + timedelta(seconds=1), captured_at=None,
    message_id="message-approval", text=None, mutate_draft=None, include_draft=True,
):
    captured_at = captured_at or now
    timestamp = _stamp(captured_at)
    bundle = _bundle(now=now, operation_id=session.get("operation_id", "operation-1"))
    bundle.update({
        "purpose": "authorize",
        "demo_session_id": session["session_id"],
        "session_nonce": session["session_nonce"],
    })
    if include_draft:
        bundle["draft_result"] = _draft_result(session, now=now, mutate=mutate_draft)
    bundle["context"].update({
        "message_id": message_id,
        "session_id": session["chat_session_id"],
        "operation_id": session.get("operation_id", "operation-1"),
        "captured_at": timestamp,
    })
    if text is None:
        bundle["approval_event"] = {
            "source": "user_question_answered",
            "event_id": message_id,
            "user_id": session["requester_user_id"],
            "session_id": session["chat_session_id"],
            "operation_id": session.get("operation_id", "operation-1"),
            "question_event_id": (session.get("preview_event_binding") or {}).get("event_id"),
            "captured_at": timestamp,
            "answer": "Approve and send",
        }
    else:
        bundle["approval_event"] = {
            "source": "platform_message",
            "user_id": session["requester_user_id"],
            "message_id": message_id,
            "session_id": session["chat_session_id"],
            "operation_id": session.get("operation_id", "operation-1"),
            "question_event_id": (session.get("preview_event_binding") or {}).get("event_id"),
            "captured_at": timestamp,
            "text": text,
        }
    if session.get("status") == "reviewed":
        review_event_at = captured_at - timedelta(milliseconds=250)
        _add_preview_event(
            bundle,
            event_id=f"assistant-draft-review-{session['session_id']}",
            captured_at=review_event_at,
        )
        bundle["approval_event"]["question_event_id"] = bundle["preview_event"]["event_id"]
    return bundle


def _reserve_bundle(session, *, now=NOW + timedelta(seconds=3), mutate=None):
    result = _bundle(now=now, operation_id=session.get("operation_id", "operation-1"))
    result.update({
        "purpose": "reserve",
        "demo_session_id": session["session_id"],
        "session_nonce": session["session_nonce"],
    })
    result["context"].update({
        "message_id": session["approval"]["message_id"],
        "session_id": session["chat_session_id"],
        "operation_id": session.get("operation_id", "operation-1"),
        "captured_at": session["approval"]["captured_at"],
    })
    result["draft_result"] = _draft_result(session, now=now, mutate=mutate)
    return result


def _recipient_bundle(session, *, recipient=TEST_RECIPIENT, now=NOW + timedelta(seconds=2),
                      message_id="message-recipient-late", operation_id=None):
    operation_id = operation_id or session["operation_id"]
    bundle = _bundle(recipient=None, operation_id=operation_id, now=now)
    bundle.update({
        "purpose": "bind_recipient",
        "demo_session_id": session["session_id"],
        "session_nonce": session["session_nonce"],
    })
    bundle["context"].update({
        "message_id": message_id,
        "session_id": session["chat_session_id"],
        "operation_id": operation_id,
        "captured_at": _stamp(now),
    })
    bundle["designation"] = {
        "source": "platform_message",
        "user_id": session["requester_user_id"],
        "session_id": session["chat_session_id"],
        "operation_id": operation_id,
        "message_id": message_id,
        "captured_at": _stamp(now),
        "contact_id": session["selected_contact_id"],
        "message_text": f"Use {recipient} as the demo destination for this contact.",
        "recipient_email": recipient,
    }
    return bundle


def _question_answer_bundle(session, *, answer="Approve and send",
                            now=NOW - timedelta(seconds=2), event_id="question-answer-1",
                            question_event_id=None):
    bundle = _approval_bundle(session, now=NOW, captured_at=now, include_draft=False,
                              message_id=event_id)
    bundle["context"]["captured_at"] = _stamp(now)
    preview_event = bundle.get("preview_event") or session["preview_event_binding"]
    bundle["approval_event"] = {
        "source": "user_question_answered",
        "event_id": event_id,
        "question_event_id": question_event_id or preview_event["event_id"],
        "user_id": session["requester_user_id"],
        "session_id": session["chat_session_id"],
        "operation_id": session["operation_id"],
        "captured_at": _stamp(now),
        "answer": answer,
    }
    return bundle


def _combined_approval_bundle(session, *, now=NOW + timedelta(seconds=1),
                              text="Okay, looks good. Send it to synthetic-address-1@example.invalid",
                              message_id="combined-approval-1", question_event_id=None):
    bundle = _approval_bundle(
        session, now=now, captured_at=now, include_draft=False, message_id=message_id,
    )
    bundle["approval_event"] = {
        "source": "platform_message",
        "user_id": session["requester_user_id"],
        "session_id": session["chat_session_id"],
        "operation_id": session["operation_id"],
        "message_id": message_id,
        "question_event_id": question_event_id or session["preview_event_binding"]["event_id"],
        "captured_at": _stamp(now),
        "text": text,
    }
    return bundle


@pytest.mark.parametrize("suffix,accepted", [("\n", True), ("\n\n", False), (" changed", False)])
def test_compose_request_allows_only_one_extra_terminal_lf(tmp_path, suffix, accepted):
    session = _prepared(tmp_path)
    session["envelope"]["body"] = session["envelope"]["body"].removesuffix("\n")
    session["envelope_hash"] = demo._hash(session["envelope"])
    bundle = _draft_bundle(session, "bind", compose=True)
    bundle["compose_result"]["request"]["body"] += suffix
    if accepted:
        assert demo._validate_draft(bundle, session, NOW, require_compose=True) == GMAIL_DRAFT_ID
    else:
        with pytest.raises(demo.DemoError, match="request must match"):
            demo._validate_draft(bundle, session, NOW, require_compose=True)


def test_compose_request_builder_and_preflight_keep_canonical_envelope(tmp_path):
    session = _prepared(tmp_path)
    session["envelope"]["body"] = session["envelope"]["body"].removesuffix("\n")
    session["envelope_hash"] = demo._hash(session["envelope"])
    envelope = dict(session["envelope"])
    envelope_hash = session["envelope_hash"]

    request = demo.build_compose_request(session)
    assert request == {**envelope, "to": [envelope["to"]]}
    transport_request = {**request, "body": request["body"] + "\n"}
    assert demo.preflight_compose_request(session, transport_request) == request
    assert transport_request["body"] == request["body"] + "\n"

    for body in (request["body"] + "\n\n", request["body"] + " ", request["body"] + " changed"):
        with pytest.raises(demo.DemoError, match="request must match"):
            demo.preflight_compose_request(session, {**request, "body": body})

    assert session["envelope"] == envelope
    assert session["envelope_hash"] == envelope_hash


@pytest.mark.parametrize("request_state", ["missing", "none", "empty"])
def test_compose_receipt_requires_a_nonempty_request_mapping(tmp_path, request_state):
    session = _prepared(tmp_path)
    bundle = _draft_bundle(session, "bind", compose=True)
    if request_state == "missing":
        bundle["compose_result"].pop("request")
    elif request_state == "none":
        bundle["compose_result"]["request"] = None
    else:
        bundle["compose_result"]["request"] = {}

    with pytest.raises(demo.DemoError, match="request must match"):
        demo._validate_draft(bundle, session, NOW, require_compose=True)


def _approve_and_reserve(session, root):
    reviewed = session if session["status"] == "reviewed" else _bound_and_reviewed(session, root)
    approved = demo.authorize(
        reviewed["session_id"], _approval_bundle(reviewed), root=root,
        now=NOW + timedelta(seconds=1),
    )
    reserved = demo.reserve(
        approved["session_id"], _reserve_bundle(approved), root=root,
        now=NOW + timedelta(seconds=3),
    )
    return approved, reserved


def _send_bundle(session, *, success=True, message_id="gmail-message-1", now=NOW + timedelta(seconds=4)):
    return {
        "origin": demo.HOST_ORIGIN, "purpose": "receipt",
        "demo_session_id": session["session_id"], "session_nonce": session["session_nonce"],
        "context": {
            "source": "platform_message", "user_id": session["requester_user_id"],
            "message_id": session["approval"]["message_id"], "session_id": session["chat_session_id"],
            "operation_id": session.get("operation_id", "operation-1"),
            "captured_at": session["approval"]["approved_at"],
        },
        "send_result": {
            "tool": "send_draft", "draft_id": session["gmail_draft_id"],
            "success": success, "message_id": message_id, "thread_id": "gmail-thread-1",
            "received_at": _stamp(now),
        },
    }


def test_prepare_creates_private_test_preview_only(tmp_path):
    session = _prepared(tmp_path)
    assert session["status"] == "prepared"
    assert session["gmail_draft_id"] is None
    assert session["approval"] is None
    assert session["reservation"] is None
    assert session["recipient_provenance"] == "rep_designated_for_contact_in_current_session_not_oauth_verified"
    assert session["selected_contact_id"] == "p_contact_a"
    assert session["draft_id"] == "d_v3"
    assert session["envelope"]["from"] == demo.DEMO_SENDER
    assert session["envelope"]["to"] == TEST_RECIPIENT
    assert session["envelope"]["subject"] == "[TEST] Engineering capacity at DBS"
    preview = demo._session_dir(session["session_id"], demo.DEMO_USER_ID, tmp_path) / "preview.eml"
    rendered = preview.read_bytes().decode("utf-8")
    assert "From: demo-rep@example.invalid" in rendered
    assert "To: synthetic-address-1@example.invalid" in rendered
    assert "Subject: [TEST] Engineering capacity at DBS" in rendered
    assert "Hi Synthetic Contact A," in rendered


@pytest.mark.parametrize("mutation", [
    lambda b: b["identity"].update(fetched_at=_stamp(NOW - timedelta(minutes=3))),
    lambda b: b["identity"].update(people=[]),
    lambda b: b["identity"].update(people=[{}, {}]),
    lambda b: b["identity"]["people"][0].update(type="Admin"),
    lambda b: b["identity"]["people"][0].update(id="different-user"),
    lambda b: b["identity"]["people"][0].update(email_source="admin"),
    lambda b: b["integration"].update(integrations=[]),
    lambda b: b["integration"]["integrations"][0].update(connected_account="synthetic-address-2@example.invalid"),
    lambda b: b["integration"]["integrations"][0]["auth_info"].update(has_token=False),
    lambda b: b["integration"]["integrations"][0].update(is_shared=True),
])
def test_missing_ambiguous_stale_or_mismatched_identity_fails_closed(tmp_path, mutation):
    bundle = _bundle()
    mutation(bundle)
    with pytest.raises(demo.DemoError):
        demo.prepare(bundle, root=tmp_path, now=NOW)


def test_oauth_person_with_admin_role_is_not_rejected_and_installation_scope_is_not_proof(tmp_path):
    bundle = _bundle()
    bundle["identity"]["people"][0]["is_admin"] = True
    bundle["identity"]["people"][0]["role"] = "admin"
    session = demo.prepare(bundle, root=tmp_path, now=NOW)
    assert session["sender_provenance"] == "oauth_verified_at_prepare"

    confused = _bundle()
    confused["context"]["user_id"] = "another-user"
    confused["identity"]["requested_user_id"] = "another-user"
    with pytest.raises(demo.DemoError, match="person does not match"):
        demo.prepare(confused, root=tmp_path, now=NOW)


def test_destination_is_current_session_and_contact_bound_but_not_hard_coded(tmp_path):
    bundle = _bundle()
    bundle["designation"]["message_text"] = "Use another address for the demo."
    with pytest.raises(demo.DemoError, match="explicitly named"):
        demo.prepare(bundle, root=tmp_path, now=NOW)
    stale_designation = _bundle()
    stale_designation["context"]["operation_id"] = "operation-new"
    stale_designation["contact_selection"]["operation_id"] = "operation-new"
    stale_designation["designation"]["operation_id"] = "operation-old"
    with pytest.raises(demo.DemoError, match="operation"):
        demo.prepare(stale_designation, root=tmp_path, now=NOW)
    other = _bundle(user_id="rep-user-2", sender="synthetic-address-3@example.invalid", recipient="synthetic-address-3@example.invalid")
    with pytest.raises(demo.DemoError, match="restricted to its demo reviewer"):
        demo.prepare(other, root=tmp_path, now=NOW)
    rep_supplied = _bundle(recipient="synthetic-address-4@example.invalid")
    session = demo.prepare(rep_supplied, root=tmp_path, now=NOW)
    assert session["envelope"]["to"] == "synthetic-address-4@example.invalid"
    assert session["designating_message_id"] != session["prepare_message_id"]
    mismatch = _bundle(designated_contact_id="different-contact")
    with pytest.raises(demo.DemoError, match="selected contact"):
        demo.prepare(mismatch, root=tmp_path, now=NOW)


def test_missing_destination_is_bound_after_copy_approval_without_second_approval(tmp_path):
    session = demo.prepare(
        _add_preview_event(_bundle(recipient=None), captured_at=NOW),
        root=tmp_path, now=NOW,
    )
    assert session["envelope"]["to"] is None
    assert session["destination_binding"] is None
    preview = demo._session_dir(session["session_id"], demo.DEMO_USER_ID, tmp_path) / "preview.eml"
    assert "To:" not in preview.read_text(encoding="utf-8")

    approved = demo.authorize(
        session["session_id"],
        _approval_bundle(session, include_draft=False),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )
    assert approved["approval"]["stage"] == "pre_gmail_copy"
    assert approved["approval"]["copy_hash"] == session["copy_hash"]
    assert approved["approval"]["envelope_hash"] is None

    with pytest.raises(demo.DemoError, match="destination.*before Gmail"):
        demo.bind(
            approved["session_id"],
            _draft_bundle(approved, "bind", now=NOW + timedelta(seconds=2), compose=True),
            root=tmp_path, now=NOW + timedelta(seconds=2),
        )
    with pytest.raises(demo.DemoError, match="destination is required"):
        demo.reserve(
            approved["session_id"],
            _reserve_bundle(approved, now=NOW + timedelta(seconds=2)),
            root=tmp_path, now=NOW + timedelta(seconds=2),
        )

    bound_destination = demo.bind_recipient(
        approved["session_id"], _recipient_bundle(approved),
        root=tmp_path, now=NOW + timedelta(seconds=2),
    )
    assert bound_destination["envelope"]["to"] == TEST_RECIPIENT
    assert bound_destination["copy_hash"] == approved["copy_hash"]
    assert bound_destination["approval"]["message_id"] == approved["approval"]["message_id"]
    assert bound_destination["approval"]["used"] is False
    assert bound_destination["destination_binding"]["envelope_hash"] == bound_destination["envelope_hash"]
    assert "To: synthetic-address-1@example.invalid" in preview.read_text(encoding="utf-8")

    gmail_bound = demo.bind(
        bound_destination["session_id"],
        _draft_bundle(bound_destination, "bind", now=NOW + timedelta(seconds=3), reuse_existing=True),
        root=tmp_path, now=NOW + timedelta(seconds=3),
    )
    reserved = demo.reserve(
        gmail_bound["session_id"],
        _reserve_bundle(gmail_bound, now=NOW + timedelta(seconds=4)),
        root=tmp_path, now=NOW + timedelta(seconds=4),
    )
    assert reserved["status"] == "reserved"
    stored = demo._read_session(gmail_bound["session_id"], demo.DEMO_USER_ID, tmp_path)[0]
    assert stored["approval"]["used"] is True


def test_bind_recipient_accepts_documented_hyphenated_purpose(tmp_path):
    session = _prepared(
        tmp_path,
        bundle=_add_preview_event(_bundle(recipient=None), captured_at=NOW),
    )
    approved = demo.authorize(
        session["session_id"], _approval_bundle(session, include_draft=False),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )
    bundle = _recipient_bundle(approved)
    bundle["purpose"] = "bind-recipient"

    bound = demo.bind_recipient(
        approved["session_id"], bundle,
        root=tmp_path, now=NOW + timedelta(seconds=2),
    )

    assert bound["envelope"]["to"] == TEST_RECIPIENT
    assert bound["destination_binding"]["envelope_hash"] == bound["envelope_hash"]


def test_preprepare_question_answer_binds_original_review_and_keeps_timestamp(tmp_path):
    review_at = NOW - timedelta(seconds=3)
    approval_at = NOW - timedelta(seconds=2)
    bundle = _add_preview_event(
        _bundle(recipient=None), event_id="assistant-review-original", captured_at=review_at,
    )
    prepared = demo.prepare(bundle, root=tmp_path, now=NOW)
    assert prepared["prepare_message_id"] == "assistant-review-original"
    assert prepared["previewed_at"] == _stamp(review_at)
    assert prepared["created_at"] == _stamp(NOW)

    done = _question_answer_bundle(
        prepared, answer="Done", now=approval_at, event_id="question-done",
    )
    with pytest.raises(demo.DemoError, match="exact approval choice"):
        demo.authorize(prepared["session_id"], done, root=tmp_path, now=NOW)
    unrelated = _question_answer_bundle(
        prepared, now=approval_at, event_id="question-unrelated",
        question_event_id="different-review-event",
    )
    with pytest.raises(demo.DemoError, match="exact approval choice"):
        demo.authorize(prepared["session_id"], unrelated, root=tmp_path, now=NOW)
    before_review = _question_answer_bundle(
        prepared, now=NOW - timedelta(seconds=4), event_id="question-before-review",
    )
    with pytest.raises(demo.DemoError, match="after the exact"):
        demo.authorize(prepared["session_id"], before_review, root=tmp_path, now=NOW)

    approved = demo.authorize(
        prepared["session_id"],
        _question_answer_bundle(prepared, now=approval_at),
        root=tmp_path, now=NOW,
    )
    assert approved["approval"]["stage"] == "pre_gmail_copy"
    assert approved["approval"]["event_source"] == "user_question_answered"
    assert approved["approval"]["question_event_id"] == "assistant-review-original"
    assert approved["approval"]["captured_at"] == _stamp(approval_at)
    assert _time(approved["approval"]["captured_at"]) < _time(approved["created_at"])

    bound = demo.bind_recipient(
        approved["session_id"],
        _recipient_bundle(approved, now=NOW + timedelta(seconds=1)),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )
    assert bound["envelope"]["to"] == TEST_RECIPIENT
    assert bound["approval"]["message_id"] == "question-answer-1"


def test_combined_typed_approval_and_destination_never_authorize(tmp_path):
    bundle = _add_preview_event(
        _bundle(recipient=None), event_id="assistant-review-combined",
        captured_at=NOW - timedelta(seconds=3),
    )
    prepared = demo.prepare(bundle, root=tmp_path, now=NOW)
    approval_event = _combined_approval_bundle(prepared)
    with pytest.raises(demo.DemoError, match="selected button"):
        demo.authorize(
            prepared["session_id"], approval_event, root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )
    stored = demo._read_session(prepared["session_id"], demo.DEMO_USER_ID, tmp_path)[0]
    assert stored["status"] == "prepared"
    assert stored["approval"] is None
    assert stored["destination_binding"] is None
def test_preprepare_review_hash_mismatch_and_event_replay_fail_closed(tmp_path):
    mismatched = _add_preview_event(
        _bundle(recipient=None), event_id="assistant-review-changed",
    )
    mismatched["preview_event"]["body"] += "\nChanged after review."
    with pytest.raises(demo.DemoError, match="exact preview"):
        demo.prepare(mismatched, root=tmp_path, now=NOW)

    first_bundle = _add_preview_event(
        _bundle(recipient=None, operation_id="replayable-operation"),
        event_id="assistant-review-replay",
    )
    first = demo.prepare(first_bundle, root=tmp_path, now=NOW)
    replay = _add_preview_event(
        _bundle(recipient=None, operation_id="replayable-operation"),
        event_id="assistant-review-replay",
    )
    with pytest.raises(demo.DemoError, match="already been consumed"):
        demo.prepare(replay, root=tmp_path, now=NOW)
    assert demo._read_session(first["session_id"], demo.DEMO_USER_ID, tmp_path)[0]["status"] == "prepared"


def test_preview_body_allows_one_optional_terminal_lf_without_changing_copy(tmp_path):
    bundle = _add_preview_event(_bundle(recipient=None), captured_at=NOW)
    exact_body = bundle["preview_event"]["body"]
    copy_hash = bundle["preview_event"]["copy_hash"]
    bundle["preview_event"]["body"] = (
        exact_body[:-1] if exact_body.endswith("\n") else exact_body + "\n"
    )

    session = demo.prepare(bundle, root=tmp_path, now=NOW)

    assert session["envelope"]["body"] == exact_body
    assert session["envelope_hash"] == demo._hash(session["envelope"])
    assert session["preview_event_binding"]["copy_hash"] == copy_hash

    invalid = _add_preview_event(_bundle(recipient=None), captured_at=NOW)
    invalid["preview_event"]["body"] += "\n\n"
    with pytest.raises(demo.DemoError, match="exact preview"):
        demo.prepare(invalid, root=tmp_path, now=NOW)


def test_review_window_starts_only_on_trusted_display_and_expires_from_that_event(tmp_path):
    local_prepare = demo.prepare(_bundle(recipient=None), root=tmp_path, now=NOW)
    assert local_prepare["previewed_at"] is None
    without_display = _approval_bundle(
        local_prepare, now=NOW + timedelta(seconds=2),
        captured_at=NOW + timedelta(seconds=2), include_draft=False,
    )
    with pytest.raises(demo.DemoError, match="display event"):
        demo.authorize(local_prepare["session_id"], without_display, root=tmp_path,
                      now=NOW + timedelta(seconds=2))

    preview = _add_preview_event(
        _bundle(recipient=None), event_id="assistant-display-after-prepare",
        captured_at=NOW + timedelta(seconds=1),
    )["preview_event"]
    with_display = _approval_bundle(
        local_prepare, now=NOW + timedelta(seconds=2),
        captured_at=NOW + timedelta(seconds=2), include_draft=False,
    )
    with_display["preview_event"] = preview
    with_display["approval_event"]["question_event_id"] = preview["event_id"]
    approved = demo.authorize(
        local_prepare["session_id"], with_display, root=tmp_path,
        now=NOW + timedelta(seconds=2),
    )
    assert approved["previewed_at"] == _stamp(NOW + timedelta(seconds=1))

    stale_preview = _add_preview_event(
        _bundle(recipient=None), event_id="assistant-expired-display",
        captured_at=NOW - timedelta(minutes=6),
    )
    expired_session = demo.prepare(stale_preview, root=tmp_path, now=NOW)
    fresh_approval = _approval_bundle(
        expired_session, now=NOW + timedelta(seconds=1),
        captured_at=NOW + timedelta(seconds=1), include_draft=False,
        message_id="approval-after-expired-display",
    )
    with pytest.raises(demo.DemoError, match="five-minute window"):
        demo.authorize(
            expired_session["session_id"], fresh_approval, root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )

    refreshed = _add_preview_event(
        _bundle(recipient=None), event_id="assistant-fresh-display",
        captured_at=NOW,
    )["preview_event"]
    fresh_approval["preview_event"] = refreshed
    fresh_approval["approval_event"]["question_event_id"] = refreshed["event_id"]
    fresh_approval["context"]["captured_at"] = _stamp(NOW + timedelta(seconds=2))
    fresh_approval["approval_event"]["captured_at"] = _stamp(NOW + timedelta(seconds=2))
    accepted = demo.authorize(
        expired_session["session_id"], fresh_approval, root=tmp_path,
        now=NOW + timedelta(seconds=2),
    )
    assert accepted["approval"]["stage"] == "pre_gmail_copy"
    assert accepted["previewed_at"] == _stamp(NOW)


def test_destination_cannot_be_rebound_or_reused_across_operations(tmp_path):
    initial = _prepared(tmp_path, bundle=_bundle(recipient=None))
    approved = demo.authorize(
        initial["session_id"],
        _approval_bundle(initial, include_draft=False),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )
    first = demo.bind_recipient(
        approved["session_id"], _recipient_bundle(approved),
        root=tmp_path, now=NOW + timedelta(seconds=2),
    )
    before = first["envelope"]["to"]
    with pytest.raises(demo.DemoError, match="already bound"):
        demo.bind_recipient(
            first["session_id"],
            _recipient_bundle(first, recipient="synthetic-address-5@example.invalid", now=NOW + timedelta(seconds=3),
                              message_id="message-recipient-second"),
            root=tmp_path, now=NOW + timedelta(seconds=3),
        )
    assert demo._read_session(first["session_id"], demo.DEMO_USER_ID, tmp_path)[0]["envelope"]["to"] == before

    second_operation = _bundle(
        operation_id="operation-2", designation_message_id="message-recipient-late",
    )
    with pytest.raises(demo.DemoError, match="already been consumed"):
        demo.prepare(second_operation, root=tmp_path, now=NOW)


def test_prepare_requires_an_explicit_host_selected_source_record(tmp_path):
    bundle = _bundle()
    bundle.pop("source_record_path")

    with pytest.raises(demo.DemoError, match="host-selected source_record_path is required"):
        demo.prepare(bundle, root=tmp_path, now=NOW)
    assert not (tmp_path / "sessions").exists()


def test_prepare_rejects_source_records_outside_allowed_roots(tmp_path):
    source_path = tmp_path / "outside-record.yml"
    source_path.write_text("synthetic-only source fixture\n", encoding="utf-8")

    with pytest.raises(demo.DemoError, match="inside package examples or demo-runtime"):
        demo.prepare(_bundle(source_record_path=source_path), root=tmp_path / "demo-state", now=NOW)
    assert not (tmp_path / "demo-state" / "sessions").exists()


def test_contact_selection_is_bound_to_current_user_chat_and_saved_person(tmp_path):
    wrong_user = _bundle()
    wrong_user["contact_selection"]["user_id"] = "another-user"
    with pytest.raises(demo.DemoError, match="Contact selection"):
        demo.prepare(wrong_user, root=tmp_path, now=NOW)

    wrong_chat = _bundle()
    wrong_chat["contact_selection"]["session_id"] = "another-chat"
    with pytest.raises(demo.DemoError, match="Contact selection"):
        demo.prepare(wrong_chat, root=tmp_path, now=NOW)

    missing_person = _bundle(contact_id="missing-saved-person")
    with pytest.raises(demo.DemoError, match="not uniquely present"):
        demo.prepare(missing_person, root=tmp_path, now=NOW)


def test_prepare_binds_current_contact_to_its_unique_saved_day1_draft(tmp_path, monkeypatch):
    source_path = tmp_path / "synthetic-source.yml"
    source_path.write_text("synthetic-only source fixture\n", encoding="utf-8")
    monkeypatch.setattr(demo, "ALLOWED_SOURCE_ROOTS", (tmp_path,))
    record = {
        "people": [
            {"id": "synthetic_contact_b", "name": "Synthetic Contact B", "title": "VP of Data and AI"},
            {"id": "synthetic-contact-a-id", "name": "Synthetic Contact A", "title": "Chief AI Officer"},
        ],
        "selected_contacts": [{"id": "synthetic_contact_b", "selected_by": "rep"}],
        "drafts": [{
            "id": "synthetic-contact-a-day1", "recipient_id": "synthetic-contact-a-id",
            "channel": "email", "kind": "first_email",
            "subject": "Synthetic selected-contact subject", "text": "Synthetic test body.",
        }],
    }
    monkeypatch.setattr(demo, "_live_record", lambda _source_path: record)
    bundle = _bundle(
        contact_id="synthetic-contact-a-id", recipient="synthetic-address-6@example.invalid",
        source_record_path=source_path,
    )

    session = demo.prepare(bundle, root=tmp_path / "demo-state", now=NOW)

    assert session["selected_contact_id"] == "synthetic-contact-a-id"
    assert session["selected_contact_name"] == "Synthetic Contact A"
    assert session["source_record"] == str(source_path.resolve())
    assert session["draft_id"] == "synthetic-contact-a-day1"
    assert session["envelope"]["subject"] == "[TEST] Synthetic selected-contact subject"
    assert session["envelope"]["body"] == "Synthetic test body."
    assert session["envelope"]["to"] == "synthetic-address-6@example.invalid"


@pytest.mark.parametrize(
    ("drafts", "message"),
    [
        ([], "saved Day 1 email is unavailable"),
        ([{
            "id": "synthetic-contact-a-day1", "recipient_id": "synthetic-contact-a-id",
            "channel": "email", "kind": "first_email", "subject": "Subject", "text": "Body",
        }] * 2, "saved Day 1 email is ambiguous"),
    ],
)
def test_selected_contact_requires_one_saved_day1_draft(tmp_path, monkeypatch, drafts, message):
    source_path = tmp_path / "synthetic-source.yml"
    source_path.write_text("synthetic-only source fixture\n", encoding="utf-8")
    monkeypatch.setattr(demo, "ALLOWED_SOURCE_ROOTS", (tmp_path,))
    record = {
        "people": [{"id": "synthetic-contact-a-id", "name": "Synthetic Contact A"}],
        "drafts": drafts,
    }
    monkeypatch.setattr(demo, "_live_record", lambda _source_path: record)
    bundle = _bundle(
        contact_id="synthetic-contact-a-id", recipient="synthetic-address-6@example.invalid",
        source_record_path=source_path,
    )

    with pytest.raises(demo.DemoError, match=message):
        demo.prepare(bundle, root=tmp_path / "demo-state", now=NOW)


def test_selected_contact_without_saved_source_fails_closed_without_fallback(tmp_path):
    bundle = _bundle(contact_id="contact-without-saved-source")
    with pytest.raises(demo.DemoError, match="not uniquely present in the saved source record"):
        demo.prepare(bundle, root=tmp_path, now=NOW)
    assert not (tmp_path / "sessions").exists()


def test_prepare_does_not_create_session_for_a_known_lint_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "check_record", lambda *args: ["known Day 1 lint failure"])
    with pytest.raises(demo.DemoError, match="failed lint.check"):
        demo.prepare(_bundle(), root=tmp_path, now=NOW)
    assert not (tmp_path / "sessions").exists()


def test_session_rejects_tampered_selected_contact_binding(tmp_path):
    session = _prepared(tmp_path)
    path = demo._session_dir(session["session_id"], demo.DEMO_USER_ID, tmp_path) / "session.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    stored["selected_contact_id"] = "different-contact"
    demo._write_json(path, stored)
    with pytest.raises(demo.DemoError, match="contact, destination, or source binding changed"):
        demo._read_session(session["session_id"], demo.DEMO_USER_ID, tmp_path)


def test_session_rejects_tampered_source_path_outside_allowed_roots(tmp_path):
    session = _prepared(tmp_path)
    path = demo._session_dir(session["session_id"], demo.DEMO_USER_ID, tmp_path) / "session.json"
    stored = json.loads(path.read_text(encoding="utf-8"))
    outside_path = tmp_path / "outside.yml"
    outside_path.write_text("synthetic-only outside fixture\n", encoding="utf-8")
    stored["source_record"] = str(outside_path)
    stored["source_binding_hash"] = demo._source_binding_hash(stored)
    demo._write_json(path, stored)

    with pytest.raises(demo.DemoError, match="inside package examples or demo-runtime"):
        demo._read_session(session["session_id"], demo.DEMO_USER_ID, tmp_path)


def test_untrusted_json_arbitrary_flags_and_host_paths_are_rejected(tmp_path):
    with pytest.raises(demo.DemoError, match="host-obtained"):
        demo.prepare({"origin": "user_supplied"}, root=tmp_path, now=NOW)
    with pytest.raises(SystemExit) as exc:
        demo.main(["prepare", "--verified"])
    assert exc.value.code == 2
    with pytest.raises(demo.DemoError, match="private host staging"):
        demo.load_host_receipt("/tmp/user-supplied.json")


@pytest.mark.parametrize("mutation", [
    lambda d: d["headers"].update(to="synthetic-address-7@example.invalid"),
    lambda d: d["headers"].update(subject="edited"),
    lambda d: d.update(body="tampered"),
    lambda d: d["headers"].update(cc="synthetic-address-8@example.invalid"),
    lambda d: d["headers"].update(bcc="synthetic-address-8@example.invalid"),
    lambda d: d.update(attachments=["file.pdf"]),
    lambda d: d.update(in_reply_to="message-1"),
    lambda d: d["headers"].update(**{"in-reply-to": "message-1"}),
])
def test_bind_rejects_tampered_gmail_draft_envelope(tmp_path, mutation):
    session = _prepared(tmp_path)
    with pytest.raises(demo.DemoError):
        demo.bind(
            session["session_id"],
            _draft_bundle(session, "bind", compose=True, mutate=mutation),
            root=tmp_path, now=NOW,
        )


def test_bind_accepts_only_crlf_normalization_or_one_terminal_lf_omission(tmp_path):
    exact_session = _prepared(tmp_path)
    exact = _draft_bundle(
        exact_session, "bind", compose=True,
        mutate=lambda draft: draft.update(body=draft["body"].replace("\n", "\r\n")),
    )
    demo.bind(exact_session["session_id"], exact, root=tmp_path, now=NOW)

    omitted_session = _prepared(tmp_path)
    expected = omitted_session["envelope"]["body"]
    assert expected.endswith("\n") and not expected.endswith("\n\n")
    omitted = _draft_bundle(
        omitted_session, "bind", compose=True,
        mutate=lambda draft: draft.update(body=draft["body"][:-1]),
    )
    original_transport_body = omitted["draft_result"]["body"]
    demo.bind(omitted_session["session_id"], omitted, root=tmp_path, now=NOW)
    assert omitted["draft_result"]["body"] == original_transport_body


def test_get_draft_accepts_one_extra_terminal_lf_but_rejects_blank_lines(tmp_path):
    session = _prepared(tmp_path)
    session["envelope"]["body"] = session["envelope"]["body"].removesuffix("\n")
    session["envelope_hash"] = demo._hash(session["envelope"])
    session["gmail_draft_id"] = GMAIL_DRAFT_ID
    session["gmail_thread_id"] = "new-standalone-gmail-thread"

    extra_lf = _draft_bundle(
        session, "review", mutate=lambda draft: draft.update(body=draft["body"] + "\n"),
    )
    assert demo._validate_draft(extra_lf, session, NOW) == GMAIL_DRAFT_ID

    extra_blank_line = _draft_bundle(
        session, "review", mutate=lambda draft: draft.update(body=draft["body"] + "\n\n"),
    )
    with pytest.raises(demo.DemoError, match="body differs"):
        demo._validate_draft(extra_blank_line, session, NOW)


@pytest.mark.parametrize("mutate_body", [
    lambda body: body.replace("team’s", "team's"),
    lambda body: body.replace("extra engineering", "extra  engineering"),
    lambda body: body.replace("\n\n", "\n", 1),
    lambda body: body[:-2],
])
def test_body_normalization_rejects_internal_or_additional_omissions(tmp_path, mutate_body):
    session = _prepared(tmp_path)
    bundle = _draft_bundle(
        session, "bind", compose=True,
        mutate=lambda draft: draft.update(body=mutate_body(draft["body"])),
    )
    with pytest.raises(demo.DemoError, match="body differs"):
        demo.bind(session["session_id"], bundle, root=tmp_path, now=NOW)


def test_bind_requires_matching_compose_get_ids_and_fresh_get_result(tmp_path):
    session = _prepared(tmp_path)
    bundle = _draft_bundle(session, "bind", compose=True)
    bundle["compose_result"]["draft_id"] = "different-id"
    with pytest.raises(demo.DemoError, match="different draft ids"):
        demo.bind(session["session_id"], bundle, root=tmp_path, now=NOW)
    stale = _draft_bundle(session, "bind", now=NOW, compose=True)
    stale["draft_result"]["received_at"] = _stamp(NOW - timedelta(minutes=3))
    with pytest.raises(demo.DemoError, match="stale"):
        demo.bind(session["session_id"], stale, root=tmp_path, now=NOW)


def test_bind_accepts_original_same_session_compose_receipt_older_than_120_seconds(tmp_path):
    session = _prepared(tmp_path)
    bind_time = NOW + timedelta(minutes=3)
    bundle = _draft_bundle(session, "bind", now=bind_time, compose=True)
    bundle["compose_result"]["received_at"] = _stamp(NOW)
    bound = demo.bind(session["session_id"], bundle, root=tmp_path, now=bind_time)
    assert bound["status"] == "bound"
    assert bound["gmail_draft_id"] == GMAIL_DRAFT_ID


@pytest.mark.parametrize("compose_at", [
    NOW - timedelta(seconds=1),
    NOW + timedelta(minutes=4),
])
def test_bind_rejects_compose_receipt_before_session_or_in_future(tmp_path, compose_at):
    session = _prepared(tmp_path)
    bind_time = NOW + timedelta(minutes=3)
    bundle = _draft_bundle(session, "bind", now=bind_time, compose=True)
    bundle["compose_result"]["received_at"] = _stamp(compose_at)
    with pytest.raises(demo.DemoError, match="within this demo session"):
        demo.bind(session["session_id"], bundle, root=tmp_path, now=bind_time)


def test_bind_requires_unexpired_session_even_with_original_compose_receipt(tmp_path):
    session = _prepared(tmp_path)
    expired_at = NOW + timedelta(minutes=20)
    bundle = _draft_bundle(session, "bind", now=expired_at, compose=True)
    bundle["compose_result"]["received_at"] = _stamp(NOW)
    with pytest.raises(demo.DemoError, match="expired"):
        demo.bind(session["session_id"], bundle, root=tmp_path, now=expired_at)


def test_new_gmail_thread_is_allowed_but_requested_reply_is_not(tmp_path):
    session = _prepared(tmp_path)
    bundle = _draft_bundle(session, "bind", compose=True)
    bundle["compose_result"]["request"]["threadId"] = "existing-thread"
    with pytest.raises(demo.DemoError, match="no threading"):
        demo.bind(session["session_id"], bundle, root=tmp_path, now=NOW)
    bound = demo.bind(session["session_id"], _draft_bundle(session, "bind", compose=True), root=tmp_path, now=NOW)
    assert bound["gmail_thread_id"] == "new-standalone-gmail-thread"
    changed = _draft_bundle(bound, "review", mutate=lambda d: d.update(thread_id="changed"))
    with pytest.raises(demo.DemoError, match="thread changed"):
        demo.review(session["session_id"], changed, root=tmp_path, now=NOW)


def test_approval_requires_fresh_send_email_after_exact_review(tmp_path):
    session = _prepared(tmp_path)
    reviewed = _bound_and_reviewed(session, tmp_path)
    wrong = _approval_bundle(reviewed, text="yes")
    with pytest.raises(demo.DemoError, match="selected button"):
        demo.authorize(session["session_id"], wrong, root=tmp_path, now=NOW + timedelta(seconds=1))
    forwarded_stale = _approval_bundle(
        reviewed, captured_at=datetime(2026, 12, 3, 7, 28, 10, 914525, tzinfo=timezone.utc),
    )
    forwarded_stale["preview_event"] = wrong["preview_event"]
    with pytest.raises(demo.DemoError, match="stale or from the future"):
        demo.authorize(session["session_id"], forwarded_stale, root=tmp_path, now=NOW + timedelta(seconds=1))
    before_review = _approval_bundle(reviewed, captured_at=NOW - timedelta(seconds=1))
    before_review["preview_event"] = wrong["preview_event"]
    with pytest.raises(demo.DemoError, match="after the exact"):
        demo.authorize(session["session_id"], before_review, root=tmp_path, now=NOW + timedelta(seconds=1))
    replayed_timestamp = _approval_bundle(reviewed)
    replayed_timestamp["approval_event"]["captured_at"] = _stamp(NOW)
    with pytest.raises(demo.DemoError, match="after the exact"):
        demo.authorize(session["session_id"], replayed_timestamp, root=tmp_path, now=NOW + timedelta(seconds=1))


@pytest.mark.parametrize("text", ["approve", "send it", "looks good", "Approve and send"])
def test_typed_replies_never_authorize_even_when_linked_to_the_current_preview(tmp_path, text):
    prepared = _prepared(tmp_path)
    with pytest.raises(demo.DemoError, match="selected button"):
        demo.authorize(
            prepared["session_id"],
            _approval_bundle(prepared, include_draft=False, text=text),
            root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )
    stored = demo._read_session(prepared["session_id"], demo.DEMO_USER_ID, tmp_path)[0]
    assert stored["status"] == "prepared"
    assert stored["approval"] is None
    assert stored["reservation"] is None


def test_typed_affirmation_does_not_authorize_even_if_bound_to_current_preview(tmp_path):
    prepared = _prepared(tmp_path)
    bundle = _approval_bundle(prepared, include_draft=False, text="looks good")
    bundle["approval_event"]["question_event_id"] = "content-review-event"
    with pytest.raises(demo.DemoError, match="selected button"):
        demo.authorize(
            prepared["session_id"], bundle, root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )


def test_old_demo_button_answer_is_not_the_shared_approval_action(tmp_path):
    prepared = _prepared(tmp_path)
    bundle = _question_answer_bundle(prepared, answer="Approve Day 1 for one test send")
    with pytest.raises(demo.DemoError, match="exact approval choice"):
        demo.authorize(
            prepared["session_id"], bundle, root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )


def test_leave_unsent_choice_does_not_authorize_or_mutate_session(tmp_path):
    prepared = _prepared(tmp_path)
    bundle = _question_answer_bundle(prepared, answer="Leave it unsent")
    with pytest.raises(demo.DemoError, match="exact approval choice"):
        demo.authorize(prepared["session_id"], bundle, root=tmp_path, now=NOW + timedelta(seconds=1))
    stored, _ = demo._read_session(prepared["session_id"], demo.DEMO_USER_ID, tmp_path)
    assert stored["status"] == "prepared"
    assert stored["approval"] is None
    assert stored["reservation"] is None


def test_selected_bound_button_is_one_use_approval(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    bundle = _approval_bundle(
        reviewed,
    )
    approved = demo.authorize(
        reviewed["session_id"], bundle, root=tmp_path,
        now=NOW + timedelta(seconds=1),
    )
    assert approved["approval"]["intent_text"] == "Approve and send"
    assert approved["approval"]["event_source"] == "user_question_answered"
    assert approved["approval"]["envelope_hash"] == reviewed["envelope_hash"]


def test_pre_gmail_approval_reuses_existing_exact_draft_without_postcompose_approval(tmp_path):
    prepared = _prepared(tmp_path)
    approved = demo.authorize(
        prepared["session_id"],
        _approval_bundle(prepared, include_draft=False),
        root=tmp_path,
        now=NOW + timedelta(seconds=1),
    )
    assert approved["status"] == "approved"
    assert approved["approval"]["stage"] == "pre_gmail"
    assert approved["approval"]["envelope_hash"] == prepared["envelope_hash"]
    assert approved["gmail_draft_id"] is None

    bound = demo.bind(
        approved["session_id"],
        _draft_bundle(
            approved, "bind", now=NOW + timedelta(seconds=2), reuse_existing=True,
        ),
        root=tmp_path,
        now=NOW + timedelta(seconds=2),
    )
    assert bound["status"] == "approved"
    assert bound["gmail_draft_id"] == GMAIL_DRAFT_ID
    assert bound["approval"]["message_id"] == "message-approval"

    reserved = demo.reserve(
        bound["session_id"],
        _reserve_bundle(bound, now=NOW + timedelta(seconds=3)),
        root=tmp_path,
        now=NOW + timedelta(seconds=3),
    )
    assert reserved["gmail_draft_id"] == GMAIL_DRAFT_ID
    with pytest.raises(demo.DemoError, match="already been reserved"):
        demo.reserve(
            bound["session_id"],
            _reserve_bundle(bound, now=NOW + timedelta(seconds=3)),
            root=tmp_path,
            now=NOW + timedelta(seconds=3),
        )


def test_pre_gmail_approval_must_follow_exact_preview_and_is_not_workflow_discussion(tmp_path):
    prepared = _prepared(tmp_path)
    before_preview = _approval_bundle(
        prepared,
        now=NOW + timedelta(seconds=1),
        captured_at=NOW,
        include_draft=False,
    )
    with pytest.raises(demo.DemoError, match=r"after the exact \[TEST\] preview"):
        demo.authorize(
            prepared["session_id"], before_preview,
            root=tmp_path, now=NOW + timedelta(seconds=1),
        )

    discussion = _approval_bundle(
        prepared,
        text="This workflow should send after I review it",
        include_draft=False,
    )
    with pytest.raises(demo.DemoError, match="selected button"):
        demo.authorize(
            prepared["session_id"], discussion,
            root=tmp_path, now=NOW + timedelta(seconds=1),
        )


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda draft: draft.update(body="changed after approval"), "body differs"),
        (lambda draft: draft["headers"].update(to="synthetic-address-5@example.invalid"), "To differs"),
    ],
)
def test_pre_gmail_approval_rejects_existing_draft_content_or_recipient_changes(
    tmp_path, mutate, message,
):
    prepared = _prepared(tmp_path)
    approved = demo.authorize(
        prepared["session_id"], _approval_bundle(prepared, include_draft=False),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )
    receipt = _draft_bundle(
        approved, "bind", now=NOW + timedelta(seconds=2),
        reuse_existing=True, mutate=mutate,
    )
    with pytest.raises(demo.DemoError, match=message):
        demo.bind(approved["session_id"], receipt, root=tmp_path, now=NOW + timedelta(seconds=2))


def test_pre_gmail_existing_draft_must_match_trusted_reuse_request(tmp_path):
    prepared = _prepared(tmp_path)
    approved = demo.authorize(
        prepared["session_id"], _approval_bundle(prepared, include_draft=False),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )
    receipt = _draft_bundle(
        approved, "bind", now=NOW + timedelta(seconds=2), reuse_existing=True,
    )
    receipt["requested_draft_id"] = "different-draft-id"
    with pytest.raises(demo.DemoError, match="different draft from the trusted reuse request"):
        demo.bind(approved["session_id"], receipt, root=tmp_path, now=NOW + timedelta(seconds=2))


def test_new_draft_compose_receipt_must_follow_pre_gmail_approval(tmp_path):
    prepared = _prepared(tmp_path)
    approved = demo.authorize(
        prepared["session_id"], _approval_bundle(prepared, include_draft=False),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )
    receipt = _draft_bundle(
        approved, "bind", now=NOW + timedelta(seconds=2), compose=True,
    )
    receipt["compose_result"]["received_at"] = _stamp(NOW + timedelta(seconds=1))
    with pytest.raises(demo.DemoError, match="must follow the exact pre-Gmail approval"):
        demo.bind(approved["session_id"], receipt, root=tmp_path, now=NOW + timedelta(seconds=2))


@pytest.mark.parametrize("text", [
    "I approve this exact email for one automated send if it looks good",
    "I approve this email if you think it is ready",
    "Once I review the email drafts and they look good in the chat with you, I mean, "
    "you should just send an email directly once I confirm I'm okay with it being automated",
    "okay go",
])
def test_automation_discussion_and_conditional_text_are_not_approval(tmp_path, text):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    with pytest.raises(demo.DemoError, match="selected button"):
        demo.authorize(
            reviewed["session_id"], _approval_bundle(reviewed, text=text),
            root=tmp_path, now=NOW + timedelta(seconds=1),
        )


@pytest.mark.parametrize("mutation", [
    lambda b: b["identity"].update(fetched_at=_stamp(NOW - timedelta(minutes=3))),
    lambda b: b["integration"].update(fetched_at=_stamp(NOW - timedelta(minutes=3))),
    lambda b: b["integration"]["integrations"][0].update(connected_account="synthetic-address-2@example.invalid"),
    lambda b: b["draft_result"].update(body="tampered"),
    lambda b: b["draft_result"]["headers"].update(to="synthetic-address-7@example.invalid"),
])
def test_authorize_revalidates_current_identity_integration_and_gmail_draft(tmp_path, mutation):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    bundle = _approval_bundle(reviewed)
    mutation(bundle)
    with pytest.raises(demo.DemoError):
        demo.authorize(
            reviewed["session_id"], bundle, root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )


@pytest.mark.parametrize("source_change", ["modified", "removed"])
def test_authorize_and_reserve_use_current_run_copy_after_saved_source_changes(
    tmp_path, monkeypatch, source_change,
):
    source_path = tmp_path / "saved-proposal.yml"
    source_path.write_bytes(demo.SOURCE_RECORD.read_bytes())
    monkeypatch.setattr(demo, "ALLOWED_SOURCE_ROOTS", (tmp_path,))
    selected = demo.prepare(
        _bundle(source_record_path=source_path), root=tmp_path, now=NOW,
    )
    reviewed = _bound_and_reviewed(selected, tmp_path)
    if source_change == "modified":
        source_path.write_bytes(source_path.read_bytes() + b"\n# changed after review\n")
    else:
        source_path.unlink()

    approved = demo.authorize(
        reviewed["session_id"], _approval_bundle(reviewed),
        root=tmp_path, now=NOW + timedelta(seconds=1),
    )

    assert approved["status"] == "approved"
    assert approved["approval"]["copy_hash"] == reviewed["copy_hash"]
    assert approved["envelope"] == reviewed["envelope"]
    reservation = demo.reserve(
        approved["session_id"],
        _reserve_bundle(approved, now=NOW + timedelta(seconds=3)),
        root=tmp_path, now=NOW + timedelta(seconds=3),
    )
    assert reservation["status"] == "reserved"
    assert reservation["envelope_hash"] == reviewed["envelope_hash"]


def test_revised_current_run_copy_is_approved_and_gmail_mismatch_rejected(
    tmp_path, monkeypatch, capsys,
):
    prepared = _prepared(tmp_path)
    source_body = prepared["envelope"]["body"]
    original_preview_id = prepared["preview_event_binding"]["event_id"]
    revision_request_at = NOW + timedelta(minutes=6)
    revision_preview_at = revision_request_at + timedelta(seconds=1)
    approval_at = revision_preview_at + timedelta(seconds=1)
    bind_at = approval_at + timedelta(seconds=1)
    reserve_at = bind_at + timedelta(seconds=1)
    revision_bundle = _revision_bundle(
        prepared, request_at=revision_request_at, preview_at=revision_preview_at,
    )
    monkeypatch.setattr(demo, "load_host_receipt", lambda _path: revision_bundle)
    real_revise = demo.revise
    monkeypatch.setattr(
        demo, "revise",
        lambda session_id, bundle: real_revise(
            session_id, bundle, root=tmp_path, now=revision_preview_at,
        ),
    )

    assert demo.main([
        "revise", prepared["session_id"], "--host-receipt", "fixture.json",
    ]) == 0
    monkeypatch.setattr(demo, "revise", real_revise)
    assert "Recorded revised current-run copy" in capsys.readouterr().out
    revised, _ = demo._read_session(
        prepared["session_id"], demo.DEMO_USER_ID, tmp_path,
    )
    assert revised["source_sha256"] == prepared["source_sha256"]
    assert revised["envelope"]["body"] != source_body
    assert revised["copy_hash"] != prepared["copy_hash"]
    assert revised["copy_hash"] == demo._copy_binding_hash(revised)

    stale_approval = _approval_bundle(
        revised, now=approval_at, message_id="message-stale-copy-approval",
    )
    stale_approval["approval_event"]["question_event_id"] = original_preview_id
    with pytest.raises(demo.DemoError, match="exact approval choice answering the current copy-review event"):
        demo.authorize(
            revised["session_id"], stale_approval,
            root=tmp_path, now=approval_at,
        )

    approved = demo.authorize(
        revised["session_id"],
        _approval_bundle(
            revised, now=approval_at, message_id="message-revised-copy-approval",
        ),
        root=tmp_path, now=approval_at,
    )
    assert approved["approval"]["copy_hash"] == revised["copy_hash"]
    assert approved["approval"]["envelope_hash"] == revised["envelope_hash"]
    assert _time(approved["approval"]["captured_at"]) > _time(revised["preview_event_binding"]["captured_at"])
    with pytest.raises(demo.DemoError, match="only before approval or Gmail activity"):
        demo.revise(
            approved["session_id"],
            _revision_bundle(
                approved,
                request_at=approval_at + timedelta(seconds=1),
                preview_at=approval_at + timedelta(seconds=2),
            ),
            root=tmp_path, now=approval_at + timedelta(seconds=2),
        )

    mismatched_draft = _draft_bundle(
        approved, "bind", now=bind_at, reuse_existing=True,
        mutate=lambda draft: draft.update(body=source_body),
    )
    with pytest.raises(demo.DemoError, match="Gmail draft body differs from the approved envelope"):
        demo.bind(approved["session_id"], mismatched_draft, root=tmp_path, now=bind_at)

    bound = demo.bind(
        approved["session_id"],
        _draft_bundle(approved, "bind", now=bind_at, reuse_existing=True),
        root=tmp_path, now=bind_at,
    )
    reservation = demo.reserve(
        bound["session_id"],
        _reserve_bundle(bound, now=reserve_at),
        root=tmp_path, now=reserve_at,
    )
    assert reservation["envelope_hash"] == revised["envelope_hash"]


@pytest.mark.parametrize("mismatch", ["contact_id", "copy_hash", "recipient_email"])
def test_revision_requires_trusted_matching_preview_event(tmp_path, mismatch):
    prepared = _prepared(tmp_path)
    bundle = _revision_bundle(prepared)
    if mismatch == "contact_id":
        bundle["preview_event"]["contact_id"] = "different-contact"
    elif mismatch == "copy_hash":
        bundle["preview_event"]["copy_hash"] = "not-the-captured-copy-hash"
    else:
        bundle["preview_event"]["recipient_email"] = "synthetic-address-9@example.invalid"

    with pytest.raises(demo.DemoError):
        demo.revise(
            prepared["session_id"], bundle,
            root=tmp_path, now=NOW + timedelta(seconds=2),
        )
    unchanged, _ = demo._read_session(
        prepared["session_id"], demo.DEMO_USER_ID, tmp_path,
    )
    assert unchanged["envelope"] == prepared["envelope"]
    assert unchanged["preview_event_binding"] == prepared["preview_event_binding"]


def test_authorize_and_reserve_do_not_rerun_source_evidence_lint(tmp_path, monkeypatch):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)

    def unexpected_lint(*args, **kwargs):
        pytest.fail("source evidence lint was rerun after preview preparation")

    monkeypatch.setattr(demo, "check_record", unexpected_lint)
    authorized = demo.authorize(
        reviewed["session_id"], _approval_bundle(reviewed), root=tmp_path,
        now=NOW + timedelta(seconds=1),
    )
    reservation = demo.reserve(
        authorized["session_id"], _reserve_bundle(authorized), root=tmp_path,
        now=NOW + timedelta(seconds=3),
    )

    assert reservation["status"] == "reserved"


def test_authorize_rejects_another_user_or_chat(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    another_chat = _approval_bundle(reviewed)
    another_chat["context"]["session_id"] = "other-chat"
    another_chat["approval_event"]["session_id"] = "other-chat"
    with pytest.raises(demo.DemoError, match="does not own this demo"):
        demo.authorize(
            reviewed["session_id"], another_chat, root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )

    another_user = _approval_bundle(reviewed)
    another_user["context"]["user_id"] = "other-user"
    another_user["identity"]["requested_user_id"] = "other-user"
    another_user["identity"]["people"][0]["id"] = "other-user"
    another_user["approval_event"]["user_id"] = "other-user"
    with pytest.raises(demo.DemoError, match="not found for this user"):
        demo.authorize(
            reviewed["session_id"], another_user, root=tmp_path,
            now=NOW + timedelta(seconds=1),
        )


def test_expired_reviewed_session_renews_after_fresh_exact_reverification_and_reserves(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    original_path = demo._session_dir(
        reviewed["session_id"], reviewed["requester_user_id"], tmp_path,
    ) / "session.json"
    original_bytes = original_path.read_bytes()
    expired_at = datetime.fromisoformat(reviewed["expires_at"])
    authorize_at = expired_at + timedelta(seconds=1)
    authorized = demo.authorize(
        reviewed["session_id"],
        _approval_bundle(reviewed, now=authorize_at, message_id="fresh-renewed-approval"),
        root=tmp_path, now=authorize_at,
    )

    assert authorized["session_id"] != reviewed["session_id"]
    assert authorized["renewed_from_session_id"] == reviewed["session_id"]
    assert authorized["status"] == "approved"
    assert authorized["reviewed_at"] == reviewed["reviewed_at"]
    assert authorized["envelope_hash"] == reviewed["envelope_hash"]
    assert authorized["gmail_draft_id"] == reviewed["gmail_draft_id"]
    assert original_path.read_bytes() == original_bytes
    assert json.loads(original_path.read_text(encoding="utf-8"))["approval"] is None

    reserve_at = authorize_at + timedelta(seconds=3)
    reservation = demo.reserve(
        authorized["session_id"],
        _reserve_bundle(authorized, now=reserve_at),
        root=tmp_path, now=reserve_at,
    )
    assert reservation["session_id"] == authorized["session_id"]
    assert reservation["gmail_draft_id"] == reviewed["gmail_draft_id"]


def test_expired_reviewed_session_without_preview_pointer_can_migrate_and_renew(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    pointer = demo._current_preview_path(
        tmp_path, reviewed["requester_user_id"], reviewed["chat_session_id"],
    )
    pointer.unlink()
    original_path = demo._session_dir(
        reviewed["session_id"], reviewed["requester_user_id"], tmp_path,
    ) / "session.json"
    original_bytes = original_path.read_bytes()
    authorize_at = datetime.fromisoformat(reviewed["expires_at"]) + timedelta(seconds=1)
    authorized = demo.authorize(
        reviewed["session_id"],
        _approval_bundle(reviewed, now=authorize_at, message_id="fresh-migrated-approval"),
        root=tmp_path, now=authorize_at,
    )

    assert authorized["renewed_from_session_id"] == reviewed["session_id"]
    assert original_path.read_bytes() == original_bytes
    assert json.loads(pointer.read_text(encoding="utf-8"))["session_id"] == authorized["session_id"]


@pytest.mark.parametrize("activity", [
    "approval", "reservation", "receipt", "reservation_file", "receipt_file",
    "orphan_approval_marker", "malformed_approval_marker",
])
def test_expired_review_with_prior_send_activity_is_not_renewed(tmp_path, activity):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    session_path = demo._session_dir(
        reviewed["session_id"], reviewed["requester_user_id"], tmp_path,
    ) / "session.json"
    if activity in {"approval", "reservation", "receipt"}:
        reviewed[activity] = {"prior": True}
    elif activity == "orphan_approval_marker":
        prior = _approval_bundle(reviewed)
        prior_event = {
            **prior["approval_event"],
            "message_id": prior["approval_event"]["event_id"],
        }
        demo._consume_approval(
            tmp_path, prior["context"], reviewed, prior_event,
        )
    elif activity == "malformed_approval_marker":
        demo._write_json(
            tmp_path / "approvals" / reviewed["requester_user_id"] / "malformed.json",
            ["invalid-marker"],
        )
    else:
        marker = session_path.parent / (
            "reservation.json" if activity == "reservation_file" else "receipt.json"
        )
        demo._write_json(marker, {"prior": True})
    demo._write_json(session_path, reviewed)
    expired_at = datetime.fromisoformat(reviewed["expires_at"]) + timedelta(seconds=1)
    with pytest.raises(demo.DemoError, match="reviewed, unused"):
        demo.authorize(
            reviewed["session_id"],
            _approval_bundle(reviewed, now=expired_at, message_id=f"approval-{activity}"),
            root=tmp_path, now=expired_at,
        )
    sessions = list((tmp_path / "sessions" / reviewed["requester_user_id"]).glob("*/session.json"))
    assert len(sessions) == 1


def test_reservation_rejects_retimed_or_expired_original_approval(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    approved = demo.authorize(
        reviewed["session_id"],
        _approval_bundle(reviewed, captured_at=NOW + timedelta(milliseconds=500)),
        root=tmp_path,
        now=NOW + timedelta(seconds=1),
    )
    changed_time = _reserve_bundle(approved)
    changed_time["context"]["captured_at"] = approved["approval"]["approved_at"]
    with pytest.raises(demo.DemoError, match="preserve the original platform approval timestamp"):
        demo.reserve(
            approved["session_id"], changed_time, root=tmp_path,
            now=NOW + timedelta(seconds=3),
        )
    stale_time = NOW + timedelta(minutes=6)
    with pytest.raises(demo.DemoError, match="stale or from the future"):
        demo.reserve(
            approved["session_id"], _reserve_bundle(approved, now=stale_time),
            root=tmp_path, now=stale_time,
        )


def test_reserve_still_enforces_demo_session_expiry(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    authorize_at = NOW + timedelta(minutes=19)
    authorized = demo.authorize(
        reviewed["session_id"],
        _approval_bundle(reviewed, now=authorize_at, message_id="last-minute-approval"),
        root=tmp_path, now=authorize_at,
    )
    expired_at = datetime.fromisoformat(authorized["expires_at"])
    with pytest.raises(demo.DemoError, match="expired"):
        demo.reserve(
            authorized["session_id"],
            _reserve_bundle(authorized, now=expired_at),
            root=tmp_path, now=expired_at,
        )
    reservation_path = demo._session_dir(
        authorized["session_id"], authorized["requester_user_id"], tmp_path,
    ) / "reservation.json"
    assert not reservation_path.exists()


def test_same_approval_message_cannot_authorize_two_sessions(tmp_path):
    first_session = _prepared(tmp_path)
    second_session = _prepared(tmp_path)
    demo._set_current_preview(tmp_path, first_session)
    first = _bound_and_reviewed(first_session, tmp_path)
    demo._set_current_preview(tmp_path, second_session)
    second = _bound_and_reviewed(second_session, tmp_path)
    event = _approval_bundle(first)
    demo._set_current_preview(tmp_path, first)
    approved = demo.authorize(first["session_id"], event, root=tmp_path, now=NOW + timedelta(seconds=1))
    demo._set_current_preview(tmp_path, second)
    replay = _approval_bundle(second, message_id=event["context"]["message_id"])
    with pytest.raises(demo.DemoError, match="already been consumed"):
        demo.authorize(second["session_id"], replay, root=tmp_path, now=NOW + timedelta(seconds=1))
    assert approved["approval"]["demo_session_id"] == first["session_id"]


def test_superseded_review_cannot_be_approved(tmp_path):
    old = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    _prepared(tmp_path)
    with pytest.raises(demo.DemoError, match="superseded"):
        demo.authorize(
            old["session_id"], _approval_bundle(old),
            root=tmp_path, now=NOW + timedelta(seconds=1),
        )


def test_superseded_preview_cannot_be_bound(tmp_path):
    old = _prepared(tmp_path)
    _prepared(tmp_path)
    with pytest.raises(demo.DemoError, match="superseded"):
        demo.bind(old["session_id"], _draft_bundle(old, "bind", compose=True), root=tmp_path, now=NOW)


def test_missing_current_preview_migrates_unique_session_without_editing_session_json(tmp_path):
    session = _prepared(tmp_path)
    pointer = demo._current_preview_path(
        tmp_path, session["requester_user_id"], session["chat_session_id"],
    )
    pointer.unlink()
    session_file = demo._session_dir(
        session["session_id"], session["requester_user_id"], tmp_path,
    ) / "session.json"
    before = session_file.read_bytes()
    context = demo._context(_bundle())

    demo._require_current_preview(tmp_path, session, context, NOW)
    marker = json.loads(pointer.read_text(encoding="utf-8"))
    assert marker == {
        "session_id": session["session_id"],
        "envelope_hash": session["envelope_hash"],
        "set_at": session["created_at"],
    }
    assert session_file.read_bytes() == before
    demo._require_current_preview(tmp_path, session, context, NOW)


def test_missing_current_preview_migration_rejects_multiple_sessions_or_wrong_context(tmp_path):
    first = _prepared(tmp_path)
    second = _prepared(tmp_path)
    pointer = demo._current_preview_path(
        tmp_path, second["requester_user_id"], second["chat_session_id"],
    )
    pointer.unlink()
    context = demo._context(_bundle())
    with pytest.raises(demo.DemoError, match="exactly one existing session"):
        demo._require_current_preview(tmp_path, second, context, NOW)
    assert not pointer.exists()

    context["session_id"] = "different-chat"
    with pytest.raises(demo.DemoError, match="context"):
        demo._require_current_preview(tmp_path, first, context, NOW)
    assert not pointer.exists()


def test_reservation_rechecks_real_draft_and_is_one_use(tmp_path):
    session = _prepared(tmp_path)
    reviewed = _bound_and_reviewed(session, tmp_path)
    approved = demo.authorize(reviewed["session_id"], _approval_bundle(reviewed), root=tmp_path, now=NOW + timedelta(seconds=1))
    tampered = _reserve_bundle(approved, mutate=lambda d: d.update(body="tampered"))
    with pytest.raises(demo.DemoError, match="body differs"):
        demo.reserve(approved["session_id"], tampered, root=tmp_path, now=NOW + timedelta(seconds=3))
    reserved = demo.reserve(approved["session_id"], _reserve_bundle(approved), root=tmp_path, now=NOW + timedelta(seconds=3))
    assert reserved["gmail_draft_id"] == GMAIL_DRAFT_ID
    with pytest.raises(demo.DemoError, match="already been reserved"):
        demo.reserve(approved["session_id"], _reserve_bundle(approved), root=tmp_path, now=NOW + timedelta(seconds=3))


def test_uncertain_or_missing_send_receipt_is_terminal(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    approved = demo.authorize(reviewed["session_id"], _approval_bundle(reviewed), root=tmp_path, now=NOW + timedelta(seconds=1))
    demo.reserve(approved["session_id"], _reserve_bundle(approved), root=tmp_path, now=NOW + timedelta(seconds=3))
    result = _send_bundle(approved, success=True, message_id=None)
    receipt = demo.receipt(approved["session_id"], result, root=tmp_path, now=NOW + timedelta(seconds=4))
    assert receipt["status"] == "uncertain"
    assert receipt["message_id"] is None
    with pytest.raises(demo.DemoError, match="already been reserved"):
        demo.reserve(approved["session_id"], _reserve_bundle(approved), root=tmp_path, now=NOW + timedelta(seconds=5))


def test_receipt_uses_bound_gmail_draft_id_and_success_message_id(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    approved, _ = _approve_and_reserve(reviewed, tmp_path)
    wrong = _send_bundle(approved)
    wrong["send_result"]["draft_id"] = reviewed["draft_id"]
    with pytest.raises(demo.DemoError, match="different draft"):
        demo.receipt(approved["session_id"], wrong, root=tmp_path, now=NOW + timedelta(seconds=4))


def _reconciliation_fixture(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    approved, reservation = _approve_and_reserve(reviewed, tmp_path)
    session, _ = demo._read_session(approved["session_id"], demo.DEMO_USER_ID, tmp_path)
    raw_response = {
        "received_at": _stamp(NOW + timedelta(seconds=4)),
        "result": {
            "isError": False,
            "structuredContent": {
                "sent": True,
                "messageId": "gmail-message-reconcile-test",
                "threadId": session["gmail_thread_id"],
            },
        },
    }
    return session, raw_response, reservation


def test_local_receipt_reconciliation_is_idempotent_and_preserves_original_evidence(tmp_path):
    session, raw_response, reservation = _reconciliation_fixture(tmp_path)
    raw_copy = json.loads(json.dumps(raw_response))
    reservation_path = demo._session_dir(session["session_id"], demo.DEMO_USER_ID, tmp_path) / "reservation.json"
    reservation_bytes = reservation_path.read_bytes()
    approval_times = (
        session["approval"]["captured_at"],
        session["approval"]["approved_at"],
    )
    reconciled_at = NOW + timedelta(minutes=25)

    result = demo.reconcile_receipt(
        session["session_id"], raw_response, reservation,
        root=tmp_path, now=reconciled_at,
    )

    assert result["status"] == "sent"
    assert result["message_id"] == "gmail-message-reconcile-test"
    assert result["thread_id"] == session["gmail_thread_id"]
    assert result["send_result_received_at"] == raw_response["received_at"]
    assert result["reserved_at"] == reservation["reserved_at"]
    assert result["reservation_id"] == reservation["reservation_id"]
    assert result["recording_method"] == "local_reconciliation"
    assert result["reconciled_at"] == reconciled_at.isoformat()
    assert raw_response == raw_copy
    assert reservation_path.read_bytes() == reservation_bytes

    stored, session_path = demo._read_session(session["session_id"], demo.DEMO_USER_ID, tmp_path)
    assert stored["status"] == "sent"
    assert (stored["approval"]["captured_at"], stored["approval"]["approved_at"]) == approval_times
    receipt_path = session_path.parent / "receipt.json"
    receipt_bytes = receipt_path.read_bytes()
    session_bytes = session_path.read_bytes()

    repeated = demo.reconcile_receipt(
        session["session_id"], raw_response, reservation,
        root=tmp_path, now=reconciled_at + timedelta(minutes=1),
    )
    assert repeated == result
    assert receipt_path.read_bytes() == receipt_bytes
    assert session_path.read_bytes() == session_bytes


def test_local_receipt_reconciliation_repairs_missing_receipt_file_without_rewriting_time(tmp_path):
    session, raw_response, reservation = _reconciliation_fixture(tmp_path)
    first = demo.reconcile_receipt(
        session["session_id"], raw_response, reservation,
        root=tmp_path, now=NOW + timedelta(minutes=25),
    )
    stored, session_path = demo._read_session(session["session_id"], demo.DEMO_USER_ID, tmp_path)
    receipt_path = session_path.parent / "receipt.json"
    receipt_path.unlink()

    repeated = demo.reconcile_receipt(
        session["session_id"], raw_response, reservation,
        root=tmp_path, now=NOW + timedelta(minutes=26),
    )

    assert repeated == first == stored["receipt"]
    assert json.loads(receipt_path.read_text(encoding="utf-8")) == first
    assert repeated["reconciled_at"] == first["reconciled_at"]


@pytest.mark.parametrize("mutation", [
    "missing_response", "missing_reservation", "connector_error", "not_sent",
    "missing_message_id", "wrong_thread", "wrong_reservation", "before_reservation",
])
def test_local_receipt_reconciliation_rejects_missing_or_mismatched_evidence(tmp_path, mutation):
    session, raw_response, reservation = _reconciliation_fixture(tmp_path)
    if mutation == "missing_response":
        raw_response = None
    elif mutation == "missing_reservation":
        reservation = None
    elif mutation == "connector_error":
        raw_response["result"]["isError"] = True
    elif mutation == "not_sent":
        raw_response["result"]["structuredContent"]["sent"] = False
    elif mutation == "missing_message_id":
        raw_response["result"]["structuredContent"].pop("messageId")
    elif mutation == "wrong_thread":
        raw_response["result"]["structuredContent"]["threadId"] = "different-thread"
    elif mutation == "wrong_reservation":
        reservation = {**reservation, "envelope_hash": "different-envelope"}
    else:
        raw_response["received_at"] = _stamp(NOW + timedelta(seconds=2))

    with pytest.raises(demo.DemoError):
        demo.reconcile_receipt(
            session["session_id"], raw_response, reservation,
            root=tmp_path, now=NOW + timedelta(minutes=25),
        )

    stored, session_path = demo._read_session(session["session_id"], demo.DEMO_USER_ID, tmp_path)
    assert stored["status"] == "reserved"
    assert stored["receipt"] is None
    assert not (session_path.parent / "receipt.json").exists()


def test_local_receipt_reconciliation_rejects_conflicting_repeats_and_never_calls_send_gates(tmp_path, monkeypatch):
    session, raw_response, reservation = _reconciliation_fixture(tmp_path)
    result = demo.reconcile_receipt(
        session["session_id"], raw_response, reservation,
        root=tmp_path, now=NOW + timedelta(minutes=25),
    )
    original_receipt = json.dumps(result, sort_keys=True)

    def forbidden(*args, **kwargs):
        raise AssertionError("local receipt reconciliation must not call send or authorization gates")

    for name in ("authorize", "reserve", "receipt", "_identity"):
        monkeypatch.setattr(demo, name, forbidden)
    monkeypatch.setattr(demo, "send_draft", forbidden, raising=False)
    monkeypatch.setattr(demo, "release", forbidden, raising=False)
    conflicting = json.loads(json.dumps(raw_response))
    conflicting["result"]["structuredContent"]["messageId"] = "different-message"
    with pytest.raises(demo.DemoError, match="conflicts"):
        demo.reconcile_receipt(
            session["session_id"], conflicting, reservation,
            root=tmp_path, now=NOW + timedelta(minutes=26),
        )

    stored, session_path = demo._read_session(session["session_id"], demo.DEMO_USER_ID, tmp_path)
    assert json.dumps(stored["receipt"], sort_keys=True) == original_receipt
    assert json.loads((session_path.parent / "receipt.json").read_text()) == result


def test_normal_receipt_retains_120_second_freshness_limit(tmp_path):
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    approved, _ = _approve_and_reserve(reviewed, tmp_path)
    stale_now = NOW + timedelta(minutes=3)
    result = _send_bundle(approved, now=NOW + timedelta(seconds=4))
    with pytest.raises(demo.DemoError, match="stale or from the future"):
        demo.receipt(approved["session_id"], result, root=tmp_path, now=stale_now)


def test_reconciliation_inputs_are_restricted_to_private_host_files(tmp_path, monkeypatch):
    host_root = tmp_path / ".host"
    host_root.mkdir(mode=0o700)
    host_root.chmod(0o700)
    private_file = host_root / "evidence.json"
    private_file.write_text("{}", encoding="utf-8")
    private_file.chmod(0o600)
    monkeypatch.setattr(demo, "HOST_ROOT", host_root)

    assert demo._load_private_host_json(private_file) == {}
    with pytest.raises(demo.DemoError, match="inside the private host directory"):
        demo._load_private_host_json(tmp_path / "outside.json")


def test_reconcile_receipt_cli_reads_private_files_and_only_dispatches_local_recording(tmp_path, monkeypatch, capsys):
    host_root = tmp_path / ".host"
    host_root.mkdir(mode=0o700)
    host_root.chmod(0o700)
    send_path = host_root / "send.json"
    reservation_path = host_root / "reservation.json"
    send_path.write_text('{"received_at":"original"}', encoding="utf-8")
    reservation_path.write_text('{"reservation_id":"local-only"}', encoding="utf-8")
    send_path.chmod(0o600)
    reservation_path.chmod(0o600)
    monkeypatch.setattr(demo, "HOST_ROOT", host_root)
    calls = []

    def record(session_id, response, reservation):
        calls.append((session_id, response, reservation))
        return {"session_id": session_id, "status": "sent", "message_id": "local-message"}

    monkeypatch.setattr(demo, "reconcile_receipt", record)
    assert demo.main([
        "reconcile-receipt", "session-local-only",
        "--send-response", str(send_path), "--reservation", str(reservation_path),
    ]) == 0
    assert calls == [
        ("session-local-only", {"received_at": "original"}, {"reservation_id": "local-only"}),
    ]
    assert "status=sent message_id=local-message" in capsys.readouterr().out


def test_successful_demo_receipt_never_changes_live_gate_or_campaign_state(tmp_path):
    paths = [demo.SOURCE_RECORD, demo.ROOT / "lint" / "send.py"]
    before = {path: path.read_bytes() for path in paths}
    record = demo._live_record(demo.SOURCE_RECORD)
    draft_id = next(row["id"] for row in record.get("drafts", []) if row.get("kind") == "first_email")

    def live_gate():
        return send_gate(
            record,
            draft_id,
            rules=demo.STARTER_RULES, preferences=demo.merged({}),
            gmail_connected=False, track_state={}, sent_log={},
            today="2026-12-03", account_slug=demo.SOURCE_RECORD.stem,
        )

    live_before = live_gate()
    reviewed = _bound_and_reviewed(_prepared(tmp_path), tmp_path)
    approved, _ = _approve_and_reserve(reviewed, tmp_path)
    result = demo.receipt(
        approved["session_id"], _send_bundle(approved), root=tmp_path,
        now=NOW + timedelta(seconds=4),
    )
    assert result["status"] == "sent"
    assert result["message_id"] == "gmail-message-1"
    assert live_gate() == live_before
    assert before == {path: path.read_bytes() for path in paths}
    session_dir = demo._session_dir(approved["session_id"], demo.DEMO_USER_ID, tmp_path)
    assert (session_dir / "receipt.json").exists()
