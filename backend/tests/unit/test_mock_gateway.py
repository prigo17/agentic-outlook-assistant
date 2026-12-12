"""Tests for the deterministic mock LLM gateway."""

from __future__ import annotations

import re

import pytest

from src.app.models import ACTIONS_MAX, Tone
from src.app.services.llm.mock import MockLLMGateway

TAXONOMY = ["BILLING", "BUG", "FEATURE_REQUEST", "SCHEDULING", "SALES"]
ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
PROMISE_PHRASES = (
    "guarantee",
    "i will send",
    "we will send",
    "i have already",
    "i've already",
    "definitely",
    "refund",
    "by tomorrow",
)


@pytest.fixture
def gateway() -> MockLLMGateway:
    return MockLLMGateway()


SCHEDULING_SALES_EMAIL = (
    "Hi team, could we schedule a demo next week? "
    "Also please send pricing and a quote for 50 seats."
)


@pytest.mark.asyncio
async def test_classify_returns_exactly_one_score_per_taxonomy_label(gateway: MockLLMGateway) -> None:
    draft = await gateway.classify(SCHEDULING_SALES_EMAIL, TAXONOMY)

    assert list(draft.scores) == TAXONOMY
    assert all(0.0 <= score <= 1.0 for score in draft.scores.values())


@pytest.mark.asyncio
async def test_classify_scores_scheduling_and_sales_above_threshold(gateway: MockLLMGateway) -> None:
    draft = await gateway.classify(SCHEDULING_SALES_EMAIL, TAXONOMY)

    assert draft.scores["SCHEDULING"] >= 0.5
    assert draft.scores["SALES"] >= 0.5
    assert draft.scores["BILLING"] < 0.5


@pytest.mark.asyncio
async def test_classify_flags_bug_reports(gateway: MockLLMGateway) -> None:
    draft = await gateway.classify("The export crashes and shows an error every time.", TAXONOMY)

    assert draft.scores["BUG"] >= 0.5
    assert draft.scores["SALES"] < 0.5


@pytest.mark.asyncio
async def test_classify_scores_unknown_label_from_its_own_words(gateway: MockLLMGateway) -> None:
    draft = await gateway.classify("Our support team has not replied for a week.", ["SUPPORT", "SALES"])

    assert draft.scores["SUPPORT"] >= 0.5
    assert draft.scores["SALES"] < 0.5


@pytest.mark.asyncio
async def test_classify_collapses_duplicate_taxonomy_labels(gateway: MockLLMGateway) -> None:
    draft = await gateway.classify("invoice please", ["BILLING", "BILLING", "SALES"])

    assert list(draft.scores) == ["BILLING", "SALES"]


@pytest.mark.asyncio
async def test_classify_is_deterministic(gateway: MockLLMGateway) -> None:
    first = await gateway.classify(SCHEDULING_SALES_EMAIL, TAXONOMY)
    second = await gateway.classify(SCHEDULING_SALES_EMAIL, TAXONOMY)

    assert first == second


@pytest.mark.asyncio
async def test_extract_actions_returns_raw_relative_phrase_not_a_date(gateway: MockLLMGateway) -> None:
    email = "Hi Jane,\n\nCan you send the revised SOW by next Tuesday?\n\nThanks"

    actions = await gateway.extract_actions(email)

    assert len(actions) == 1
    assert actions[0].actor == "Me"
    assert actions[0].when_text == "next Tuesday"
    assert ISO_DATE.search(actions[0].when_text or "") is None
    assert 0.0 <= actions[0].confidence <= 1.0


@pytest.mark.asyncio
async def test_extract_actions_attributes_sender_commitments(gateway: MockLLMGateway) -> None:
    actions = await gateway.extract_actions("I'll review the logs tomorrow. Thanks for your patience.")

    assert len(actions) == 1
    assert actions[0].actor == "Sender"
    assert actions[0].when_text == "tomorrow"


@pytest.mark.asyncio
async def test_extract_actions_uses_null_when_no_time_phrase(gateway: MockLLMGateway) -> None:
    actions = await gateway.extract_actions("Please confirm the attendee list.")

    assert len(actions) == 1
    assert actions[0].when_text is None


@pytest.mark.asyncio
async def test_extract_actions_skips_greetings_and_small_talk(gateway: MockLLMGateway) -> None:
    actions = await gateway.extract_actions("Hi Sam, hope you had a good weekend. Cheers.")

    assert actions == []


@pytest.mark.asyncio
async def test_extract_actions_when_text_is_a_substring_of_the_email(gateway: MockLLMGateway) -> None:
    email = "Could you call the client this Friday? I will prepare the deck in the meantime."

    actions = await gateway.extract_actions(email)

    assert actions
    for action in actions:
        if action.when_text is not None:
            assert action.when_text in email


@pytest.mark.asyncio
async def test_extract_actions_is_capped_at_the_action_limit(gateway: MockLLMGateway) -> None:
    email = " ".join(f"Please send report {index}." for index in range(ACTIONS_MAX + 10))

    actions = await gateway.extract_actions(email)

    assert len(actions) == ACTIONS_MAX


@pytest.mark.asyncio
async def test_draft_reply_is_tone_aware(gateway: MockLLMGateway) -> None:
    email = "Can we move the review to Thursday?"
    replies = {tone: await gateway.draft_reply(email, tone, []) for tone in Tone}

    assert len(set(replies.values())) == len(Tone)
    assert replies[Tone.CONCISE] != replies[Tone.PROFESSIONAL]
    assert len(replies[Tone.CONCISE]) < len(replies[Tone.PROFESSIONAL])
    assert "Kind regards" in replies[Tone.PROFESSIONAL]
    assert "Cheers" in replies[Tone.FRIENDLY]
    assert "understand" in replies[Tone.EMPATHETIC]


@pytest.mark.asyncio
async def test_draft_reply_includes_hints_as_points_to_cover(gateway: MockLLMGateway) -> None:
    reply = await gateway.draft_reply("Any update?", Tone.FRIENDLY, ["Budget is approved", "Next steps"])

    assert "Points to cover:" in reply
    assert "- Budget is approved" in reply
    assert "- Next steps" in reply


@pytest.mark.parametrize("tone", list(Tone))
@pytest.mark.asyncio
async def test_draft_reply_avoids_overpromising(gateway: MockLLMGateway, tone: Tone) -> None:
    reply = (await gateway.draft_reply(SCHEDULING_SALES_EMAIL, tone, [])).lower()

    assert not any(phrase in reply for phrase in PROMISE_PHRASES)


@pytest.mark.asyncio
async def test_combined_output_matches_focused_operations(gateway: MockLLMGateway) -> None:
    email = "Can you send the SOW by next Tuesday? Also, could we book a call?"

    combined = await gateway.extract_actions_and_reply(email, Tone.PROFESSIONAL)

    assert combined.actions == await gateway.extract_actions(email)
    assert combined.reply_text == await gateway.draft_reply(email, Tone.PROFESSIONAL, [])


@pytest.mark.asyncio
async def test_hard_wrapped_request_stays_one_action(gateway: MockLLMGateway) -> None:
    email = "Can you send the Acme renewal paperwork to\nMark Lee by Friday?"

    actions = await gateway.extract_actions(email)

    assert len(actions) == 1
    assert "Acme" in actions[0].action
    assert "Mark Lee" in actions[0].action
    assert actions[0].action == "Can you send the Acme renewal paperwork to Mark Lee by Friday?"


@pytest.mark.asyncio
async def test_greeting_line_is_not_joined_to_the_request(gateway: MockLLMGateway) -> None:
    email = "Hi Jane,\nCan you send the SOW by Friday?\nThanks"

    actions = await gateway.extract_actions(email)

    assert len(actions) == 1
    assert actions[0].action == "Can you send the SOW by Friday?"
    assert actions[0].actor == "Me"


@pytest.mark.asyncio
async def test_separate_bullet_items_remain_separate_actions(gateway: MockLLMGateway) -> None:
    email = "Action items:\n- Send the SOW by next Tuesday\n- Book the call for Friday"

    actions = await gateway.extract_actions(email)

    assert [action.action for action in actions] == [
        "Send the SOW by next Tuesday",
        "Book the call for Friday",
    ]
    assert [action.when_text for action in actions] == ["next Tuesday", "Friday"]


@pytest.mark.asyncio
async def test_wrapped_bullet_item_is_one_action(gateway: MockLLMGateway) -> None:
    email = "- Send the SOW by next Tuesday\n  and copy finance\n- Book the call"

    actions = await gateway.extract_actions(email)

    assert len(actions) == 2
    assert actions[0].action == "Send the SOW by next Tuesday and copy finance"


@pytest.mark.asyncio
async def test_blank_line_separates_paragraph_actions(gateway: MockLLMGateway) -> None:
    actions = await gateway.extract_actions("Can you send A.\n\nI'll review B tomorrow.")

    assert [action.actor for action in actions] == ["Me", "Sender"]
    assert actions[1].when_text == "tomorrow"


@pytest.mark.asyncio
async def test_sentence_punctuation_splits_wrapped_text(gateway: MockLLMGateway) -> None:
    actions = await gateway.extract_actions("Please confirm the list.\nI will prepare the deck")

    assert [action.action for action in actions] == ["Please confirm the list.", "I will prepare the deck"]


@pytest.mark.asyncio
async def test_relative_date_is_extracted_across_a_hard_wrap(gateway: MockLLMGateway) -> None:
    actions = await gateway.extract_actions("Can you send the revised SOW by\nnext Tuesday?")

    assert len(actions) == 1
    assert actions[0].when_text == "next Tuesday"
    assert ISO_DATE.search(actions[0].when_text or "") is None


@pytest.mark.asyncio
async def test_action_extraction_is_deterministic_for_wrapped_text(gateway: MockLLMGateway) -> None:
    email = "Hi Jane,\nCan you send the Acme renewal paperwork to\nMark Lee by Friday?\n- Book the call"

    first = await gateway.extract_actions(email)
    second = await gateway.extract_actions(email)

    assert first == second
