from lint.approval import (
    APPROVAL_BUTTON_LABEL,
    LEAVE_UNSENT_BUTTON_LABEL,
    PREVIEW_BUTTON_CHOICES,
    approval_intent,
    preview_choice_action,
    preview_question,
)


def test_new_and_revised_previews_each_offer_both_exact_choices():
    for event_id, digest in (("preview-new", "hash-new"), ("preview-revised", "hash-revised")):
        question = preview_question(event_id, digest)
        assert question["choices"] == ["Approve and send", "Leave it unsent"]
        assert question["preview_event_id"] == event_id
        assert question["copy_hash"] == digest


def test_declining_or_dismissing_preview_never_approves():
    assert preview_choice_action(
        LEAVE_UNSENT_BUTTON_LABEL,
        question_event_id="preview-1",
        preview_event_id="preview-1",
    ) == "decline"
    assert preview_choice_action(
        None,
        question_event_id=None,
        preview_event_id="preview-1",
    ) is None


def test_unlinked_typed_approval_is_not_authorization():
    assert approval_intent("approve")
    assert preview_choice_action(
        "approve",
        question_event_id=None,
        preview_event_id="preview-1",
    ) is None


def test_wrong_preview_or_non_button_answer_never_approves():
    assert preview_choice_action(
        APPROVAL_BUTTON_LABEL,
        question_event_id="stale-preview",
        preview_event_id="current-preview",
    ) is None
    assert preview_choice_action(
        "Looks good",
        question_event_id="current-preview",
        preview_event_id="current-preview",
    ) is None


def test_only_selected_bound_approval_can_reach_send_authorization():
    assert preview_choice_action(
        APPROVAL_BUTTON_LABEL,
        question_event_id="current-preview",
        preview_event_id="current-preview",
    ) == "approve"


def test_preview_question_requires_exact_event_and_copy_binding():
    try:
        preview_question("", "hash")
    except ValueError as error:
        assert "preview event id" in str(error)
    else:
        raise AssertionError("missing preview event id was accepted")
    try:
        preview_question("preview-1", "")
    except ValueError as error:
        assert "copy hash" in str(error)
    else:
        raise AssertionError("missing preview copy hash was accepted")
