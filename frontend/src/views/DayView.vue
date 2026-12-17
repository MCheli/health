<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@/api'
import ComponentBars from '@/components/ComponentBars.vue'
import { METRIC_LABELS, longDate, num, signed } from '@/lib/format'
import type { ComponentResult } from '@/types'

interface ScoreDetail {
  value: number
  base: number
  adjustment: number
  coverage: number
  components?: ComponentResult[]
}
interface Day {
  day: string
  metrics: { metric: string; value: number; source: string }[]
  score: { config_version: number; scores: Record<string, ScoreDetail> } | null
  bp: { taken_at: string; systolic: number; diastolic: number }[]
  moods: { taken_at: string; valence: number; kind: string }[]
  checkins: { score: number }[]
  ai_ratings: { component: string; value: number; evidence: string; model: string }[]
  review: { summary: string; physical_adjustment: number; mental_adjustment: number; reason: string } | null
}

const route = useRoute()
const router = useRouter()
function yesterday() {
  const d = new Date()
  d.setDate(d.getDate() - 1)
  return d.toLocaleDateString('en-CA')
}
const day = computed(() => (route.params.day as string) || yesterday())
const data = ref<Day | null>(null)
const error = ref('')
async function load() {
  error.value = ''
  try {
    data.value = await api<Day>(`/api/day/${day.value}`)
  } catch (e) {
    error.value = (e as Error).message
  }
}
watch(day, load, { immediate: true })
function shift(n: number) {
  const d = new Date(day.value + 'T12:00:00')
  d.setDate(d.getDate() + n)
  router.push(`/day/${d.toLocaleDateString('en-CA')}`)
}
const COLORS: Record<string, string> = { physical: 'var(--series-physical)', mental: 'var(--series-mental)' }
</script>

<template>
  <div class="flex flex-col gap-4">
    <div class="flex items-center gap-2">
      <button class="btn-quiet" type="button" aria-label="Previous day" @click="shift(-1)">‹</button>
      <input type="date" :value="day" aria-label="Day" @change="router.push(`/day/${($event.target as HTMLInputElement).value}`)" />
      <button class="btn-quiet" type="button" aria-label="Next day" @click="shift(1)">›</button>
      <h1 class="ml-2">{{ longDate(day) }}</h1>
    </div>
    <p v-if="error" class="card">{{ error }}</p>
    <template v-if="data">
      <p v-if="!data.score" class="card muted">No score for this day.</p>
      <template v-else>
        <div class="grid gap-4 md:grid-cols-2">
          <section v-for="(s, key) in data.score.scores" :key="key" class="card">
            <h2 class="capitalize">{{ key }}</h2>
            <p class="text-3xl font-bold tabular-nums">{{ num(s.value, 1) }}</p>
            <p class="text-sm muted">
              formula {{ num(s.base, 1) }} · AI adjustment {{ signed(s.adjustment) }} · coverage {{ num(s.coverage * 100) }}% · config v{{ data.score.config_version }}
            </p>
          </section>
        </div>
        <template v-for="(s, key) in data.score.scores" :key="'c' + key">
          <ComponentBars v-if="s.components" :components="s.components" :color="COLORS[key] ?? COLORS.physical!" />
        </template>
      </template>
      <section v-if="data.review" class="card">
        <h2>AI review</h2>
        <p class="mt-1">{{ data.review.summary }}</p>
        <p class="text-sm muted mt-1">
          Adjustments: physical {{ signed(data.review.physical_adjustment) }}, mental {{ signed(data.review.mental_adjustment) }}<template v-if="data.review.reason"> · {{ data.review.reason }}</template>
        </p>
      </section>
      <section v-if="data.ai_ratings.length" class="card">
        <h2>AI ratings with evidence (only you see these)</h2>
        <ul class="text-sm mt-2">
          <li v-for="r in data.ai_ratings" :key="r.component" class="border-t py-1" style="border-color: var(--grid)">
            <strong class="capitalize">{{ r.component }}</strong> {{ num(r.value) }} <span class="muted">· {{ r.evidence }}</span>
          </li>
        </ul>
      </section>
      <section v-if="data.metrics.length || data.bp.length || data.moods.length" class="card">
        <h2>Every input</h2>
        <table class="w-full text-sm mt-2">
          <tbody>
            <tr v-for="m in data.metrics" :key="m.metric" class="border-t" style="border-color: var(--grid)">
              <td class="py-1">{{ METRIC_LABELS[m.metric] ?? m.metric }}</td>
              <td class="py-1 text-right tabular-nums">{{ num(m.value, m.value % 1 ? 2 : 0) }}</td>
              <td class="py-1 text-right muted">{{ m.source.replace('_', ' ') }}</td>
            </tr>
            <tr v-for="b in data.bp" :key="b.taken_at" class="border-t" style="border-color: var(--grid)">
              <td class="py-1">Blood pressure {{ new Date(b.taken_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }}</td>
              <td class="py-1 text-right tabular-nums">{{ b.systolic }}/{{ b.diastolic }}</td>
              <td class="py-1 text-right muted">apple health</td>
            </tr>
            <tr v-for="m in data.moods" :key="m.taken_at" class="border-t" style="border-color: var(--grid)">
              <td class="py-1">State of Mind ({{ m.kind.replace('_', ' ') }})</td>
              <td class="py-1 text-right tabular-nums">{{ num(m.valence, 2) }}</td>
              <td class="py-1 text-right muted">apple health</td>
            </tr>
            <tr v-for="(c, i) in data.checkins" :key="'w' + i" class="border-t" style="border-color: var(--grid)">
              <td class="py-1">WHO-5</td>
              <td class="py-1 text-right tabular-nums">{{ c.score }}</td>
              <td class="py-1 text-right muted">check-in</td>
            </tr>
          </tbody>
        </table>
      </section>
    </template>
  </div>
</template>
