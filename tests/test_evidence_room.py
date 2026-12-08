"""The data room as one text: what every extraction request of a run repeats."""

from evidence_fakes import pages, rows

from esgcheck.catalogue.card import Card
from esgcheck.evidence.room import build_data_room

WATER = rows("b/water.csv", "Water reused;310;m3", "Water used;900;m3")
REPORT = pages("a/report.pdf", "Annual report\nWe reuse water.", "")
CARDS = (
    Card("b/water.csv", "ok", reliability="primary_record", company="own"),
    Card("a/report.pdf", "ok", reliability="self_declared", company="other"),
)


def test_documents_are_numbered_in_path_order_with_their_catalogue_facts() -> None:
    room = build_data_room((WATER, REPORT), CARDS, "Count calendar years.", "Reuse: used twice.")

    assert room.text == (
        "## Counting rules\n"
        "Count calendar years.\n"
        "\n"
        "## Definitions\n"
        "Reuse: used twice.\n"
        "\n"
        "## Documents\n"
        "\n"
        "=== D1 | a/report.pdf | pdf | company: other | reliability: self_declared ===\n"
        "[page 1] Annual report\n"
        "We reuse water.\n"
        "\n"
        "=== D2 | b/water.csv | csv | company: own | reliability: primary_record ===\n"
        "[row 1] Water reused;310;m3\n"
        "[row 2] Water used;900;m3"
    )
    assert {key: document.path for key, document in room.documents.items()} == {
        "D1": "a/report.pdf",
        "D2": "b/water.csv",
    }
    assert room.identifier("b/water.csv") == "D2"


def test_the_text_does_not_depend_on_the_order_the_documents_come_in() -> None:
    assert build_data_room((WATER, REPORT), CARDS, "r", "d") == build_data_room(
        (REPORT, WATER), CARDS[::-1], "r", "d"
    )


def test_a_document_without_text_is_left_out_and_one_without_a_card_is_unknown() -> None:
    room = build_data_room((pages("scan.pdf", ""), WATER), (), "", "")

    assert list(room.documents) == ["D1"]
    assert "=== D1 | b/water.csv | csv | company: unknown | reliability: unknown ===" in room.text
    assert "Counting rules" not in room.text and "Definitions" not in room.text
