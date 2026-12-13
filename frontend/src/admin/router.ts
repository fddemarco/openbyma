import { createRouter, createWebHistory } from "vue-router";
import CalendarView from "./views/CalendarView.vue";
import CedearsView from "./views/CedearsView.vue";
import DataView from "./views/DataView.vue";
import PipelinesView from "./views/PipelinesView.vue";
import RunsView from "./views/RunsView.vue";

export const routes = [
  { path: "/", redirect: "/pipelines" },
  { path: "/pipelines", component: PipelinesView, meta: { title: "Pipelines" } },
  { path: "/runs", component: RunsView, meta: { title: "Runs" } },
  { path: "/calendar", component: CalendarView, meta: { title: "Calendar" } },
  { path: "/data", component: DataView, meta: { title: "Data" } },
  { path: "/cedears", component: CedearsView, meta: { title: "CEDEARs" } },
];

export const router = createRouter({ history: createWebHistory(), routes });
