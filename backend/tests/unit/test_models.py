from datetime import date

import pytest
from pydantic import ValidationError

from src.app.models import (
    ActionItem,
    ActionsRequest,
    AnalyzeRequest,
    AnalyzeResponse,
    Classification,
    ClassifyRequest,
    CatalogEntity,
    EntityMatch,
    NerRequest,
    ReplyDraft,
    ReplySuggestRequest,
    ReplySuggestResponse,
    Tone,
)

TAXONOMY = ["BILLING", "BUG", "FEATURE_REQUEST", "SCHEDULING", "SALES"]
ENTITIES = [
    {"id": "ACC-001", "name": "Acme Corp", "type": "Account"},
    {"id": "PROD-42", "name": "SignalDesk", "type": "Product"},
    {"id": "PERSON-7", "name": "Jane Doe", "type": "Person"},
]


def analyze_payload(**overrides):
    payload = {
        "emailText": "Hi Jane, can we book a demo for Acme next week?",
        "tone": "professional",
        "taxonomy": TAXONOMY,
        "entities": ENTITIES,
    }
    payload.update(overrides)
    return payload


# ---- Round-trip against README shapes --------------------------------------


def test_analyze_request_parses_readme_shape_and_serializes_aliases():
    req = AnalyzeRequest.model_validate(analyze_payload())

    assert req.email_text.startswith("Hi Jane")
    assert req.tone is Tone.PROFESSIONAL
    dumped = req.model_dump(mode="json")
    assert set(dumped) == {"emailText", "tone", "taxonomy", "entities"}
    assert dumped["entities"][0] == {"id": "ACC-001", "name": "Acme Corp", "type": "Account"}


def test_analyze_tone_is_required():
    payload = analyze_payload()
    del payload["tone"]
    with pytest.raises(ValidationError):
        AnalyzeRequest.model_validate(payload)


def test_email_text_is_preserved_untrimmed_for_ner_offsets():
    text = "   Leading spaces matter for offsets.\n"
    req = ActionsRequest.model_validate({"emailText": text})
    assert req.email_text == text


def test_analyze_response_has_exact_top_level_keys():
    resp = AnalyzeResponse.model_validate(
        {
            "classification": {"labels": ["SCHEDULING"], "scores": {"SCHEDULING": 0.9, "BUG": 0.1}},
            "entities": [{"match": "Acme", "id": "ACC-001", "type": "Account", "start": 15, "end": 19}],
            "actions": [
                {"actor": "Me", "action": "Propose demo", "when": "2025-09-25", "confidence": 0.82}
            ],
            "reply": {"tone": "professional", "text": "Hi Jane — thanks."},
        }
    )
    dumped = resp.model_dump(mode="json")
    assert set(dumped) == {"classification", "entities", "actions", "reply"}
    assert dumped["actions"][0]["when"] == "2025-09-25"
    assert dumped["entities"][0] == {"match": "Acme", "id": "ACC-001", "type": "Account", "start": 15, "end": 19}


def test_classification_serializes_without_wrapper():
    cls = Classification(labels=["BUG"], scores={"BUG": 0.7, "BILLING": 0.2})
    assert cls.model_dump(mode="json") == {"labels": ["BUG"], "scores": {"BUG": 0.7, "BILLING": 0.2}}


def test_reply_suggest_response_is_exactly_text():
    resp = ReplySuggestResponse(text="Thanks for the note.")
    assert resp.model_dump(mode="json") == {"text": "Thanks for the note."}


def test_reply_draft_has_tone_and_text():
    draft = ReplyDraft(tone=Tone.FRIENDLY, text="Hi!")
    assert draft.model_dump(mode="json") == {"tone": "friendly", "text": "Hi!"}


@pytest.mark.parametrize(
    ("model", "payload"),
    [
        (ClassifyRequest, {"emailText": "x", "taxonomy": TAXONOMY}),
        (NerRequest, {"emailText": "x", "entities": ENTITIES}),
        (ActionsRequest, {"emailText": "x"}),
        (ReplySuggestRequest, {"emailText": "x", "tone": "concise", "hints": ["bullets ok"]}),
    ],
)
def test_focused_requests_accept_readme_payloads(model, payload):
    model.model_validate(payload)


# ---- Unknown fields and required aliases -----------------------------------


@pytest.mark.parametrize(
    "model, payload",
    [
        (AnalyzeRequest, analyze_payload(extra=1)),
        (ClassifyRequest, {"emailText": "x", "taxonomy": TAXONOMY, "extra": 1}),
        (ActionsRequest, {"emailText": "x", "extra": 1}),
        (ReplySuggestResponse, {"text": "x", "extra": 1}),
        (EntityMatch, {"match": "A", "id": "1", "type": "T", "start": 0, "end": 1, "extra": 1}),
    ],
)
def test_unknown_fields_are_rejected(model, payload):
    with pytest.raises(ValidationError):
        model.model_validate(payload)


def test_missing_email_text_alias_is_rejected():
    with pytest.raises(ValidationError):
        ActionsRequest.model_validate({"email_body": "x"})


# ---- Email limits ----------------------------------------------------------


def test_email_text_at_max_length_is_accepted():
    ActionsRequest.model_validate({"emailText": "a" * 20_000})


@pytest.mark.parametrize("value", ["", "   \n\t  ", "a" * 20_001])
def test_email_text_rejects_blank_or_oversized(value):
    with pytest.raises(ValidationError):
        ActionsRequest.model_validate({"emailText": value})


# ---- Taxonomy --------------------------------------------------------------


def test_taxonomy_rejects_duplicate_labels():
    with pytest.raises(ValidationError, match="unique"):
        ClassifyRequest.model_validate({"emailText": "x", "taxonomy": ["BUG", "BUG"]})


@pytest.mark.parametrize("label", ["bug", "1BUG", "BUG-FIX", "", "A" * 65])
def test_taxonomy_rejects_invalid_label_format(label):
    with pytest.raises(ValidationError):
        ClassifyRequest.model_validate({"emailText": "x", "taxonomy": [label]})


def test_taxonomy_limit_is_fifty_labels():
    labels = [f"L{i:02d}" for i in range(50)]
    ClassifyRequest.model_validate({"emailText": "x", "taxonomy": labels})
    with pytest.raises(ValidationError):
        ClassifyRequest.model_validate({"emailText": "x", "taxonomy": labels + ["EXTRA"]})


def test_taxonomy_must_not_be_empty():
    with pytest.raises(ValidationError):
        ClassifyRequest.model_validate({"emailText": "x", "taxonomy": []})


# ---- Entities --------------------------------------------------------------


def test_entities_reject_duplicate_names_case_insensitively():
    entities = [
        {"id": "A-1", "name": "Acme Corp", "type": "Account"},
        {"id": "A-2", "name": "ACME CORP", "type": "Account"},
    ]
    with pytest.raises(ValidationError, match="unique"):
        NerRequest.model_validate({"emailText": "x", "entities": entities})


def test_entities_limit_is_one_thousand():
    entities = [{"id": f"E{i}", "name": f"Name {i}", "type": "T"} for i in range(1_000)]
    NerRequest.model_validate({"emailText": "x", "entities": entities})
    too_many = entities + [{"id": "E-x", "name": "Extra", "type": "T"}]
    with pytest.raises(ValidationError):
        NerRequest.model_validate({"emailText": "x", "entities": too_many})


def test_entity_name_must_not_have_surrounding_whitespace():
    with pytest.raises(ValidationError):
        CatalogEntity.model_validate({"id": "A-1", "name": " Acme ", "type": "Account"})


def test_entity_type_is_exposed_as_type():
    entity = CatalogEntity.model_validate({"id": "A-1", "name": "Acme", "type": "Account"})
    assert entity.entity_type == "Account"
    assert entity.model_dump(mode="json") == {"id": "A-1", "name": "Acme", "type": "Account"}


# ---- Entity matches (spans) ------------------------------------------------


def test_entity_match_is_half_open_span():
    match = EntityMatch.model_validate({"match": "Acme", "id": "ACC-001", "type": "Account", "start": 15, "end": 19})
    assert match.end - match.start == len(match.match)


@pytest.mark.parametrize(("start", "end"), [(5, 5), (5, 4), (-1, 3)])
def test_entity_match_rejects_invalid_spans(start, end):
    with pytest.raises(ValidationError):
        EntityMatch.model_validate({"match": "A", "id": "1", "type": "T", "start": start, "end": end})


# ---- Classification --------------------------------------------------------


def test_classification_rejects_selected_label_without_score():
    with pytest.raises(ValidationError, match="score"):
        Classification.model_validate({"labels": ["BUG"], "scores": {"SALES": 0.9}})


def test_classification_rejects_duplicate_selected_labels():
    with pytest.raises(ValidationError, match="unique"):
        Classification.model_validate({"labels": ["BUG", "BUG"], "scores": {"BUG": 0.9}})


@pytest.mark.parametrize("score", [-0.01, 1.01, float("nan"), float("inf")])
def test_classification_scores_must_be_finite_unit_interval(score):
    with pytest.raises(ValidationError):
        Classification.model_validate({"labels": [], "scores": {"BUG": score}})


def test_classification_accepts_empty_selection():
    cls = Classification.model_validate({"labels": [], "scores": {"BUG": 0.1}})
    assert cls.labels == []


# ---- Action items ----------------------------------------------------------


def test_action_item_allows_null_when():
    item = ActionItem.model_validate({"actor": "Me", "action": "Reply", "when": None, "confidence": 0.5})
    assert item.when is None
    assert item.model_dump(mode="json")["when"] is None


def test_action_item_when_serializes_as_iso_date():
    item = ActionItem.model_validate({"actor": "Me", "action": "Demo", "when": "2026-11-09", "confidence": 0.8})
    assert item.when == date(2026, 11, 9)
    assert item.model_dump(mode="json")["when"] == "2026-11-09"


def test_action_item_rejects_impossible_date():
    with pytest.raises(ValidationError):
        ActionItem.model_validate({"actor": "Me", "action": "Demo", "when": "2026-02-30", "confidence": 0.8})


@pytest.mark.parametrize("confidence", [-0.1, 1.5, float("nan")])
def test_action_item_confidence_bounds(confidence):
    with pytest.raises(ValidationError):
        ActionItem.model_validate({"actor": "Me", "action": "Demo", "when": None, "confidence": confidence})


def test_action_item_actor_length_limit():
    ActionItem.model_validate({"actor": "a" * 100, "action": "x", "when": None, "confidence": 0.1})
    with pytest.raises(ValidationError):
        ActionItem.model_validate({"actor": "a" * 101, "action": "x", "when": None, "confidence": 0.1})


def test_analyze_response_limits_actions_to_twenty():
    action = {"actor": "Me", "action": "x", "when": None, "confidence": 0.1}
    base = {
        "classification": {"labels": [], "scores": {}},
        "entities": [],
        "reply": {"tone": "concise", "text": "ok"},
    }
    AnalyzeResponse.model_validate({**base, "actions": [action] * 20})
    with pytest.raises(ValidationError):
        AnalyzeResponse.model_validate({**base, "actions": [action] * 21})


# ---- Reply -----------------------------------------------------------------


@pytest.mark.parametrize("tone", ["casual", "Professional", ""])
def test_tone_rejects_values_outside_enum(tone):
    with pytest.raises(ValidationError):
        ReplySuggestRequest.model_validate({"emailText": "x", "tone": tone})


def test_reply_suggest_tone_is_required():
    with pytest.raises(ValidationError):
        ReplySuggestRequest.model_validate({"emailText": "x"})


def test_reply_suggest_hints_default_to_empty_list():
    req = ReplySuggestRequest.model_validate({"emailText": "x", "tone": "friendly"})
    assert req.hints == []


def test_reply_suggest_default_hints_are_not_shared_between_instances():
    first = ReplySuggestRequest.model_validate({"emailText": "x", "tone": "friendly"})
    second = ReplySuggestRequest.model_validate({"emailText": "y", "tone": "concise"})
    first.hints.append("only for first")
    assert second.hints == []
    assert first.hints is not second.hints


def test_reply_suggest_hint_limits():
    ok_hints = ["h"] * 10
    ReplySuggestRequest.model_validate({"emailText": "x", "tone": "friendly", "hints": ok_hints})
    with pytest.raises(ValidationError):
        ReplySuggestRequest.model_validate({"emailText": "x", "tone": "friendly", "hints": ["h"] * 11})
    with pytest.raises(ValidationError):
        ReplySuggestRequest.model_validate({"emailText": "x", "tone": "friendly", "hints": ["h" * 201]})


def test_reply_text_length_limit():
    ReplyDraft(tone=Tone.CONCISE, text="a" * 4_000)
    with pytest.raises(ValidationError):
        ReplyDraft(tone=Tone.CONCISE, text="a" * 4_001)
    with pytest.raises(ValidationError):
        ReplySuggestResponse(text="   ")
