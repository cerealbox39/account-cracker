"""Shared intent parser for direct email-send approval replies."""
import sys


APPROVAL_BUTTON_LABEL = "Approve and send"
LEAVE_UNSENT_BUTTON_LABEL = "Leave it unsent"
PREVIEW_BUTTON_CHOICES = (APPROVAL_BUTTON_LABEL, LEAVE_UNSENT_BUTTON_LABEL)
_APPROVAL_INTENTS = frozenset({
    "approve",
    "approved",
    "i approve",
    APPROVAL_BUTTON_LABEL.casefold(),
    "please approve and send",
    "send it",
    "please send it",
    "yes, send it",
    "looks good",
    "looks good, send it",
    "looks good and send it",
    "looks good, please send it",
    "okay, looks good",
    "ok, looks good",
    "okay, send it",
    "ok, send it",
    "send email",
    "i approve this exact email for one automated send",
})


def preview_question(preview_event_id, copy_hash):
    if not isinstance(preview_event_id, str) or not preview_event_id.strip():
        raise ValueError("A preview event id is required.")
    if not isinstance(copy_hash, str) or not copy_hash.strip():
        raise ValueError("An exact preview copy hash is required.")
    return {
        "question": "Do you want to send this exact email?",
        "choices": list(PREVIEW_BUTTON_CHOICES),
        "preview_event_id": preview_event_id,
        "copy_hash": copy_hash,
    }


def preview_choice_action(answer, *, question_event_id, preview_event_id):
    if not question_event_id or question_event_id != preview_event_id:
        return None
    if answer == APPROVAL_BUTTON_LABEL:
        return "approve"
    if answer == LEAVE_UNSENT_BUTTON_LABEL:
        return "decline"
    return None


def approval_intent(text):
    if not isinstance(text, str):
        return False
    normalized = " ".join(text.split()).casefold().rstrip(".!").strip()
    return normalized in _APPROVAL_INTENTS


def main():
    approved = approval_intent(sys.stdin.read())
    print(f"APPROVAL INTENT: {'yes' if approved else 'no'}")
    return 0 if approved else 1


if __name__ == "__main__":
    raise SystemExit(main())
