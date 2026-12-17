<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'

interface Cfg {
  version: number
  status: string
  note: string
  created_by: string
  created_at: string
  activated_at: string | null
  config?: Record<string, unknown>
}
interface Settings {
  active: Cfg
  history: Cfg[]
  proposals: Cfg[]
  default: Record<string, unknown>
}
const data = ref<Settings | null>(null)
const text = ref('')
const note = ref('')
const message = ref('')
const error = ref('')
const busy = ref(false)
const loadError = ref('')

async function load() {
  loadError.value = ''
  try {
    data.value = await api<Settings>('/api/settings/config', { owner: false })
    text.value = JSON.stringify(data.value.active.config, null, 2)
  } catch (e) {
    loadError.value = (e as Error).message
  }
}
onMounted(load)

async function save() {
  error.value = ''
  message.value = ''
  let config: unknown
  try {
    config = JSON.parse(text.value)
  } catch {
    error.value = 'That isn’t valid JSON.'
    return
  }
  busy.value = true
  try {
    const r = await api<{ version: number; recomputed_days: number }>('/api/settings/config', { method: 'POST', json: { config, note: note.value, recompute: true }, owner: false })
    message.value = `Saved as version ${r.version}; ${r.recomputed_days} days recomputed.`
    note.value = ''
    await load()
  } catch (e) {
    error.value = (e as Error).message
  } finally {
    busy.value = false
  }
}
function loadDefault() {
  if (data.value) text.value = JSON.stringify(data.value.default, null, 2)
}
async function decide(v: number, action: 'accept' | 'reject') {
  await api(`/api/settings/proposals/${v}/${action}`, { method: 'POST', owner: false })
  await load()
}
</script>

<template>
  <div class="flex flex-col gap-4 md:gap-5">
    <header>
      <p class="eyebrow">For the owner</p>
      <h1 class="mt-1">Scoring settings</h1>
    </header>
    <ErrorState v-if="loadError" :message="loadError" @retry="load" />
    <LoadingCards v-else-if="!data" :blocks="2" />
    <template v-else>
      <section class="card flex flex-col gap-2">
        <p class="muted text-sm">Weights, reference bands, half-lives, the AI nudge limit and the written guides. Saving makes a new version (with your note on why) and recomputes history under it; the chart marks the day. A personal goal, such as a target weight, goes in <code>weight_vs_target.score.target</code> and stays private to you.</p>
        <p class="text-sm">In use now: <strong>version {{ data.active.version }}</strong><template v-if="data.active.note"> · {{ data.active.note }}</template></p>
      </section>
      <section v-for="p in data.proposals" :key="p.version" class="card flex flex-col gap-3" style="border-color: var(--accent)">
        <div class="flex flex-wrap items-center gap-2">
          <span class="chip chip-note">Waiting for you</span>
          <h2>Proposed version {{ p.version }}</h2>
          <span class="muted text-sm">from {{ p.created_by === 'mcp' ? 'Claude' : p.created_by }}</span>
        </div>
        <p>{{ p.note }}</p>
        <div class="flex flex-wrap gap-2">
          <button class="btn" type="button" @click="decide(p.version, 'accept')">Accept and recompute</button>
          <button class="btn-quiet" type="button" @click="decide(p.version, 'reject')">Reject</button>
        </div>
      </section>
      <section class="card flex flex-col gap-3">
        <label for="cfg"><h2>Edit the config</h2><span class="text-sm muted">JSON</span></label>
        <textarea id="cfg" v-model="text" rows="22" spellcheck="false" class="font-mono text-xs! w-full"></textarea>
        <label class="text-sm flex flex-col gap-1 font-semibold">Why this change
          <input v-model="note" type="text" maxlength="2000" placeholder="e.g. weigh activity more for the winter" class="font-normal" />
        </label>
        <div class="flex flex-wrap items-center gap-2">
          <button class="btn" type="button" :disabled="busy || note.trim().length < 3" @click="save">{{ busy ? 'Saving…' : 'Save as a new version' }}</button>
          <button class="btn-quiet" type="button" @click="loadDefault">Start from the default</button>
        </div>
        <p v-if="message" class="notice notice-calm" role="status"><AppIcon name="check" class="notice-icon" /><span>{{ message }}</span></p>
        <p v-if="error" class="notice notice-error" role="alert"><AppIcon name="alert" class="notice-icon" /><span>{{ error }}</span></p>
      </section>
      <section class="card">
        <h2>History</h2>
        <div class="overflow-x-auto mt-2">
          <table class="data">
            <tbody>
              <tr v-for="h in data.history" :key="h.version">
                <td class="whitespace-nowrap font-semibold">v{{ h.version }}</td>
                <td><span class="chip">{{ h.status }}</span></td>
                <td class="muted whitespace-nowrap">{{ new Date(h.created_at).toLocaleDateString() }}</td>
                <td>{{ h.note }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
