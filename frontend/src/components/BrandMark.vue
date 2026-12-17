<script setup lang="ts">
// The logo: two open rings, physical (teal) outside and mental (clay) inside, the way the two
// scores are drawn. Decorative wherever a text label sits beside it.
withDefaults(defineProps<{ size?: number; wordmark?: boolean }>(), { size: 32, wordmark: false })
</script>

<template>
  <span class="inline-flex items-center gap-2.5">
    <svg :width="size" :height="size" viewBox="0 0 32 32" aria-hidden="true" class="shrink-0">
      <circle cx="16" cy="16" r="13" fill="none" stroke="var(--physical-soft)" stroke-width="4" />
      <circle cx="16" cy="16" r="6.5" fill="none" stroke="var(--mental-soft)" stroke-width="4" />
      <path d="M16 3a13 13 0 1 1-12.36 8.98" fill="none" stroke="var(--series-physical)" stroke-width="4" stroke-linecap="round" />
      <path d="M16 9.5a6.5 6.5 0 1 1-6.5 6.5" fill="none" stroke="var(--series-mental)" stroke-width="4" stroke-linecap="round" />
    </svg>
    <span v-if="wordmark" class="serif text-[1.3rem] font-semibold leading-none tracking-tight">Health</span>
  </span>
</template>
