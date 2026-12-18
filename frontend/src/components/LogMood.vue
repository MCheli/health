<script setup lang="ts">
// "Log my mood": runs a one-step iPhone shortcut that opens Health, where Apple's State of
// Mind is logged (iPhone has no Mindfulness app; that one is on Apple Watch). Apple has no web
// link to that screen and a website can't write to Apple Health, so this is the shortest path.
// The button shows on phones only.
import AppIcon from '@/components/AppIcon.vue'

withDefaults(defineProps<{ logged?: boolean }>(), { logged: true })
const SHORTCUT = 'shortcuts://run-shortcut?name=Log%20my%20mood'
const isPhone = /iPhone|iPod|Android/i.test(navigator.userAgent) || window.matchMedia('(max-width: 640px)').matches
</script>

<template>
  <section class="card flex flex-col gap-3" aria-labelledby="mood-title">
    <div class="flex items-start gap-3">
      <span class="grid place-items-center w-10 h-10 rounded-full shrink-0" style="background: var(--mental-soft)">
        <AppIcon name="smile" class="w-5 h-5" />
      </span>
      <div>
        <h2 id="mood-title">{{ logged ? 'How are you feeling?' : 'No mood logged yet' }}</h2>
        <p class="text-sm muted mt-0.5">
          <template v-if="logged">A quick State of Mind entry keeps the mental score current.</template>
          <template v-else>Log how you feel in Apple Health’s State of Mind. It shows here after the next nightly import.</template>
        </p>
      </div>
    </div>
    <a v-if="isPhone" :href="SHORTCUT" class="btn self-start">Log my mood</a>
    <p v-else class="text-sm muted">The “Log my mood” button shows on your phone.</p>
    <details class="text-sm">
      <summary class="inline-flex items-center gap-1 muted py-1">
        <AppIcon name="right" class="chev w-4 h-4" />One-time setup on your iPhone
      </summary>
      <ol class="list-decimal ml-5 mt-2 flex flex-col gap-1">
        <li>Open the Shortcuts app and make a new shortcut named <strong>Log my mood</strong>.</li>
        <li>Give it one action: <strong>Open App</strong> &gt; <strong>Health</strong>.</li>
        <li>In Health, go to <strong>Browse</strong> &gt; <strong>Mental Wellbeing</strong> &gt; <strong>State of Mind</strong> and tap <strong>Log</strong>.</li>
        <li>The button above then runs the shortcut for you. iOS may ask once to allow opening Shortcuts.</li>
      </ol>
      <p class="muted mt-2">Tip: pin State of Mind to your Health Summary (Summary &gt; Edit next to Pinned) so it’s one tap away.</p>
      <p class="muted mt-1">Health can also remind you daily (State of Mind &gt; Options at the bottom).</p>
    </details>
  </section>
</template>
