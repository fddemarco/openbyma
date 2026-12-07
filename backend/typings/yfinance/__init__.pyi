# Only the parts of yfinance this project calls. Frames are pandas DataFrames at
# runtime; they are typed here by the few methods the Yahoo client uses, so no
# pandas type reaches the rest of the code.
from typing import Any, Literal, Protocol, Self

class Frame(Protocol):
    empty: bool
    def __getitem__(self, key: str) -> Frame: ...
    def reset_index(self) -> Self: ...
    def to_dict(self, orient: Literal["records"]) -> list[dict[str, Any]]: ...

class EquityQuery:
    def __init__(self, operator: str, operand: list[Any]) -> None: ...

def screen(
    query: str | EquityQuery,
    offset: int | None = None,
    size: int | None = None,
    count: int | None = None,
    sortField: str | None = None,
    sortAsc: bool | None = None,
    userId: str | None = None,
    userIdType: str | None = None,
    session: Any = None,
) -> dict[str, Any]: ...
def download(
    tickers: str | list[str],
    start: str | None = None,
    end: str | None = None,
    actions: bool = False,
    threads: bool | int = True,
    ignore_tz: bool | None = None,
    group_by: Literal["column", "ticker"] = "column",
    auto_adjust: bool = True,
    back_adjust: bool = False,
    repair: bool = False,
    keepna: bool = False,
    progress: bool = True,
    period: str | None = None,
    interval: str = "1d",
    prepost: bool = False,
    rounding: bool = False,
    timeout: float = 10,
    session: Any = None,
    multi_level_index: bool = True,
) -> Frame | None: ...
def set_tz_cache_location(cache_dir: str) -> None: ...

class Ticker:
    def __init__(self, ticker: str, session: Any = None) -> None: ...
    def get_info(self) -> dict[str, Any]: ...
    def get_earnings_dates(self, limit: int = 12, offset: int = 0) -> Frame | None: ...
