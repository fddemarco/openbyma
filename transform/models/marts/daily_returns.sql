-- Daily bars on the days a ticker traded, with the return since its previous traded day.
-- No-trade bars are left out: their open/high/low are 0.
select
    symbol || '|' || settlement || '|' || cast(trade_date as varchar) as candle_id,
    symbol,
    settlement,
    trade_date,
    open,
    high,
    low,
    close,
    volume,
    close * volume as turnover,
    previous_close,
    close / previous_close - 1 as daily_return
from (
    select
        *,
        lag(close) over (partition by symbol, settlement order by trade_date) as previous_close
    from {{ ref('stg_byma__candles') }}
    where resolution = 'D' and traded
) as traded_bars
