import createClient from "openapi-fetch";
import type { components, paths } from "./schema";

/** Typed client for the admin API. Regenerate types with `make gen-api`. */
export const api = createClient<paths>({ baseUrl: "" });

export { errorMessage } from "@/lib/errors";

export type Schemas = components["schemas"];
export type Pipeline = Schemas["PipelineRead"];
export type PipelineCreate = Schemas["PipelineCreate"];
export type Run = Schemas["RunRead"];
export type DailySchedule = Schemas["ScheduleRead"];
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
export type CedearMapping = Schemas["CedearMappingRead"];
export type SyncReport = Schemas["SyncReport"];
export type DayDetail = Schemas["DayDetail"];
export type TickerDay = Schemas["TickerDay"];
