import sys
from io import StringIO
from pathlib import Path

import pytest

from lint.approval import APPROVAL_BUTTON_LABEL, approval_intent, main


ROOT = Path(__file__).resolve().parents[1]
APPROVAL_INSTRUCTIONS = (
    ROOT / "BOT_PROMPT.md",
    ROOT / "skills" / "draft-outreach" / "SKILL.md",
    ROOT / "skills" / "track-accounts" / "SKILL.md",
    ROOT / "routines" / "reply-and-sequence-watch.md",
    ROOT / "skills" / "airwallex-demo" / "SKILL.md",
)


@pytest.mark.parametrize("text", [
    "approve",
    "Approved.",
    "I approve",
    "Approve and send",
    "send it",
    "Please send it",
    "Yes, send it",
    "looks good",
    "Looks good!",
    "looks good, send it",
    "looks good and send it",
    "okay, looks good",
    "send email",
    "I approve this exact email for one automated send",
])
def test_clear_direct_affirmatives_are_recognized(text):
    assert approval_intent(text)


@pytest.mark.parametrize("text", [
    None,
    "",
    "yes",
    "approve?",
    "Do not send it",
    "send it if it looks good",
    "I approve this email if you think it is ready",
    "looks good, but change the opening",
    "I approve the other draft",
    "The rule should accept 'approve' or 'looks good'.",
    '"Approve and send"',
    "For content review, looks good.",
    "Once I review it, send it",
])
def test_discussion_quotes_conditions_and_feedback_are_not_approval(text):
    assert not approval_intent(text)


@pytest.mark.parametrize("text, expected, status", [
    ("approve", "APPROVAL INTENT: yes", 0),
    ("The rule should accept 'approve'.", "APPROVAL INTENT: no", 1),
])
def test_cli_classifies_text_without_sending(monkeypatch, capsys, text, expected, status):
    monkeypatch.setattr(sys, "stdin", StringIO(text))
    assert main() == status
    assert capsys.readouterr().out.strip() == expected


def test_live_and_demo_instructions_share_the_button_and_context_rules():
    for path in APPROVAL_INSTRUCTIONS:
        text = path.read_text(encoding="utf-8").casefold()
        assert APPROVAL_BUTTON_LABEL.casefold() in text
        assert "lint.approval" in text
        assert "approve" in text
        assert "send it" in text
        assert "looks good" in text
        assert "latest exact" in text
        assert "every new or revised" in text
        assert "quoted" in text
        assert "content review" in text
