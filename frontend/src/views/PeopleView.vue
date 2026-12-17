<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '@/api'

interface Person {
  id: string
  email: string
  note: string | null
  physical_score: boolean
  physical_details: boolean
  mental_score: boolean
  mental_details: boolean
  expires_on: string | null
  expired: boolean
}
const SWITCHES = [
  ['physical_score', 'Physical score and trend'],
  ['physical_details', 'Physical details (weight, blood pressure, heart)'],
  ['mental_score', 'Mental score and trend'],
  ['mental_details', 'Mental details and the nightly summary'],
] as const

const people = ref<Person[]>([])
const visits = ref<{ email: string; page: string; at: string }[]>([])
const email = ref('')
const error = ref('')
async function load() {
  people.value = (await api<{ people: Person[] }>('/api/people', { owner: false })).people
  visits.value = (await api<{ visits: typeof visits.value }>('/api/people/visits', { owner: false })).visits
}
onMounted(load)

async function add() {
  error.value = ''
  try {
    await api('/api/people', { method: 'POST', json: { email: email.value }, owner: false })
    email.value = ''
    await load()
  } catch (e) {
    error.value = (e as Error).message
  }
}
async function patch(p: Person, body: Record<string, unknown>) {
  await api(`/api/people/${p.id}`, { method: 'PATCH', json: body, owner: false })
  await load()
}
async function remove(p: Person) {
  if (!confirm(`Remove ${p.email}? Their sessions end at once.`)) return
  await api(`/api/people/${p.id}`, { method: 'DELETE', owner: false })
  await load()
}
</script>

<template>
  <div class="flex flex-col gap-4">
    <section class="card flex flex-col gap-3">
      <h1>People</h1>
      <p class="muted text-sm">Only Google addresses on this list can sign in. Everyone here is read-only and sees only what you switch on. The AI’s evidence (who you talked to, transcript notes, room tidiness) is never shared. Removing someone signs them out at once.</p>
      <form class="flex flex-wrap gap-2" @submit.prevent="add">
        <input v-model="email" type="email" required placeholder="name@gmail.com" aria-label="Google address" class="min-w-64" />
        <button class="btn" type="submit">Add</button>
        <span v-if="error" role="alert" style="color: #c62828">{{ error }}</span>
      </form>
    </section>
    <p v-if="!people.length" class="muted">Nobody else yet: only you can sign in.</p>
    <section v-for="p in people" :key="p.id" class="card flex flex-col gap-2">
      <div class="flex flex-wrap items-center gap-2">
        <strong>{{ p.email }}</strong>
        <span v-if="p.expired" class="text-xs px-2 py-0.5 rounded" style="background: var(--band)">expired</span>
        <button class="btn-quiet ml-auto text-sm" type="button" @click="remove(p)">Remove</button>
      </div>
      <div class="grid sm:grid-cols-2 gap-1 text-sm">
        <label v-for="[key, label] in SWITCHES" :key="key" class="flex items-center gap-2">
          <input type="checkbox" :checked="p[key]" @change="patch(p, { [key]: ($event.target as HTMLInputElement).checked })" />
          {{ label }}
        </label>
      </div>
      <label class="text-sm flex flex-wrap items-center gap-2">
        Access ends
        <input type="date" :value="p.expires_on ?? ''" @change="patch(p, ($event.target as HTMLInputElement).value ? { expires_on: ($event.target as HTMLInputElement).value } : { clear_expiry: true })" />
        <span class="muted">(optional)</span>
      </label>
    </section>
    <section class="card">
      <h2>Visit log</h2>
      <p v-if="!visits.length" class="muted text-sm mt-1">No visits yet.</p>
      <table v-else class="w-full text-sm mt-2">
        <tbody>
          <tr v-for="(v, i) in visits" :key="i" class="border-t" style="border-color: var(--grid)">
            <td class="py-1">{{ new Date(v.at).toLocaleString() }}</td>
            <td class="py-1">{{ v.email }}</td>
            <td class="py-1 muted">{{ v.page }}</td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
