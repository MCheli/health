<script setup lang="ts">
// "Log my mood": runs a one-step iPhone shortcut that opens Mindfulness (or Health), where
// Apple's State of Mind is logged. Apple has no web link to that screen and a website can't
// write to Apple Health, so this is the shortest path. Shown on phones only.
const SHORTCUT = 'shortcuts://run-shortcut?name=Log%20my%20mood'
const isPhone = /iPhone|iPod|Android/i.test(navigator.userAgent) || window.matchMedia('(max-width: 640px)').matches
</script>

<template>
  <section class="card flex flex-col gap-2">
    <h2>Mood</h2>
    <a v-if="isPhone" :href="SHORTCUT" class="btn self-start">Log my mood</a>
    <p v-else class="muted text-sm">The “Log my mood” button shows on your phone.</p>
    <details class="text-sm">
      <summary class="cursor-pointer muted">One-time setup on your iPhone</summary>
      <ol class="list-decimal ml-5 mt-2 flex flex-col gap-1">
        <li>Open the Shortcuts app and make a new shortcut named <strong>Log my mood</strong>.</li>
        <li>Give it one action: <strong>Open App</strong> &gt; <strong>Mindfulness</strong> (or <strong>Health</strong>).</li>
        <li>The button above then runs it and lands you one or two taps from State of Mind. iOS may ask once to allow opening Shortcuts.</li>
      </ol>
      <p class="muted mt-2">Your Apple Watch can also remind you daily (Mindfulness app settings). Mood logged in Apple Health arrives here with the next nightly import.</p>
    </details>
  </section>
</template>
