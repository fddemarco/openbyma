<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { RouterLink } from "vue-router";
import {
  type AlertTarget,
  conditionsFor,
  inputToValue,
  isDuplicate,
  loadAlertOptions,
  presetsFor,
  ruleBody,
  unitSuffix,
  valueToInput,
} from "@/user/lib/alerts";
import {
  api,
  errorMessage,
  type AlertCondition,
  type AlertOptions,
  type AlertPreset,
  type AlertRule,
  type InstrumentLine,
} from "@/user/api/client";

/** One button that opens a dialog: one-click presets, or a rule of your own. */
const props = withDefaults(
  defineProps<{
    symbol?: string;
    market?: InstrumentLine["market"];
    strategyKey?: string;
    strategyName?: string;
    origin: string;
    /** Only these presets (keys); all usable ones when unset. */
    presetKeys?: string[];
    /** Hides presets that need a position or a target the instrument lacks. */
    line?: Pick<InstrumentLine, "quantity" | "target_price"> | null;
    /** Prefills price conditions (the latest close, a target). */
    price?: number | null;
    buttonLabel?: string;
    small?: boolean;
  }>(),
  { buttonLabel: "Add alert", small: false },
);

const emit = defineEmits<{ added: [rule: AlertRule] }>();

const open = ref(false);
const options = ref<AlertOptions | null>(null);
const rules = ref<AlertRule[]>([]);
const condition = ref<AlertCondition | "">("");
const valueText = ref("");
const email = ref(true);
const error = ref<string | null>(null);
const added = ref<string[]>([]);
const trigger = ref<HTMLButtonElement | null>(null);
const closeButton = ref<HTMLButtonElement | null>(null);
const titleId = useId();

const target = computed<AlertTarget>(() => ({
  symbol: props.symbol,
  market: props.market,
  strategyKey: props.strategyKey,
  origin: props.origin,
}));
const title = computed(() =>
  props.strategyKey
    ? `Alert on ${props.strategyName ?? props.strategyKey}`
    : props.symbol
      ? `Alert on ${props.symbol}`
      : "Alert on all my instruments",
);
const conditions = computed(() =>
  options.value ? conditionsFor(options.value, target.value) : [],
);
const presets = computed(() =>
  options.value && !props.strategyKey
    ? presetsFor(options.value, props.presetKeys, props.line)
    : [],
);
const selected = computed(() =>
  conditions.value.find((info) => info.condition === condition.value),
);

watch(condition, () => {
  const info = selected.value;
  valueText.value =
    info?.unit === "price"
      ? props.price
        ? String(+props.price.toFixed(2))
        : ""
      : valueToInput(info, info?.default ?? null);
});

function onKeydown(event: KeyboardEvent) {
  if (event.key === "Escape") open.value = false;
}

watch(open, async (isOpen) => {
  if (isOpen) {
    document.addEventListener("keydown", onKeydown);
    error.value = null;
    added.value = [];
    const [loaded, existing] = await Promise.all([
      loadAlertOptions(),
      api.GET("/api/alerts/rules"),
    ]);
    options.value = loaded;
    rules.value = existing.data ?? [];
    if (!condition.value) condition.value = conditions.value[0]?.condition ?? "";
    await nextTick();
    closeButton.value?.focus();
  } else {
    document.removeEventListener("keydown", onKeydown);
    trigger.value?.focus();
  }
});

onBeforeUnmount(() => document.removeEventListener("keydown", onKeydown));

async function save(chosen: AlertCondition, value: number | null, key: string) {
  const body = ruleBody(target.value, chosen, value, email.value);
  if (isDuplicate(rules.value, body)) {
    added.value = [...added.value, key];
    return;
  }
  const { data, error: requestError } = await api.POST("/api/alerts/rules", { body });
  if (requestError || !data) {
    error.value = errorMessage(requestError);
    return;
  }
  rules.value = [...rules.value, data];
  added.value = [...added.value, key];
  emit("added", data);
}

function addPreset(preset: AlertPreset) {
  return save(preset.condition, preset.value ?? null, preset.key);
}

function addCustom() {
  if (!selected.value) return;
  const value = inputToValue(selected.value, valueText.value);
  if (selected.value.unit && value === null) {
    error.value = "Enter a value.";
    return;
  }
  error.value = null;
  return save(selected.value.condition, value, `custom-${condition.value}-${valueText.value}`);
}
</script>

<template>
  <span class="inline-flex">
    <button
      ref="trigger"
      type="button"
      :class="['btn', small ? 'px-2 py-0.5 text-xs' : '']"
      :aria-label="
        buttonLabel.length < 3 ? `Add an alert on ${symbol ?? 'all my instruments'}` : undefined
      "
      :title="buttonLabel.length < 3 ? 'Add alert' : undefined"
      aria-haspopup="dialog"
      :aria-expanded="open"
      @click.stop.prevent="open = true"
    >
      {{ buttonLabel }}
    </button>
    <Teleport to="body">
      <div
        v-if="open"
        class="fixed inset-0 z-50 flex items-center justify-center bg-scrim p-4"
        @click.self="open = false"
      >
        <div
          role="dialog"
          aria-modal="true"
          :aria-labelledby="titleId"
          class="max-h-full w-full max-w-lg space-y-4 overflow-y-auto rounded-lg bg-surface p-6 text-left text-sm text-ink shadow-xl"
        >
          <div class="flex items-start justify-between gap-4">
            <h3 :id="titleId" class="text-base font-semibold">{{ title }}</h3>
            <button
              ref="closeButton"
              type="button"
              class="rounded px-1 text-lg leading-none text-ink-3 hover:text-ink"
              aria-label="Close"
              @click="open = false"
            >
              &times;
            </button>
          </div>

          <p v-if="!options" class="text-ink-2">Loading&hellip;</p>

          <section v-if="presets.length" class="space-y-2">
            <h4 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">One click</h4>
            <ul class="space-y-1.5">
              <li
                v-for="preset in presets"
                :key="preset.key"
                class="flex items-start justify-between gap-3"
              >
                <div>
                  <p class="font-medium">{{ preset.label }}</p>
                  <p class="text-xs text-ink-2">
                    {{ preset.description }} <span class="text-ink-3">({{ preset.source }})</span>
                  </p>
                </div>
                <button
                  type="button"
                  class="btn shrink-0 px-2 py-0.5 text-xs"
                  :disabled="added.includes(preset.key)"
                  @click="addPreset(preset)"
                >
                  {{ added.includes(preset.key) ? "Added" : "Add" }}
                </button>
              </li>
            </ul>
          </section>

          <form v-if="conditions.length" class="space-y-2" @submit.prevent="addCustom">
            <h4 class="text-xs font-semibold tracking-wide text-ink-2 uppercase">
              {{ presets.length ? "Or your own rule" : "Rule" }}
            </h4>
            <div class="flex flex-wrap items-end gap-2">
              <label class="flex flex-col gap-1" :for="`${titleId}-condition`">
                <span class="text-xs text-ink-2">When</span>
                <select :id="`${titleId}-condition`" v-model="condition" class="input">
                  <option v-for="info in conditions" :key="info.condition" :value="info.condition">
                    {{ info.label }}
                  </option>
                </select>
              </label>
              <label v-if="selected?.unit" class="flex flex-col gap-1" :for="`${titleId}-value`">
                <span class="text-xs text-ink-2">Value ({{ unitSuffix(selected) }})</span>
                <input
                  :id="`${titleId}-value`"
                  v-model="valueText"
                  class="input w-28 text-right num"
                  inputmode="decimal"
                />
              </label>
              <button
                type="submit"
                class="btn btn-primary"
                :disabled="added.includes(`custom-${condition}-${valueText}`)"
              >
                {{ added.includes(`custom-${condition}-${valueText}`) ? "Added" : "Add" }}
              </button>
            </div>
            <p v-if="selected" class="text-xs text-ink-2">{{ selected.description }}</p>
          </form>

          <label class="flex items-center gap-2 text-xs text-ink-2">
            <input v-model="email" type="checkbox" />
            Also list it in the weekly email
          </label>
          <p v-if="error" class="text-danger">{{ error }}</p>
          <p class="text-xs text-ink-2">
            Alerts fire once when the rule starts to hold, after each check (the weekly run, or
            <RouterLink to="/alerts" class="link" @click="open = false">Check now</RouterLink> on
            the Alerts page).
          </p>
        </div>
      </div>
    </Teleport>
  </span>
</template>
