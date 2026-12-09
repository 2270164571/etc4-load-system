<script setup lang="ts">
import { availabilityStates } from '../composables/usePartAvailability'
</script>
<template>
  <div class="availability-legend" aria-label="可用内容颜色说明">
    <span v-for="state in availabilityStates" :key="state.code" class="availability-legend-item">
      <span class="availability-swatch" :class="`availability-${state.code}`" aria-hidden="true"><svg viewBox="0 0 12 12" fill="none"><path :d="state.icon" /></svg></span>
      {{state.label}}
    </span>
  </div>
</template>
