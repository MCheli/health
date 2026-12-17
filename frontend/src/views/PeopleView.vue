<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { api } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import ErrorState from '@/components/ErrorState.vue'
import LoadingCards from '@/components/LoadingCards.vue'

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
const loaded = ref(false)
const loadError = ref('')
async function load() {
  loadError.value = ''
  try {
    people.value = (await api<{ people: Person[] }>('/api/people', { owner: false })).people
    visits.value = (await api<{ visits: typeof visits.value }>('/api/people/visits', { owner: false })).visits
    loaded.value = true
  } catch (e) {
    loadError.value = (e as Error).message
  }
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
  <div class="flex flex-col gap-4 md:gap-5">
    <header>
      <p class="eyebrow">Who can see what</p>
      <h1 class="mt-1">Sharing</h1>
    </header>
    <section class="card flex flex-col gap-3">
      <h2>Invite someone</h2>
      <p class="muted text-sm">Only Google addresses on this list can sign in. Everyone here is read-only and sees only what you switch on. The AI’s evidence (who you talked to, transcript notes, room tidiness) is never shared. Removing someone signs them out at once.</p>
      <form class="flex flex-wrap gap-2" @submit.prevent="add">
        <input v-model="email" type="email" required placeholder="name@gmail.com" aria-label="Google address" class="flex-1 min-w-56" />
        <button class="btn" type="submit">Add</button>
      </form>
      <p v-if="error" class="notice notice-error" role="alert"><AppIcon name="alert" class="notice-icon" /><span>{{ error }}</span></p>
    </section>
    <ErrorState v-if="loadError" :message="loadError" @retry="load" />
    <LoadingCards v-else-if="!loaded" :blocks="1" />
    <template v-else>
      <section v-if="!people.length" class="card flex items-start gap-3">
        <AppIcon name="lock" class="w-5 h-5 mt-0.5 shrink-0" style="color: var(--accent)" />
        <p class="muted">Nobody else yet: only you can sign in.</p>
      </section>
      <section v-for="p in people" :key="p.id" class="card flex flex-col gap-3">
        <div class="flex flex-wrap items-center gap-2">
          <strong class="break-all">{{ p.email }}</strong>
          <span v-if="p.expired" class="chip chip-note">Access ended</span>
          <button class="btn-quiet btn-sm ml-auto" type="button" @click="remove(p)">Remove</button>
        </div>
        <div class="grid sm:grid-cols-2 gap-2 text-sm">
          <label v-for="[key, label] in SWITCHES" :key="key" class="flex items-center gap-2.5 panel cursor-pointer">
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
        <p v-if="!visits.length" class="muted text-sm mt-1">No visits yet. When someone you share with opens a page, it shows here.</p>
        <div v-else class="overflow-x-auto mt-2">
          <table class="data">
            <tbody>
              <tr v-for="(v, i) in visits" :key="i">
                <td class="whitespace-nowrap">{{ new Date(v.at).toLocaleString() }}</td>
                <td class="break-all">{{ v.email }}</td>
                <td class="muted">{{ v.page }}</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>
    </template>
  </div>
</template>
