<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '@/api'
import ComponentBars from '@/components/ComponentBars.vue'
import ScoreCard from '@/components/ScoreCard.vue'
import TrendChart from '@/components/TrendChart.vue'
import { rolling } from '@/lib/format'
import type { ComponentResult, Point, ScoreBlock, SeriesMap } from '@/types'

interface Physical {
  score: ScoreBlock | null
  components: ComponentResult[]
  series: SeriesMap
  bp: { day: string; systolic: number; diastolic: number }[]
}
const data = ref<Physical | null>(null)
const error = ref('')
onMounted(async () => {
  try {
    data.value = await api<Physical>('/api/physical')
  } catch (e) {
    error.value = (e as Error).message
  }
})
const s = (k: string): Point[] => data.value?.series[k] ?? []
const P = 'var(--series-physical)'
const M = 'var(--series-mental)'
const bpSys = computed<Point[]>(() => (data.value?.bp ?? []).map((r) => [r.day, r.systolic]))
const bpDia = computed<Point[]>(() => (data.value?.bp ?? []).map((r) => [r.day, r.diastolic]))
// 2025 AHA/ACC categories, shown as bands behind the systolic readings.
const BP_BANDS = [
  { from: 0, to: 120, label: 'normal <120' },
  { from: 130, to: 140, label: 'stage 1 130–139' },
]
</script>

<template>
  <div class="flex flex-col gap-4">
    <p v-if="error" class="card">{{ error }}</p>
    <template v-if="data">
      <ScoreCard label="Physical" :score="data.score" :color="P" />
      <ComponentBars :components="data.components" :color="P" />
      <div class="grid gap-4 md:grid-cols-2">
        <TrendChart title="Weight (lb)" :series="[{ key: 'w', label: 'Weight', color: P, points: s('weight_lb'), dots: true }]" :digits="1" />
        <TrendChart title="Body fat (%)" :series="[{ key: 'f', label: 'Body fat', color: P, points: s('body_fat_pct'), dots: true }]" :digits="1" unit="%" />
        <TrendChart title="Resting heart rate (bpm, 7-day average)" :series="[{ key: 'r', label: 'Resting HR', color: P, points: rolling(s('resting_hr')) }]" :digits="1" />
        <TrendChart title="HRV SDNN (ms, 7-day average)" :series="[{ key: 'h', label: 'HRV', color: P, points: rolling(s('hrv_sdnn')) }]" :digits="1" />
        <TrendChart title="VO2 max (ml/kg/min)" :series="[{ key: 'v', label: 'VO2 max', color: P, points: s('vo2_max'), dots: true }]" :digits="1" />
        <TrendChart
          title="Blood pressure readings (mmHg)"
          :series="[
            { key: 's', label: 'Systolic', color: P, points: bpSys, dots: true },
            { key: 'd', label: 'Diastolic', color: M, points: bpDia, dots: true },
          ]"
          :bands="BP_BANDS"
        />
        <TrendChart title="Steps (7-day average)" :series="[{ key: 'st', label: 'Steps', color: P, points: rolling(s('steps')) }]" />
        <TrendChart title="Exercise minutes (7-day average)" :series="[{ key: 'e', label: 'Exercise', color: P, points: rolling(s('exercise_min')) }]" :digits="1" />
        <TrendChart title="Time in daylight (min, 7-day average)" :series="[{ key: 'dl', label: 'Daylight', color: P, points: rolling(s('daylight_min')) }]" />
        <TrendChart title="Sleep (hours, nights the watch was worn)" :series="[{ key: 'sl', label: 'Sleep', color: P, points: s('sleep_hours'), dots: true }]" :digits="1" />
      </div>
    </template>
  </div>
</template>
