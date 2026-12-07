"""The data room as one text, with an identifier for each document.

Every extraction request of a run repeats this text, so it must come out the same whatever
order the documents are given in: the model provider caches it byte for byte.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from esgcheck.catalogue.card import Card
from esgcheck.documents import Document


@dataclass(frozen=True)
class DataRoom:
    text: str
    documents: Mapping[str, Document]  # the readable documents by identifier

    def identifier(self, path: str) -> str | None:
        return next((key for key, doc in self.documents.items() if doc.path == path), None)


def document_text(identifier: str, document: Document, card: Card | None) -> str:
    """One document under its heading, each page or row after its address."""
    company = card.company if card else "unknown"
    reliability = card.reliability if card else "unknown"
    heading = (
        f"=== {identifier} | {document.path} | {document.kind} | company: {company} | "
        f"reliability: {reliability} ==="
    )
    units = [f"[{unit.address}] {unit.text}" for unit in document.units if unit.text.strip()]
    return "\n".join([heading, *units])


def build_data_room(
    documents: Sequence[Document],
    cards: Sequence[Card],
    counting_rules: str,
    definitions: str,
) -> DataRoom:
    """The counting rules, the definitions and every document that has text, in path order."""
    by_path = {card.path: card for card in cards}
    readable = sorted(
        (doc for doc in documents if any(unit.text.strip() for unit in doc.units)),
        key=lambda doc: doc.path,
    )
    numbered = {f"D{number}": doc for number, doc in enumerate(readable, start=1)}
    sections = [("Counting rules", counting_rules), ("Definitions", definitions)]
    parts = [f"## {title}\n{text}" for title, text in sections if text.strip()]
    parts.append("## Documents")
    parts += [document_text(key, doc, by_path.get(doc.path)) for key, doc in numbered.items()]
    return DataRoom("\n\n".join(parts), numbered)
