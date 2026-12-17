<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '@/api'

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

async function load() {
  data.value = await api<Settings>('/api/settings/config', { owner: false })
  text.value = JSON.stringify(data.value.active.config, null, 2)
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
  <div v-if="data" class="flex flex-col gap-4">
    <section class="card flex flex-col gap-2">
      <h1>Settings: scoring config</h1>
      <p class="muted text-sm">Weights, reference bands, half-lives, the AI adjustment limit and the rubrics. Saving makes a new version (with your note on why) and recomputes history under it; the chart marks the day. A personal goal, such as a target weight, goes in <code>weight_vs_target.score.target</code> and stays private to you.</p>
      <p class="text-sm">Active: <strong>version {{ data.active.version }}</strong> · {{ data.active.note }}</p>
    </section>
    <section v-for="p in data.proposals" :key="p.version" class="card flex flex-col gap-2">
      <h2>Proposal: version {{ p.version }} <span class="muted font-normal text-sm">from {{ p.created_by === 'mcp' ? 'Claude' : p.created_by }}</span></h2>
      <p class="text-sm">{{ p.note }}</p>
      <div class="flex gap-2">
        <button class="btn" type="button" @click="decide(p.version, 'accept')">Accept and recompute</button>
        <button class="btn-quiet" type="button" @click="decide(p.version, 'reject')">Reject</button>
      </div>
    </section>
    <section class="card flex flex-col gap-2">
      <label for="cfg" class="font-semibold">Config (JSON)</label>
      <textarea id="cfg" v-model="text" rows="22" spellcheck="false" class="font-mono text-xs w-full"></textarea>
      <label class="text-sm flex flex-col gap-1">Why this change
        <input v-model="note" type="text" maxlength="2000" placeholder="e.g. weigh activity more for the winter" />
      </label>
      <div class="flex flex-wrap items-center gap-2">
        <button class="btn" type="button" :disabled="busy || note.trim().length < 3" @click="save">Save as a new version</button>
        <button class="btn-quiet" type="button" @click="loadDefault">Start from the default</button>
        <span v-if="message" role="status">{{ message }}</span>
        <span v-if="error" role="alert" style="color: #c62828">{{ error }}</span>
      </div>
    </section>
    <section class="card">
      <h2>History</h2>
      <table class="w-full text-sm mt-2">
        <tbody>
          <tr v-for="h in data.history" :key="h.version" class="border-t" style="border-color: var(--grid)">
            <td class="py-1">v{{ h.version }}</td>
            <td class="py-1">{{ h.status }}</td>
            <td class="py-1 muted">{{ new Date(h.created_at).toLocaleDateString() }}</td>
            <td class="py-1">{{ h.note }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
