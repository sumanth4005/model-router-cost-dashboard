"""Model catalog. PRICES ARE EXAMPLES (USD per 1M tokens), not any provider's real price list.

tier = the hardest kind of request a model handles well (1 = simple, 3 = hard reasoning).
Each tier has a backup on a different provider for SLO fallback.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Model:
    name: str
    provider: str
    tier: int
    price_in: float      # USD per 1M input tokens (example)
    price_out: float     # USD per 1M output tokens (example)
    latency_ms: int      # typical latency (example)

    def cost(self, tokens_in: int, tokens_out: int) -> float:
        return (tokens_in * self.price_in + tokens_out * self.price_out) / 1_000_000


CATALOG = [
    Model("small-a", "provider-a", 1, 0.15, 0.60, 400),
    Model("small-b", "provider-b", 1, 0.20, 0.80, 450),
    Model("medium-a", "provider-a", 2, 1.00, 4.00, 900),
    Model("medium-b", "provider-b", 2, 1.20, 4.80, 1000),
    Model("large-a", "provider-a", 3, 5.00, 20.00, 1800),
    Model("large-b", "provider-b", 3, 6.00, 24.00, 2000),
]


def by_name(name: str) -> Model:
    return next(m for m in CATALOG if m.name == name)


def cheapest(tier: int, exclude=()) -> Model | None:
    """Cheapest model whose tier is at least `tier`, skipping excluded names."""
    ok = [m for m in CATALOG if m.tier >= tier and m.name not in exclude]
    return min(ok, key=lambda m: (m.tier, m.price_out)) if ok else None


LARGEST = by_name("large-a")
