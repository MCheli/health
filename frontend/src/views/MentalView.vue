<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { api } from '@/api'
import ComponentBars from '@/components/ComponentBars.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'
import LogMood from '@/components/LogMood.vue'
import ScoreCard from '@/components/ScoreCard.vue'
import TrendChart from '@/components/TrendChart.vue'
import { longDate, num, rolling } from '@/lib/format'
import { useLoad } from '@/lib/useLoad'
import { useSession } from '@/stores/session'
import type { ComponentResult, Point, ScoreBlock, SeriesMap } from '@/types'

interface Mental {
  score: ScoreBlock | null
  components: ComponentResult[]
  series: SeriesMap
  moods: { day: string; valence: number; kind: string }[]
  checkins: { day: string; score: number }[]
  ai_ratings: { day: string; component: string; value: number; evidence: string }[]
  mood_logged: boolean
}
const session = useSession()
const { data, error, load } = useLoad(() => api<Mental>('/api/mental'))
onMounted(load)
const s = (k: string): Point[] => data.value?.series[k] ?? []
const M = 'var(--series-mental)'
const P = 'var(--series-physical)'
const EMPTY = 'No data yet. Missing data slowly lowers the score.'
// State of Mind valence -1..+1 shown on 0-100, like the score uses it.
const mood = computed<Point[]>(() => (data.value?.moods ?? []).map((m) => [m.day, (m.valence + 1) * 50]))
const who5 = computed<Point[]>(() => (data.value?.checkins ?? []).map((c) => [c.day, c.score]))
</script>

<template>
  <div class="flex flex-col gap-4 md:gap-5">
    <header>
      <p class="eyebrow">Your days</p>
      <h1 class="mt-1">Mental</h1>
    </header>
    <ErrorState v-if="error" :message="error" @retry="load" />
    <LoadingCards v-else-if="!data" :rings="1" :blocks="2" />
    <div v-else class="flex flex-col gap-4 md:gap-5 fade-in">
      <div class="grid gap-4 md:gap-5 lg:grid-cols-[minmax(0,5fr)_minmax(0,7fr)] items-start">
        <div class="flex flex-col gap-4 md:gap-5 lg:sticky lg:top-24">
          <ScoreCard kind="mental" label="Mental score" :score="data.score" />
          <LogMood v-if="session.isOwnerView" :logged="data.mood_logged" />
        </div>
        <ComponentBars :components="data.components" :color="M" />
      </div>
      <h2 class="mt-2">Your signals</h2>
      <div class="grid gap-4 md:gap-5 md:grid-cols-2">
        <TrendChart
          title="How you say you feel"
          subtitle="0 to 100: State of Mind entries and weekly WHO-5 check-ins"
          empty="No mood or check-in logged yet. Log a State of Mind or do a check-in to start this line."
          :series="[
            { key: 'mood', label: 'Mood (State of Mind)', color: M, points: mood, dots: true },
            { key: 'who5', label: 'WHO-5 check-in', color: P, points: who5, dots: true },
          ]"
          :y-min="0"
          :y-max="100"
        />
        <TrendChart title="People you messaged" subtitle="Per day, 7-day average" :empty="EMPTY" :series="[{ key: 'p', label: 'People', color: M, points: rolling(s('msg_people')) }]" :digits="1" />
        <TrendChart title="Back-and-forth conversations" subtitle="Per day, 7-day average" :empty="EMPTY" :series="[{ key: 't', label: 'Two-way', color: M, points: rolling(s('msg_two_way')) }]" :digits="1" />
        <TrendChart title="Time out, not at work" subtitle="Hours per day, 7-day average" :empty="EMPTY" :series="[{ key: 'a', label: 'Out', color: M, points: rolling(s('outing_hours')) }]" :digits="1" />
        <TrendChart title="Time outside" subtitle="Minutes per day, 7-day average: Watch daylight, walks while out, outdoor workouts, the yard" :empty="EMPTY" :series="[{ key: 'd', label: 'Outside', color: M, points: rolling(s('outside_min')) }]" />
        <TrendChart
          title="Tasks"
          subtitle="Per day, 7-day average"
          :empty="EMPTY"
          :series="[
            { key: 'done', label: 'Done', color: M, points: rolling(s('tasks_completed')) },
            { key: 'added', label: 'Added', color: P, points: rolling(s('tasks_created')) },
          ]"
          :digits="1"
        />
        <TrendChart title="Late-night screen time" subtitle="Minutes after 11 PM on the Macs (not the phone), 7-day average" :empty="EMPTY" :series="[{ key: 'l', label: 'After 11 PM', color: M, points: rolling(s('late_screen_min')) }]" />
      </div>
      <section v-if="data.ai_ratings.length" class="card">
        <h2>AI ratings</h2>
        <p class="text-sm muted mt-1">The soft parts, rated against a written guide with the evidence. Only you see these.</p>
        <div class="overflow-x-auto mt-2">
          <table class="data">
            <tbody>
              <tr v-for="r in data.ai_ratings" :key="r.day + r.component">
                <td class="whitespace-nowrap">{{ longDate(r.day) }}</td>
                <td class="capitalize">{{ r.component }}</td>
                <td class="tabular-nums font-semibold">{{ num(r.value) }}</td>
                <td class="muted min-w-48">{{ r.evidence }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </div>
  </div>
</template>
