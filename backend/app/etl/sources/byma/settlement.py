"""Settlement windows and tickers.

The quote API takes a settlement *code* (``"2"``); history symbols use the
*label* (``"GGAL 24HS"``).
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict


class Settlement(StrEnum):
    CI = "CI"  # contado inmediato, same day
    T24 = "24HS"
    T48 = "48HS"

    def code(self) -> str:
        """The numeric code the quote endpoint expects."""
        return {"CI": "1", "24HS": "2", "48HS": "3"}[self.value]

    @classmethod
    def parse(cls, value: "str | Settlement") -> "Settlement":
        """Accept a label (``"24hs"``) or a code (``"2"``)."""
        normalized = str(value).strip().upper()
        for settlement in cls:
            if normalized in (settlement.value, settlement.code()):
                return settlement
        raise ValueError(f"Unknown settlement {value!r}. Use CI/24HS/48HS or 1/2/3.")


class Ticker(BaseModel):
    """A tradable series: a symbol in a settlement window (indices have none)."""

    model_config = ConfigDict(frozen=True)

    symbol: str
    settlement: Settlement | None = None

    @classmethod
    def of(cls, symbol: str, settlement: "str | Settlement | None" = None) -> "Ticker":
        return cls(
            symbol=symbol.strip().upper(),
            settlement=Settlement.parse(settlement) if settlement is not None else None,
        )

    def history_symbol(self) -> str:
        """What the history endpoint wants: ``"GGAL 24HS"``, or ``"M"`` for an index."""
        return f"{self.symbol} {self.settlement}" if self.settlement else self.symbol
