"""Starting weights of a strategy: its own asset list, or the user's holdings."""

from collections.abc import Sequence

from app import holdings, models
from app.strategies import backtest, spec


def from_assets(assets: Sequence[spec.AssetWeight]) -> backtest.Targets:
    weights: dict[str, float] = {}
    for asset in assets:
        weights[asset.symbol] = weights.get(asset.symbol, 0) + asset.weight
    return backtest.Targets(weights=weights)


def from_holdings(
    review: holdings.Review, mapping: Sequence[models.CedearMapping]
) -> backtest.Targets:
    """Today's dollar value of each holding, under the ticker with a dollar price history."""
    underlying = {row.byma_symbol: row.us_symbol for row in mapping if row.ratio}
    weights: dict[str, float] = {}
    excluded: list[str] = []
    for line in review.positions:
        if line.value_usd is None or line.value_usd <= 0:
            excluded.append(f"{line.symbol}: no value in dollars")
            continue
        match line.kind:
            case models.HoldingKind.us:
                symbol = line.symbol
            case models.HoldingKind.cash:
                symbol = spec.CASH
            case models.HoldingKind.byma if line.symbol in underlying:
                symbol = underlying[line.symbol]
            case _:
                excluded.append(f"{line.symbol}: no dollar price history (not a CEDEAR)")
                continue
        weights[symbol] = weights.get(symbol, 0) + line.value_usd
    return backtest.Targets(weights=weights, excluded=excluded)


def resolve(
    strategy: spec.InvestmentStrategy,
    review: holdings.Review,
    mapping: Sequence[models.CedearMapping],
) -> backtest.Targets:
    if strategy.universe is spec.Universe.custom:
        return from_assets(strategy.assets)
    return from_holdings(review, mapping)
