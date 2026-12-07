"""Shared pytest setup."""

import socket
from collections.abc import Iterator
from typing import Any

import pytest


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Tests never call a model service: any attempt to connect fails the test.

    The attempt is also reported afterwards, because the program turns a failed request into a
    warning and would otherwise let the test pass.
    """
    attempts: list[Any] = []

    def refuse(_socket: socket.socket, address: Any) -> None:
        attempts.append(address)
        raise OSError("tests must not open network connections")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    yield
    assert not attempts, f"the test tried to connect to {attempts}"
