<script setup lang="ts">
import BrandMark from '@/components/BrandMark.vue'
import { useSession } from '@/stores/session'

const session = useSession()
</script>

<template>
  <div :class="session.me ? '' : 'px-4 pt-[max(1.25rem,env(safe-area-inset-top))]'">
    <header v-if="!session.me" class="max-w-2xl mx-auto py-3">
      <RouterLink to="/login" class="inline-block rounded-lg" aria-label="Health, sign-in page"><BrandMark :size="30" wordmark /></RouterLink>
    </header>
    <article class="max-w-2xl mx-auto card flex flex-col gap-3 leading-relaxed p-6! sm:p-9! mt-3 prose-health">
      <p class="eyebrow">Plain-words policy</p>
      <h1>Privacy policy</h1>
      <p class="chip self-start">Last updated December 17, 2026</p>
      <p>This is a private health dashboard run by its owner on their own server. It is not a commercial service and has no ads, trackers or analytics.</p>
      <h2>Signing in with Google</h2>
      <p>Google sends the site your name, email address, Google account ID and whether the address is verified. Only the email address decides access: you get in only if the owner has put it on the site’s list. The site keeps your email, name, Google account ID and your last sign-in time. It does not keep your profile picture.</p>
      <h2>What the site holds</h2>
      <ul class="list-disc ml-6 flex flex-col gap-1.5">
        <li>The owner’s own health and daily-life numbers (for example activity, heart rate, blood pressure, mood check-ins) and the scores computed from them. From messages and other private sources it keeps counts only, never message text or other people’s names.</li>
        <li>For people the owner shares with: their email address, what the owner chose to show them, an optional end date, and a log of when they opened which page.</li>
        <li>If the owner connects Claude (an AI assistant) to the site, the tokens for that connection.</li>
      </ul>
      <h2>Who sees it</h2>
      <p>The owner sees everything. People the owner adds see only what the owner switches on for them, read-only, until the owner removes them or their end date passes. Nothing is sold or given to anyone else. The data lives on the owner’s server and in the owner’s backups. The server’s request logs (IP address, page) are kept in the server’s own logs.</p>
      <h2>Cookies</h2>
      <p>Two cookies: your sign-in session, and a short-lived one that carries the Google sign-in state.</p>
      <h2>Not medical advice</h2>
      <p>The scores describe trends in the owner’s own data. They are not a diagnosis or medical advice.</p>
      <h2>Removing your data</h2>
      <p>Ask the owner to remove you; your entry and visit log go with it.</p>
      <RouterLink :to="session.me ? '/' : '/login'" class="link text-sm mt-3 self-start">← Back</RouterLink>
    </article>
  </div>
</template>

<style scoped>
.prose-health h2 { margin-top: 0.75rem; }
</style>
