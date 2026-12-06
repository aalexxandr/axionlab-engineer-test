"""Helpers for perimeter tests: recorded answers built from short descriptions."""

import json
from typing import Any


def event(
    quote: str,
    *,
    type: str = "sale",
    role: str = "control_end",
    date: str | None = "2024-05-14",
    path: str = "sale.pdf",
    address: str = "page 1",
) -> dict[str, Any]:
    return {
        "type": type,
        "role": role,
        "date": date,
        "path": path,
        "address": address,
        "quote": quote,
    }


def entity(
    name: str, *events: dict[str, Any], kind: str = "site", parent: str | None = None
) -> dict[str, Any]:
    return {"name": name, "kind": kind, "parent": parent, "events": list(events)}


def declared(
    name: str,
    years: list[int],
    status: str,
    quote: str,
    *,
    path: str = "report.pdf",
    address: str = "page 1",
) -> dict[str, Any]:
    return {
        "entity": name,
        "years": years,
        "status": status,
        "path": path,
        "address": address,
        "quote": quote,
    }


def perimeter_answer(
    entities: list[dict[str, Any]], statements: list[dict[str, Any]] | None = None
) -> str:
    return json.dumps({"entities": entities, "declared": statements or []})
