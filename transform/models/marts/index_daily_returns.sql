-- Daily index returns. A move larger than 50% is a series break, not a return: BYMA
-- rebased the S&P Merval (M) about 28x lower on 2026-10-21. Same threshold as the Calendar.
select
    symbol || '|' || cast(trade_date as varchar) as candle_id,
    symbol,
    trade_date,
    close,
    previous_close,
    case when not is_series_break then close / previous_close - 1 end as daily_return,
    is_series_break
from (
    select
        *,
        coalesce(abs(close / previous_close - 1) > 0.5, false) as is_series_break
    from (
        select
            symbol,
            trade_date,
            close,
            lag(close) over (partition by symbol order by trade_date) as previous_close
        from {{ ref('stg_byma__index_candles') }}
        where resolution = 'D'
    ) as bars
) as flagged
