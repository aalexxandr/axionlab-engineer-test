"""The company of a data room: the request, the answer, and the marking of cards."""

import json
from pathlib import Path

from catalogue_fakes import COMPANY, PerDocumentTransport, make_model, settings_for
from fakes import capture_logger

from esgcheck.catalogue.card import Card
from esgcheck.catalogue.company import CompanyGroup, identify_company, mark_cards
from esgcheck.model.client import ModelClient, ModelError


def card(path: str, *subjects: str, status: str = "ok") -> Card:
    return Card(path=path, status=status, subject_entities=tuple(subjects))  # type: ignore[arg-type]


def answer(group: str, *members: str) -> str:
    return json.dumps({"group_name": group, "members": list(members)})


def identify(
    tmp_path: Path,
    cards: list[Card],
    script: list[str | Exception] | None,
    *,
    key: str | None = "test-key-123",
) -> tuple[CompanyGroup | None, PerDocumentTransport, list[str], ModelClient]:
    settings = settings_for(tmp_path, key=key)
    transport = PerDocumentTransport({COMPANY: script or ["unused"]})
    model, _ = make_model(settings, transport)
    logger, handler = capture_logger("test-company")
    group = identify_company(cards, settings, model, logger)
    return group, transport, handler.lines, model


ROOM = [
    *[card(f"nv{n}.pdf", "Brimlow NV") for n in range(5)],
    card("holding.pdf", "Brimlow Holding BV"),
    card("paints.pdf", "Ostrava Paints AG"),
]
GOOD = answer("Brimlow", "Brimlow NV", "Brimlow Holding BV")


def test_the_request_lists_each_name_once_with_its_document_count(tmp_path: Path) -> None:
    _, transport, _, _ = identify(tmp_path, ROOM, [GOOD])

    [request] = transport.requests
    assert request.input_text.splitlines() == [
        "- Brimlow NV (5 documents)",
        "- Brimlow Holding BV (1 document)",
        "- Ostrava Paints AG (1 document)",
    ]


def test_the_group_and_its_members_come_from_the_answer(tmp_path: Path) -> None:
    group, _, lines, _ = identify(tmp_path, ROOM, [GOOD])

    assert group == CompanyGroup("Brimlow", ("Brimlow NV", "Brimlow Holding BV"))
    assert any(line.startswith("info:") and "company: Brimlow" in line for line in lines)


def test_the_six_cards_of_the_group_are_own_and_the_other_company_is_other(
    tmp_path: Path,
) -> None:
    group, _, _, _ = identify(tmp_path, ROOM, [GOOD])

    marked = mark_cards(ROOM, group)

    assert [c.company for c in marked] == ["own"] * 6 + ["other"]
    assert [c.path for c in marked] == [c.path for c in ROOM]


def test_a_document_about_the_company_and_a_customer_is_own(tmp_path: Path) -> None:
    cards = [*ROOM, card("deal.pdf", "Brimlow NV", "Kettering Foods Ltd")]
    group, _, _, _ = identify(tmp_path, cards, [GOOD])

    assert mark_cards(cards, group)[-1].company == "own"


def test_names_are_compared_without_case_and_inner_spacing(tmp_path: Path) -> None:
    cards = [card("a.pdf", "Brimlow NV"), card("b.pdf", "BRIMLOW nv")]
    group, transport, _, _ = identify(tmp_path, cards, [answer("Brimlow", "Brimlow NV")])

    assert transport.requests[0].input_text == "- Brimlow NV (2 documents)"
    assert [c.company for c in mark_cards(cards, group)] == ["own", "own"]


def test_a_member_that_was_not_sent_is_ignored_with_a_warning(tmp_path: Path) -> None:
    group, _, lines, _ = identify(tmp_path, ROOM, [answer("Brimlow", "Brimlow NV", "Invented Co")])

    assert group == CompanyGroup("Brimlow", ("Brimlow NV",))
    assert any(line.startswith("warning:") and "Invented Co" in line for line in lines)


def test_a_failed_company_request_leaves_every_card_unknown_with_a_warning(
    tmp_path: Path,
) -> None:
    group, _, lines, _ = identify(tmp_path, ROOM, [ModelError("request failed (HTTP 500)")])

    assert group is None
    assert {c.company for c in mark_cards(ROOM, group)} == {"unknown"}
    assert any(line.startswith("warning:") and "could not be identified" in line for line in lines)


def test_an_answer_without_members_gives_unknown_and_not_other(tmp_path: Path) -> None:
    group, _, lines, _ = identify(
        tmp_path,
        ROOM,
        [
            answer(
                "",
            )
        ],
    )

    assert group is None
    assert {c.company for c in mark_cards(ROOM, group)} == {"unknown"}
    assert any("could not be identified" in line for line in lines)


def test_an_answer_whose_members_are_all_unknown_names_gives_no_group(tmp_path: Path) -> None:
    group, _, _, _ = identify(tmp_path, ROOM, [answer("X", "Invented Co")])

    assert group is None


def test_no_subject_entities_means_no_request(tmp_path: Path) -> None:
    cards = [card("a.pdf"), card("b.pdf", status="unavailable")]

    group, transport, _, _ = identify(tmp_path, cards, None)

    assert group is None
    assert transport.requests == []
    assert {c.company for c in mark_cards(cards, group)} == {"unknown"}


def test_no_key_means_no_request_and_every_card_unknown(tmp_path: Path) -> None:
    group, transport, _, _ = identify(tmp_path, ROOM, None, key=None)

    assert group is None
    assert transport.requests == []


def test_cards_of_file_names_do_not_count_towards_the_request(tmp_path: Path) -> None:
    guesses = Card(path="x.docx", status="ok", basis="file_name", subject_entities=("Brimlow",))

    _, transport, _, _ = identify(tmp_path, [*ROOM, guesses], [GOOD])

    assert "Brimlow (" not in transport.requests[0].input_text


def test_an_unavailable_card_is_unknown_even_with_a_group(tmp_path: Path) -> None:
    group, _, _, _ = identify(tmp_path, ROOM, [GOOD])

    [marked] = mark_cards([card("lost.pdf", status="unavailable")], group)

    assert marked.company == "unknown"


def test_a_second_identification_is_served_from_the_cache(tmp_path: Path) -> None:
    identify(tmp_path, ROOM, [GOOD])

    group, transport, _, model = identify(tmp_path, ROOM, [GOOD])

    assert group == CompanyGroup("Brimlow", ("Brimlow NV", "Brimlow Holding BV"))
    assert transport.requests == []
    assert (model.calls, model.cached) == (0, 1)


GROUP = CompanyGroup("Brimlow", ("Brimlow NV", "Brimlow Holding BV"))


def guess(path: str, *subjects: str) -> Card:
    return Card(path=path, status="ok", basis="file_name", subject_entities=subjects)


def test_a_file_of_another_company_is_other_and_not_relevant() -> None:
    [marked] = mark_cards([guess("Ostrava_Paints_Report_2025.pdf", "Ostrava Paints AG")], GROUP)

    assert (marked.company, marked.relevance) == ("other", "not_relevant")


def test_a_short_guess_that_starts_a_member_name_is_own_and_possible() -> None:
    [marked] = mark_cards([guess("Brimlow_waste_2025.docx", "Brimlow")], GROUP)

    assert (marked.company, marked.relevance) == ("own", "possible")


def test_a_guess_with_a_legal_form_matches_a_member_written_without_it() -> None:
    group = CompanyGroup("Brimlow", ("Brimlow",))

    [marked] = mark_cards([guess("a.docx", "Brimlow N.V.")], group)

    assert marked.company == "own"


def test_a_guess_equal_to_the_group_name_is_own() -> None:
    [marked] = mark_cards(
        [guess("a.docx", "Brimlow Group")], CompanyGroup("Brimlow Group", ("Brimlow NV",))
    )

    assert marked.company == "own"


def test_a_guess_that_only_shares_a_letter_prefix_is_not_a_match() -> None:
    [marked] = mark_cards([guess("a.docx", "Brim")], GROUP)

    assert marked.company == "other"


def test_a_file_without_a_guess_is_unknown_and_possible() -> None:
    [marked] = mark_cards([guess("scan0017.tif")], GROUP)

    assert (marked.company, marked.relevance) == ("unknown", "possible")


def test_without_a_group_a_file_guess_stays_possible() -> None:
    [marked] = mark_cards([guess("Ostrava_Paints_Report_2025.pdf", "Ostrava Paints AG")], None)

    assert (marked.company, marked.relevance) == ("unknown", "possible")


def test_a_guess_that_is_only_a_legal_form_counts_as_no_guess() -> None:
    [marked] = mark_cards([guess("a.docx", "N.V.")], GROUP)

    assert (marked.company, marked.relevance) == ("unknown", "possible")


def test_a_guess_that_starts_with_the_group_name_is_own() -> None:
    [marked] = mark_cards([guess("a.docx", "Brimlow Energy Services BV")], GROUP)

    assert (marked.company, marked.relevance) == ("own", "possible")
