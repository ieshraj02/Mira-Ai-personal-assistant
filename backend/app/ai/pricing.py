"""Estimated API cost per model, USD per 1M tokens (input, output).

Only prices taken from official sources are listed. A model that isn't here gets
estimated_cost = NULL rather than a guess; add entries as you confirm them on
https://www.anthropic.com/pricing and https://ai.google.dev/gemini-api/docs/pricing.

Claude prices: Anthropic model table, cached 2026-11-03.
"""

from decimal import Decimal

PRICES: dict[str, tuple[Decimal, Decimal]] = {
    "claude-fable-5-2": (Decimal("8"), Decimal("40")),
    "claude-opus-5-5": (Decimal("4"), Decimal("20")),
    "claude-opus-5": (Decimal("5"), Decimal("25")),
    "claude-sonnet-5-5": (Decimal("2"), Decimal("10")),
    "claude-sonnet-5": (Decimal("2"), Decimal("10")),
    "claude-haiku-5-5": (Decimal("0.10"), Decimal("0.50")),
}


def estimate_cost(model: str, input_tokens: int, output_tokens: int) -> Decimal | None:
    price = PRICES.get(model)
    if price is None:
        return None
    pin, pout = price
    return (pin * input_tokens + pout * output_tokens) / Decimal(1_000_000)
