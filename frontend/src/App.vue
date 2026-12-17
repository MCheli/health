<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AppIcon from '@/components/AppIcon.vue'
import BrandMark from '@/components/BrandMark.vue'
import SiteFooter from '@/components/SiteFooter.vue'
import { useSession } from '@/stores/session'

const session = useSession()
const route = useRoute()
const router = useRouter()
// The sign-in page and the signed-out privacy page bring their own layout.
const bare = computed(() => route.name === 'login' || (route.name === 'privacy' && !session.me))
const showFooter = computed(() => route.name !== 'login')

const links = computed(() => {
  const a = session.access
  const owner = !!session.me?.is_owner && !!a?.is_self
  return [
    { to: '/', label: 'Today', show: true },
    { to: '/physical', label: 'Physical', show: !!a?.physical_details },
    { to: '/mental', label: 'Mental', show: !!a?.mental_details },
    { to: '/check-in', label: 'Check-in', show: owner },
    { to: '/day', label: 'Day by day', show: true },
    { to: '/how', label: 'How it works', show: true },
    { to: '/people', label: 'Sharing', show: owner },
    { to: '/settings', label: 'Settings', show: owner },
  ].filter((l) => l.show)
})

// On phones the page links scroll sideways: keep the current one in view.
const nav = ref<HTMLElement | null>(null)
watch(
  () => route.path,
  async () => {
    await nextTick()
    nav.value?.querySelector<HTMLElement>('.nav-pill.active')?.scrollIntoView({ block: 'nearest', inline: 'center' })
  },
)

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
  <div class="min-h-dvh flex flex-col">
    <a href="#main" class="sr-only-focusable btn fixed top-2 left-2 z-50">Skip to content</a>
    <header
      v-if="!bare && session.me"
      class="sticky top-0 z-30 border-b backdrop-blur-md"
      style="background: color-mix(in srgb, var(--bg) 85%, transparent); border-color: var(--line); padding-top: env(safe-area-inset-top)"
    >
      <div class="max-w-5xl mx-auto px-4 pt-2.5 md:py-2.5 flex flex-wrap md:flex-nowrap items-center gap-x-4 gap-y-1">
        <RouterLink to="/" class="rounded-lg py-1" aria-label="Health, today">
          <BrandMark :size="30" wordmark />
        </RouterLink>
        <div class="ml-auto flex items-center gap-2 text-sm md:order-last">
          <select v-if="(session.me?.access.length ?? 0) > 1" :value="session.access?.owner_id" aria-label="Whose data" class="max-w-40 text-sm" @change="onChoose">
            <option v-for="a in session.me?.access" :key="a.owner_id" :value="a.owner_id">{{ a.is_self ? 'My data' : a.owner_name }}</option>
          </select>
          <span v-else-if="session.access && !session.access.is_self" class="chip">Viewing {{ session.access.owner_name }}, read-only</span>
          <button type="button" class="btn-quiet btn-sm" aria-label="Sign out" @click="signOut">
            <AppIcon name="out" class="w-4 h-4" /><span class="hidden sm:inline">Sign out</span>
          </button>
        </div>
        <nav ref="nav" class="nav-pills w-full md:w-auto -mx-4 px-4 md:mx-0 md:px-0 pb-2 md:pb-0" aria-label="Pages">
          <RouterLink v-for="l in links" :key="l.to" :to="l.to" class="nav-pill" exact-active-class="active" :class="l.to !== '/' && route.path.startsWith(l.to) ? 'active' : ''">{{ l.label }}</RouterLink>
        </nav>
      </div>
    </header>
    <main id="main" class="flex-1 w-full" :class="bare ? '' : 'max-w-5xl mx-auto px-4 py-5 md:py-8'" tabindex="-1">
      <RouterView />
    </main>
    <SiteFooter v-if="showFooter" />
  </div>
</template>
