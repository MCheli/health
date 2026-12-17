<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { api } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import ComponentBars from '@/components/ComponentBars.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'
import ScoreRing from '@/components/ScoreRing.vue'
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
const today = new Date().toLocaleDateString('en-CA')
const day = computed(() => (route.params.day as string) || yesterday())
const data = ref<Day | null>(null)
const error = ref('')
async function load() {
  error.value = ''
  data.value = null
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
const KINDS: Record<string, 'physical' | 'mental'> = { physical: 'physical', mental: 'mental' }
const kind = (k: string | number) => KINDS[String(k)] ?? 'physical'
// Physical first, then mental, then anything newer, the same order as everywhere else.
const ORDER = ['physical', 'mental']
const scores = computed(() =>
  Object.entries(data.value?.score?.scores ?? {}).sort(([a], [b]) => (ORDER.indexOf(a) + 1 || 99) - (ORDER.indexOf(b) + 1 || 99)),
)
</script>

<template>
  <div class="flex flex-col gap-4 md:gap-5">
    <header class="flex flex-col gap-3">
      <div>
        <p class="eyebrow">Day by day</p>
        <h1 class="mt-1">{{ longDate(day) }}</h1>
      </div>
      <div class="flex items-center gap-2">
        <button class="btn-quiet btn-icon" type="button" aria-label="Previous day" @click="shift(-1)"><AppIcon name="left" class="w-5 h-5" /></button>
        <input type="date" :value="day" :max="today" aria-label="Choose a day" @change="router.push(`/day/${($event.target as HTMLInputElement).value}`)" />
        <button class="btn-quiet btn-icon" type="button" aria-label="Next day" :disabled="day >= today" @click="shift(1)"><AppIcon name="right" class="w-5 h-5" /></button>
      </div>
    </header>
    <ErrorState v-if="error" :message="error" @retry="load" />
    <LoadingCards v-else-if="!data" :rings="2" :blocks="1" />
    <div v-else class="flex flex-col gap-4 md:gap-5 fade-in">
      <section v-if="!data.score" class="card flex flex-col items-start gap-2">
        <h2>No score for this day</h2>
        <p class="muted">Days before the first import, or days with no data at all, have no score. Try another day.</p>
      </section>
      <template v-else>
        <div class="grid gap-4 md:gap-5 md:grid-cols-2">
          <section v-for="[key, s] in scores" :key="key" class="card flex items-center gap-5">
            <ScoreRing :value="s.value" :color="`var(--series-${kind(key)})`" :track="`var(--${kind(key)}-soft)`" :size="112" :label="`${key} score`" />
            <div class="flex flex-col gap-1 text-sm">
              <h2 class="capitalize">{{ key }}</h2>
              <span>From the readings: <strong class="tabular-nums">{{ num(s.base, 1) }}</strong></span>
              <span>AI nudge: <strong class="tabular-nums">{{ signed(s.adjustment) }}</strong></span>
              <span>Data up to date: <strong class="tabular-nums">{{ num(s.coverage * 100) }}%</strong></span>
              <span class="muted">Scoring version {{ data.score.config_version }}</span>
            </div>
          </section>
        </div>
        <template v-for="[key, s] in scores" :key="'c' + key">
          <ComponentBars v-if="s.components" :components="s.components" :color="`var(--series-${kind(key)})`" :title="`${String(key).charAt(0).toUpperCase()}${String(key).slice(1)}: what went into it`" />
        </template>
      </template>
      <section v-if="data.review" class="card">
        <div class="flex items-center gap-2">
          <AppIcon name="leaf" class="w-5 h-5" style="color: var(--accent)" />
          <h2>The night’s review</h2>
        </div>
        <p class="serif mt-2 text-[1.05rem] leading-relaxed">{{ data.review.summary }}</p>
        <p class="text-sm muted mt-2">
          Nudges: physical {{ signed(data.review.physical_adjustment) }}, mental {{ signed(data.review.mental_adjustment) }}<template v-if="data.review.reason"> · {{ data.review.reason }}</template>
        </p>
      </section>
      <section v-if="data.ai_ratings.length" class="card">
        <h2>AI ratings with evidence</h2>
        <p class="text-sm muted mt-1">Only you see these.</p>
        <ul class="text-sm mt-2">
          <li v-for="r in data.ai_ratings" :key="r.component" class="rule first:border-t-0 py-2">
            <strong class="capitalize">{{ r.component }}</strong> <span class="tabular-nums font-semibold">{{ num(r.value) }}</span> <span class="muted">· {{ r.evidence }}</span>
          </li>
        </ul>
      </section>
      <section v-if="data.metrics.length || data.bp.length || data.moods.length" class="card">
        <h2>Every reading that day</h2>
        <div class="overflow-x-auto mt-2">
          <table class="data">
            <tbody>
              <tr v-for="m in data.metrics" :key="m.metric">
                <td>{{ METRIC_LABELS[m.metric] ?? m.metric }}</td>
                <td class="text-right tabular-nums">{{ num(m.value, m.value % 1 ? 2 : 0) }}</td>
                <td class="text-right muted">{{ m.source.replace('_', ' ') }}</td>
              </tr>
              <tr v-for="b in data.bp" :key="b.taken_at">
                <td>Blood pressure {{ new Date(b.taken_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) }}</td>
                <td class="text-right tabular-nums">{{ b.systolic }}/{{ b.diastolic }}</td>
                <td class="text-right muted">apple health</td>
              </tr>
              <tr v-for="m in data.moods" :key="m.taken_at">
                <td>State of Mind ({{ m.kind.replace('_', ' ') }})</td>
                <td class="text-right tabular-nums">{{ num(m.valence, 2) }}</td>
                <td class="text-right muted">apple health</td>
              </tr>
              <tr v-for="(c, i) in data.checkins" :key="'w' + i">
                <td>WHO-5 check-in</td>
                <td class="text-right tabular-nums">{{ c.score }}</td>
                <td class="text-right muted">check-in</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
      <p v-else-if="data.score" class="card muted">No readings were imported for this day.</p>
    </div>
  </div>
</template>
