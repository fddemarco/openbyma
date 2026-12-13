import { createRouter, createWebHistory } from "vue-router";
import AlertsView from "./views/AlertsView.vue";
import CompareView from "./views/CompareView.vue";
import HoldingsView from "./views/HoldingsView.vue";
import IndicatorsView from "./views/IndicatorsView.vue";
import InstrumentsView from "./views/InstrumentsView.vue";
import PortfolioView from "./views/PortfolioView.vue";
import RulesView from "./views/RulesView.vue";
import SettingsView from "./views/SettingsView.vue";
import SignalsView from "./views/SignalsView.vue";
import SpreadsView from "./views/SpreadsView.vue";
import StrategiesView from "./views/StrategiesView.vue";
import StrategyView from "./views/StrategyView.vue";
import SummaryView from "./views/SummaryView.vue";
import TickerView from "./views/TickerView.vue";

export const routes = [
  { path: "/", redirect: "/signals" },
  { path: "/signals", component: SignalsView, meta: { title: "Signals" } },
  { path: "/indicators", component: IndicatorsView, meta: { title: "Indicators" } },
  { path: "/indicators/:symbol", component: TickerView },
  { path: "/compare", component: CompareView, meta: { title: "Compare" } },
  { path: "/spreads", component: SpreadsView, meta: { title: "Spreads" } },
  { path: "/summary", component: SummaryView, meta: { title: "Summary" } },
  { path: "/portfolio", component: PortfolioView, meta: { title: "Portfolio" } },
  { path: "/holdings", component: HoldingsView, meta: { title: "Holdings" } },
  { path: "/instruments", component: InstrumentsView, meta: { title: "My instruments" } },
  { path: "/alerts", component: AlertsView, meta: { title: "Alerts" } },
  { path: "/strategies", component: StrategiesView, meta: { title: "Strategies" } },
  { path: "/strategies/:key", component: StrategyView },
  { path: "/settings", component: SettingsView },
  { path: "/rules", component: RulesView },
];

export const router = createRouter({ history: createWebHistory(), routes });
