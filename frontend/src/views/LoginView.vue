<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { api } from '@/api'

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
</script>

<template>
  <div class="max-w-md mx-auto mt-16 card flex flex-col gap-4">
    <h1>Health</h1>
    <p class="muted">A private dashboard: two scores out of 100, physical and mental, and how they change over time. Sign-in is by invitation only.</p>
    <p v-if="error" class="text-sm" role="alert" style="color: #c62828">{{ error }}</p>
    <a v-if="configured" href="/api/auth/google/login" class="btn self-start">Sign in with Google</a>
    <p v-else-if="configured === false" class="muted text-sm">Sign-in isn’t switched on yet.</p>
    <p class="text-sm muted">Scores describe trends in the owner’s own data. They are not a diagnosis or medical advice.</p>
    <RouterLink to="/privacy" class="text-sm link self-start">Privacy policy</RouterLink>
  </div>
</template>
