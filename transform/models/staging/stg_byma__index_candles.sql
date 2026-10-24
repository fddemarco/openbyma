select
    symbol,
    resolution,
    trade_date,
    ts_utc,
    open,
    high,
    low,
    close
from {{ source('byma', 'index_candles') }}
