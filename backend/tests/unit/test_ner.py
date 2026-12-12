"""Unit tests for deterministic, catalog-constrained NER."""

from __future__ import annotations

import re

from src.app.models import MATCH_MAX_CHARS, CatalogEntity
from src.app.services.ner import find_entities


def _entity(entity_id: str, name: str, entity_type: str = "Account") -> CatalogEntity:
    return CatalogEntity(id=entity_id, name=name, type=entity_type)


def _spans(text: str, entities: list[CatalogEntity]) -> list[tuple[str, str, int, int]]:
    return [(m.id, m.match, m.start, m.end) for m in find_entities(text, entities)]


def test_empty_catalog_returns_empty_list() -> None:
    assert find_entities("Acme Corp sent an invoice.", []) == []


def test_empty_email_returns_empty_list() -> None:
    assert find_entities("", [_entity("ACC-001", "Acme")]) == []


def test_no_catalog_names_in_text_returns_empty_list() -> None:
    assert find_entities("Nothing relevant here.", [_entity("ACC-001", "Acme")]) == []


def test_returns_exact_half_open_offsets_into_original_email() -> None:
    text = "Hi team, Acme Corp renewed."
    matches = find_entities(text, [_entity("ACC-001", "Acme Corp")])

    assert len(matches) == 1
    match = matches[0]
    assert (match.start, match.end) == (9, 18)
    assert text[match.start : match.end] == match.match == "Acme Corp"


def test_preserves_original_casing_of_matched_text() -> None:
    text = "ACME CORP and acme corp and Acme Corp."
    matches = find_entities(text, [_entity("ACC-001", "Acme Corp")])

    assert [m.match for m in matches] == ["ACME CORP", "acme corp", "Acme Corp"]
    assert all(text[m.start : m.end] == m.match for m in matches)


def test_returns_id_type_and_match_fields() -> None:
    matches = find_entities("Ping SignalDesk.", [_entity("PROD-42", "SignalDesk", "Product")])

    assert len(matches) == 1
    assert matches[0].id == "PROD-42"
    assert matches[0].entity_type == "Product"
    assert matches[0].match == "SignalDesk"


def test_matches_repeated_occurrences_in_text_order() -> None:
    text = "Acme called. Then Acme emailed, and acme replied."
    matches = find_entities(text, [_entity("ACC-001", "Acme")])
    expected_starts = [found.start() for found in re.finditer(r"acme", text, re.IGNORECASE)]

    assert [m.start for m in matches] == expected_starts
    assert [m.match for m in matches] == ["Acme", "Acme", "acme"]
    assert all(text[m.start : m.end] == m.match for m in matches)


def test_word_boundary_prevents_match_inside_larger_word() -> None:
    text = "Acmeology and Reacme and Acme2 are not Acme."
    matches = find_entities(text, [_entity("ACC-001", "Acme")])

    assert [m.match for m in matches] == ["Acme"]
    assert text[matches[0].start : matches[0].end] == "Acme"
    assert matches[0].start == text.rindex("Acme")


def test_word_boundary_allows_punctuation_around_match() -> None:
    text = "(Acme), Acme. Acme's invoice."
    matches = find_entities(text, [_entity("ACC-001", "Acme")])

    assert [m.match for m in matches] == ["Acme", "Acme", "Acme"]


def test_multi_word_name_matches_across_whitespace_variants() -> None:
    text = "Jane\nDoe and Jane   Doe."
    matches = find_entities(text, [_entity("PERSON-7", "Jane Doe", "Person")])

    assert [m.match for m in matches] == ["Jane\nDoe", "Jane   Doe"]


def test_excessive_whitespace_between_tokens_is_ignored_without_error() -> None:
    # The full-name span would exceed MATCH_MAX_CHARS, so it must be dropped, not raised.
    gap = " " * (MATCH_MAX_CHARS + 10)
    text = f"Jane{gap}Doe"
    matches = find_entities(text, [_entity("PERSON-7", "Jane Doe", "Person")])

    assert all(len(m.match) <= MATCH_MAX_CHARS for m in matches)
    assert all(m.match != text for m in matches)
    # Only the leading-token alias remains valid.
    assert [(m.id, m.match, m.start, m.end) for m in matches] == [("PERSON-7", "Jane", 0, 4)]


def test_full_multi_word_name_match_has_exact_span() -> None:
    text = "Call Jane Doe tomorrow."
    matches = find_entities(text, [_entity("PERSON-7", "Jane Doe", "Person")])

    assert _spans(text, [_entity("PERSON-7", "Jane Doe", "Person")]) == [
        ("PERSON-7", "Jane Doe", 5, 13)
    ]
    assert matches[0].match == "Jane Doe"


# ---- Fuzzy and near matches must not match ---------------------------------


def test_near_and_fuzzy_names_do_not_match() -> None:
    # The catalog names have no standalone leading-token alias in these texts
    # ("Acme" and "John" are never whole words here), so only exact names could match.
    catalog = [_entity("ACC-001", "Acme Corp"), _entity("PERSON-7", "John Doe", "Person")]
    text = "Acmee Corp, Acmecorp, Ac me Corp, AcmeCorp, Jon Doe, Jhon Doe, Johnn Doe, Johndoe."

    assert find_entities(text, catalog) == []


def test_near_names_of_single_word_entity_do_not_match() -> None:
    catalog = [_entity("PROD-42", "SignalDesk", "Product")]
    text = "SignalDesc, Signal Desk, SignalDeskk, Signaldsk, SigналDesk."

    assert find_entities(text, catalog) == []


def test_single_character_typo_in_single_word_name_does_not_match() -> None:
    assert find_entities("Ask Signaldsk.", [_entity("PROD-42", "SignalDesk", "Product")]) == []


def test_partial_token_of_multi_word_name_does_not_match_without_alias() -> None:
    # "Jan" is not the leading token "Jane", so it cannot match.
    assert find_entities("Jan Doe", [_entity("PERSON-7", "Jane Doe", "Person")]) == []


# ---- Leading-token aliases ---------------------------------------------------


def test_unique_leading_token_alias_matches_multi_word_name() -> None:
    text = "Jane said hi. Thanks, Jane!"
    matches = find_entities(text, [_entity("PERSON-7", "Jane Doe", "Person")])

    assert [(m.id, m.match) for m in matches] == [("PERSON-7", "Jane"), ("PERSON-7", "Jane")]


def test_common_leading_word_does_not_become_an_alias() -> None:
    text = "The report says the customer is The Sharks."
    matches = find_entities(text, [_entity("ACC-010", "The Sharks")])

    start = text.index("The Sharks")
    assert [(m.id, m.match, m.start, m.end) for m in matches] == [
        ("ACC-010", "The Sharks", start, start + len("The Sharks"))
    ]


def test_alias_is_not_created_when_leading_token_is_shared_by_another_name() -> None:
    catalog = [_entity("PERSON-7", "Jane Doe", "Person"), _entity("PERSON-8", "Jane Smith", "Person")]

    assert find_entities("Jane emailed.", catalog) == []


def test_alias_is_not_created_when_leading_token_is_a_single_word_full_name() -> None:
    catalog = [_entity("PERSON-7", "Jane Doe", "Person"), _entity("ACC-009", "Jane", "Account")]
    text = "Jane emailed."

    matches = find_entities(text, catalog)

    assert [(m.id, m.match) for m in matches] == [("ACC-009", "Jane")]


def test_alias_conflict_check_is_case_insensitive() -> None:
    catalog = [_entity("PERSON-7", "Jane Doe", "Person"), _entity("ACC-009", "JANE", "Account")]

    assert [m.id for m in find_entities("jane wrote", catalog)] == ["ACC-009"]


def test_single_word_names_never_produce_aliases() -> None:
    # "Acme" has no tokens to alias; only its own full name can match.
    assert _spans("Acme Corp is here.", [_entity("ACC-001", "Acme")]) == [
        ("ACC-001", "Acme", 0, 4)
    ]


def test_alias_does_not_match_inside_larger_word() -> None:
    catalog = [_entity("PERSON-7", "Jane Doe", "Person")]

    assert find_entities("Janet and Majane", catalog) == []


# ---- Overlap and precedence --------------------------------------------------


def test_full_name_takes_precedence_over_overlapping_alias() -> None:
    # "Jane" is a valid alias for "Jane Doe"; the full name must win the span.
    text = "Jane Doe signed."
    matches = find_entities(text, [_entity("PERSON-7", "Jane Doe", "Person")])

    assert [(m.match, m.start, m.end) for m in matches] == [("Jane Doe", 0, 8)]


def test_full_name_beats_overlapping_shorter_full_name_and_alias() -> None:
    # "Jane" (alias of "Jane Doe") and "Doe" (full name) both overlap the full "Jane Doe".
    catalog = [_entity("PERSON-7", "Jane Doe", "Person"), _entity("PERSON-9", "Doe", "Person")]

    matches = find_entities("Jane Doe", catalog)

    assert [(m.id, m.match) for m in matches] == [("PERSON-7", "Jane Doe")]


def test_longer_span_wins_over_shorter_overlapping_full_name() -> None:
    catalog = [_entity("ACC-001", "Acme Corp"), _entity("ACC-002", "Acme Corp Holdings")]
    text = "Acme Corp Holdings signed."

    matches = find_entities(text, catalog)

    assert [(m.id, m.match, m.start, m.end) for m in matches] == [
        ("ACC-002", "Acme Corp Holdings", 0, len("Acme Corp Holdings"))
    ]


def test_overlapping_full_names_pick_longer_then_leave_no_overlap() -> None:
    # "Big Acme Corp" (full) overlaps "Acme Corp" (full) and the alias "Acme".
    catalog = [
        _entity("ACC-001", "Acme Corp"),
        _entity("ACC-002", "Big Acme Corp"),
    ]
    text = "Big Acme Corp here."

    matches = find_entities(text, catalog)

    assert [(m.id, m.match) for m in matches] == [("ACC-002", "Big Acme Corp")]


def test_alias_and_full_name_on_different_spans_both_returned_in_text_order() -> None:
    catalog = [_entity("ACC-001", "Acme Corp"), _entity("PERSON-7", "Jane Doe", "Person")]
    text = "Jane Doe asked Acme for a quote; Acme Corp replied."

    matches = find_entities(text, catalog)

    assert [(m.id, m.match) for m in matches] == [
        ("PERSON-7", "Jane Doe"),
        ("ACC-001", "Acme"),
        ("ACC-001", "Acme Corp"),
    ]
    starts = [m.start for m in matches]
    assert starts == sorted(starts)


def test_results_never_overlap() -> None:
    catalog = [
        _entity("ACC-001", "Acme Corp"),
        _entity("ACC-002", "Acme Corp Holdings"),
        _entity("PERSON-7", "Jane Doe", "Person"),
        _entity("PERSON-9", "Doe", "Person"),
    ]
    text = "Acme Corp Holdings, Jane Doe, Acme Corp, Doe."

    matches = find_entities(text, catalog)

    for earlier, later in zip(matches, matches[1:], strict=False):
        assert earlier.end <= later.start


def test_names_run_together_without_a_boundary_do_not_match() -> None:
    catalog = [_entity("ACC-001", "Acme"), _entity("PROD-42", "SignalDesk", "Product")]

    assert find_entities("AcmeSignalDesk", catalog) == []


def test_adjacent_names_separated_by_space_are_both_kept() -> None:
    catalog = [_entity("ACC-001", "Acme"), _entity("PROD-42", "SignalDesk", "Product")]

    assert [(m.id, m.start, m.end) for m in find_entities("Acme SignalDesk", catalog)] == [
        ("ACC-001", 0, 4),
        ("PROD-42", 5, 15),
    ]


# ---- Determinism -------------------------------------------------------------


def test_same_input_returns_identical_output() -> None:
    catalog = [_entity("ACC-001", "Acme Corp"), _entity("PERSON-7", "Jane Doe", "Person")]
    text = "Jane Doe and Acme Corp and Jane."

    assert find_entities(text, catalog) == find_entities(text, catalog)
