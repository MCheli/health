<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { api } from '@/api'
import ComponentBars from '@/components/ComponentBars.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'
import ScoreCard from '@/components/ScoreCard.vue'
import TrendChart from '@/components/TrendChart.vue'
import { rolling } from '@/lib/format'
import { useLoad } from '@/lib/useLoad'
import type { ComponentResult, Point, ScoreBlock, SeriesMap } from '@/types'

interface Physical {
  score: ScoreBlock | null
  components: ComponentResult[]
  series: SeriesMap
  bp: { day: string; systolic: number; diastolic: number }[]
}
const { data, error, load } = useLoad(() => api<Physical>('/api/physical'))
onMounted(load)
const s = (k: string): Point[] => data.value?.series[k] ?? []
const P = 'var(--series-physical)'
const M = 'var(--series-mental)'
const EMPTY = 'No readings yet. Missing readings slowly lower the score.'
const bpSys = computed<Point[]>(() => (data.value?.bp ?? []).map((r) => [r.day, r.systolic]))
const bpDia = computed<Point[]>(() => (data.value?.bp ?? []).map((r) => [r.day, r.diastolic]))
// 2025 AHA/ACC categories, shown as bands behind the systolic readings.
const BP_BANDS = [
  { from: 0, to: 120, label: 'normal <120' },
  { from: 130, to: 140, label: 'stage 1 130–139' },
]
</script>

<template>
  <div class="flex flex-col gap-4 md:gap-5">
    <header>
      <p class="eyebrow">Your body</p>
      <h1 class="mt-1">Physical</h1>
    </header>
    <ErrorState v-if="error" :message="error" @retry="load" />
    <LoadingCards v-else-if="!data" :rings="1" :blocks="2" />
    <div v-else class="flex flex-col gap-4 md:gap-5 fade-in">
      <div class="grid gap-4 md:gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] items-start">
        <ScoreCard kind="physical" label="Physical score" :score="data.score" class="lg:sticky lg:top-24" />
        <ComponentBars :components="data.components" :color="P" />
      </div>
      <h2 class="mt-2">Your readings</h2>
      <div class="grid gap-4 md:gap-5 md:grid-cols-2">
        <TrendChart title="Weight" subtitle="Pounds, each weigh-in" :empty="EMPTY" :series="[{ key: 'w', label: 'Weight', color: P, points: s('weight_lb'), dots: true }]" :digits="1" />
        <TrendChart title="Body fat" subtitle="Percent, each measurement" :empty="EMPTY" :series="[{ key: 'f', label: 'Body fat', color: P, points: s('body_fat_pct'), dots: true }]" :digits="1" unit="%" />
        <TrendChart title="Resting heart rate" subtitle="Beats per minute, 7-day average; lower is usually fitter" :empty="EMPTY" :series="[{ key: 'r', label: 'Resting HR', color: P, points: rolling(s('resting_hr')) }]" :digits="1" />
        <TrendChart title="Heart rate variability" subtitle="HRV (SDNN) in ms, 7-day average; higher usually means better recovered" :empty="EMPTY" :series="[{ key: 'h', label: 'HRV', color: P, points: rolling(s('hrv_sdnn')) }]" :digits="1" />
        <TrendChart title="Cardio fitness" subtitle="VO2 max (ml/kg/min), as your watch estimates it" :empty="EMPTY" :series="[{ key: 'v', label: 'VO2 max', color: P, points: s('vo2_max'), dots: true }]" :digits="1" />
        <TrendChart
          title="Blood pressure"
          subtitle="mmHg, each reading; shaded: normal and stage 1 for the top number"
          :empty="EMPTY"
          :series="[
            { key: 's', label: 'Systolic (top)', color: P, points: bpSys, dots: true },
            { key: 'd', label: 'Diastolic (bottom)', color: M, points: bpDia, dots: true },
          ]"
          :bands="BP_BANDS"
        />
        <TrendChart title="Steps" subtitle="Per day, 7-day average" :empty="EMPTY" :series="[{ key: 'st', label: 'Steps', color: P, points: rolling(s('steps')) }]" />
        <TrendChart title="Exercise" subtitle="Minutes per day, 7-day average" :empty="EMPTY" :series="[{ key: 'e', label: 'Exercise', color: P, points: rolling(s('exercise_min')) }]" :digits="1" />
        <TrendChart title="Time in daylight" subtitle="Minutes per day, 7-day average" :empty="EMPTY" :series="[{ key: 'dl', label: 'Daylight', color: P, points: rolling(s('daylight_min')) }]" />
        <TrendChart title="Night in bed" subtitle="Hours, 7-day average, from the house: last activity outside the bedroom to the first in the morning" :empty="EMPTY" :series="[{ key: 'sl', label: 'In bed', color: P, points: rolling(s('in_bed_hours')) }]" :digits="1" />
      </div>
    </div>
  </div>
</template>
