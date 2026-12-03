"""Send gate for Gmail. The bot calls the Gmail send tool only when this exits 0.

  python -m lint.send state/<account>.yml --draft <draft_id> --gmail-connected [--today YYYY-MM-DD]
  python -m lint.send state/<account>.yml --draft <draft_id> --record-sent --message-id M --thread-id T

A failing draft never sends. LinkedIn is copy-only and never passes this gate.
Recipient addresses are supplied by the rep (send_queue[].to, to_supplied_by: rep).
The bot never looks up, guesses, or constructs an address.
"""
import argparse
import re
import sys
from datetime import date
from pathlib import Path

import yaml

from .check import check_record, load
from .hashes import draft_hash
from .prefs import merged, opening_step

ROOT = Path(__file__).resolve().parent.parent
ADDRESS = re.compile(r"^[\w.+-]+@([\w-]+(?:\.[\w-]+)+)$")
STOPPED = {"replied", "stopped", "wrong_person", "unsubscribed", "completed"}


def _domain_ok(address, account):
    match = ADDRESS.match(address or "")
    if not match:
        return False
    host = match[1].casefold()
    allowed = [str(account.get("domain") or "").casefold()] + [str(d).casefold() for d in account.get("email_domains") or []]
    return any(host == d or host.endswith("." + d) for d in allowed if d)


def _thread(track_state, account_slug, contact_id):
    entry = ((track_state or {}).get("tracked_accounts") or {}).get(account_slug) or {}
    return next((t for t in entry.get("threads") or [] if t.get("contact_id") == contact_id), None)


def _draft_step(draft, sequence):
    step = draft.get("step")
    if not step and draft.get("kind") == "first_email":
        step = opening_step(sequence).get("step")
    return step


def send_gate(record, draft_id, *, rules, preferences, gmail_connected, track_state, sent_log, today, account_slug):
    """Return {"allowed": bool, "reasons": [...]}. Every reason blocks the send."""
    preferences = merged(preferences)
    reasons = []
    drafts = {row.get("id"): row for row in record.get("drafts") or []}
    draft = drafts.get(draft_id)
    if draft is None:
        return {"allowed": False, "reasons": [f"No draft {draft_id} on the record."]}
    lint_errors = check_record(record, rules, preferences)
    if lint_errors:
        reasons.append(f"Lint failed ({len(lint_errors)} issue(s)). A failing draft never sends: " + "; ".join(lint_errors[:5]))
    if draft.get("channel") != "email":
        reasons.append("LinkedIn is copy-only. The bot never sends it.")
    if not gmail_connected:
        reasons.append("Gmail is not connected. Keep the draft for the rep.")
    mode = preferences["send"].get("mode")
    if mode not in {"manual", "auto"}:
        reasons.append("Send mode is not set. Show the rep the whole sequence and ask: approve each email, or send automatically.")
    picked = {row.get("id"): row for row in record.get("selected_contacts") or []}
    if (picked.get(draft.get("recipient_id")) or {}).get("selected_by") != "rep":
        reasons.append("the rep has not picked this recipient from the contact list.")
    queue = next((row for row in record.get("send_queue") or [] if row.get("draft_id") == draft_id), None)
    account = record.get("account") or {}
    if not queue or queue.get("to_supplied_by") != "rep" or not queue.get("to"):
        reasons.append("No recipient address from the rep. Ask her to paste it. Never look one up or construct it.")
    elif not _domain_ok(queue["to"], account):
        reasons.append(f"Recipient address domain does not match {account.get('domain')} or a listed alias.")
    if mode == "manual":
        if not queue or queue.get("approved_by") != "rep":
            reasons.append("Manual mode: the rep has not approved this email.")
        elif queue.get("approved_hash") != draft_hash(draft):
            reasons.append("Manual mode: the draft changed after the rep approved it. Ask again.")
    if any(row.get("draft_id") == draft_id and row.get("account") == account_slug for row in (sent_log or {}).get("sends") or []):
        reasons.append("Already sent. Never send the same draft twice.")
    thread = _thread(track_state, account_slug, draft.get("recipient_id"))
    step = _draft_step(draft, preferences["sequence"])
    if draft.get("channel") == "email" and not any(
        row["step"] == step and row["channel"] == "email" and row["kind"] == draft.get("kind")
        for row in preferences["sequence"]
    ):
        reasons.append("This email is not a step in the saved sequence.")
    if draft.get("kind") == "follow_up":
        if not thread or not thread.get("thread_id"):
            reasons.append("A follow-up needs the opening email sent first (no thread on track-state).")
        else:
            if thread.get("status") in STOPPED:
                reasons.append(f"Sequence is {thread.get('status')}. No more steps go out.")
            due = (thread.get("due") or {}).get(step)
            if due and str(today) < str(due):
                reasons.append(f"{step} is not due until {due}.")
    elif thread and thread.get("status") in STOPPED:
        reasons.append(f"Sequence is {thread.get('status')}. No more steps go out.")
    return {"allowed": not reasons, "reasons": reasons, "mode": mode, "draft_hash": draft_hash(draft)}


def record_sent(record, draft_id, *, track_state, sent_log, account_slug, message_id, thread_id, sent_at, preferences):
    """Log a send that the Gmail tool confirmed, and make the account a Tracked Account."""
    from datetime import timedelta

    preferences = merged(preferences)
    draft = next(row for row in record.get("drafts") or [] if row.get("id") == draft_id)
    sequence = preferences["sequence"]
    step = _draft_step(draft, sequence)
    queue = next((row for row in record.get("send_queue") or [] if row.get("draft_id") == draft_id), {})
    sent_log = dict(sent_log or {})
    sent_log.setdefault("sends", [])
    sent_log["sends"].append({
        "account": account_slug, "draft_id": draft_id, "contact_id": draft.get("recipient_id"),
        "step": step, "to": queue.get("to"), "sent_at": sent_at,
        "gmail_message_id": message_id, "gmail_thread_id": thread_id, "draft_hash": draft_hash(draft),
        "mode": preferences["send"].get("mode"),
    })
    track_state = dict(track_state or {})
    tracked = track_state.setdefault("tracked_accounts", {})
    entry = tracked.setdefault(account_slug, {"reason": "email_sent", "since": str(sent_at)[:10], "threads": []})
    thread = next((t for t in entry["threads"] if t.get("contact_id") == draft.get("recipient_id")), None)
    if thread is None:
        start = date.fromisoformat(str(sent_at)[:10])
        opening_day = opening_step(sequence).get("day", 0)
        thread = {
            "contact_id": draft.get("recipient_id"), "thread_id": thread_id, "status": "active",
            "steps_sent": [], "last_checked": None,
            "due": {row["step"]: (start + timedelta(days=row["day"] - opening_day)).isoformat()
                    for row in sequence},
        }
        entry["threads"].append(thread)
    thread["steps_sent"].append(step)
    remaining = [row["step"] for row in sequence
                 if row.get("channel") == "email" and row["step"] not in thread["steps_sent"]]
    if not remaining:
        thread["status"] = "completed"
    return track_state, sent_log


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("record")
    ap.add_argument("--draft", required=True)
    ap.add_argument("--gmail-connected", action="store_true")
    ap.add_argument("--today", default=date.today().isoformat())
    ap.add_argument("--record-sent", action="store_true")
    ap.add_argument("--message-id")
    ap.add_argument("--thread-id")
    ap.add_argument("--sent-at")
    ap.add_argument("--state", default=str(ROOT / "state"))
    args = ap.parse_args(argv)
    state = Path(args.state)
    record = load(args.record)
    slug = Path(args.record).stem
    rules = load(state / "rules.yml").get("rules") or []
    preferences = load(state / "preferences.yml")
    track_state = load(state / "track-state.yml")
    sent_log = load(state / "sent-log.yml")
    if args.record_sent:
        if not (args.message_id and args.thread_id):
            print("Record a send only with the Gmail message id and thread id the send tool returned.")
            return 2
        track_state, sent_log = record_sent(
            record, args.draft, track_state=track_state, sent_log=sent_log, account_slug=slug,
            message_id=args.message_id, thread_id=args.thread_id, sent_at=args.sent_at or args.today,
            preferences=preferences,
        )
        (state / "track-state.yml").write_text(yaml.safe_dump(track_state, sort_keys=False, allow_unicode=True), encoding="utf-8")
        (state / "sent-log.yml").write_text(yaml.safe_dump(sent_log, sort_keys=False, allow_unicode=True), encoding="utf-8")
        print(f"Logged {args.draft} as sent. {slug} is a Tracked Account.")
        return 0
    result = send_gate(record, args.draft, rules=rules, preferences=preferences, gmail_connected=args.gmail_connected,
                       track_state=track_state, sent_log=sent_log, today=args.today, account_slug=slug)
    if result["allowed"]:
        print(f"ALLOWED: {args.draft} may be sent (mode {result['mode']}, hash {result['draft_hash']}).")
        return 0
    print(f"BLOCKED: {args.draft} must not be sent.")
    if result.get("draft_hash"):
        print(f"Draft hash: {result['draft_hash']}")
    for reason in result["reasons"]:
        print(f"- {reason}")
    return 1


if __name__ == "__main__":
    sys.exit(main())
