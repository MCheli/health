<script setup lang="ts">
import { onMounted } from 'vue'
import { api } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'
import { COMPONENT_ABOUT, SCORE_ABOUT } from '@/lib/explain'
import { useLoad } from '@/lib/useLoad'

interface InputSpec {
  key: string
  label: string
  weight?: number
  half_life_days?: number
  window_days?: number
  reference?: string
}
interface Component {
  key: string
  label: string
  weight: number
  inputs: InputSpec[]
  ai_input?: InputSpec & { max_age_days?: number }
  formula_cap?: number
}
interface Method {
  version: number
  note: string
  config: {
    floor: number
    ai_adjust_limit: number
    scores: { key: string; label: string; components: Component[] }[]
    rubrics: Record<string, string>
  }
}
const { data, error, load } = useLoad(() => api<Method>('/api/method'))
onMounted(load)
</script>

<template>
  <div class="flex flex-col gap-4 md:gap-5">
    <header>
      <p class="eyebrow">The method, in the open</p>
      <h1 class="mt-1">How the scores work</h1>
    </header>
    <ErrorState v-if="error" :message="error" @retry="load" />
    <LoadingCards v-else-if="!data" :blocks="3" />
    <article v-else class="flex flex-col gap-4 md:gap-5 leading-relaxed fade-in">
      <p class="notice notice-calm">
        <AppIcon name="info" class="notice-icon" />
        <span>The scores describe trends in your own data. They are descriptive, not a diagnosis or medical advice; anything clinical belongs with your care team.</span>
      </p>
      <section class="card flex flex-col gap-3">
        <h2>The short version</h2>
        <p>Each score is 0 to 100, a weighted mix of parts. Measurable parts are scored against published reference ranges (named below), not against your own past, so a low starting point can’t inflate them. Soft parts (connection, the state of the home, engagement) are rated by an AI against a fixed written guide, with evidence. The AI may then nudge each total by at most ±{{ data.config.ai_adjust_limit }} points, with its reason shown on the Day by day page.</p>
        <h3 class="mt-1">Missing data costs points</h3>
        <p>Every reading has a half-life. As its newest value gets older, its contribution fades toward a floor of {{ data.config.floor }}:</p>
        <p class="panel font-mono text-sm overflow-x-auto whitespace-nowrap">value = c × score + (1 − c) × {{ data.config.floor }}, &nbsp; c = 0.5 ^ (age ÷ half-life)</p>
        <p>So not measuring pulls a score down, and stepping on the scale only helps if the reading is good. <strong>Data up to date</strong> is the weighted freshness of everything behind a score: 100% means every reading is from today.</p>
        <h3 class="mt-1">Change over time</h3>
        <p>The ring shows the 7-day average. Beside it: the change against the 7-day average 30 days earlier (“up 3 over 30 days”), and the 90-day trend in points per month. Late data (the phone syncs late, blood pressure apps write days later) is picked up because the last 30 days are re-imported and re-scored every night.</p>
        <h3 class="mt-1">What moved the scores</h3>
        <p>Recent increases and decreases compare the 7-day average with the one a week earlier. A score is a weighted sum, so each reading’s share of the move can be worked out exactly, and the two columns add up to the move itself. A reading can also move the score only because its data got older, came back or is measured differently; those items carry a tag.</p>
        <p class="muted text-sm">Scoring version {{ data.version }}<template v-if="data.note">: {{ data.note }}</template>. When the scoring changes, history is recomputed and the chart marks the day.</p>
      </section>
      <section v-for="s in data.config.scores" :key="s.key" class="card">
        <div class="flex items-center gap-2">
          <span class="inline-block w-2.5 h-2.5 rounded-full" :style="{ background: `var(--series-${s.key})` }" aria-hidden="true"></span>
          <h2>{{ s.label }} score</h2>
        </div>
        <p v-if="SCORE_ABOUT[s.key]" class="muted mt-1">{{ SCORE_ABOUT[s.key] }}</p>
        <div v-for="c in s.components" :key="c.key" class="rule first:border-t-0 mt-4 pt-4">
          <h3 class="flex flex-wrap items-baseline gap-2">{{ c.label }} <span class="chip font-sans">{{ c.weight }}% of score</span></h3>
          <p v-if="COMPONENT_ABOUT[c.key]" class="mt-1">{{ COMPONENT_ABOUT[c.key] }}</p>
          <p v-if="c.ai_input" class="text-sm muted mt-1">
            AI rating against the {{ c.key }} guide (half-life {{ c.ai_input.half_life_days }} days, used while under {{ c.ai_input.max_age_days }} days old).<template v-if="c.inputs.length"> Without one, the readings below, capped at {{ c.formula_cap ?? 100 }}.</template>
          </p>
          <ul class="text-sm list-disc ml-5 mt-1.5 flex flex-col gap-1">
            <li v-for="i in c.inputs" :key="i.key">
              {{ i.label }} <span class="muted">· weight {{ i.weight }} · half-life {{ i.half_life_days }} d<template v-if="i.window_days"> · {{ i.window_days }}-day window</template> · {{ i.reference }}</span>
            </li>
          </ul>
        </div>
      </section>
      <section class="card">
        <h2>The AI’s written guides</h2>
        <dl class="text-sm">
          <template v-for="(text, key) in data.config.rubrics" :key="key">
            <dt class="font-semibold capitalize mt-3">{{ key }}</dt>
            <dd class="muted">{{ text }}</dd>
          </template>
        </dl>
      </section>
    </article>
  </div>
</template>
