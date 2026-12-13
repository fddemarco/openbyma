# Portfolio risk cap

The Portfolio page can keep a strategy's risk under a ceiling. Pick a **measure**
(volatility, CVaR or CDaR) and a **profile** (None, Conservative, Moderate, Aggressive). You
can also type a custom limit. The API takes it as `risk_cap: {measure, limit}` on
`POST /api/portfolio/optimize`, or `null` for no cap. `GET /api/portfolio/risk-measures` lists
the measures with their method, presets and references.

## How it works

- At every rebalance, each capped strategy is refit on its training window (`train_bars`) with
  the cap as a hard constraint. All three caps are convex problems that skfolio's `MeanRisk`
  solves in milliseconds on a laptop, so a capped backtest costs about the same as an uncapped
  one.
- **Capped strategies:** minimum variance, maximum Sharpe, minimum CVaR and **max return under
  the risk cap**. That last strategy is new and only runs when a cap is set. It is the classic
  risk-budgeted portfolio: the highest expected return whose risk stays under the cap.
- **Not capped:** equal weight, inverse volatility, risk parity, maximum diversification, HRP and
  HERC. These size positions by rules of thumb and take no constraint. The results table flags
  them when they run above the cap but doesn't change them.
- **Unreachable cap:** when no mix of the tickers gets under the cap on a training window, the
  strategy holds the least risky mix on that measure. The results show how many rebalances
  that happened on ("over on N of M rebalances").
- The portfolio stays long-only and fully invested. The cap picks a calmer mix of stocks; it
  never moves money to cash.
- The results table colors each strategy's out-of-sample risk by the profile it falls in, from
  green (Conservative) through amber (Moderate) to red (Aggressive, and solid red above it).

## Choosing a measure

| Measure | Limits | Method | Pick it if |
|---|---|---|---|
| Volatility / yr | Standard deviation of daily returns, annualized | Mean-variance with a volatility ceiling (Markowitz 1952), on the sample covariance of the training window | You want a familiar number to compare with funds and indices. It is the most stable to estimate, but it counts gains as risk and underrates crashes. |
| CVaR 95 / day | Average daily loss on the worst 5 % of days | Rockafellar & Uryasev (2000) linear program on the historical returns | Sharp one-day losses are what you fear. CVaR is a coherent risk measure (Artzner et al. 1999); it needs more history than volatility. |
| CDaR 95 | Average of the worst 5 % of drawdowns over the training window | Chekhlov, Uryasev & Zabarankin (2005) linear program | A deep slide below your peak would make you sell. It depends on the order of returns, so it is the noisiest to estimate. |

These three are the standard, well-studied measures that a convex solver handles exactly. Others
(EVaR, the Ulcer index, worst realization) are either variants of these or less robust on
120-day windows, so they are left out to keep the choice simple.

## Presets

The presets are calibrated on two years (2024-12 to 2026-12) of daily peso returns of 20
leading-panel stocks, over 120-bar windows with a 25 % weight cap:

| Measure | Conservative | Moderate | Aggressive | For reference |
|---|---|---|---|---|
| Volatility / yr | 35 % | 45 % | 60 % | least risky mix about 30 %, equal weight 44 %, single stock 52 % (medians) |
| CVaR 95 / day | 3.5 % | 4.5 % | 6 % | 3.4 %, 4.6 %, 6.4 % |
| CDaR 95 | 12 % | 20 % | 30 % | 9 % (minimum-CDaR mix), 22 %, 51 % |

Conservative sits a little above what the least risky mix reaches, so it binds on most windows
and can't be met on the roughest ones. Moderate sits near equal weight, and Aggressive near a
single stock. Universes of dollar tickers or CEDEARs run calmer, so pick a lower custom limit
there.

## Caveats

- The cap holds on the past (the training window). Out-of-sample risk can be higher, and
  drawdowns get deeper over longer periods, so a 20 % CDaR cap on 120 days can show a larger
  realized CDaR over a two-year backtest.
- Peso returns include the peso's own depreciation. The research in
  [portfolio-practices.md](research/portfolio-practices.md) recommends measuring in dollars;
  the optimizer still runs on one currency at a time (pick USD tickers for a dollar view).
- Expected returns are noisy (DeMiguel, Garlappi & Uppal 2009). "Max return under the risk cap"
  shrinks them toward their common mean (James-Stein, Jorion 1986), but treat its weights with
  care: the cap does most of the work.
- Weight caps and the long-only rule act as shrinkage on the covariance matrix (Jagannathan & Ma
  2003). For that reason the volatility cap uses the sample covariance, the same one it is
  checked on. A Ledoit-Wolf covariance under the constraint let concentrated mixes through that
  ran above the cap on the sample.

## References

- Markowitz (1952), [Portfolio Selection](https://doi.org/10.1111/j.1540-6261.1952.tb01525.x), Journal of Finance.
- Rockafellar & Uryasev (2000), [Optimization of Conditional Value-at-Risk](https://doi.org/10.21314/JOR.2000.038), Journal of Risk.
- Artzner, Delbaen, Eber & Heath (1999), [Coherent Measures of Risk](https://doi.org/10.1111/1467-9965.00068), Mathematical Finance.
- Chekhlov, Uryasev & Zabarankin (2005), [Drawdown Measure in Portfolio Optimization](https://doi.org/10.1142/S0219024905002767), International Journal of Theoretical and Applied Finance.
- Jagannathan & Ma (2003), [Risk Reduction in Large Portfolios: Why Imposing the Wrong Constraints Helps](https://doi.org/10.1111/1540-6261.00580), Journal of Finance.
- Jorion (1986), [Bayes-Stein Estimation for Portfolio Analysis](https://doi.org/10.2307/2331042), Journal of Financial and Quantitative Analysis.
- DeMiguel, Garlappi & Uppal (2009), [Optimal Versus Naive Diversification](https://ideas.repec.org/a/oup/rfinst/v22y2009i5p1915-1953.html), Review of Financial Studies.
- [skfolio MeanRisk](https://skfolio.org/generated/skfolio.optimization.MeanRisk.html), the solver behind every cap.
