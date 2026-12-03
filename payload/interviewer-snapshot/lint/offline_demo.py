"""Print a synthetic Airwallex preview and approval-choice walkthrough."""

import hashlib
import json
from pathlib import Path

from .approval import (
    APPROVAL_BUTTON_LABEL,
    LEAVE_UNSENT_BUTTON_LABEL,
    preview_choice_action,
    preview_question,
)

ROOT = Path(__file__).resolve().parent.parent
FIXTURE = ROOT / "examples" / "synthetic-airwallex-run.json"


def copy_hash(copy):
    canonical = json.dumps(copy, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_preview(item):
    digest = copy_hash(item["copy"])
    question = preview_question(item["event_id"], digest)
    event_id = item["event_id"]
    return {
        "revision": item["revision"],
        "copy": item["copy"],
        "copy_hash": digest,
        "approval_question": question,
        "decision_checks": {
            "decline": preview_choice_action(
                LEAVE_UNSENT_BUTTON_LABEL,
                question_event_id=event_id,
                preview_event_id=event_id,
            ),
            "dismissal": preview_choice_action(
                None,
                question_event_id=None,
                preview_event_id=event_id,
            ),
            "unlinked_typed_approval": preview_choice_action(
                APPROVAL_BUTTON_LABEL,
                question_event_id=None,
                preview_event_id=event_id,
            ),
            "selected_bound_approval": preview_choice_action(
                APPROVAL_BUTTON_LABEL,
                question_event_id=event_id,
                preview_event_id=event_id,
            ),
        },
    }


def run():
    fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
    return {
        "mode": "synthetic offline preview only",
        "connector": "not configured or invoked",
        "send_attempted": False,
        "previews": [build_preview(item) for item in fixture["previews"]],
    }


def main():
    print(json.dumps(run(), indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
