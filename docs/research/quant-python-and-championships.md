# Quant Python and trading championships: what Openbyma should add

As of 2026-12-09. Second research pass, after "Evidence-based portfolio practices for a personal investor" (`portfolio-practices.md`). Scope: the open-source quant Python community and international trading competitions, filtered for a long-horizon personal investor (under US$1M, cash trades, no futures) using CEDEARs and US tickers. Not financial advice.

Status: proposals 1-10 below are implemented (see "Implementation in Openbyma" at the end).

## Summary

The two worlds teach opposite lessons, and the useful one is the quant community's. Its hardest-won finding is that a good backtest says almost nothing about the future: across 888 Quantopian algorithms, backtest Sharpe ratios predicted live Sharpe with an R-squared of 0.01-0.02, while volatility (R-squared 0.67) and drawdown (0.34) carried over well. Championships, meanwhile, crown whoever took the most risk in a crowded field: a simulation of 451 zero-skill entrants holding concentrated, volatile accounts typically produces a winner above +500%, more than the 2024 US Investing Championship records.

So the most valuable additions are not new return-seeking strategies but an honesty layer for the strategies Openbyma already has: risk-first metrics, confidence intervals, a count of how many variants were tried, and live tracking of a strategy after the day it was saved. After that come a few transparent allocation rules that fit the existing `InvestmentStrategy` spec (inverse-volatility weights, a volatility target, a relative-momentum rotation, a blend of strategies), each labelled with honest evidence strength.

| Rank | Proposal | Kind | Evidence | Effort |
| --- | --- | --- | --- | --- |
| 1 | Risk-first metrics and benchmark tearsheet | Backtest output | Strong | Small |
| 2 | Bootstrap confidence bands and drawdown Monte Carlo | Backtest output | Strong (method) | Medium |
| 3 | Trial counter and deflated Sharpe | Backtest output | Strong (method) | Small |
| 4 | Incubation: live track from the day a strategy is saved, with a pre-set failure rule | Feature | Strong (practice) | Medium |
| 5 | Parameter robustness sweep | Feature | Moderate | Medium |
| 6 | Inverse-volatility and HRP weighting in the spec | Strategy option | Moderate | Small |
| 7 | Volatility target with a cash sleeve | Strategy option | Speculative-moderate | Small |
| 8 | Strategy blend (ensemble of strategies) | Strategy option | Moderate | Medium |
| 9 | Relative-momentum rotation (dual momentum) | Strategy option | Speculative | Medium |
| 10 | Trend-template / 52-week-high watchlist | Summary context | Speculative | Small |

Not recommended: championship-style concentration and leverage, tight automatic stops, full Kelly sizing, ML price prediction (BigQuery ML or otherwise), and adding a heavy backtesting framework as a dependency.

## Lessons from the quant Python community

**Backtests overfit, and the more you try the worse it gets.** Quantopian's study of 888 live algorithms found in-sample Sharpe nearly useless for predicting out-of-sample Sharpe (R-squared 0.01-0.02), annual return slightly negatively correlated, and the gap growing with the amount of backtesting each author did. What persisted was risk: volatility and drawdown. Bailey and Lopez de Prado formalised this as the Probability of Backtest Overfitting and the Deflated Sharpe Ratio, which discounts a Sharpe ratio for the number of trials, the sample length and fat tails. Strength: strong (large real cohort plus peer-reviewed method).

**Simple, composable allocation beats clever signals for most users.** The `bt` library models a strategy as a stack of small algos: run monthly, select all, weigh equally or by inverse volatility, rebalance. Openbyma's spec already mirrors that shape; it is the right design to extend rather than replace. PyPortfolioOpt, Riskfolio-Lib and skfolio cover the same optimisers; skfolio, already a dependency, is the most actively developed and has walk-forward and combinatorial purged cross-validation built in.

**Tearsheets matter more than engines.** QuantStats (0.0.86, September 2026) and pyfolio/empyrical-reloaded made the tearsheet the community's standard output: benchmark-relative return, Sortino, Calmar, underwater curve, worst periods, monthly return heatmap, rolling metrics. They all depend on pandas, which this project bans, so the metrics are reimplemented in numpy (each is a few lines) rather than added as dependencies.

**Engines are not the bottleneck.** zipline-reloaded (Pipeline API, bundles), backtrader (event-driven, broker emulation) and vectorbt (vectorised, very fast parameter sweeps) solve intraday, order-level or massive-grid problems. Openbyma trades monthly at the close on a handful of assets; its numpy backtester is adequate, transparent and testable. Adopting a framework would add pandas, a heavy install and opaque fill logic for no gain. Borrow vectorbt's idea (sweep a parameter grid cheaply), not its code.

**Forecasting skill does not equal investing skill.** The M6 competition (163 teams on the full leaderboard, 2022-2023) found the correlation between forecast accuracy and investment return was 0.04; only 11 teams (6.7%) beat the benchmark on both. The best investors more often held lower exposure and diversified with similar weights. Numerai and the Jane Street Kaggle contests point the same way: signals in market data are tiny and unstable, winners rely on ensembles and validation by time period, and the data volumes involved are orders of magnitude beyond one person's weekly Yahoo snapshot. This is the main argument against using BigQuery ML for price prediction here.

## Lessons from trading championships

**What the contests are.** The World Cup Trading Championships (formerly the Robbins Cup) are real-money, mostly futures, one-year return contests; Larry Williams' 1987 +11,376% is the famous record. The US Investing Championship has stock and "enhanced growth" (options/futures) divisions split at US$1M; 2024 had 451 entrants, with winning stock-division returns of +353.9% (US$1M+) and +449.1% (under US$1M). Mark Minervini (1997, 2021) and David Ryan (1985-87) won it with CAN SLIM-style momentum stock picking.

**Why the winners say little about skill.** Entry is self-selected, there is no penalty for losing, the score is one year of raw return, and nobody reports risk. That rewards maximum variance. A simulation for this report (2,000 trials of 451 entrants with zero expected excess return): at 40% annual volatility the typical winner earns about +200%; at 80% (a concentrated or leveraged account) about +570%; at 120% about +1,500%, while the median entrant loses 8%, 27% and 51% respectively. The 2024 records are inside what pure luck produces. Kevin Davey, a three-time World Cup podium finisher, says as much: one copper trade decided his 2006 win, and he assumes every backtest contains luck that won't repeat.

**Where there is real signal.** A study of CME Group Trading Challenges (2014-2018) found performance persistence among non-professionals, but most teams had negative five-factor alpha before costs; the persistence is mostly that losers keep losing. Repeat winners exist but are rare, and their edge comes from short-horizon futures trading that this app does not support.

**What transfers to a long-horizon investor.** Not the returns, but the professionals' process: decide in advance how you will know a strategy has failed (Davey's predefined failure criteria), stress-test drawdowns with Monte Carlo before risking money, incubate a system on paper before trusting it, and size positions for the drawdown you can survive. The stock pickers' screens (price above rising 150/200-day averages, near the 52-week high) have some academic backing (George and Hwang 2004 on 52-week-high momentum) but are watchlist ideas, not allocation rules; their tight 7-8% stops conflict with the first report's finding on stop-losses.

## Ranked proposals

1. **Risk-first metrics and a benchmark tearsheet.** Sortino, Calmar, longest time under water, worst calendar year, worst 12 months; against the policy's benchmark: excess return, beta, tracking error, up/down capture; an underwater curve and a monthly return table. Comparisons rank by drawdown by default.
2. **Bootstrap confidence bands and a drawdown Monte Carlo.** Stationary block bootstrap (20-day mean blocks, 500 paths) of the strategy's own daily returns: 5-95% ranges for annual return, Sharpe and max drawdown, and the chance of a 10-50% fall within 10 years. A note when history is under 3 years.
3. **Trial counter and deflated Sharpe.** Every distinct set of rules backtested (previews, saves, sweep points, predefined strategies) is counted; the Deflated Sharpe Ratio is shown next to the raw Sharpe, with the Sharpe that the best of that many no-edge variants would reach.
4. **Incubation and pre-set failure rules.** Saving a strategy starts a live track that day (changing a rule restarts it). The failure rule is the user's drawdown or lag limit, or by default the 95th percentile of simulated drawdowns for a period as long as the live track. The weekly summary reports each track and flags broken rules.
5. **Parameter robustness sweep.** A grid around each numeric rule; "fragile" when a neighbouring value's Sharpe ratio is lower by more than half the standard error of a Sharpe ratio over the period. Every grid point counts as a trial.
6. **Inverse-volatility and HRP weighting.** A `weighting` field (given, equal, inverse volatility, HRP) with a risk window, recomputed at each rebalance. They need no return forecasts, which sidesteps the DeMiguel critique of optimisers; their edge over 1/N is small and period-dependent.
7. **Volatility target with a cash sleeve.** Scale the risky weights down (never up) to a target annual volatility. Moreira and Muir (2017) and Harvey et al. (2018) found lower tail risk; Cederburg et al. (2020) found the return gain does not hold out of sample. A risk tool, labelled speculative; cash earns 0% in USD.
8. **Strategy blend.** A strategy whose assets are other strategies, each replayed as one fund. Combining weakly related approaches is more reliable than picking the best (M6, Numerai).
9. **Relative-momentum rotation (dual momentum).** Hold the top N assets by past return, each only if that return is positive (else cash). The published backtests were excellent; post-publication results have been weak. Labelled speculative, shown for comparison.
10. **Trend watchlist.** Liquid stocks above a rising 200-day average and within 25% of their 250-day high, as context in the weekly summary, not a buy list.

## Not recommended

- **Copying championship strategies.** One-year raw-return contests reward variance; the winners' returns are within the luck range, and most use futures, options or leverage.
- **Tight automatic stops (7-8%) and full Kelly sizing.** Stops cost money in non-trending markets and trigger on CCL noise on CEDEARs; full Kelly needs edge estimates nobody has and gives drawdowns over 50%.
- **ML price prediction (including BigQuery ML).** M6 found forecast accuracy unrelated to investment results (r = 0.04). If BigQuery ML is used at all, use it for descriptive work (clustering tickers by return behaviour for diversification checks), not forecasting.
- **Max-Sharpe as a named strategy.** Already in the Portfolio optimizer for exploration; as a named strategy it invites the in-sample Sharpe chasing the Quantopian data warns about.
- **Adopting zipline, backtrader or vectorbt as engines.** pandas, heavy installs and order-level detail the app does not need.

## Implementation in Openbyma

- Metrics, bootstrap and deflated Sharpe: `backend/app/strategies/stats.py`; shown on the strategy detail page and (metrics, benchmark gap, deflated Sharpe) in the comparison table.
- Rules at a decision date (momentum, weighting, cap, trend filter, volatility target): `backend/app/strategies/weights.py`. Each rule reads only the rows up to the decision day.
- Blends, benchmark and trial count: `backend/app/strategies/replay.py`; trials in the `StrategyTrialRow` table.
- Incubation: `backend/app/strategies/incubation.py`, start dates in `StrategyIncubationRow`; `GET /api/strategies/{key}/incubation`, and the "Strategies compared" email section.
- Sweep: `backend/app/strategies/sweep.py`, `POST /api/strategies/sweep`.
- New predefined strategies: inverse volatility, hierarchical risk parity, 12% volatility target, dual momentum rotation, and a core-satellite blend (`catalog.py`).
- Watchlist: the "Strong trends" summary section.

## Sources

- Wiecki et al. (2016), All that glitters is not gold: comparing backtest and out-of-sample performance on a large cohort of trading algorithms. Summary: https://www.cxoadvisory.com/big-ideas/in-sample-vs-out-of-sample-performance-of-888-trading-strategies
- Bailey and Lopez de Prado (2014), The Deflated Sharpe Ratio: https://papers.ssrn.com/abstract=2460551
- Bailey, Borwein, Lopez de Prado and Zhu, The Probability of Backtest Overfitting: https://papers.ssrn.com/abstract=2326253
- Politis and Romano (1994), The stationary bootstrap, JASA.
- Makridakis et al. (2025), The M6 forecasting competition, IJF: https://arxiv.org/abs/2310.13357
- 2024 United States Investing Championship final results: https://www.businesswire.com/news/home/20250127956815/en/2024-United-States-Investing-Championship-Final-Results
- Kevin Davey's World Cup results and methods: https://completetradersedge.com/?p=235275
- Persistence among non-professionals, CME Group Trading Challenges, Review of Behavioral Finance: https://emerald.com/insight/content/doi/10.1108/RBF-09-2019-0122
- CXO Advisory, notes on dual momentum investing: https://cxoadvisory.com/momentum-investing/a-few-notes-on-dual-momentum-investing
- QuantStats on PyPI (0.0.86, 2026-09-27): https://pypi.org/project/quantstats/
- empyrical-reloaded: https://github.com/stefan-jansen/empyrical-reloaded
- zipline-reloaded: https://github.com/stefan-jansen/zipline-reloaded
- Framework comparison (backtrader, vectorbt, zipline-reloaded): https://dev.to/pickuma/python-backtesting-frameworks-compared-backtrader-vectorbt-and-zipline-reloaded-41l8
- Numerai lessons from a top participant: https://kenfus.github.io/machine%20learning/quant/competition/2025/06/20/numerai-2025.html
- Not re-checked online for this report: Moreira and Muir (2017, JF) and Cederburg et al. (2020, JFE) on volatility-managed portfolios; Harvey et al. (2018) on volatility targeting; George and Hwang (2004) on 52-week-high momentum; Antonacci (2014), Dual Momentum Investing; Lopez de Prado (2016) on HRP.
