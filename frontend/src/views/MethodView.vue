<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '@/api'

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
const data = ref<Method | null>(null)
onMounted(async () => {
  data.value = await api<Method>('/api/method')
})
</script>

<template>
  <article v-if="data" class="flex flex-col gap-4 leading-relaxed">
    <section class="card flex flex-col gap-2">
      <h1>How the score works</h1>
      <p class="font-semibold">The scores describe trends in your own data. They are descriptive, not a diagnosis or medical advice; anything clinical belongs with your care team.</p>
      <p>Each score is 0–100, a weighted mix of components. Objective parts are scored against published reference ranges (named below), not against your own past, so a low starting point can’t inflate them. Soft parts (connection, the state of the home, engagement) are rated by an AI against a fixed written rubric, with evidence. The AI may then move each total by at most ±{{ data.config.ai_adjust_limit }} points, with its reason shown on the Day page.</p>
      <h2>Missing data costs points</h2>
      <p>Every input has a half-life. As its newest data ages, its contribution fades toward a floor of {{ data.config.floor }}:</p>
      <p class="font-mono text-sm card !py-2">value = c × score + (1 − c) × {{ data.config.floor }}, &nbsp; c = 0.5 ^ (age ÷ half-life)</p>
      <p>So not measuring pulls a score down, and stepping on the scale only helps if the reading is good. <strong>Coverage</strong> is the weighted freshness of everything behind a score: 100% means every input is from today.</p>
      <h2>Change over time</h2>
      <p>The headline is the 7-day average. Beside it: the change against the 7-day average 30 days earlier, and the 90-day trend in points per month. Late data (the phone syncs late, blood pressure apps write days later) is picked up because the last 30 days are re-imported and re-scored every night.</p>
      <p class="muted text-sm">Scoring config version {{ data.version }}<template v-if="data.note">: {{ data.note }}</template>. When the config changes, history is recomputed and the chart marks the day.</p>
    </section>
    <section v-for="s in data.config.scores" :key="s.key" class="card">
      <h2>{{ s.label }} score</h2>
      <div v-for="c in s.components" :key="c.key" class="mt-3">
        <h3 class="font-semibold">{{ c.label }} <span class="muted font-normal">· weight {{ c.weight }}</span></h3>
        <p v-if="c.ai_input" class="text-sm">
          AI rating against the {{ c.key }} rubric (half-life {{ c.ai_input.half_life_days }} days, used while under {{ c.ai_input.max_age_days }} days old).<template v-if="c.inputs.length"> Without one, the formula below, capped at {{ c.formula_cap ?? 100 }}.</template>
        </p>
        <ul class="text-sm list-disc ml-5">
          <li v-for="i in c.inputs" :key="i.key">
            {{ i.label }} <span class="muted">· weight {{ i.weight }} · half-life {{ i.half_life_days }} d<template v-if="i.window_days"> · {{ i.window_days }}-day window</template> · {{ i.reference }}</span>
          </li>
        </ul>
      </div>
    </section>
    <section class="card">
      <h2>AI rubrics</h2>
      <dl class="text-sm">
        <template v-for="(text, key) in data.config.rubrics" :key="key">
          <dt class="font-semibold capitalize mt-2">{{ key }}</dt>
          <dd>{{ text }}</dd>
        </template>
      </dl>
    </section>
  </article>
</template>
