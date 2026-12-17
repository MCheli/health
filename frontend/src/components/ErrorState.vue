<script setup lang="ts">
// A friendly "that didn't load" card with a retry.
import AppIcon from '@/components/AppIcon.vue'

defineProps<{ message?: string }>()
defineEmits<{ retry: [] }>()
</script>

<template>
  <section class="card flex flex-col gap-3 items-start" role="alert">
    <div class="flex items-center gap-2">
      <AppIcon name="alert" class="w-5 h-5" style="color: var(--danger)" />
      <h2>This page didn’t load</h2>
    </div>
    <p class="muted">The server didn’t answer as expected. Your data is safe; it’s usually fixed by trying again.</p>
    <p v-if="message" class="text-sm muted">Details: {{ message }}</p>
    <button type="button" class="btn-quiet btn-sm" @click="$emit('retry')"><AppIcon name="refresh" class="w-4 h-4" />Try again</button>
  </section>
</template>
