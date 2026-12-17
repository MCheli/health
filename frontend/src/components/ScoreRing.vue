<script setup lang="ts">
// A 0-100 score as a ring: the coloured arc is the score, the pale track the rest. The number
// sits in the middle. The arc grows in once on load (instant with reduced motion).
import { computed, onMounted, ref } from 'vue'
import { num } from '@/lib/format'

const props = withDefaults(
  defineProps<{ value: number | null; color: string; track: string; size?: number; label: string }>(),
  { size: 132 },
)
const STROKE = 11
const r = computed(() => (props.size - STROKE) / 2)
const circ = computed(() => 2 * Math.PI * r.value)
const shown = ref(false)
onMounted(() => requestAnimationFrame(() => (shown.value = true)))
const offset = computed(() => {
  const v = Math.max(0, Math.min(100, props.value ?? 0))
  return circ.value * (1 - (shown.value ? v : 0) / 100)
})
</script>

<template>
  <div
    class="relative shrink-0"
    :style="{ width: `${size}px`, height: `${size}px` }"
    role="img"
    :aria-label="value === null ? `${label}: no score yet` : `${label}: ${num(value)} out of 100`"
  >
    <svg :width="size" :height="size" :viewBox="`0 0 ${size} ${size}`" class="-rotate-90">
      <circle :cx="size / 2" :cy="size / 2" :r="r" fill="none" :stroke="track" :stroke-width="STROKE" />
      <circle
        v-if="value !== null"
        :cx="size / 2"
        :cy="size / 2"
        :r="r"
        fill="none"
        :stroke="color"
        :stroke-width="STROKE"
        stroke-linecap="round"
        :stroke-dasharray="circ"
        :stroke-dashoffset="offset"
        class="ring-arc"
      />
    </svg>
    <div class="absolute inset-0 flex flex-col items-center justify-center" aria-hidden="true">
      <span class="serif font-semibold tabular-nums leading-none" :style="{ fontSize: `${size * 0.32}px` }">{{ value === null ? '–' : num(value) }}</span>
      <span class="text-xs muted mt-1">of 100</span>
    </div>
  </div>
</template>

<style scoped>
.ring-arc {
  transition: stroke-dashoffset 900ms cubic-bezier(0.22, 1, 0.36, 1);
}
</style>
