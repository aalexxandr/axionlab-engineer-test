"""What model requests cost: token totals and the estimated price."""

from dataclasses import dataclass

from esgcheck.settings import Settings


@dataclass(frozen=True)
class Spend:
    """Requests sent, the tokens their answers were billed for and the estimated price."""

    requests: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0

    def __str__(self) -> str:
        return (
            f"requests {self.requests}, input tokens {self.input_tokens}, "
            f"output tokens {self.output_tokens}, cost about ${self.cost_usd:.4f}"
        )

    def __add__(self, other: "Spend") -> "Spend":
        return Spend(
            self.requests + other.requests,
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cost_usd + other.cost_usd,
        )


def price(settings: Settings, input_tokens: int, output_tokens: int, *, scan: bool) -> float:
    """The estimated price in US dollars, at the prices of the scan model or the main model."""
    if scan:
        per_input, per_output = settings.ocr_input_usd_per_mtok, settings.ocr_output_usd_per_mtok
    else:
        per_input = settings.model_input_usd_per_mtok
        per_output = settings.model_output_usd_per_mtok
    return (input_tokens * per_input + output_tokens * per_output) / 1_000_000
