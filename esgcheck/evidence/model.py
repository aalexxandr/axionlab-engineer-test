"""The typed evidence that the evidence search hands to the later stages."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Candidate:
    """A page or row that is likely to matter for a condition."""

    path: str
    address: str
