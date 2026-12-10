-- The MEP and CCL dollar rates BYMA's own prices imply, per market date.
-- An instrument listed in pesos (AAPL) and in dollars (AAPLD: MEP, paid in dollars in
-- Argentina; AAPLC: cable, paid in dollars abroad) is the same asset on every line, so
-- pesos close / dollar close is the rate that day. The median over every pair that
-- traded on both lines resists the odd stale or thin print. A date needs at least
-- 3 pairs for a rate.
with bars as (
    select symbol, trade_date, close
    from {{ ref('daily_returns') }}
    where settlement = '24HS' and close > 0
),

pairs as (
    select
        pesos.trade_date,
        right(dollars.symbol, 1) as line,
        pesos.close / dollars.close as rate
    from bars as pesos
    inner join bars as dollars
        on dollars.trade_date = pesos.trade_date
        and dollars.symbol in (pesos.symbol || 'D', pesos.symbol || 'C')
),

per_line as (
    select trade_date, line, median(rate) as rate, count(*) as pairs
    from pairs
    group by trade_date, line
    having count(*) >= 3
)

select
    trade_date,
    max(case when line = 'D' then rate end) as mep,
    max(case when line = 'C' then rate end) as ccl,
    coalesce(max(case when line = 'D' then pairs end), 0) as mep_pairs,
    coalesce(max(case when line = 'C' then pairs end), 0) as ccl_pairs
from per_line
group by trade_date
