import { createRouter, createWebHistory } from "vue-router";
import CalendarView from "./views/CalendarView.vue";
import DataView from "./views/DataView.vue";
import PipelinesView from "./views/PipelinesView.vue";
import RunsView from "./views/RunsView.vue";

export const routes = [
  { path: "/", redirect: "/pipelines" },
  { path: "/pipelines", component: PipelinesView, meta: { title: "Pipelines" } },
  { path: "/runs", component: RunsView, meta: { title: "Runs" } },
  { path: "/data", component: DataView, meta: { title: "Data" } },
  { path: "/calendar", component: CalendarView, meta: { title: "Calendar" } },
];

export const router = createRouter({ history: createWebHistory(), routes });
