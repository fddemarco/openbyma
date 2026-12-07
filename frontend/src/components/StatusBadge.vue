<script setup lang="ts">
import { computed } from "vue";
import type { RunStatus } from "@/lib/api/client";

const props = defineProps<{ status: RunStatus }>();

const classes: Record<RunStatus, string> = {
  pending: "bg-slate-100 text-slate-700",
  running: "bg-amber-100 text-amber-800",
  success: "bg-emerald-100 text-emerald-800",
  partial: "bg-orange-100 text-orange-800",
  failed: "bg-red-100 text-red-800",
};
const cls = computed(() => classes[props.status]);
</script>

<template>
  <span :class="['rounded-full px-2 py-0.5 text-xs font-medium', cls]">{{ status }}</span>
</template>
