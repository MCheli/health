<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import SiteFooter from '@/components/SiteFooter.vue'
import { useSession } from '@/stores/session'

const session = useSession()
const route = useRoute()
const router = useRouter()
const bare = computed(() => route.name === 'login' || (route.name === 'privacy' && !session.me))

const links = computed(() => {
  const a = session.access
  const owner = !!session.me?.is_owner && !!a?.is_self
  return [
    { to: '/', label: 'Home', show: true },
    { to: '/physical', label: 'Physical', show: !!a?.physical_details },
    { to: '/mental', label: 'Mental', show: !!a?.mental_details },
    { to: '/check-in', label: 'Check-in', show: owner },
    { to: '/day', label: 'Day', show: true },
    { to: '/how', label: 'How it works', show: true },
    { to: '/people', label: 'People', show: owner },
    { to: '/settings', label: 'Settings', show: owner },
  ].filter((l) => l.show)
})

async function signOut() {
  await session.logout()
  router.push('/login')
}
function onChoose(ev: Event) {
  session.choose((ev.target as HTMLSelectElement).value)
  router.go(0)
}
</script>

<template>
  <div class="min-h-screen flex flex-col">
    <header v-if="!bare && session.me" class="border-b" style="background: var(--surface-1); border-color: var(--grid)">
      <div class="max-w-5xl mx-auto px-4 py-2 flex flex-wrap items-center gap-x-4 gap-y-2">
        <RouterLink to="/" class="font-bold text-lg">Health</RouterLink>
        <nav class="flex flex-wrap gap-x-3 gap-y-1 text-sm">
          <RouterLink v-for="l in links" :key="l.to" :to="l.to" class="py-1" active-class="font-semibold underline">{{ l.label }}</RouterLink>
        </nav>
        <div class="ml-auto flex items-center gap-2 text-sm">
          <select v-if="(session.me?.access.length ?? 0) > 1" :value="session.access?.owner_id" aria-label="Whose data" @change="onChoose">
            <option v-for="a in session.me?.access" :key="a.owner_id" :value="a.owner_id">{{ a.is_self ? 'My data' : a.owner_name }}</option>
          </select>
          <span v-else-if="session.access && !session.access.is_self" class="muted">Viewing {{ session.access.owner_name }} (read-only)</span>
          <button type="button" class="btn-quiet" @click="signOut">Sign out</button>
        </div>
      </div>
    </header>
    <main class="flex-1 w-full max-w-5xl mx-auto px-4 py-6">
      <RouterView />
    </main>
    <SiteFooter />
  </div>
</template>
