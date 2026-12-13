<script setup lang="ts">
import { computed } from "vue";
import type { PeriodReturn } from "@/user/api/client";
import { formatPercent, monthlyTable, returnTone } from "@/user/lib/strategies";

/** Return of each month, newest year first, with the year's compounded total. */
const props = defineProps<{ monthly: PeriodReturn[] }>();

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const rows = computed(() => monthlyTable(props.monthly));
</script>

<template>
  <table class="w-full text-right num text-xs" data-testid="monthly">
    <thead>
      <tr class="text-ink-2">
        <th class="text-left font-normal">Year</th>
        <th v-for="month in MONTHS" :key="month" class="font-normal">{{ month }}</th>
        <th class="font-normal">Year</th>
      </tr>
    </thead>
    <tbody>
      <tr v-for="row in rows" :key="row.year">
        <td class="text-left text-ink-2">{{ row.year }}</td>
        <td
          v-for="(value, index) in row.months"
          :key="index"
          class="px-1 py-0.5"
          :style="{ background: returnTone(value) }"
        >
          {{ value === null ? "" : formatPercent(value) }}
        </td>
        <td class="px-1 font-semibold" :style="{ background: returnTone(row.total) }">
          {{ formatPercent(row.total) }}
        </td>
      </tr>
    </tbody>
  </table>
</template>
