<script setup lang="ts">
defineProps<{ warnings: string[] }>();
</script>

<template>
  <div class="rounded bg-amber-50 p-2 text-xs text-amber-900">
    <p class="mb-1 font-medium">
      {{ warnings.length }} warning{{ warnings.length === 1 ? "" : "s" }}
    </p>
    <ul class="max-h-64 list-disc space-y-0.5 overflow-auto pl-4">
      <li v-for="(w, i) in warnings" :key="i" class="font-mono break-words">{{ w }}</li>
    </ul>
  </div>
</template>
