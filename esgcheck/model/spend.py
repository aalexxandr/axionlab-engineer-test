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
    cache_write_tokens: int = 0  # of the provider's prompt cache
    cache_read_tokens: int = 0

    def tokens(self) -> str:
        """The token numbers; those of the prompt cache only when there are any."""
        text = f"input tokens {self.input_tokens}, output tokens {self.output_tokens}"
        if self.cache_write_tokens or self.cache_read_tokens:
            text += (
                f", cache written {self.cache_write_tokens}, cache read {self.cache_read_tokens}"
            )
        return text

    def __str__(self) -> str:
        return f"requests {self.requests}, {self.tokens()}, cost about ${self.cost_usd:.4f}"

    def __add__(self, other: "Spend") -> "Spend":
        return Spend(
            self.requests + other.requests,
            self.input_tokens + other.input_tokens,
            self.output_tokens + other.output_tokens,
            self.cost_usd + other.cost_usd,
            self.cache_write_tokens + other.cache_write_tokens,
            self.cache_read_tokens + other.cache_read_tokens,
        )


def price(settings: Settings, spend: Spend, *, scan: bool) -> float:
    """The estimated price in US dollars of the tokens of `spend`, for the scan model or the
    main model. The scan model's requests never use the prompt cache.
    """
    if scan:
        per_input, per_output = settings.ocr_input_usd_per_mtok, settings.ocr_output_usd_per_mtok
    else:
        per_input = settings.model_input_usd_per_mtok
        per_output = settings.model_output_usd_per_mtok
    return (
        spend.input_tokens * per_input
        + spend.output_tokens * per_output
        + spend.cache_write_tokens * settings.model_cache_write_usd_per_mtok
        + spend.cache_read_tokens * settings.model_cache_read_usd_per_mtok
    ) / 1_000_000
