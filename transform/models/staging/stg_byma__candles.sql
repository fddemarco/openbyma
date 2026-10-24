-- A bar with volume = 0 is a no-trade day: BYMA sets open/high/low to 0 and carries the
-- previous close forward.
select
    symbol,
    settlement,
    resolution,
    trade_date,
    ts_utc,
    open,
    high,
    low,
    close,
    volume,
    volume > 0 as traded
from {{ source('byma', 'candles') }}
