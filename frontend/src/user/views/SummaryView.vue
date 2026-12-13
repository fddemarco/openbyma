<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from "vue";
import AddAlert from "@/user/components/AddAlert.vue";
import {
  api,
  errorMessage,
  type SummaryOptions,
  type SummaryPreview,
  type SummaryTemplate,
} from "@/user/api/client";
import {
  NOTABLE_RANKS,
  NUMBER_FIELDS,
  SECTION_ALERTS,
  SECTION_HELP,
  THRESHOLD_FIELDS,
  moveItem,
  parseHorizons,
  parseSymbols,
  readingTime,
  type NumberField,
  type ThresholdField,
} from "@/user/lib/summary";

type Tab = "sections" | "criteria" | "profiles";

const spec = ref<SummaryTemplate | null>(null);
const saved = ref("");
const options = ref<SummaryOptions | null>(null);
const preview = ref<SummaryPreview | null>(null);
const tab = ref<Tab>("sections");
const error = ref<string | null>(null);
const notice = ref<string | null>(null);
const previewing = ref(false);
const busy = ref(false);
let timer: ReturnType<typeof setTimeout> | undefined;

const dirty = computed(() => spec.value !== null && JSON.stringify(spec.value) !== saved.value);
const metricNames = computed(() => Object.entries(options.value?.metrics ?? {}));

function adopt(template: SummaryTemplate) {
  spec.value = template;
  saved.value = JSON.stringify(template);
}

async function load() {
  const [template, settings] = await Promise.all([
    api.GET("/api/summary/template"),
    api.GET("/api/summary/options"),
  ]);
  if (template.data) adopt(template.data);
  if (settings.data) options.value = settings.data;
  await refresh();
}

async function refresh() {
  if (!spec.value) return;
  previewing.value = true;
  const res = await api.POST("/api/summary/preview", { body: spec.value });
  previewing.value = false;
  if (res.data) {
    preview.value = res.data;
    error.value = null;
  } else error.value = errorMessage(res.error);
}

// Re-render the preview shortly after the last edit.
watch(
  spec,
  () => {
    clearTimeout(timer);
    timer = setTimeout(refresh, 600);
  },
  { deep: true },
);
onBeforeUnmount(() => clearTimeout(timer));

async function save() {
  if (!spec.value) return;
  busy.value = true;
  const res = await api.PUT("/api/summary/template", { body: spec.value });
  busy.value = false;
  if (res.data) {
    adopt(res.data);
    notice.value = "Saved. The weekly job uses this template.";
  } else error.value = errorMessage(res.error);
}

async function reset() {
  busy.value = true;
  const res = await api.DELETE("/api/summary/template");
  busy.value = false;
  if (res.data) {
    adopt(res.data);
    notice.value = "Back to the defaults.";
  }
}

async function send() {
  busy.value = true;
  notice.value = null;
  const res = await api.POST("/api/summary/send");
  busy.value = false;
  if (res.data) notice.value = `Sent "${res.data.subject}" to ${res.data.recipients.join(", ")}.`;
  else error.value = errorMessage(res.error);
}

function move(index: number, delta: number) {
  if (spec.value) spec.value.sections = moveItem(spec.value.sections, index, delta);
}

function numberValue(field: NumberField): number {
  return spec.value ? spec.value.criteria[field.key] / (field.scale ?? 1) : 0;
}
function setNumber(field: NumberField, event: Event) {
  const value = Number((event.target as HTMLInputElement).value);
  if (spec.value && Number.isFinite(value)) {
    spec.value.criteria[field.key] = value * (field.scale ?? 1);
  }
}

function thresholdValue(field: ThresholdField): number {
  const value = spec.value ? spec.value.criteria.portfolio[field.key] : 0;
  return field.percent ? +(value * 100).toFixed(4) : value;
}
function setThreshold(field: ThresholdField, event: Event) {
  const value = Number((event.target as HTMLInputElement).value);
  if (spec.value && Number.isFinite(value)) {
    spec.value.criteria.portfolio[field.key] = field.percent ? value / 100 : value;
  }
}

function addCheck(profileIndex: number) {
  spec.value?.profiles[profileIndex]!.checks.push({
    metric: "trailing_pe",
    comparison: "max",
    value: 20,
  });
}

onMounted(load);
</script>

<template>
  <div class="space-y-4">
    <div class="flex flex-wrap items-baseline gap-3">
      <h1 class="text-xl font-semibold">Weekly summary</h1>
      <span class="text-sm text-ink-2">
        Pick the sections and criteria; the weekly job fills the saved template and emails it.
      </span>
    </div>

    <div v-if="spec" class="card flex flex-wrap items-center gap-2 text-sm">
      <button class="btn btn-primary" :disabled="busy || !dirty" @click="save">
        {{ dirty ? "Save template" : "Saved" }}
      </button>
      <button class="btn" :disabled="busy" @click="reset">Reset to defaults</button>
      <button
        class="btn"
        :disabled="busy || !options?.mail_configured || dirty"
        :title="
          options?.mail_configured
            ? dirty
              ? 'Save first: the saved template is sent'
              : ''
            : 'Set GMAIL_USER and GMAIL_APP_PASSWORD in .env'
        "
        @click="send"
      >
        Send now
      </button>
      <span v-if="options" class="text-ink-2">
        <template v-if="options.mail_configured">To {{ options.recipients.join(", ") }}</template>
        <template v-else>Email is off: set GMAIL_USER and GMAIL_APP_PASSWORD in .env</template>
      </span>
      <span v-if="notice" class="ml-auto text-ok" role="status">{{ notice }}</span>
    </div>

    <p v-if="error" class="card text-sm text-danger">{{ error }}</p>

    <div v-if="spec" class="grid gap-4 lg:grid-cols-[30rem_1fr]">
      <section class="card space-y-3 text-sm">
        <div class="flex gap-1" role="tablist">
          <button
            v-for="(label, key) in {
              sections: 'Sections',
              criteria: 'Criteria',
              profiles: 'Fundamentals',
            }"
            :key="key"
            role="tab"
            :aria-selected="tab === key"
            :class="['btn', tab === key ? 'btn-primary' : '']"
            @click="tab = key"
          >
            {{ label }}
          </button>
        </div>

        <div v-if="tab === 'sections'" class="space-y-3">
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Subject ({date} is the data's date)</span>
            <input v-model="spec.subject" class="input" aria-label="Subject" />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Intro (optional)</span>
            <textarea v-model="spec.intro" rows="2" class="input" aria-label="Intro" />
          </label>
          <ol class="space-y-2">
            <li
              v-for="(section, index) in spec.sections"
              :key="section.kind"
              class="rounded border border-line p-2"
              :class="section.enabled ? '' : 'opacity-60'"
            >
              <div class="flex items-center gap-2">
                <input
                  v-model="section.enabled"
                  type="checkbox"
                  :aria-label="`Include ${section.title}`"
                />
                <input
                  v-model="section.title"
                  class="input flex-1"
                  :aria-label="`Title of ${section.kind}`"
                />
                <label class="flex items-center gap-1 text-xs text-ink-2">
                  rows
                  <input
                    v-model.number="section.limit"
                    type="number"
                    min="1"
                    max="50"
                    class="input w-16"
                    :aria-label="`Rows of ${section.kind}`"
                  />
                </label>
                <button
                  class="btn px-2"
                  :disabled="index === 0"
                  :aria-label="`Move ${section.title} up`"
                  @click="move(index, -1)"
                >
                  &uarr;
                </button>
                <button
                  class="btn px-2"
                  :disabled="index === spec.sections.length - 1"
                  :aria-label="`Move ${section.title} down`"
                  @click="move(index, 1)"
                >
                  &darr;
                </button>
              </div>
              <div class="mt-1 flex items-start gap-2">
                <p class="flex-1 text-xs text-ink-2">{{ SECTION_HELP[section.kind] }}</p>
                <AddAlert
                  v-if="SECTION_ALERTS[section.kind]"
                  origin="summary"
                  small
                  :preset-keys="
                    SECTION_ALERTS[section.kind]?.length ? SECTION_ALERTS[section.kind] : undefined
                  "
                  button-label="Alert me"
                />
              </div>
            </li>
          </ol>
        </div>

        <div v-else-if="tab === 'criteria'" class="space-y-3">
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Horizons (trading days)</span>
            <input
              :value="spec.criteria.horizons.join(', ')"
              class="input"
              aria-label="Horizons"
              @change="
                spec.criteria.horizons = parseHorizons(($event.target as HTMLInputElement).value)
              "
            />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Benchmarks</span>
            <input
              :value="spec.criteria.benchmarks.join(', ')"
              class="input"
              aria-label="Benchmarks"
              @change="
                spec.criteria.benchmarks = parseSymbols(($event.target as HTMLInputElement).value)
              "
            />
          </label>
          <label class="flex flex-col gap-1">
            <span class="text-ink-2">Notable movers are ranked by</span>
            <select v-model="spec.criteria.notable_by" class="input" aria-label="Notable by">
              <option v-for="(label, key) in NOTABLE_RANKS" :key="key" :value="key">
                {{ label }}
              </option>
            </select>
          </label>
          <label class="flex items-center gap-2">
            <input v-model="spec.criteria.include_etfs" type="checkbox" />
            ETFs can be notable movers
          </label>
          <div class="grid grid-cols-2 gap-3">
            <label v-for="field in NUMBER_FIELDS" :key="field.key" class="flex flex-col gap-1">
              <span class="text-ink-2">{{ field.label }}</span>
              <input
                type="number"
                :step="field.step"
                min="0"
                class="input"
                :aria-label="field.label"
                :value="numberValue(field)"
                @change="setNumber(field, $event)"
              />
              <span class="text-xs text-ink-2">{{ field.help }}</span>
            </label>
          </div>
          <h3 class="pt-2 font-semibold">
            Portfolio rules
            <RouterLink to="/rules" class="ml-1 text-xs font-normal text-accent hover:underline">
              how they work
            </RouterLink>
          </h3>
          <div class="grid grid-cols-2 gap-3">
            <label v-for="field in THRESHOLD_FIELDS" :key="field.key" class="flex flex-col gap-1">
              <span class="text-ink-2">{{ field.label }}</span>
              <input
                type="number"
                :step="field.step"
                min="0"
                class="input"
                :aria-label="field.label"
                :value="thresholdValue(field)"
                @change="setThreshold(field, $event)"
              />
              <span class="text-xs text-ink-2">{{ field.help }}</span>
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Strong trends: max. distance from the high (%)</span>
              <input
                type="number"
                min="0"
                max="100"
                class="input"
                aria-label="Trend distance from high"
                :value="Math.round(spec.criteria.trend_from_high * 100)"
                @change="
                  spec.criteria.trend_from_high =
                    Number(($event.target as HTMLInputElement).value) / 100
                "
              />
            </label>
            <label class="flex flex-col gap-1">
              <span class="text-ink-2">Strategies replayed over (years)</span>
              <input
                v-model.number="spec.criteria.strategy_years"
                type="number"
                min="1"
                max="20"
                class="input"
                aria-label="Strategy years"
              />
              <span class="text-xs text-ink-2">
                <RouterLink to="/strategies" class="text-accent hover:underline">
                  Compare strategies
                </RouterLink>
              </span>
            </label>
          </div>
        </div>

        <div v-else class="space-y-3">
          <p class="text-xs text-ink-2">
            Each stock gets the first profile whose sectors (Yahoo's), industry words and minimum
            revenue growth all match; leave a list empty to match any. Ratios are fractions (0.15 =
            15%) except debt / equity and dividend yield, in percent.
          </p>
          <details
            v-for="(profile, profileIndex) in spec.profiles"
            :key="profile.key"
            class="rounded border border-line p-2"
          >
            <summary class="cursor-pointer font-medium">
              {{ profile.label }}
              <span class="text-xs font-normal text-ink-2">
                &middot; {{ profile.checks.length }} checks
              </span>
            </summary>
            <div class="mt-2 space-y-2">
              <label class="flex flex-col gap-1">
                <span class="text-ink-2">Label</span>
                <input
                  v-model="profile.label"
                  class="input"
                  :aria-label="`Label of ${profile.key}`"
                />
              </label>
              <label class="flex flex-col gap-1">
                <span class="text-ink-2">Sectors</span>
                <input
                  :value="profile.sectors.join(', ')"
                  class="input"
                  :aria-label="`Sectors of ${profile.key}`"
                  @change="
                    profile.sectors = ($event.target as HTMLInputElement).value
                      .split(',')
                      .map((part) => part.trim())
                      .filter(Boolean)
                  "
                />
              </label>
              <div class="grid grid-cols-2 gap-2">
                <label class="flex flex-col gap-1">
                  <span class="text-ink-2">Industry words</span>
                  <input
                    :value="profile.industry_words.join(', ')"
                    class="input"
                    :aria-label="`Industry words of ${profile.key}`"
                    @change="
                      profile.industry_words = ($event.target as HTMLInputElement).value
                        .split(',')
                        .map((part) => part.trim())
                        .filter(Boolean)
                    "
                  />
                </label>
                <label class="flex flex-col gap-1">
                  <span class="text-ink-2">Min. revenue growth</span>
                  <input
                    :value="profile.min_revenue_growth ?? ''"
                    type="number"
                    step="0.05"
                    class="input"
                    :aria-label="`Minimum growth of ${profile.key}`"
                    @change="
                      profile.min_revenue_growth =
                        ($event.target as HTMLInputElement).value === ''
                          ? null
                          : Number(($event.target as HTMLInputElement).value)
                    "
                  />
                </label>
              </div>
              <table class="w-full">
                <tbody>
                  <tr v-for="(threshold, checkIndex) in profile.checks" :key="checkIndex">
                    <td class="py-1 pr-1">
                      <select
                        v-model="threshold.metric"
                        class="input"
                        :aria-label="`Metric ${checkIndex + 1} of ${profile.key}`"
                      >
                        <option v-for="[key, label] in metricNames" :key="key" :value="key">
                          {{ label }}
                        </option>
                      </select>
                    </td>
                    <td class="pr-1">
                      <select v-model="threshold.comparison" class="input w-24">
                        <option value="max">at most</option>
                        <option value="min">at least</option>
                      </select>
                    </td>
                    <td class="pr-1">
                      <input
                        v-model.number="threshold.value"
                        type="number"
                        step="any"
                        class="input w-24"
                        :aria-label="`Value ${checkIndex + 1} of ${profile.key}`"
                      />
                    </td>
                    <td>
                      <button
                        class="btn btn-danger px-2"
                        :aria-label="`Remove check ${checkIndex + 1}`"
                        @click="profile.checks.splice(checkIndex, 1)"
                      >
                        &times;
                      </button>
                    </td>
                  </tr>
                </tbody>
              </table>
              <button class="btn" @click="addCheck(profileIndex)">Add check</button>
            </div>
          </details>
        </div>
      </section>

      <section class="card min-w-0 space-y-2">
        <div class="flex items-baseline gap-2 text-sm">
          <h2 class="font-semibold">Preview</h2>
          <span v-if="preview" class="text-ink-2" data-testid="reading-time">
            {{ preview.rendered.words }} words, {{ readingTime(preview.rendered.minutes) }}
          </span>
          <span v-if="previewing" class="text-ink-3">updating&hellip;</span>
        </div>
        <iframe
          v-if="preview"
          title="Email preview"
          class="h-[60rem] w-full rounded border border-line bg-sunken"
          sandbox=""
          :srcdoc="preview.rendered.html"
        />
      </section>
    </div>
  </div>
</template>
