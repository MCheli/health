<script setup lang="ts">
// A hero number: the score, its 30-day change, the 90-day trend and data coverage.
import { num, pct, signed } from '@/lib/format'
import type { ScoreBlock } from '@/types'

defineProps<{ label: string; score: ScoreBlock | null; color: string; to?: string }>()
</script>

<template>
  <section class="card flex flex-col gap-1">
    <div class="flex items-center gap-2">
      <span class="inline-block w-3 h-3 rounded-full" :style="{ background: color }"></span>
      <h2>{{ label }}</h2>
      <RouterLink v-if="to" :to="to" class="ml-auto text-sm link">Details</RouterLink>
    </div>
    <template v-if="score">
      <div class="flex items-baseline gap-3">
        <span class="text-5xl font-bold tabular-nums">{{ num(score.avg7 ?? score.value) }}</span>
        <span class="muted">/ 100, 7-day average</span>
      </div>
      <div class="flex flex-wrap gap-x-5 gap-y-1 text-sm">
        <span>
          <strong class="tabular-nums">{{ signed(score.change_30d) }}</strong>
          <span class="muted"> vs 30 days ago</span>
        </span>
        <span>
          <strong class="tabular-nums">{{ signed(score.trend_per_month) }}</strong>
          <span class="muted"> per month (90-day trend)</span>
        </span>
        <span>
          <strong class="tabular-nums">{{ pct(score.coverage) }}</strong>
          <span class="muted"> data coverage today</span>
        </span>
      </div>
    </template>
    <p v-else class="muted">Not shared, or no data yet.</p>
  </section>
</template>
