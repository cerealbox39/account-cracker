"""Isolated Airwallex self-test gate. Never writes campaign state or sends mail."""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.policy import SMTP
from email.utils import getaddresses
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import sys
from uuid import uuid4

import yaml

from .approval import (
    APPROVAL_BUTTON_LABEL,
    preview_choice_action,
)
from .check import check_record
from .prefs import fresh_preferences, merged
from .dry_run import STARTER_RULES

ROOT = Path(__file__).resolve().parent.parent
DEMO_ROOT = ROOT / ".demo-runtime"
HOST_ROOT = DEMO_ROOT / ".host"
SOURCE_RECORD = ROOT / "examples" / "offline-demo-source.yml"
ALLOWED_SOURCE_ROOTS = (ROOT / "examples", DEMO_ROOT)
DEMO_USER_ID = "synthetic-reviewer"
DEMO_SENDER = "demo-rep@example.invalid"
MAX_IDENTITY_AGE = timedelta(seconds=120)
MAX_APPROVAL_AGE = timedelta(minutes=5)
PREVIEW_APPROVAL_WINDOW = timedelta(minutes=5)
SESSION_TTL = timedelta(minutes=20)
EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
HOST_ORIGIN = "devin_host_receipt_v1"


class DemoError(ValueError):
    pass


def _now(value=None):
    value = value or datetime.now(timezone.utc)
    if value.tzinfo is None:
        raise DemoError("Timestamps must include a timezone.")
    return value.astimezone(timezone.utc)


def _time(value):
    if not isinstance(value, str):
        raise DemoError("A trusted timestamp is missing.")
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise DemoError("A trusted timestamp is invalid.") from exc
    if parsed.tzinfo is None:
        raise DemoError("Timestamps must include a timezone.")
    return parsed.astimezone(timezone.utc)


def _fresh(value, now, age):
    delta = _now(now) - _time(value)
    if delta < timedelta(seconds=-5) or delta > age:
        raise DemoError("Trusted identity/approval receipt is stale or from the future.")


def _not_expired(value, now):
    if _time(value) <= _now(now):
        raise DemoError("Demo session expired; prepare a new session and review it again.")


def _host_bundle(bundle):
    if not isinstance(bundle, dict) or bundle.get("origin") != HOST_ORIGIN:
        raise DemoError("Only host-obtained JSON receipts are accepted; user-supplied receipts are rejected.")
    return bundle


def _selected_source_path(value, *, require_file=True):
    if not isinstance(value, str) or not value.strip():
        raise DemoError("A host-selected source_record_path is required.")
    candidate = Path(value)
    if not candidate.is_absolute():
        raise DemoError("The selected source record path must be absolute.")
    try:
        source_path = candidate.resolve(strict=require_file)
    except (OSError, RuntimeError) as exc:
        raise DemoError("The selected source record is missing or unreadable.") from exc
    if require_file and not source_path.is_file():
        raise DemoError("The selected source record must be a file.")
    for root in ALLOWED_SOURCE_ROOTS:
        try:
            source_path.relative_to(Path(root).resolve())
            return source_path
        except ValueError:
            pass
    raise DemoError("The selected source record must be inside package examples or demo-runtime.")


def _context(bundle, *, conversation_id=None, requester_id=None):
    bundle = _host_bundle(bundle)
    context = bundle.get("context")
    if not isinstance(context, dict) or context.get("source") != "platform_message":
        raise DemoError("A current host-provided platform message context is required.")
    user_id = context.get("user_id")
    if not user_id or not context.get("message_id") or not context.get("session_id"):
        raise DemoError("The host platform message is missing its user, message, or session id.")
    operation_id = context.get("operation_id")
    if operation_id is not None and (
        not isinstance(operation_id, str)
        or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", operation_id)
    ):
        raise DemoError("The trusted host operation id is invalid.")
    if conversation_id and context["session_id"] != conversation_id:
        raise DemoError("This receipt belongs to a different chat session.")
    if requester_id and user_id != requester_id:
        raise DemoError("The current platform user does not own this demo session.")
    return context


def _identity(bundle, now=None):
    context = _context(bundle)
    identity = bundle.get("identity")
    integration = bundle.get("integration")
    if not isinstance(identity, dict) or identity.get("tool") != "devin_user_lookup":
        raise DemoError("Fresh devin_user_lookup host output is required.")
    if not isinstance(integration, dict) or integration.get("tool") != "devin_list_integrations":
        raise DemoError("Fresh devin_list_integrations host output is required.")
    if identity.get("requested_user_id") != context["user_id"]:
        raise DemoError("User lookup was not requested for the current platform user.")
    if integration.get("query") != "google":
        raise DemoError("Google integration metadata is required.")
    _fresh(identity.get("fetched_at"), now, MAX_IDENTITY_AGE)
    _fresh(integration.get("fetched_at"), now, MAX_IDENTITY_AGE)

    people = identity.get("people")
    if not isinstance(people, list) or len(people) != 1:
        raise DemoError("Identity lookup must return exactly one person.")
    person = people[0]
    if person.get("type") != "Person" or person.get("id") != context["user_id"]:
        raise DemoError("The authenticated person does not match the current platform user.")
    sender = str(person.get("email") or "").strip().casefold()
    if not EMAIL.fullmatch(sender) or person.get("email_source") != "oauth":
        raise DemoError("The sender must come from the user's OAuth-sourced email.")

    rows = integration.get("integrations")
    if not isinstance(rows, list):
        raise DemoError("Google integration results are missing.")
    valid = [
        row for row in rows
        if row.get("type") == "google-productivity"
        and row.get("enabled") is True
        and row.get("installed") is True
    ]
    if len(valid) != 1:
        raise DemoError("Exactly one enabled Google Productivity integration is required.")
    account = valid[0]
    auth = account.get("auth_info") or {}
    shared_with = account.get("shared_with") or []
    if (
        auth.get("method") != "oauth"
        or auth.get("grant") != "authorization_code"
        or auth.get("has_token") is not True
        or str(account.get("connected_account") or "").strip().casefold() != sender
        or account.get("is_shared") is True
        or account.get("shared") is True
        or bool(shared_with)
        or (account.get("owner_user_id") and account.get("owner_user_id") != context["user_id"])
        or (account.get("connected_user_id") and account.get("connected_user_id") != context["user_id"])
    ):
        raise DemoError("The connected OAuth mailbox does not exactly match the authenticated user's email.")
    return context, sender


def _selected_contact(bundle, context, record):
    selection = bundle.get("contact_selection")
    if not isinstance(selection, dict) or selection.get("source") != "platform_message":
        raise DemoError("A current-session host-captured contact selection is required.")
    if (
        selection.get("user_id") != context["user_id"]
        or selection.get("session_id") != context["session_id"]
        or selection.get("operation_id") != context.get("operation_id")
        or not selection.get("message_id")
    ):
        raise DemoError("Contact selection is not bound to this user, chat session, and operation.")
    contact_id = selection.get("contact_id")
    if not isinstance(contact_id, str) or not contact_id.strip():
        raise DemoError("The selected contact is missing its saved source id.")
    people = [row for row in record.get("people") or [] if row.get("id") == contact_id]
    if len(people) != 1:
        raise DemoError(
            "No trusted pre-review handoff for selected contact: the contact is not uniquely present in the saved source record."
        )
    return contact_id, people[0]


def _recipient(bundle, context, sender, contact_id, *, allow_missing=False):
    if context["user_id"] != DEMO_USER_ID:
        raise DemoError("This synthetic demo copy is restricted to its demo reviewer.")
    if sender != DEMO_SENDER:
        raise DemoError("This synthetic demo copy is restricted to its demo sender.")
    designation = bundle.get("designation")
    if designation is None and allow_missing:
        return None
    if not isinstance(designation, dict) or designation.get("source") != "platform_message":
        raise DemoError("A current-session, host-captured recipient designation is required.")
    if (
        designation.get("user_id") != context["user_id"]
        or designation.get("session_id") != context["session_id"]
        or designation.get("operation_id") != context.get("operation_id")
        or not designation.get("message_id")
    ):
        raise DemoError("Recipient designation is not bound to this operation, user, and chat.")
    if designation.get("contact_id") != contact_id:
        raise DemoError("Recipient designation is not bound to the selected contact.")
    designation_at = _time(designation.get("captured_at"))
    if designation_at > _time(context.get("captured_at")):
        raise DemoError("Recipient designation cannot be from after the current platform event.")
    recipient = str(designation.get("recipient_email") or "").strip().casefold()
    designation_text = str(designation.get("message_text") or "").casefold()
    if not EMAIL.fullmatch(recipient) or recipient not in designation_text:
        raise DemoError("The recipient must be explicitly named in the current rep's message.")
    return recipient


def _hash(envelope):
    stable = {key: envelope[key] for key in ("from", "to", "cc", "bcc", "subject", "body")}
    blob = json.dumps(stable, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _source_binding_hash(session):
    keys = (
        "requester_user_id", "chat_session_id", "designating_message_id",
        "contact_selection_message_id", "selected_contact_id", "selected_contact_name",
        "source_record", "source_sha256", "draft_id", "envelope_hash",
    )
    stable = {key: session.get(key) for key in keys}
    for key in (
        "prepare_message_id", "previewed_at", "operation_id", "copy_hash",
        "destination_binding", "preview_event_binding",
    ):
        if key in session:
            stable[key] = session[key]
    blob = json.dumps(stable, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _copy_binding_hash(session):
    envelope = session.get("envelope") or {}
    stable = {
        key: session.get(key)
        for key in (
            "requester_user_id", "chat_session_id", "operation_id",
            "contact_selection_message_id", "selected_contact_id",
            "source_record", "source_sha256", "draft_id",
        )
    }
    stable["copy"] = {
        key: envelope.get(key)
        for key in ("from", "subject", "body")
    }
    blob = json.dumps(stable, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _review_event_hash(envelope, *, user_id, chat_session_id, operation_id, contact_id):
    stable = {
        "user_id": user_id,
        "chat_session_id": chat_session_id,
        "operation_id": operation_id,
        "contact_id": contact_id,
        "from": envelope.get("from"),
        "subject": envelope.get("subject"),
        "body": envelope.get("body"),
    }
    blob = json.dumps(stable, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _same_transport_text(expected, actual):
    if not isinstance(expected, str) or not isinstance(actual, str):
        return False
    expected = expected.replace("\r\n", "\n").replace("\r", "\n")
    actual = actual.replace("\r\n", "\n").replace("\r", "\n")
    if expected == actual:
        return True
    if expected.endswith("\n") and not expected.endswith("\n\n"):
        return expected[:-1] == actual and not actual.endswith("\n")
    if actual.endswith("\n") and not actual.endswith("\n\n"):
        return actual[:-1] == expected and not expected.endswith("\n")
    return False


def _capture_preview_event(bundle, context, contact_id, envelope, operation_id, now):
    event = bundle.get("preview_event")
    if event is None:
        return None
    if not isinstance(event, dict) or event.get("source") != "platform_event" or event.get("event_type") != "assistant_message":
        raise DemoError("The prior copy review must be a trusted assistant preview event.")
    if (
        not isinstance(event.get("event_id"), str)
        or not event.get("event_id")
        or event.get("user_id") != context["user_id"]
        or event.get("session_id") != context["session_id"]
        or event.get("operation_id") != operation_id
        or event.get("contact_id") != contact_id
        or event.get("from") != envelope.get("from")
        or event.get("subject") != envelope.get("subject")
        or event.get("recipient_email") != envelope.get("to")
    ):
        raise DemoError("The prior copy review does not match this user, run, contact, or exact preview.")
    if not _same_transport_text(envelope.get("body"), event.get("body")):
        raise DemoError("The prior copy review does not match this user, run, contact, or exact preview.")
    captured_at = _time(event.get("captured_at"))
    if captured_at > _now(now):
        raise DemoError("A copy review event cannot be from the future.")
    expected_hash = _review_event_hash(
        envelope,
        user_id=context["user_id"],
        chat_session_id=context["session_id"],
        operation_id=operation_id,
        contact_id=contact_id,
    )
    if event.get("copy_hash") != expected_hash:
        raise DemoError("The host-captured review hash does not match the exact prepared copy.")
    return {
        "event_id": event["event_id"],
        "captured_at": captured_at.isoformat(),
        "user_id": context["user_id"],
        "session_id": context["session_id"],
        "operation_id": operation_id,
        "contact_id": contact_id,
        "copy_hash": expected_hash,
    }


def _approval_matches_session(session):
    approval = session.get("approval") or {}
    stage = approval.get("stage")
    if stage == "pre_gmail":
        return (
            approval.get("envelope_hash") == session.get("envelope_hash")
            and approval.get("copy_hash") in (None, session.get("copy_hash"))
        )
    if stage == "pre_gmail_copy":
        destination = session.get("destination_binding") or {}
        return bool(
            approval.get("copy_hash")
            and approval.get("copy_hash") == session.get("copy_hash")
            and session.get("envelope", {}).get("to")
            and destination.get("recipient_email") == session["envelope"]["to"]
            and destination.get("envelope_hash") == session.get("envelope_hash")
            and destination.get("operation_id") == session.get("operation_id")
            and destination.get("user_id") == session.get("requester_user_id")
            and destination.get("session_id") == session.get("chat_session_id")
            and destination.get("contact_id") == session.get("selected_contact_id")
            and destination.get("message_id") == session.get("designating_message_id")
            and _time(destination.get("captured_at")) > _time(approval.get("captured_at"))
            and _time(destination.get("bound_at")) > _time(approval.get("approved_at"))
        )
    if stage == "post_gmail_review":
        return approval.get("envelope_hash") == session.get("envelope_hash")
    return False


def _bind_destination_state(context, session, designation, recipient, now):
    session["envelope"]["to"] = recipient
    session["envelope_hash"] = _hash(session["envelope"])
    session["designating_message_id"] = designation["message_id"]
    session["recipient_provenance"] = "rep_designated_for_contact_in_current_session_not_oauth_verified"
    session["destination_binding"] = {
        "operation_id": session["operation_id"],
        "user_id": context["user_id"],
        "session_id": context["session_id"],
        "contact_id": session["selected_contact_id"],
        "message_id": designation["message_id"],
        "captured_at": designation["captured_at"],
        "bound_at": _now(now).isoformat(),
        "recipient_email": recipient,
        "envelope_hash": session["envelope_hash"],
    }
    session["source_binding_hash"] = _source_binding_hash(session)


def _session_dir(session_id, user_id, root=DEMO_ROOT):
    if not re.fullmatch(r"[0-9a-f]{32}", str(session_id or "")):
        raise DemoError("Invalid demo session id.")
    if not re.fullmatch(r"[A-Za-z0-9_-]{3,96}", str(user_id or "")):
        raise DemoError("Invalid platform user id.")
    return Path(root) / "sessions" / user_id / session_id


def _write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    temp = path.with_name(path.name + "." + secrets.token_hex(4) + ".tmp")
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temp, path)


def _read_session(session_id, user_id, root=DEMO_ROOT):
    path = _session_dir(session_id, user_id, root) / "session.json"
    try:
        session = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DemoError("Demo session was not found for this user.") from exc
    if session.get("requester_user_id") != user_id or session.get("session_id") != session_id:
        raise DemoError("Demo session ownership does not match.")
    if session.get("envelope_hash") != _hash(session.get("envelope") or {}):
        raise DemoError("Demo envelope changed after preparation.")
    if session.get("source_binding_hash") != _source_binding_hash(session):
        raise DemoError("Selected contact, destination, or source binding changed after preparation.")
    _selected_source_path(session.get("source_record"), require_file=False)
    if "copy_hash" in session and session.get("copy_hash") != _copy_binding_hash(session):
        raise DemoError("Approved demo copy changed after preparation.")
    preview_binding = session.get("preview_event_binding")
    if preview_binding is not None:
        if not isinstance(preview_binding, dict) or (
            preview_binding.get("user_id") != session.get("requester_user_id")
            or preview_binding.get("session_id") != session.get("chat_session_id")
            or preview_binding.get("operation_id") != session.get("operation_id")
            or preview_binding.get("contact_id") != session.get("selected_contact_id")
            or not preview_binding.get("event_id")
            or preview_binding.get("copy_hash") != _review_event_hash(
                session.get("envelope") or {},
                user_id=session["requester_user_id"],
                chat_session_id=session["chat_session_id"],
                operation_id=session.get("operation_id"),
                contact_id=session.get("selected_contact_id"),
            )
        ):
            raise DemoError("The bound platform review no longer matches the exact prepared copy.")
    return session, path


def _current_preview_path(root, user_id, chat_session_id):
    chat_key = hashlib.sha256(chat_session_id.encode("utf-8")).hexdigest()
    return Path(root) / "current-previews" / user_id / f"{chat_key}.json"


def _set_current_preview(root, session):
    _write_json(
        _current_preview_path(root, session["requester_user_id"], session["chat_session_id"]),
        {
            "session_id": session["session_id"],
            "envelope_hash": session["envelope_hash"],
            "set_at": session["created_at"],
        },
    )


def _migrate_current_preview(root, session, context, now):
    user_id = context["user_id"]
    chat_session_id = context["session_id"]
    sessions_root = Path(root) / "sessions" / user_id
    try:
        session_files = sorted(sessions_root.glob("*/session.json"))
    except OSError as exc:
        raise DemoError("Cannot safely inspect sessions for current-preview migration.") from exc
    matching = []
    for session_file in session_files:
        try:
            candidate = json.loads(session_file.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DemoError("Cannot safely inspect sessions for current-preview migration.") from exc
        if (
            not isinstance(candidate, dict)
            or candidate.get("requester_user_id") != user_id
            or candidate.get("session_id") != session_file.parent.name
            or not isinstance(candidate.get("envelope"), dict)
            or candidate.get("envelope_hash") != _hash(candidate["envelope"])
        ):
            raise DemoError("Session history is invalid; current-preview migration is blocked.")
        if candidate.get("chat_session_id") == chat_session_id:
            matching.append(candidate)
    if (
        len(matching) != 1
        or matching[0].get("session_id") != session["session_id"]
        or matching[0].get("envelope_hash") != session["envelope_hash"]
    ):
        raise DemoError("Safe migration requires exactly one existing session for this user and chat.")

    path = _current_preview_path(root, user_id, chat_session_id)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    marker = {
        "session_id": session["session_id"],
        "envelope_hash": session["envelope_hash"],
        "set_at": session["created_at"],
    }
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(marker, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _require_current_preview(root, session, context, now=None):
    if (
        context.get("user_id") != session["requester_user_id"]
        or context.get("session_id") != session["chat_session_id"]
    ):
        raise DemoError("Current user/chat context does not own this demo preview.")
    path = _current_preview_path(root, context["user_id"], context["session_id"])
    try:
        current = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        _migrate_current_preview(root, session, context, now)
        try:
            current = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise DemoError("There is no unambiguous current demo preview for this chat.") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise DemoError("Current preview marker is invalid; fail closed.") from exc
    if not isinstance(current, dict):
        raise DemoError("Current preview marker is invalid; fail closed.")
    if (
        current.get("session_id") != session["session_id"]
        or current.get("envelope_hash") != session["envelope_hash"]
    ):
        raise DemoError("This demo preview was superseded; prepare and review the current envelope.")


def _private_session_dir(session_id, user_id, root):
    root = Path(root)
    for directory in (root, root / "sessions", root / "sessions" / user_id):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(directory, 0o700)
    session_dir = _session_dir(session_id, user_id, root)
    session_dir.mkdir(mode=0o700, exist_ok=False)
    return session_dir


def _bound_host_session(bundle, session):
    if (
        bundle.get("demo_session_id") != session["session_id"]
        or bundle.get("session_nonce") != session["session_nonce"]
    ):
        raise DemoError("Host receipt is not bound to this one-use demo session.")
    if "operation_id" in session:
        context = _context(bundle)
        if context.get("operation_id") != session["operation_id"]:
            raise DemoError("Host receipt belongs to a different demo operation.")


def _live_record(source_path):
    record = yaml.safe_load(source_path.read_text(encoding="utf-8")) or {}
    errors = check_record(record, STARTER_RULES, fresh_preferences())
    if errors:
        raise DemoError("Offline demo draft failed lint.check: " + "; ".join(errors[:5]))
    return record


def _envelope(record, sender, recipient, contact_id):
    selected = next(row for row in record.get("people") or [] if row.get("id") == contact_id)
    drafts = [
        row for row in record.get("drafts") or []
        if row.get("recipient_id") == contact_id
        and row.get("channel") == "email"
        and row.get("kind") == "first_email"
    ]
    if not drafts:
        raise DemoError(
            f"No trusted pre-review handoff for selected contact {selected.get('name') or contact_id}: saved Day 1 email is unavailable."
        )
    if len(drafts) != 1:
        raise DemoError(
            f"No trusted pre-review handoff for selected contact {selected.get('name') or contact_id}: saved Day 1 email is ambiguous."
        )
    draft = drafts[0]
    subject = str(draft.get("subject") or "")
    if not subject or subject.startswith("[TEST]"):
        raise DemoError("The saved Day 1 subject is invalid for the demo marker.")
    envelope = {
        "from": sender,
        "to": recipient,
        "cc": [],
        "bcc": [],
        "subject": "[TEST] " + subject,
        "body": str(draft.get("text") or ""),
    }
    return envelope, draft["id"], selected


def build_compose_request(session):
    envelope = session.get("envelope") if isinstance(session, dict) else None
    if not isinstance(envelope, dict) or session.get("envelope_hash") != _hash(envelope):
        raise DemoError("The session envelope is invalid for compose request generation.")
    if set(envelope) != {"from", "to", "cc", "bcc", "subject", "body"}:
        raise DemoError("The session envelope has unsupported compose fields.")
    if (
        not isinstance(envelope.get("from"), str)
        or not isinstance(envelope.get("to"), str)
        or not envelope["to"]
        or not isinstance(envelope.get("subject"), str)
        or not isinstance(envelope.get("body"), str)
        or envelope.get("cc") != []
        or envelope.get("bcc") != []
    ):
        raise DemoError("A complete sender, recipient, subject, body, and empty Cc/Bcc are required.")
    return {
        "from": envelope["from"],
        "to": [envelope["to"]],
        "cc": [],
        "bcc": [],
        "subject": envelope["subject"],
        "body": envelope["body"],
    }


def preflight_compose_request(session, request):
    expected = build_compose_request(session)
    if not isinstance(request, dict) or set(request) != set(expected):
        raise DemoError("compose_draft request must match the envelope with no threading or attachments.")
    actual = dict(request)
    actual_body = actual.pop("body")
    expected_fields = dict(expected)
    expected_body = expected_fields.pop("body")
    if actual != expected_fields or not _same_transport_text(expected_body, actual_body):
        raise DemoError("compose_draft request must match the envelope with no threading or attachments.")
    return expected


def _validate_draft(bundle, session, now, *, require_compose=False, allow_unbound_existing=False):
    draft = bundle.get("draft_result")
    if not isinstance(draft, dict) or draft.get("tool") != "get_draft":
        raise DemoError("A trusted get_draft result is required to verify the composed Gmail draft.")
    draft_id = str(draft.get("draft_id") or "")
    if not draft_id:
        raise DemoError("The Gmail draft id is missing.")
    _fresh(draft.get("received_at"), now, MAX_IDENTITY_AGE)

    if require_compose:
        composed = bundle.get("compose_result")
        if not isinstance(composed, dict) or composed.get("tool") != "compose_draft":
            raise DemoError("A trusted compose_draft result is required to bind the Gmail draft.")
        composed_at = _time(composed.get("received_at"))
        if (
            composed_at < _time(session.get("created_at"))
            or composed_at > _now(now)
        ):
            raise DemoError("Original compose_draft receipt must fall within this demo session.")
        _not_expired(session.get("expires_at"), now)
        if str(composed.get("draft_id") or "") != draft_id:
            raise DemoError("compose_draft and get_draft returned different draft ids.")
        approval = session.get("approval") or {}
        if (
            approval.get("stage") in {"pre_gmail", "pre_gmail_copy"}
            and composed_at <= _time(approval.get("approved_at"))
        ):
            raise DemoError("compose_draft must follow the exact pre-Gmail approval.")
    elif allow_unbound_existing:
        if session.get("gmail_draft_id") or bundle.get("compose_result") is not None:
            raise DemoError("An existing Gmail draft can bind only without a compose receipt.")
        approval = session.get("approval") or {}
        if approval.get("stage") not in {"pre_gmail", "pre_gmail_copy"}:
            raise DemoError("Reusing an existing Gmail draft requires pre-Gmail approval.")
        if _time(draft.get("received_at")) <= _time(approval.get("approved_at")):
            raise DemoError("get_draft must follow the exact pre-Gmail approval.")
    elif draft_id != session.get("gmail_draft_id"):
        raise DemoError("get_draft does not match the Gmail draft bound to this demo session.")

    headers = draft.get("headers")
    if not isinstance(headers, dict):
        raise DemoError("The host must normalize get_draft headers to a mapping.")
    headers = {str(key).casefold(): value for key, value in headers.items()}
    for key in ("from", "to", "subject"):
        if not isinstance(headers.get(key), str):
            raise DemoError(f"The get_draft {key} header is missing.")
    from_addresses = [address.casefold() for _, address in getaddresses([headers["from"]]) if address]
    to_addresses = [address.casefold() for _, address in getaddresses([headers["to"]]) if address]
    if from_addresses != [session["envelope"]["from"].casefold()]:
        raise DemoError("Gmail draft From differs from the approved envelope.")
    if to_addresses != [session["envelope"]["to"].casefold()]:
        raise DemoError("Gmail draft To differs from the approved envelope.")
    if headers["subject"] != session["envelope"]["subject"]:
        raise DemoError("Gmail draft subject differs from the approved envelope.")
    if any(str(headers.get(key) or "").strip() for key in ("cc", "bcc", "in-reply-to", "references")):
        raise DemoError("Gmail draft must have no Cc, Bcc, or reply-threading headers.")
    # Gmail assigns a threadId even to a new standalone draft. It is not
    # evidence that compose_draft was asked to reply to an existing message.
    if draft.get("in_reply_to") or draft.get("references"):
        raise DemoError("Gmail draft has reply-threading metadata.")
    if require_compose:
        preflight_compose_request(session, composed.get("request"))
    elif not allow_unbound_existing and draft.get("thread_id") != session.get("gmail_thread_id"):
        raise DemoError("Gmail draft thread changed after binding.")
    if draft.get("attachments") != []:
        raise DemoError("Gmail draft attachments must be explicitly empty.")
    body = draft.get("body")
    if not isinstance(body, str):
        raise DemoError("Gmail draft body must be normalized plain text.")
    if not _same_transport_text(session["envelope"]["body"], body):
        raise DemoError("Gmail draft body differs from the approved envelope.")
    return draft_id


def _consume_approval(root, context, session, event):
    root = Path(root)
    marker_dir = root / "approvals" / context["user_id"]
    for directory in (root, root / "approvals", marker_dir):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(directory, 0o700)
    marker_key = hashlib.sha256(
        f"{context['user_id']}\0{event['message_id']}".encode("utf-8")
    ).hexdigest()
    marker_path = marker_dir / f"{marker_key}.json"
    marker = {
        "user_id": context["user_id"],
        "message_id": event["message_id"],
        "session_id": session["session_id"],
        "envelope_hash": session["envelope_hash"],
        "captured_at": event["captured_at"],
    }
    try:
        fd = os.open(marker_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise DemoError("This platform approval message has already been consumed.") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(marker, stream, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _write_eml(envelope, path, *, replace=False):
    message = EmailMessage(policy=SMTP)
    message["From"] = envelope["from"]
    if envelope.get("to"):
        message["To"] = envelope["to"]
    message["Subject"] = envelope["subject"]
    message.set_content(envelope["body"], subtype="plain", charset="utf-8")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = path.with_name(path.name + "." + secrets.token_hex(4) + ".tmp") if replace else path
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(target, flags, 0o600)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(message.as_bytes(policy=SMTP))
        if replace:
            os.replace(target, path)
    except Exception:
        if replace:
            target.unlink(missing_ok=True)
        raise


def prepare(bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") != "prepare":
        raise DemoError("A host receipt for prepare is required.")
    context, sender = _identity(bundle, now)
    operation_id = context.get("operation_id")
    if not isinstance(operation_id, str) or not operation_id:
        raise DemoError("A trusted host operation id is required for this demo run.")
    source_path = _selected_source_path(bundle.get("source_record_path"))
    record = _live_record(source_path)
    contact_id, contact = _selected_contact(bundle, context, record)
    recipient = _recipient(bundle, context, sender, contact_id, allow_missing=True)
    envelope, draft_id, _ = _envelope(record, sender, recipient, contact_id)
    designation = bundle.get("designation")
    preview_binding = _capture_preview_event(
        bundle, context, contact_id, envelope, operation_id, now,
    )
    session_id = uuid4().hex
    session_dir = _session_dir(session_id, context["user_id"], root)
    now = _now(now)
    session = {
        "version": 1,
        "session_id": session_id,
        "requester_user_id": context["user_id"],
        "chat_session_id": context["session_id"],
        "operation_id": operation_id,
        "prepare_message_id": preview_binding["event_id"] if preview_binding else context["message_id"],
        "previewed_at": preview_binding["captured_at"] if preview_binding else None,
        "designating_message_id": designation.get("message_id") if isinstance(designation, dict) else None,
        "contact_selection_message_id": bundle["contact_selection"]["message_id"],
        "selected_contact_id": contact_id,
        "selected_contact_name": contact.get("name"),
        "source_record": str(source_path),
        "source_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(),
        "draft_id": draft_id,
        "sender_provenance": "oauth_verified_at_prepare",
        "recipient_provenance": (
            "rep_designated_for_contact_in_current_session_not_oauth_verified"
            if recipient else "awaiting_rep_designated_recipient"
        ),
        "destination_binding": None,
        "created_at": now.isoformat(),
        "expires_at": (now + SESSION_TTL).isoformat(),
        "session_nonce": secrets.token_urlsafe(32),
        "status": "prepared",
        "envelope": envelope,
        "envelope_hash": _hash(envelope),
        "source_binding_hash": None,
        "gmail_draft_id": None,
        "draft_bound_at": None,
        "reviewed_at": None,
        "review_message_id": None,
        "approval": None,
        "reservation": None,
        "receipt": None,
    }
    if preview_binding:
        session["preview_event_binding"] = preview_binding
    if recipient:
        session["destination_binding"] = {
            "operation_id": operation_id,
            "user_id": context["user_id"],
            "session_id": context["session_id"],
            "contact_id": contact_id,
            "message_id": designation["message_id"],
            "captured_at": _time(designation["captured_at"]).isoformat(),
            "bound_at": now.isoformat(),
            "recipient_email": recipient,
        }
    session["copy_hash"] = _copy_binding_hash(session)
    session["source_binding_hash"] = _source_binding_hash(session)
    session_dir = _private_session_dir(session_id, context["user_id"], root)
    try:
        if preview_binding:
            _consume_preview_event(root, context, session, preview_binding)
        if recipient:
            _consume_destination(root, context, session, designation)
        _write_json(session_dir / "session.json", session)
        _write_eml(envelope, session_dir / "preview.eml")
        _set_current_preview(root, session)
    except Exception:
        raise
    return session


def revise(session_id, bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") != "revise":
        raise DemoError("A host-captured revised-copy receipt is required.")
    context = _context(bundle)
    session, path = _read_session(session_id, context["user_id"], root)
    _bound_host_session(bundle, session)
    if context["session_id"] != session["chat_session_id"]:
        raise DemoError("Current chat session does not own this demo.")
    _not_expired(session.get("expires_at"), now)
    _require_current_preview(root, session, context, now)
    if (
        session.get("status") != "prepared"
        or session.get("approval") is not None
        or session.get("gmail_draft_id")
        or session.get("reviewed_at")
        or session.get("reservation") is not None
        or session.get("receipt") is not None
        or _has_prior_send_activity(session, path, root)
    ):
        raise DemoError("Revise the current-run copy only before approval or Gmail activity.")

    context_time = _time(context.get("captured_at"))
    if context_time > _now(now):
        raise DemoError("The revision request cannot be from the future.")
    previous_binding = session.get("preview_event_binding") or {}
    previous_preview_time = _time(previous_binding.get("captured_at") or session["created_at"])
    if context_time <= previous_preview_time:
        raise DemoError("A copy revision request must follow the previous exact preview.")

    event = bundle.get("preview_event")
    if not isinstance(event, dict):
        raise DemoError("The exact revised assistant preview event is required.")
    subject = event.get("subject")
    body = event.get("body")
    if (
        not isinstance(subject, str)
        or not subject.startswith("[TEST] ")
        or "\r" in subject
        or "\n" in subject
    ):
        raise DemoError("The revised copy must keep a single-line [TEST] subject.")
    if not isinstance(body, str) or not body.strip():
        raise DemoError("The revised copy must contain a non-empty plain-text body.")
    envelope = dict(session["envelope"])
    if subject == envelope["subject"] and body == envelope["body"]:
        raise DemoError("The revised copy must change the current-run subject or body.")
    envelope["subject"] = subject
    envelope["body"] = body
    preview_binding = _capture_preview_event(
        bundle, context, session["selected_contact_id"], envelope,
        session["operation_id"], now,
    )
    if preview_binding is None:
        raise DemoError("The exact revised assistant preview event is required.")
    if _time(preview_binding["captured_at"]) <= context_time:
        raise DemoError("The revised exact preview must follow its revision request.")

    session["envelope"] = envelope
    session["envelope_hash"] = _hash(envelope)
    session["copy_hash"] = _copy_binding_hash(session)
    destination = session.get("destination_binding")
    if isinstance(destination, dict) and "envelope_hash" in destination:
        destination["envelope_hash"] = session["envelope_hash"]
    session["preview_event_binding"] = preview_binding
    session["prepare_message_id"] = preview_binding["event_id"]
    session["previewed_at"] = preview_binding["captured_at"]
    session["source_binding_hash"] = _source_binding_hash(session)

    _consume_preview_event(root, context, session, preview_binding)
    _write_eml(envelope, path.parent / "preview.eml", replace=True)
    _write_json(path, session)
    _set_current_preview(root, session)
    return session


def bind_recipient(session_id, bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") not in {"bind_recipient", "bind-recipient"}:
        raise DemoError("A host-captured recipient designation is required.")
    context = _context(bundle)
    session, path = _read_session(session_id, context["user_id"], root)
    _bound_host_session(bundle, session)
    if context["session_id"] != session["chat_session_id"]:
        raise DemoError("Current chat session does not own this demo.")
    _not_expired(session.get("expires_at"), now)
    _require_current_preview(root, session, context, now)
    approval = session.get("approval") or {}
    if (
        session.get("status") != "approved"
        or approval.get("stage") != "pre_gmail_copy"
        or approval.get("used") is not False
        or approval.get("envelope_hash") is not None
        or approval.get("copy_hash") != session.get("copy_hash")
        or session.get("gmail_draft_id")
    ):
        raise DemoError("Only a fresh copy approval without a bound destination can accept an address.")
    if session["envelope"].get("to") or session.get("destination_binding"):
        raise DemoError("A destination is already bound; it cannot be changed under this approval.")

    designation = bundle.get("designation")
    recipient = _recipient(
        bundle, context, session["envelope"]["from"], session["selected_contact_id"],
    )
    if context["message_id"] != designation.get("message_id"):
        raise DemoError("The destination must be designated in the current platform message.")
    if _time(context.get("captured_at")) != _time(designation.get("captured_at")):
        raise DemoError("The destination must preserve the original platform event timestamp.")
    designation_time = _time(designation["captured_at"])
    if designation_time <= _time(approval.get("captured_at")):
        raise DemoError("The destination message must follow the approved copy event.")
    _fresh(designation["captured_at"], now, MAX_APPROVAL_AGE)
    _fresh(approval.get("captured_at"), now, MAX_APPROVAL_AGE)
    _fresh(approval.get("approved_at"), now, MAX_APPROVAL_AGE)

    _consume_destination(root, context, session, designation)
    _bind_destination_state(context, session, designation, recipient, now)
    session_dir = path.parent
    _write_eml(session["envelope"], session_dir / "preview.eml", replace=True)
    _write_json(path, session)
    _set_current_preview(root, session)
    return session


def review(session_id, bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") != "review":
        raise DemoError("A host get_draft receipt is required for final review.")
    context = _context(bundle)
    session, path = _read_session(session_id, context["user_id"], root)
    _bound_host_session(bundle, session)
    if context["session_id"] != session["chat_session_id"]:
        raise DemoError("Current chat session does not own this preview.")
    _not_expired(session.get("expires_at"), now)
    _require_current_preview(root, session, context, now)
    if session["status"] != "bound" or not session.get("gmail_draft_id"):
        raise DemoError("Bind a verified Gmail draft before final review.")
    _validate_draft(bundle, session, now)
    session["reviewed_at"] = _now(now).isoformat()
    session["review_message_id"] = context["message_id"]
    session["status"] = "reviewed"
    _write_json(path, session)
    return session


def bind(session_id, bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") != "bind":
        raise DemoError("Host compose_draft and get_draft receipts are required.")
    context = _context(bundle)
    session, path = _read_session(session_id, context["user_id"], root)
    _bound_host_session(bundle, session)
    if context["session_id"] != session["chat_session_id"]:
        raise DemoError("Current chat session does not own this demo.")
    _not_expired(session.get("expires_at"), now)
    _require_current_preview(root, session, context, now)
    approval = session.get("approval") or {}
    preapproved = (
        session.get("status") == "approved"
        and approval.get("stage") in {"pre_gmail", "pre_gmail_copy"}
        and approval.get("demo_session_id") == session["session_id"]
        and approval.get("user_id") == session["requester_user_id"]
        and _approval_matches_session(session)
        and approval.get("used") is False
        and not session.get("gmail_draft_id")
    )
    prepared_without_approval = (
        session.get("status") == "prepared"
        and session.get("approval") is None
        and not session.get("gmail_draft_id")
    )
    copy_approved_without_destination = (
        session.get("status") == "approved"
        and approval.get("stage") == "pre_gmail_copy"
        and approval.get("demo_session_id") == session["session_id"]
        and approval.get("user_id") == session["requester_user_id"]
        and approval.get("copy_hash") == session.get("copy_hash")
        and approval.get("used") is False
        and not session["envelope"].get("to")
        and not session.get("gmail_draft_id")
    )
    if not (preapproved or prepared_without_approval or copy_approved_without_destination):
        raise DemoError("This session can bind only one Gmail draft.")
    if not session["envelope"].get("to"):
        raise DemoError("Bind the rep-designated destination after copy approval before Gmail access.")
    draft_source = bundle.get("draft_source")
    if draft_source not in (None, "reuse_existing"):
        raise DemoError("Unknown Gmail draft binding source.")
    if draft_source == "reuse_existing":
        if not preapproved:
            raise DemoError("Reusing an existing Gmail draft requires prior exact-copy approval.")
        requested_draft_id = bundle.get("requested_draft_id")
        if not isinstance(requested_draft_id, str) or not requested_draft_id:
            raise DemoError("The trusted host must identify the existing Gmail draft to reuse.")
        if requested_draft_id != (bundle.get("draft_result") or {}).get("draft_id"):
            raise DemoError("get_draft returned a different draft from the trusted reuse request.")
        draft_id = _validate_draft(bundle, session, now, allow_unbound_existing=True)
    else:
        if bundle.get("requested_draft_id") is not None:
            raise DemoError("A requested existing draft id is valid only for reuse_existing binding.")
        draft_id = _validate_draft(bundle, session, now, require_compose=True)
    session["gmail_draft_id"] = draft_id
    session["gmail_thread_id"] = bundle["draft_result"].get("thread_id")
    session["draft_bound_at"] = _now(now).isoformat()
    session["status"] = "approved" if preapproved else "bound"
    _write_json(path, session)
    return session


def _record_authorization(
    root, context, session, path, event, now, *, stage, designation=None, recipient=None,
):
    if designation:
        _consume_destination(root, context, session, designation)
        _bind_destination_state(context, session, designation, recipient, now)
    _consume_approval(root, context, session, event)
    session["approval"] = {
        "demo_session_id": session["session_id"],
        "message_id": event["message_id"],
        "user_id": event["user_id"],
        "captured_at": event["captured_at"],
        "intent_text": event["text"],
        "event_source": event.get("source"),
        "question_event_id": event.get("question_event_id"),
        "envelope_hash": None if stage == "pre_gmail_copy" else session["envelope_hash"],
        "copy_hash": session.get("copy_hash"),
        "stage": stage,
        "approved_at": _now(now).isoformat(),
        "used": False,
    }
    session["status"] = "approved"
    if designation:
        _write_eml(session["envelope"], path.parent / "preview.eml", replace=True)
    _write_json(path, session)
    if designation:
        _set_current_preview(root, session)
    return session


def authorize(session_id, bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") != "authorize":
        raise DemoError("Fresh host identity, integration, and approval receipts are required.")
    context, sender = _identity(bundle, now)
    session, path = _read_session(session_id, context["user_id"], root)
    _bound_host_session(bundle, session)
    if context["session_id"] != session["chat_session_id"]:
        raise DemoError("Current chat session does not own this demo.")
    if sender != session["envelope"]["from"]:
        raise DemoError("Sender changed after preview; fail closed.")
    _require_current_preview(root, session, context, now)
    pre_gmail = (
        session.get("status") == "prepared"
        and not session.get("gmail_draft_id")
        and not session.get("reviewed_at")
        and session.get("approval") is None
    )
    post_gmail_review = (
        session.get("status") == "reviewed"
        and bool(session.get("gmail_draft_id"))
        and bool(session.get("reviewed_at"))
    )
    if not (pre_gmail or post_gmail_review) or _has_prior_send_activity(session, path, root):
        raise DemoError("Only a fresh exact preview or reviewed, unused Gmail draft can be authorized.")
    if post_gmail_review:
        _validate_draft(bundle, session, now)

    preview_event = _capture_preview_event(
        bundle, context, session["selected_contact_id"], session["envelope"],
        session["operation_id"], now,
    )
    preview_binding = session.get("preview_event_binding")
    if post_gmail_review and preview_event is None:
        raise DemoError("A fresh exact Gmail-draft display event is required for approval.")
    if preview_event:
        if post_gmail_review and _time(preview_event["captured_at"]) <= _time(session["reviewed_at"]):
            raise DemoError("The exact Gmail-draft display event must follow the draft review.")
        if preview_binding and preview_event["event_id"] == preview_binding["event_id"]:
            if preview_event != preview_binding:
                raise DemoError("The original review event ID cannot be reused with changed metadata.")
        else:
            _consume_preview_event(root, context, session, preview_event)
            session["preview_event_binding"] = preview_event
            session["prepare_message_id"] = preview_event["event_id"]
            session["previewed_at"] = preview_event["captured_at"]
            session["source_binding_hash"] = _source_binding_hash(session)
            if _time(session["expires_at"]) > _now(now):
                _write_json(path, session)
            preview_binding = preview_event
    if not preview_binding:
        raise DemoError("A host-captured exact-copy display event is required before approval.")

    event = bundle.get("approval_event")
    if not isinstance(event, dict):
        raise DemoError("Authorization must come from a fresh host-captured platform event.")
    event_source = event.get("source")
    designation = None
    recipient = None
    if event_source != "user_question_answered":
        raise DemoError("Only the selected button bound to the current exact preview can authorize a send.")
    preview_binding = session.get("preview_event_binding") or {}
    event_id = event.get("event_id")
    answer = event.get("answer")
    action = preview_choice_action(
        answer,
        question_event_id=event.get("question_event_id"),
        preview_event_id=preview_binding.get("event_id"),
    )
    if (
        not preview_binding
        or action != "approve"
        or event.get("operation_id") != session.get("operation_id")
        or not isinstance(event_id, str)
    ):
        raise DemoError("Only the exact approval choice answering the current copy-review event is accepted.")
    event = {**event, "message_id": event_id, "text": answer}
    if (
        event.get("user_id") != session["requester_user_id"]
        or event.get("session_id") != session["chat_session_id"]
        or event.get("message_id") != context["message_id"]
        or not event.get("message_id")
        or (event.get("operation_id") is not None and event.get("operation_id") != session.get("operation_id"))
    ):
        raise DemoError("Approval event is not bound to this user, chat, message, and operation.")
    if event.get("text") != APPROVAL_BUTTON_LABEL:
        raise DemoError("The current review question's exact approval option is required.")
    _fresh(event.get("captured_at"), now, MAX_APPROVAL_AGE)
    event_time = _time(event["captured_at"])
    if event_time != _time(context.get("captured_at")):
        raise DemoError("Approval timestamp must preserve the original platform time and be after the exact preview/review.")
    previewed_at = _time(preview_binding["captured_at"])
    if pre_gmail:
        if (
            context["message_id"] == session.get("prepare_message_id")
            or event_time <= previewed_at
        ):
            raise DemoError("Authorization must be a new platform message after the exact [TEST] preview.")
        if event_time > previewed_at + PREVIEW_APPROVAL_WINDOW:
            raise DemoError("The five-minute window after the exact displayed draft has expired; display it again.")
        approval_stage = "pre_gmail" if session["envelope"].get("to") or designation else "pre_gmail_copy"
    else:
        if (
            context["message_id"] == session.get("review_message_id")
            or event_time <= _time(session["reviewed_at"])
            or event_time <= previewed_at
        ):
            raise DemoError("Authorization must be a new platform message after the exact Gmail draft review.")
        if event_time > previewed_at + PREVIEW_APPROVAL_WINDOW:
            raise DemoError("The five-minute window after the exact displayed draft has expired; display it again.")
        approval_stage = "post_gmail_review"

    marker_path = _approval_marker_path(root, context["user_id"], event["message_id"])
    if marker_path.exists():
        raise DemoError("This platform approval message has already been consumed.")
    expired = _time(session.get("expires_at")) <= _now(now)
    if expired:
        if pre_gmail:
            _not_expired(session.get("expires_at"), now)
        renewed, renewed_path = _renew_reviewed_session(session, root, now)
        try:
            return _record_authorization(
                root, context, renewed, renewed_path, event, now,
                stage=approval_stage, designation=designation, recipient=recipient,
            )
        except DemoError:
            _set_current_preview(root, session)
            raise

    _not_expired(session.get("expires_at"), now)
    return _record_authorization(
        root, context, session, path, event, now, stage=approval_stage,
        designation=designation, recipient=recipient,
    )


def reserve(session_id, bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") != "reserve":
        raise DemoError("Fresh host identity receipts for reserve are required.")
    context, sender = _identity(bundle, now)
    session, path = _read_session(session_id, context["user_id"], root)
    _bound_host_session(bundle, session)
    if context["session_id"] != session["chat_session_id"]:
        raise DemoError("Current chat session does not own this demo.")
    _not_expired(session.get("expires_at"), now)
    _require_current_preview(root, session, context, now)
    if sender != session["envelope"]["from"]:
        raise DemoError("Sender changed after review; fail closed.")
    if context["message_id"] != (session.get("approval") or {}).get("message_id"):
        raise DemoError("Reservation must use the same current platform approval event.")
    if session["status"] in {"reserved", "sent", "uncertain"} or session.get("reservation"):
        raise DemoError("This one-use send has already been reserved; never retry.")
    if session["status"] != "approved" or not session.get("approval") or session["approval"].get("used"):
        raise DemoError("A fresh selected-button approval is required before reservation.")
    approval = session["approval"]
    if not session.get("envelope", {}).get("to"):
        raise DemoError("A rep-designated destination is required before reservation.")
    if not _approval_matches_session(session):
        raise DemoError("Approval no longer matches the reviewed envelope.")
    if context.get("captured_at") != approval.get("captured_at"):
        raise DemoError("Reservation must preserve the original platform approval timestamp.")
    _fresh(approval.get("captured_at"), now, MAX_APPROVAL_AGE)
    _fresh(approval.get("approved_at"), now, MAX_APPROVAL_AGE)
    if not session.get("gmail_draft_id"):
        raise DemoError("Bind the exact Gmail draft after approval before reservation.")
    _validate_draft(bundle, session, now)
    reserve_path = path.parent / "reservation.json"
    reservation = {
        "reservation_id": uuid4().hex,
        "session_id": session_id,
        "requester_user_id": context["user_id"],
        "envelope_hash": session["envelope_hash"],
        "gmail_draft_id": session["gmail_draft_id"],
        "reserved_at": _now(now).isoformat(),
        "status": "reserved",
    }
    try:
        fd = os.open(reserve_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise DemoError("This one-use send has already been reserved; never retry.") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(reservation, stream, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())
    approval["used"] = True
    session["reservation"] = reservation
    session["status"] = "reserved"
    _write_json(path, session)
    return reservation


def receipt(session_id, bundle, *, root=DEMO_ROOT, now=None):
    bundle = _host_bundle(bundle)
    if bundle.get("purpose") != "receipt":
        raise DemoError("A host send-result receipt is required.")
    context = _context(bundle)
    session, path = _read_session(session_id, context["user_id"], root)
    _bound_host_session(bundle, session)
    _not_expired(session.get("expires_at"), now)
    if context["session_id"] != session["chat_session_id"] or session["status"] != "reserved":
        raise DemoError("Only the reserved demo send can receive a tool receipt.")
    result = bundle.get("send_result")
    if not isinstance(result, dict) or result.get("tool") != "send_draft":
        raise DemoError("A host-captured send_draft result is required.")
    if result.get("draft_id") != session.get("gmail_draft_id"):
        raise DemoError("Send result is for a different draft.")
    _fresh(result.get("received_at"), now, MAX_IDENTITY_AGE)
    success = result.get("success") is True and bool(result.get("message_id"))
    status = "sent" if success else "uncertain"
    result_receipt = {
        "session_id": session_id,
        "status": status,
        "recorded_at": _now(now).isoformat(),
        "envelope_hash": session["envelope_hash"],
        "message_id": result.get("message_id") if success else None,
    }
    if success:
        result_receipt["thread_id"] = result.get("thread_id")
    session["receipt"] = result_receipt
    session["status"] = status
    _write_json(path, session)
    _write_json(path.parent / "receipt.json", result_receipt)
    return result_receipt


def reconcile_receipt(session_id, raw_response, reservation, *, root=DEMO_ROOT, now=None):
    if not isinstance(raw_response, dict):
        raise DemoError("The original local send response is required for receipt reconciliation.")
    response = raw_response.get("result")
    if not isinstance(response, dict) or response.get("isError") is not False:
        raise DemoError("The original connector response must be a successful send_draft result.")
    result = response.get("structuredContent")
    if not isinstance(result, dict) or result.get("sent") is not True:
        raise DemoError("The original connector response does not confirm an accepted send.")
    message_id = result.get("messageId")
    thread_id = result.get("threadId")
    received_at = raw_response.get("received_at")
    if not all(isinstance(value, str) and value for value in (message_id, thread_id, received_at)):
        raise DemoError("The original send result is missing its timestamp or Gmail IDs.")
    if not isinstance(reservation, dict):
        raise DemoError("The original matching reservation is required for receipt reconciliation.")
    user_id = reservation.get("requester_user_id")
    if not isinstance(user_id, str) or not user_id:
        raise DemoError("The reservation is missing its requester binding.")

    session, path = _read_session(session_id, user_id, root)
    reservation_path = path.parent / "reservation.json"
    try:
        stored_reservation = json.loads(reservation_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DemoError("The reserved session has no readable original reservation.") from exc
    if (
        reservation != stored_reservation
        or reservation != session.get("reservation")
        or reservation.get("status") != "reserved"
        or reservation.get("session_id") != session_id
        or reservation.get("requester_user_id") != session.get("requester_user_id")
        or reservation.get("gmail_draft_id") != session.get("gmail_draft_id")
        or reservation.get("envelope_hash") != session.get("envelope_hash")
        or not reservation.get("reservation_id")
        or not reservation.get("reserved_at")
    ):
        raise DemoError("The original reservation does not match the reserved session and draft.")
    if thread_id != session.get("gmail_thread_id"):
        raise DemoError("The original send response thread does not match the reserved draft.")

    received_time = _time(received_at)
    reserved_time = _time(reservation["reserved_at"])
    expires_time = _time(session.get("expires_at"))
    if (
        received_time < reserved_time
        or received_time > expires_time
        or received_time > _now(now) + timedelta(seconds=5)
    ):
        raise DemoError("The original send response must fall within the reservation and session window.")

    receipt_path = path.parent / "receipt.json"
    existing = session.get("receipt")
    if existing is not None:
        if not isinstance(existing, dict):
            raise DemoError("An existing local receipt conflicts with this original send evidence.")
        expected = {
            "session_id": session_id,
            "status": "sent",
            "envelope_hash": session["envelope_hash"],
            "draft_id": reservation["gmail_draft_id"],
            "reservation_id": reservation["reservation_id"],
            "reserved_at": reservation["reserved_at"],
            "send_result_received_at": received_at,
            "message_id": message_id,
            "thread_id": thread_id,
            "recording_method": "local_reconciliation",
        }
        if (
            session.get("status") != "sent"
            or any(existing.get(key) != value for key, value in expected.items())
            or not isinstance(existing.get("reconciled_at"), str)
            or existing.get("recorded_at") != existing.get("reconciled_at")
        ):
            raise DemoError("An existing local receipt conflicts with this original send evidence.")
        if receipt_path.exists():
            try:
                stored_receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise DemoError("The existing local receipt file is invalid.") from exc
            if stored_receipt != existing:
                raise DemoError("The session and local receipt file conflict.")
        else:
            _write_json(receipt_path, existing)
        return existing
    if session.get("status") != "reserved" or receipt_path.exists():
        raise DemoError("Only an uncompleted reserved session can be reconciled.")

    reconciled_at = _now(now).isoformat()
    result_receipt = {
        "session_id": session_id,
        "status": "sent",
        "recorded_at": reconciled_at,
        "reconciled_at": reconciled_at,
        "send_result_received_at": received_at,
        "reservation_id": reservation["reservation_id"],
        "reserved_at": reservation["reserved_at"],
        "draft_id": reservation["gmail_draft_id"],
        "envelope_hash": session["envelope_hash"],
        "message_id": message_id,
        "thread_id": thread_id,
        "recording_method": "local_reconciliation",
    }
    session["receipt"] = result_receipt
    session["status"] = "sent"
    _write_json(path, session)
    _write_json(receipt_path, result_receipt)
    return result_receipt


def _load_private_host_json(path):
    if not path:
        raise DemoError("A private host evidence path is required.")
    host_root = HOST_ROOT.resolve()
    path = Path(path).resolve()
    try:
        path.relative_to(host_root)
    except ValueError as exc:
        raise DemoError("Reconciliation evidence must be inside the private host directory.") from exc
    if not HOST_ROOT.is_dir() or os.stat(HOST_ROOT).st_mode & 0o077:
        raise DemoError("The host evidence directory must be private (0700).")
    if not path.is_file():
        raise DemoError("The private host evidence file is missing.")
    if os.stat(path).st_mode & 0o077 or os.stat(path).st_uid != os.getuid():
        raise DemoError("Host evidence must be private (0600) and owned by the current user.")
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DemoError("The private host evidence file is invalid.") from exc


def _receipt_reconciliation_inputs(send_response_path, reservation_path):
    send_response = _load_private_host_json(send_response_path)
    reservation = _load_private_host_json(reservation_path)
    return send_response, reservation


def load_host_receipt(path=None):
    host_root = HOST_ROOT.resolve()
    path = Path(path or (HOST_ROOT / "active.json")).resolve()
    try:
        path.relative_to(host_root)
    except ValueError as exc:
        raise DemoError("Host receipts must come from the private host staging directory.") from exc
    if not path.is_file():
        raise DemoError("No host receipt is available; do not substitute user-supplied identity data.")
    if not HOST_ROOT.is_dir() or os.stat(HOST_ROOT).st_mode & 0o077:
        raise DemoError("The host receipt directory must be private (0700).")
    if os.stat(path).st_mode & 0o077:
        raise DemoError("Host receipt permissions must be private (0600).")
    if os.stat(path).st_uid != os.getuid():
        raise DemoError("Host receipt must be written by the trusted Bot host user.")
    try:
        bundle = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise DemoError("Host receipt JSON is invalid.") from exc
    return _host_bundle(bundle)


def _print_review(session):
    envelope = session["envelope"]
    if session.get("selected_contact_name"):
        print(f"Selected contact: {session['selected_contact_name']} (saved contact/draft binding)")
    print(f"From: {envelope['from']} (OAuth sender; revalidate immediately before send)")
    if envelope.get("to"):
        print(f"To: {envelope['to']} (rep-designated for this contact and operation; not OAuth-verified or ownership-verified)")
    else:
        print("To: Not yet designated; this preview approves the copy only.")
    print(f"Subject: {envelope['subject']}")
    print()
    print(envelope["body"], end="" if envelope["body"].endswith("\n") else "\n")
    print(f"Envelope SHA-256: {session['envelope_hash']}")
    if session.get("status") == "reviewed":
        print(
            "After reviewing this unchanged envelope, send a fresh 'send email' message "
            "or 'I approve this exact email for one automated send' for one use."
        )
    elif session.get("status") == "prepared":
        if envelope.get("to"):
            print(
                "After reviewing this exact [TEST] envelope, send a fresh exact 'send email' message "
                "or 'I approve this exact email for one automated send' to authorize one use before Gmail access."
            )
        else:
            print(
                "After reviewing this exact [TEST] copy, send a fresh exact approval message. "
                "Then designate a recipient before Gmail access; that first address needs no second approval."
            )
    elif (
        session.get("status") == "approved"
        and (session.get("approval") or {}).get("stage") == "pre_gmail_copy"
        and envelope.get("to")
    ):
        print("This destination is bound to the previously approved copy; no second approval is needed.")
    else:
        print("Not approval-eligible: follow the displayed prepare/bind/review instructions for this session state.")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Isolated Airwallex demo gate; never touches campaign send state.")
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_cmd = commands.add_parser("prepare")
    prepare_cmd.add_argument("--host-receipt")
    reconcile_cmd = commands.add_parser("reconcile-receipt")
    reconcile_cmd.add_argument("session_id")
    reconcile_cmd.add_argument("--send-response", required=True)
    reconcile_cmd.add_argument("--reservation", required=True)
    for name in ("bind", "bind-recipient", "review", "revise", "authorize", "reserve", "receipt"):
        command = commands.add_parser(name)
        command.add_argument("session_id")
        command.add_argument("--host-receipt")
    args = parser.parse_args(argv)
    try:
        if args.command == "reconcile-receipt":
            raw_response, reservation = _receipt_reconciliation_inputs(
                args.send_response, args.reservation,
            )
            result = reconcile_receipt(args.session_id, raw_response, reservation)
            print(
                f"Reconciled local send receipt for session {result['session_id']}: "
                f"status={result['status']} message_id={result['message_id']}"
            )
            return 0
        bundle = load_host_receipt(getattr(args, "host_receipt", None))
        if args.command == "prepare":
            session = prepare(bundle)
            print(f"Prepared demo session {session['session_id']}")
            print(f"Preview: {_session_dir(session['session_id'], session['requester_user_id']) / 'preview.eml'}")
            _print_review(session)
        elif args.command == "revise":
            session = revise(args.session_id, bundle)
            print(f"Recorded revised current-run copy for session {session['session_id']}.")
            _print_review(session)
        elif args.command == "review":
            session = review(args.session_id, bundle)
            _print_review(session)
        elif args.command == "bind":
            session = bind(args.session_id, bundle)
            if session["status"] == "approved":
                print(f"Bound verified Gmail draft {session['gmail_draft_id']}; pre-Gmail approval remains bound.")
            else:
                print(f"Bound verified Gmail draft {session['gmail_draft_id']}; review before approval.")
        elif args.command == "bind-recipient":
            session = bind_recipient(args.session_id, bundle)
            print("Bound the first rep-designated destination to the previously approved copy.")
            _print_review(session)
        elif args.command == "authorize":
            session = authorize(args.session_id, bundle)
            stage = {
                "pre_gmail": "before Gmail draft binding",
                "pre_gmail_copy": "copy approved; recipient still required",
                "post_gmail_review": "after exact Gmail draft review",
            }[session["approval"]["stage"]]
            print(
                f"One-use authorization recorded for session {session['session_id']} "
                f"(envelope {session['envelope_hash']}, {stage}); do not ask for another confirmation."
            )
        elif args.command == "reserve":
            reservation = reserve(args.session_id, bundle)
            print(f"ALLOWED: one demo send reserved ({reservation['reservation_id']}, hash {reservation['envelope_hash']}).")
        elif args.command == "receipt":
            result = receipt(args.session_id, bundle)
            print(_receipt_notice(result))
    except DemoError as exc:
        print(f"BLOCKED: {exc}", file=sys.stderr)
        return 1
    return 0


def _has_prior_send_activity(session, path, root):
    if (
        session.get("approval") is not None
        or session.get("reservation") is not None
        or session.get("receipt") is not None
        or (path.parent / "reservation.json").exists()
        or (path.parent / "receipt.json").exists()
    ):
        return True
    marker_dir = Path(root) / "approvals" / session["requester_user_id"]
    try:
        for marker_path in marker_dir.glob("*.json"):
            try:
                marker = json.loads(marker_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                return True
            if not isinstance(marker, dict) or marker.get("session_id") == session["session_id"]:
                return True
    except OSError:
        return True
    return False


def _renew_reviewed_session(session, root, now):
    created_at = _now(now)
    renewed = dict(session)
    renewed.update({
        "session_id": uuid4().hex,
        "created_at": created_at.isoformat(),
        "expires_at": (created_at + SESSION_TTL).isoformat(),
        "session_nonce": secrets.token_urlsafe(32),
        "status": "reviewed",
        "approval": None,
        "reservation": None,
        "receipt": None,
        "renewed_from_session_id": session["session_id"],
    })
    session_dir = _private_session_dir(
        renewed["session_id"], renewed["requester_user_id"], root,
    )
    _write_json(session_dir / "session.json", renewed)
    _write_eml(renewed["envelope"], session_dir / "preview.eml")
    _set_current_preview(root, renewed)
    return renewed, session_dir / "session.json"


def _approval_marker_path(root, user_id, message_id):
    marker_key = hashlib.sha256(f"{user_id}\0{message_id}".encode("utf-8")).hexdigest()
    return Path(root) / "approvals" / user_id / f"{marker_key}.json"


def _consume_destination(root, context, session, designation):
    root = Path(root)
    marker_dir = root / "used-destinations" / context["user_id"]
    for directory in (root, root / "used-destinations", marker_dir):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(directory, 0o700)
    marker_path = _destination_marker_path(root, context["user_id"], designation["message_id"])
    marker = {
        "user_id": context["user_id"],
        "chat_session_id": context["session_id"],
        "operation_id": session["operation_id"],
        "message_id": designation["message_id"],
        "session_id": session["session_id"],
        "contact_id": session["selected_contact_id"],
        "recipient_email": str(designation.get("recipient_email") or "").strip().casefold(),
        "captured_at": designation["captured_at"],
    }
    try:
        fd = os.open(marker_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise DemoError("This recipient designation message has already been consumed.") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(marker, stream, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _consume_preview_event(root, context, session, binding):
    root = Path(root)
    marker_dir = root / "used-previews" / context["user_id"]
    for directory in (root, root / "used-previews", marker_dir):
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(directory, 0o700)
    marker_key = hashlib.sha256(
        f"{context['user_id']}\0{binding['event_id']}".encode("utf-8")
    ).hexdigest()
    marker_path = marker_dir / f"{marker_key}.json"
    marker = {
        "user_id": context["user_id"],
        "session_id": context["session_id"],
        "operation_id": session["operation_id"],
        "event_id": binding["event_id"],
        "copy_hash": binding["copy_hash"],
        "captured_at": binding["captured_at"],
        "demo_session_id": session["session_id"],
    }
    try:
        fd = os.open(marker_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise DemoError("This host-captured review event has already been consumed.") from exc
    with os.fdopen(fd, "w", encoding="utf-8") as stream:
        json.dump(marker, stream, ensure_ascii=False)
        stream.write("\n")
        stream.flush()
        os.fsync(stream.fileno())


def _destination_marker_path(root, user_id, message_id):
    marker_key = hashlib.sha256(f"{user_id}\0{message_id}".encode("utf-8")).hexdigest()
    return Path(root) / "used-destinations" / user_id / f"{marker_key}.json"


def _receipt_notice(result):
    if result["status"] == "sent":
        return (
            f"Gmail accepted the send request (message id {result['message_id']}); "
            "delivery to the destination is not confirmed."
        )
    return "The Gmail send outcome is uncertain; do not retry."


if __name__ == "__main__":
    sys.exit(main())
