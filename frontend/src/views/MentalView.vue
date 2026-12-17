<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '@/api'
import ComponentBars from '@/components/ComponentBars.vue'
import LogMood from '@/components/LogMood.vue'
import ScoreCard from '@/components/ScoreCard.vue'
import TrendChart from '@/components/TrendChart.vue'
import { longDate, num, rolling } from '@/lib/format'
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
const data = ref<Mental | null>(null)
const error = ref('')
onMounted(async () => {
  try {
    data.value = await api<Mental>('/api/mental')
  } catch (e) {
    error.value = (e as Error).message
  }
})
const s = (k: string): Point[] => data.value?.series[k] ?? []
const M = 'var(--series-mental)'
const P = 'var(--series-physical)'
// State of Mind valence -1..+1 shown on 0-100, like the score uses it.
const mood = computed<Point[]>(() => (data.value?.moods ?? []).map((m) => [m.day, (m.valence + 1) * 50]))
const who5 = computed<Point[]>(() => (data.value?.checkins ?? []).map((c) => [c.day, c.score]))
</script>

<template>
  <div class="flex flex-col gap-4">
    <p v-if="error" class="card">{{ error }}</p>
    <template v-if="data">
      <ScoreCard label="Mental" :score="data.score" :color="M" />
      <ComponentBars :components="data.components" :color="M" />
      <section v-if="!data.mood_logged" class="card">
        <h2>Mood (State of Mind)</h2>
        <p class="muted mt-1">No mood logged yet. Log it in Apple Health’s State of Mind (Watch or iPhone); it shows here after the next nightly import.</p>
      </section>
      <LogMood v-if="session.isOwnerView" />
      <div class="grid gap-4 md:grid-cols-2">
        <TrendChart
          v-if="data.mood_logged || who5.length"
          title="How you say you feel (0–100)"
          :series="[
            { key: 'mood', label: 'Mood (State of Mind)', color: M, points: mood, dots: true },
            { key: 'who5', label: 'WHO-5', color: P, points: who5, dots: true },
          ]"
          :y-min="0"
          :y-max="100"
        />
        <TrendChart title="People messaged per day (7-day average)" :series="[{ key: 'p', label: 'People', color: M, points: rolling(s('msg_people')) }]" :digits="1" />
        <TrendChart title="Two-way conversations per day (7-day average)" :series="[{ key: 't', label: 'Two-way', color: M, points: rolling(s('msg_two_way')) }]" :digits="1" />
        <TrendChart title="Hours away from home (7-day average)" :series="[{ key: 'a', label: 'Away', color: M, points: rolling(s('away_hours')) }]" :digits="1" />
        <TrendChart title="Time in daylight (min, 7-day average)" :series="[{ key: 'd', label: 'Daylight', color: M, points: rolling(s('daylight_min')) }]" />
        <TrendChart
          title="Tasks per day (7-day average)"
          :series="[
            { key: 'done', label: 'Done', color: M, points: rolling(s('tasks_completed')) },
            { key: 'added', label: 'Added', color: P, points: rolling(s('tasks_created')) },
          ]"
          :digits="1"
        />
        <TrendChart title="Late-night screen time (min, 7-day average)" :series="[{ key: 'l', label: 'After 11 PM', color: M, points: rolling(s('late_screen_min')) }]" />
      </div>
      <section v-if="data.ai_ratings.length" class="card">
        <h2>AI ratings (only you see these)</h2>
        <table class="w-full text-sm mt-2">
          <tbody>
            <tr v-for="r in data.ai_ratings" :key="r.day + r.component" class="border-t align-top" style="border-color: var(--grid)">
              <td class="py-1 pr-2 whitespace-nowrap">{{ longDate(r.day) }}</td>
              <td class="py-1 pr-2 capitalize">{{ r.component }}</td>
              <td class="py-1 pr-2 tabular-nums">{{ num(r.value) }}</td>
              <td class="py-1 muted">{{ r.evidence }}</td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
  </div>
</template>
