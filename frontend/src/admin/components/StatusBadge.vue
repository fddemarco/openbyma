<script setup lang="ts">
import { computed } from "vue";
import type { RunStatus } from "@/admin/api/client";

const props = defineProps<{ status: RunStatus }>();

const classes: Record<RunStatus, string> = {
  pending: "bg-sunken text-ink",
  running: "bg-info-soft text-info",
  success: "bg-ok-soft text-ok",
  partial: "bg-warn-soft text-warn",
  failed: "bg-danger-soft text-danger",
};
const cls = computed(() => classes[props.status]);
</script>

<template>
  <span :class="['rounded-full px-2 py-0.5 text-xs font-medium', cls]">{{ status }}</span>
</template>
