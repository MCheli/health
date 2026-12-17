<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '@/api'
import LogMood from '@/components/LogMood.vue'
import ScoreCard from '@/components/ScoreCard.vue'
import TrendChart, { type ChartSeries } from '@/components/TrendChart.vue'
import { longDate } from '@/lib/format'
import { useSession } from '@/stores/session'
import type { Access, Point, ScoreBlock } from '@/types'

interface Overview {
  access: Access
  physical: ScoreBlock | null
  mental: ScoreBlock | null
  history: { day: string; config_version: number; physical_avg7?: number; mental_avg7?: number }[]
  version_changes: { day: string; version: number }[]
  summary: { day: string; text: string } | null
  mood_logged: boolean
}

const session = useSession()
const data = ref<Overview | null>(null)
const error = ref('')
onMounted(async () => {
  try {
    data.value = await api<Overview>('/api/overview')
  } catch (e) {
    error.value = (e as Error).message
  }
})

const series = computed<ChartSeries[]>(() => {
  const h = data.value?.history ?? []
  const out: ChartSeries[] = []
  if (data.value?.physical)
    out.push({ key: 'p', label: 'Physical', color: 'var(--series-physical)', points: h.filter((r) => r.physical_avg7 !== undefined).map((r) => [r.day, r.physical_avg7!] as Point) })
  if (data.value?.mental)
    out.push({ key: 'm', label: 'Mental', color: 'var(--series-mental)', points: h.filter((r) => r.mental_avg7 !== undefined).map((r) => [r.day, r.mental_avg7!] as Point) })
  return out
})
const markers = computed(() => (data.value?.version_changes ?? []).map((v) => ({ day: v.day, label: `config v${v.version}` })))
</script>

<template>
  <div class="flex flex-col gap-4">
    <p v-if="error" class="card">{{ error }}</p>
    <template v-if="data">
      <div class="grid gap-4 md:grid-cols-2">
        <ScoreCard label="Physical" :score="data.physical" color="var(--series-physical)" :to="data.access.physical_details ? '/physical' : undefined" />
        <ScoreCard label="Mental" :score="data.mental" color="var(--series-mental)" :to="data.access.mental_details ? '/mental' : undefined" />
      </div>
      <TrendChart title="Both scores, 7-day average" :series="series" :y-min="0" :y-max="100" :markers="markers" :digits="1" :height="260" />
      <section v-if="data.summary" class="card">
        <h2>Nightly summary <span class="muted font-normal text-sm">· {{ longDate(data.summary.day) }}</span></h2>
        <p class="mt-1">{{ data.summary.text }}</p>
      </section>
      <LogMood v-if="session.isOwnerView" />
      <p v-if="session.isOwnerView && !data.mood_logged" class="muted text-sm">No mood logged yet.</p>
    </template>
  </div>
</template>
