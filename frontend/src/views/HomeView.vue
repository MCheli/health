<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { api } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'
import LogMood from '@/components/LogMood.vue'
import MoversCard from '@/components/MoversCard.vue'
import ScoreCard from '@/components/ScoreCard.vue'
import TrendChart, { type ChartSeries } from '@/components/TrendChart.vue'
import { greeting, longDate } from '@/lib/format'
import { useLoad } from '@/lib/useLoad'
import { useSession } from '@/stores/session'
import type { Access, Movers, Point, ScoreBlock } from '@/types'

interface Overview {
  access: Access
  today?: string
  physical: ScoreBlock | null
  mental: ScoreBlock | null
  history: { day: string; config_version: number; physical_avg7?: number; mental_avg7?: number }[]
  version_changes: { day: string; version: number }[]
  summary: { day: string; text: string } | null
  movers: Movers | null
  mood_logged: boolean
}

const session = useSession()
const { data, error, load } = useLoad(() => api<Overview>('/api/overview'))
onMounted(load)

const series = computed<ChartSeries[]>(() => {
  const h = data.value?.history ?? []
  const out: ChartSeries[] = []
  if (data.value?.physical)
    out.push({ key: 'p', label: 'Physical', color: 'var(--series-physical)', points: h.filter((r) => r.physical_avg7 !== undefined).map((r) => [r.day, r.physical_avg7!] as Point) })
  if (data.value?.mental)
    out.push({ key: 'm', label: 'Mental', color: 'var(--series-mental)', points: h.filter((r) => r.mental_avg7 !== undefined).map((r) => [r.day, r.mental_avg7!] as Point) })
  return out
})
const markers = computed(() => (data.value?.version_changes ?? []).map((v) => ({ day: v.day, label: `scoring v${v.version}` })))
const today = computed(() => longDate(data.value?.today ?? new Date().toLocaleDateString('en-CA')))
const owner = computed(() => (session.access && !session.access.is_self ? session.access.owner_name : null))
</script>

<template>
  <div class="flex flex-col gap-4 md:gap-5">
    <header>
      <p class="eyebrow">{{ today }}</p>
      <h1 class="mt-1">{{ owner ? `${owner}’s scores` : greeting() }}</h1>
    </header>
    <ErrorState v-if="error" :message="error" @retry="load" />
    <LoadingCards v-else-if="!data" :rings="2" :blocks="1" />
    <div v-else class="flex flex-col gap-4 md:gap-5 fade-in">
      <div class="grid gap-4 md:gap-5 md:grid-cols-2">
        <ScoreCard kind="physical" label="Physical" :score="data.physical" :to="data.access.physical_details ? '/physical' : undefined" />
        <ScoreCard kind="mental" label="Mental" :score="data.mental" :to="data.access.mental_details ? '/mental' : undefined" />
      </div>
      <TrendChart
        title="Both scores over time"
        subtitle="7-day average, 0 to 100. Drag or hover to see a day."
        empty="No scores yet. They start after the first nightly import."
        :series="series"
        :y-min="0"
        :y-max="100"
        :markers="markers"
        :digits="1"
        :height="240"
      />
      <section v-if="data.summary" class="card" aria-labelledby="summary-title">
        <div class="flex items-center gap-2">
          <AppIcon name="leaf" class="w-5 h-5" style="color: var(--accent)" />
          <h2 id="summary-title">Last night’s note</h2>
          <span class="ml-auto text-sm muted">{{ longDate(data.summary.day) }}</span>
        </div>
        <p class="serif mt-2 text-[1.08rem] leading-relaxed" style="font-variation-settings: 'SOFT' 100, 'opsz' 14">{{ data.summary.text }}</p>
      </section>
      <MoversCard v-if="(data.physical && data.access.physical_details) || (data.mental && data.access.mental_details)" :movers="data.movers" />
      <LogMood v-if="session.isOwnerView" :logged="data.mood_logged" />
    </div>
  </div>
</template>
