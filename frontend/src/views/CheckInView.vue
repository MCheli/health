<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'
import LogMood from '@/components/LogMood.vue'
import { longDate } from '@/lib/format'
import { useLoad } from '@/lib/useLoad'

interface Info {
  items: { id: number; day: string; score: number }[]
  who5: { items: string[]; scale: string[] }
  due: boolean
}
const { data: info, error: loadError, load } = useLoad(() => api<Info>('/api/checkins', { owner: false }))
onMounted(load)
const answers = ref<(number | null)[]>([null, null, null, null, null])
const saved = ref<number | null>(null)
const error = ref('')
const busy = ref(false)
const complete = computed(() => answers.value.every((a) => a !== null))
const answered = computed(() => answers.value.filter((a) => a !== null).length)

async function submit() {
  busy.value = true
  error.value = ''
  try {
    const r = await api<{ score: number }>('/api/checkins', { method: 'POST', json: { answers: answers.value }, owner: false })
    saved.value = r.score
    answers.value = [null, null, null, null, null]
    await load()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <div class="flex flex-col gap-4 md:gap-5">
    <header>
      <p class="eyebrow">About a minute, once a week</p>
      <h1 class="mt-1">Check-in</h1>
    </header>
    <ErrorState v-if="loadError" :message="loadError" @retry="load" />
    <LoadingCards v-else-if="!info" :blocks="2" />
    <div v-else class="grid gap-4 md:gap-5 lg:grid-cols-[minmax(0,7fr)_minmax(0,5fr)] items-start fade-in">
      <section class="card flex flex-col gap-4" aria-labelledby="who5-title">
        <div>
          <h2 id="who5-title">Weekly well-being (WHO-5)</h2>
          <p class="muted mt-1">Five short questions. <strong>Over the last two weeks</strong>, how often…</p>
        </div>
        <p v-if="!info.due" class="notice notice-calm text-sm">
          <AppIcon name="check" class="notice-icon" /><span>You’ve checked in within the last 7 days. Another one is fine, but not needed.</span>
        </p>
        <p v-if="saved !== null" class="notice notice-calm" role="status">
          <AppIcon name="check" class="notice-icon" /><span>Saved. This check-in scores <strong>{{ saved }}</strong> out of 100.</span>
        </p>
        <form class="flex flex-col gap-5" @submit.prevent="submit">
          <fieldset v-for="(item, i) in info.who5.items" :key="i" class="flex flex-col gap-2">
            <legend class="font-semibold mb-2">{{ i + 1 }}. {{ item }}</legend>
            <div class="grid grid-cols-1 sm:grid-cols-3 gap-1.5 sm:gap-2 text-[0.95rem] sm:text-sm">
              <label
                v-for="(label, v) in info.who5.scale"
                :key="v"
                class="option flex items-center gap-2.5 rounded-xl px-3 py-2 min-h-11 cursor-pointer"
                :class="{ selected: answers[i] === v }"
              >
                <input v-model="answers[i]" type="radio" class="shrink-0" :name="`q${i}`" :value="v" />
                <span>{{ label }}</span>
              </label>
            </div>
          </fieldset>
          <div class="flex flex-wrap items-center gap-3">
            <button class="btn" type="submit" :disabled="!complete || busy">{{ busy ? 'Saving…' : 'Save check-in' }}</button>
            <span class="text-sm muted">{{ answered }} of 5 answered</span>
          </div>
          <p v-if="error" class="notice notice-error" role="alert"><AppIcon name="alert" class="notice-icon" /><span>{{ error }}</span></p>
        </form>
        <p class="text-xs muted rule pt-3">
          WHO-5 Well-Being Index © World Health Organization, 1998. Used under
          <a class="underline" href="https://creativecommons.org/licenses/by-nc-sa/3.0/igo/" rel="noopener" target="_blank">CC BY-NC-SA 3.0 IGO</a>
          (non-commercial, personal use; source:
          <a class="underline" href="https://www.who.int/publications/m/item/WHO-UCN-MSD-MHE-2024.01" rel="noopener" target="_blank">WHO</a>).
          The score is the sum of the five answers × 4 (0–100); below 50 suggests low wellbeing. It is not a diagnosis.
        </p>
      </section>
      <div class="flex flex-col gap-4 md:gap-5">
        <LogMood />
        <section class="card">
          <h2>Past check-ins</h2>
          <p v-if="!info.items.length" class="muted text-sm mt-2">No check-ins yet. Your first one will show here.</p>
          <ul v-else class="mt-2">
            <li v-for="c in info.items" :key="c.id" class="flex justify-between rule first:border-t-0 py-2">
              <span>{{ longDate(c.day) }}</span><strong class="tabular-nums">{{ c.score }}</strong>
            </li>
          </ul>
        </section>
      </div>
    </div>
  </div>
</template>

<style scoped>
.option { border: 1px solid var(--line); background: var(--surface-1); transition: background-color 120ms ease, border-color 120ms ease; }
.option:hover { background: var(--surface-sunk); }
.option.selected { background: var(--accent-soft); border-color: var(--accent); }
.option:has(input:focus-visible) { outline: 2px solid var(--focus); outline-offset: 2px; }
</style>
