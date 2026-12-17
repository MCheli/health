<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@/api'
import AppIcon from '@/components/AppIcon.vue'
import BrandMark from '@/components/BrandMark.vue'

const route = useRoute()
const configured = ref<boolean | null>(null)
const ERRORS: Record<string, string> = {
  not_allowed: 'That Google account isn’t on this site’s list. Ask the owner to add you.',
  unverified: 'Google says that address isn’t verified.',
  google: 'Google sign-in didn’t finish. Please try again.',
}
const error = ERRORS[String(route.query.error ?? '')] ?? null

onMounted(async () => {
  try {
    configured.value = (await api<{ google_configured: boolean }>('/api/auth/config', { owner: false })).google_configured
  } catch {
    configured.value = false
  }
})

const FEATURES = [
  { icon: 'heart', title: 'Two scores, 0 to 100', text: 'One for the body, one for the mind, from data you already collect.' },
  { icon: 'chart', title: 'Change over time', text: 'Trends over weeks and months, said in plain words.' },
  { icon: 'lock', title: 'Private', text: 'By invitation only, read-only for anyone the owner shares with.' },
] as const
</script>

<template>
  <div class="min-h-dvh grid lg:grid-cols-[1.1fr_1fr]">
    <!-- Introduction -->
    <section
      class="hero relative isolate overflow-hidden border-b lg:border-b-0 lg:border-r px-6 sm:px-10 pb-8 lg:pb-10 flex flex-col"
      style="padding-top: max(1.75rem, env(safe-area-inset-top))"
    >
      <svg class="hero-rings -z-10" viewBox="0 0 400 400" aria-hidden="true">
        <circle cx="200" cy="200" r="170" fill="none" stroke="var(--physical-soft)" stroke-width="26" />
        <circle cx="200" cy="200" r="118" fill="none" stroke="var(--mental-soft)" stroke-width="26" />
        <circle class="arc arc-1" cx="200" cy="200" r="170" fill="none" stroke="var(--series-physical)" stroke-width="26" stroke-linecap="round" pathLength="100" stroke-dasharray="70 100" transform="rotate(-90 200 200)" opacity="0.85" />
        <circle class="arc arc-2" cx="200" cy="200" r="118" fill="none" stroke="var(--series-mental)" stroke-width="26" stroke-linecap="round" pathLength="100" stroke-dasharray="58 100" transform="rotate(-90 200 200)" opacity="0.85" />
      </svg>
      <BrandMark :size="34" wordmark />
      <div class="mt-10 lg:mt-auto max-w-lg">
        <p class="eyebrow">A personal health journal</p>
        <h1 class="mt-3 text-[2.1rem]! sm:text-5xl! leading-[1.1]!">How you’re doing, and how it’s changing.</h1>
        <p class="mt-4 text-lg muted max-w-md">A quiet dashboard that turns everyday health data into two simple scores and shows the trend, not just today.</p>
      </div>
      <ul class="mt-8 lg:mb-auto hidden lg:grid gap-3 max-w-lg">
        <li v-for="f in FEATURES" :key="f.title" class="flex items-start gap-3">
          <span class="grid place-items-center w-9 h-9 rounded-full shrink-0" style="background: var(--surface-1); border: 1px solid var(--line)">
            <AppIcon :name="f.icon" class="w-[1.1rem] h-[1.1rem]" style="color: var(--accent)" />
          </span>
          <span>
            <span class="font-semibold block">{{ f.title }}</span>
            <span class="block text-sm muted mt-0.5">{{ f.text }}</span>
          </span>
        </li>
      </ul>
    </section>

    <!-- Sign in -->
    <section class="flex flex-col justify-center px-5 sm:px-10 py-8 lg:py-16" aria-labelledby="signin-title" style="padding-bottom: max(2.5rem, env(safe-area-inset-bottom))">
      <div class="card w-full max-w-md mx-auto flex flex-col gap-5 p-6! sm:p-8!">
        <div>
          <h2 id="signin-title" class="text-2xl!">Sign in</h2>
          <p class="muted mt-1">This dashboard is private. People the owner has invited sign in with their Google account.</p>
        </div>

        <p v-if="error" class="notice notice-error" role="alert">
          <AppIcon name="alert" class="notice-icon" /><span>{{ error }}</span>
        </p>

        <div v-if="configured === null" class="skeleton h-11 w-full rounded-full!" aria-hidden="true"></div>
        <a v-else-if="configured" href="/api/auth/google/login" class="btn w-full">
          <svg aria-hidden="true" viewBox="0 0 24 24" class="h-5 w-5 shrink-0">
            <path
              fill="currentColor"
              d="M21.6 12.2c0-.7-.1-1.4-.2-2H12v3.8h5.4a4.6 4.6 0 0 1-2 3v2.5h3.2c1.9-1.7 3-4.3 3-7.3zM12 22c2.7 0 5-.9 6.6-2.4l-3.2-2.5c-.9.6-2 1-3.4 1-2.6 0-4.8-1.8-5.6-4.1H3.1v2.6A10 10 0 0 0 12 22zM6.4 14c-.2-.6-.3-1.3-.3-2s.1-1.4.3-2V7.4H3.1a10 10 0 0 0 0 9.2L6.4 14zM12 6c1.5 0 2.8.5 3.8 1.5l2.9-2.9A10 10 0 0 0 3.1 7.4L6.4 10C7.2 7.8 9.4 6 12 6z"
            />
          </svg>
          Sign in with Google
        </a>
        <div v-else class="notice notice-calm flex-col! gap-1!" role="status">
          <span class="flex items-center gap-2 font-semibold"><AppIcon name="clock" class="notice-icon mt-0!" />Sign-in is being set up</span>
          <span class="muted">Google sign-in will appear here once it’s switched on. There’s nothing you need to do in the meantime.</span>
        </div>

        <div class="rule pt-4 flex flex-col gap-2 text-sm muted">
          <p class="flex items-start gap-2"><AppIcon name="info" class="w-4 h-4 mt-0.5 shrink-0" />Scores describe trends in the owner’s own data. They are not a diagnosis or medical advice.</p>
          <RouterLink to="/privacy" class="link self-start">Privacy policy</RouterLink>
        </div>
      </div>
      <ul class="lg:hidden w-full max-w-md mx-auto mt-8 grid gap-3">
        <li v-for="f in FEATURES" :key="f.title" class="flex items-start gap-3">
          <span class="grid place-items-center w-9 h-9 rounded-full shrink-0" style="background: var(--surface-1); border: 1px solid var(--line)">
            <AppIcon :name="f.icon" class="w-[1.1rem] h-[1.1rem]" style="color: var(--accent)" />
          </span>
          <span>
            <span class="font-semibold block">{{ f.title }}</span>
            <span class="block text-sm muted mt-0.5">{{ f.text }}</span>
          </span>
        </li>
      </ul>
    </section>
  </div>
</template>

<style scoped>
.hero {
  border-color: var(--line);
  background:
    radial-gradient(120% 80% at 100% 0%, color-mix(in srgb, var(--physical-soft) 70%, transparent) 0%, transparent 60%),
    radial-gradient(90% 70% at 0% 100%, color-mix(in srgb, var(--mental-soft) 70%, transparent) 0%, transparent 60%),
    var(--bg);
}
.hero-rings {
  position: absolute;
  width: min(56vw, 260px);
  right: -24%;
  top: -14%;
  opacity: 0.4;
}
@media (min-width: 1024px) {
  .hero-rings { width: 520px; right: -140px; top: auto; bottom: -120px; opacity: 0.6; }
}
.arc {
  animation: draw 1400ms cubic-bezier(0.22, 1, 0.36, 1) both;
}
.arc-2 { animation-delay: 150ms; }
@keyframes draw {
  from { stroke-dasharray: 0 100; }
}
</style>
