<script setup lang="ts">
import type { PartAvailabilityItem } from '../composables/usePartAvailability'
defineProps<{items:PartAvailabilityItem[]}>()
</script>
<template>
  <div class="part-availability"><span v-for="item in items" :key="item.part" class="part-state" :class="`availability-${item.code}`" :data-part="item.part" :data-state="item.code" :title="item.description" :aria-label="item.description" role="img" tabindex="0">{{item.letter}}<svg class="availability-symbol" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path :d="item.icon" /></svg></span></div>
</template>
