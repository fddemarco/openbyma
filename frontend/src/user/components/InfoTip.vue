<script setup lang="ts">
import HelpTip from "@/components/HelpTip.vue";
import type { IndicatorInfo } from "@/user/api/client";
import { FAMILY_LABELS, KIND_LABELS } from "@/user/lib/indicators";

defineProps<{ info: IndicatorInfo }>();
</script>

<template>
  <HelpTip
    :label="info.label"
    :meta="`${FAMILY_LABELS[info.family]} · ${KIND_LABELS[info.kind]}`"
    :params="info.params"
    :definition="info.definition"
    :interpretation="info.interpretation"
  >
    <slot>{{ info.label }}</slot>
  </HelpTip>
</template>
