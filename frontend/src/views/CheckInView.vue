<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { api } from '@/api'
import LogMood from '@/components/LogMood.vue'
import { longDate } from '@/lib/format'

interface Info {
  items: { id: number; day: string; score: number }[]
  who5: { items: string[]; scale: string[] }
  due: boolean
}
const info = ref<Info | null>(null)
const answers = ref<(number | null)[]>([null, null, null, null, null])
const saved = ref<number | null>(null)
const error = ref('')
const busy = ref(false)
const complete = computed(() => answers.value.every((a) => a !== null))

async function load() {
  info.value = await api<Info>('/api/checkins', { owner: false })
}
onMounted(load)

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
  <div class="flex flex-col gap-4">
    <LogMood />
    <section v-if="info" class="card flex flex-col gap-3">
      <h1>Weekly check-in: WHO-5</h1>
      <p class="muted">Optional, about a minute. <strong>Over the last two weeks</strong>, how often…</p>
      <p v-if="!info.due" class="text-sm muted">You’ve checked in within the last 7 days; another one is fine but not needed.</p>
      <form class="flex flex-col gap-4" @submit.prevent="submit">
        <fieldset v-for="(item, i) in info.who5.items" :key="i" class="flex flex-col gap-1.5">
          <legend class="font-semibold mb-1">{{ i + 1 }}. {{ item }}</legend>
          <div class="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-6 gap-1.5 text-sm">
            <label
              v-for="(label, v) in info.who5.scale"
              :key="v"
              class="flex items-center gap-1.5 border rounded px-2 py-1.5 cursor-pointer"
              :style="{ borderColor: 'var(--grid)', background: answers[i] === v ? 'var(--band)' : 'transparent' }"
            >
              <input v-model="answers[i]" type="radio" :name="`q${i}`" :value="v" />
              <span>{{ v }} · {{ label }}</span>
            </label>
          </div>
        </fieldset>
        <div class="flex items-center gap-3">
          <button class="btn" type="submit" :disabled="!complete || busy">Save check-in</button>
          <span v-if="saved !== null" role="status">Saved: {{ saved }} / 100.</span>
          <span v-if="error" role="alert" style="color: #c62828">{{ error }}</span>
        </div>
      </form>
      <p class="text-xs muted">
        WHO-5 Well-Being Index © World Health Organization, 1998. Used under
        <a class="underline" href="https://creativecommons.org/licenses/by-nc-sa/3.0/igo/" rel="noopener" target="_blank">CC BY-NC-SA 3.0 IGO</a>
        (non-commercial, personal use; source:
        <a class="underline" href="https://www.who.int/publications/m/item/WHO-UCN-MSD-MHE-2024.01" rel="noopener" target="_blank">WHO</a>).
        The score is the sum of the five answers × 4 (0–100); below 50 suggests low wellbeing. It is not a diagnosis.
      </p>
    </section>
    <section v-if="info?.items.length" class="card">
      <h2>Past check-ins</h2>
      <ul class="text-sm mt-2">
        <li v-for="c in info.items" :key="c.id" class="flex justify-between border-t py-1" style="border-color: var(--grid)">
          <span>{{ longDate(c.day) }}</span><strong class="tabular-nums">{{ c.score }}</strong>
        </li>
      </ul>
    </section>
  </div>
</template>
