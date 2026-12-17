<script setup lang="ts">
// Placeholder shapes while a page loads: rings for score pages, plain blocks otherwise.
withDefaults(defineProps<{ rings?: number; blocks?: number }>(), { rings: 0, blocks: 2 })
</script>

<template>
  <div class="flex flex-col gap-4" role="status" aria-live="polite">
    <span class="sr-only">Loading…</span>
    <div v-if="rings" class="grid gap-4 md:grid-cols-2">
      <div v-for="i in rings" :key="'r' + i" class="card flex flex-col gap-4" aria-hidden="true">
        <div class="skeleton h-5 w-28"></div>
        <div class="flex items-center gap-5">
          <div class="skeleton rounded-full! w-[120px] h-[120px] shrink-0"></div>
          <div class="flex flex-col gap-3 flex-1">
            <div class="skeleton h-4 w-4/5"></div>
            <div class="skeleton h-4 w-3/5"></div>
            <div class="skeleton h-4 w-2/3"></div>
          </div>
        </div>
      </div>
    </div>
    <div v-for="i in blocks" :key="'b' + i" class="card flex flex-col gap-3" aria-hidden="true">
      <div class="skeleton h-5 w-40"></div>
      <div class="skeleton h-40 w-full"></div>
    </div>
  </div>
</template>
