---
name: add-page
description: Add a new page/view to the Vue frontend, wired to the typed API client and the nav. Use for any new UI screen.
---

# Add a UI page (Vue 3)

Pick the app first: the admin UI (`frontend/src/admin`, talks to the admin API) or the user UI (`frontend/src/user`, each person's own data). Below, `<app>` is `admin` or `user`. A page never imports from the other app (`src/apps.test.ts` fails if it does); code both need goes in `src/components` or `src/lib` and imports neither.

1. Make sure the backend endpoint exists in that app and the types are current. Run `make gen-api` if the API changed (see the `add-endpoint` skill).
2. Create `frontend/src/<app>/views/<Name>View.vue`:
   ```vue
   <script setup lang="ts">
   import { onMounted, ref } from "vue";
   import { api, errorMessage, type Run } from "@/admin/api/client";

   const items = ref<Run[]>([]);
   const error = ref<string | null>(null);

   onMounted(async () => {
     const res = await api.GET("/api/runs");
     if (res.error) error.value = errorMessage(res.error);
     else items.value = res.data;
   });
   </script>

   <template>
     <section class="card">
       <h2 class="mb-3 text-lg font-semibold">Title</h2>
       <p v-if="error" class="text-sm text-red-600">{{ error }}</p>
       <!-- ... -->
     </section>
   </template>
   ```
3. Register it in `frontend/src/<app>/router.ts`: `{ path: "/<name>", component: <Name>View, meta: { title: "<Title>" } }`. Routes with `meta.title` appear in the nav automatically.
4. Put reusable pieces in `frontend/src/<app>/components/` (or `src/components/` if both apps use them and they need no API client), and colocate a `*.test.ts` that uses `@testing-library/vue`.
5. Style with Tailwind and the shared `.card`, `.btn`, `.btn-primary`, `.input` and `.table` classes.
   - Keep data shaping in the backend (SQL, see `add-endpoint`); the page only formats. Put pure helpers in `src/<app>/lib/*.ts` (or the shared `src/lib`) with unit tests (see `lib/calendar.ts`).
   - Charts: follow the `choose-chart` skill to pick lightweight-charts, Vega-Lite or plain HTML.
   - Charts and heatmaps: shade magnitude with one hue (the validated `SHADES` ramp in `lib/calendar.ts`), show status as icon + count, never color alone, and give every mark a `title`/`aria-label`.
   - Keep shareable state (selected month, filters) in the URL query.
6. Run `make lint test`. Then check http://localhost:5173/<name> (admin) or http://localhost:5174/<name> (user) in the headless browser, following "Verify in a browser" in the `run-dev` skill. Check that the data renders, that every interaction works (clicks, `HelpTip` explanations, URL query state), that the console has no errors, and that the laptop layout (1280 px wide) holds. Start the servers through `.claude/bin/session-bound` and stop them when you're done.
