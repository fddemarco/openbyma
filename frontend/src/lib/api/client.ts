import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

/** Typed client for the FastAPI backend. Regenerate types with `make gen-api`. */
export const api = createClient<paths>({ baseUrl: "" });

export type Schemas = components["schemas"];
export type Pipeline = Schemas["PipelineRead"];
export type PipelineCreate = Schemas["PipelineCreate"];
export type Run = Schemas["RunRead"];
export type RunStatus = Schemas["RunStatus"];
export type Table = Schemas["Table"];
export type TablePreview = Schemas["TablePreview"];
export type Calendar = Schemas["Calendar"];
export type CoverageDay = Schemas["CoverageDay"];
export type SourceDay = Schemas["SourceDay"];
export type SourceKey = Schemas["SourceKey"];
export type SourceSummary = Schemas["SourceSummary"];
export type DayStatus = Schemas["DayStatus"];
export type RunEntry = Schemas["RunEntry"];
export type SyncStatus = Schemas["SyncStatus"];
export type Spread = Schemas["Spread"];
export type SpreadTable = Schemas["SpreadTable"];
export type Comparison = Schemas["Comparison"];
export type CompareSeries = Schemas["CompareSeries"];
export type CedearMapping = Schemas["CedearMappingRead"];
export type SyncReport = Schemas["SyncReport"];
export type SummaryTemplate = Schemas["Template-Output"];
export type SummarySection = Schemas["Section-Output"];
export type SummaryCriteria = Schemas["Criteria-Output"];
export type SummaryProfile = Schemas["Profile-Output"];
export type SummaryThreshold = Schemas["Threshold"];
export type SummaryPreview = Schemas["Preview"];
export type SummaryOptions = Schemas["SummaryOptions"];
export type DayDetail = Schemas["DayDetail"];
export type TickerDay = Schemas["TickerDay"];
export type IndicatorBar = Schemas["IndicatorBar"];
export type IndicatorInfo = Schemas["IndicatorInfo"];
export type SignalCount = Schemas["SignalCount"];
export type HorizonCount = Schemas["HorizonCount"];
export type SignalBreakdown = Schemas["SignalBreakdown"];
export type SignalGroup = Schemas["SignalGroup"];
export type SignalVote = Schemas["SignalVote"];
export type TickerIndicators = Schemas["TickerIndicators"];
export type Family = Schemas["Family"];
export type Kind = Schemas["Kind"];
export type TargetSet = Schemas["TargetSet"];
export type Target = Schemas["Target"];
export type TargetMethod = Schemas["Method"];
export type SearchResult = Schemas["SearchResult"];
export type Strategy = Schemas["Strategy"];
export type StrategyInfo = Schemas["StrategyInfo"];
export type UniverseFilter = Schemas["UniverseFilter"];
export type UniverseTicker = Schemas["UniverseTicker"];
export type PortfolioRequest = Schemas["PortfolioRequest"];
export type PortfolioResult = Schemas["PortfolioResult"];
export type StrategyResult = Schemas["StrategyResult"];
export type EquityPoint = Schemas["EquityPoint"];
export type ExperimentInfo = Schemas["ExperimentInfo"];
export type TrendRegime = Schemas["TrendRegime"];
export type VolatilityRegime = Schemas["VolatilityRegime"];
export type Holding = Schemas["HoldingRead"];
export type HoldingCreate = Schemas["HoldingCreate"];
export type Trade = Schemas["TradeRead"];
export type TradeCreate = Schemas["TradeCreate"];
export type Policy = Schemas["Policy-Output"];
export type PortfolioReview = Schemas["Review"];
export type PortfolioRule = Schemas["Rule"];
export type InvestmentStrategy = Schemas["InvestmentStrategy-Output"];
export type StrategyDetail = Schemas["StrategyDetail"];
export type StrategyBacktest = Schemas["StrategyBacktest"];
export type StrategyComparison = Schemas["StrategyComparison"];
export type CurvePoint = Schemas["CurvePoint"];
export type AssetWeight = Schemas["AssetWeight"];
export type ComponentWeight = Schemas["ComponentWeight"];
export type Weighting = Schemas["Weighting"];
export type BacktestMetrics = Schemas["BacktestMetrics"];
export type BacktestRelative = Schemas["Relative"];
export type BacktestConfidence = Schemas["Confidence"];
export type BacktestUncertainty = Schemas["Uncertainty"];
export type Band = Schemas["Band"];
export type PeriodReturn = Schemas["PeriodReturn"];
export type Incubation = Schemas["Incubation"];
export type SweepResult = Schemas["SweepResult"];
export type SweepPoint = Schemas["SweepPoint"];
export type SweepParameter = Schemas["SweepRequest"]["parameter"];

/** Pull a readable message out of a FastAPI error body. */
export function errorMessage(error: unknown): string {
  if (error && typeof error === "object" && "detail" in error) {
    const detail = (error as { detail: unknown }).detail;
    if (typeof detail === "string") return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg ?? String(d)).join("; ");
  }
  return "Request failed";
}
