<script setup lang="ts">
// A score as the hero: the ring (7-day average), then in plain words how it changed over 30
// days, the 90-day trend, and how up to date the data behind it is.
import { computed } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import ScoreRing from '@/components/ScoreRing.vue'
import { changeWords, direction, pct, trendWords } from '@/lib/format'
import { SCORE_ABOUT } from '@/lib/explain'
import type { ScoreBlock } from '@/types'

const props = defineProps<{ kind: 'physical' | 'mental'; label: string; score: ScoreBlock | null; to?: string }>()
const color = computed(() => `var(--series-${props.kind})`)
const track = computed(() => `var(--${props.kind}-soft)`)
const headline = computed(() => props.score?.avg7 ?? props.score?.value ?? null)
const dir = computed(() => direction(props.score?.change_30d))
const coverage = computed(() => props.score?.coverage_avg7 ?? props.score?.coverage ?? null)
</script>

<template>
  <section class="card flex flex-col gap-4" :aria-labelledby="`score-${kind}`">
    <div class="flex items-center gap-2">
      <span class="inline-block w-2.5 h-2.5 rounded-full" :style="{ background: color }" aria-hidden="true"></span>
      <h2 :id="`score-${kind}`">{{ label }}</h2>
      <RouterLink v-if="to && score" :to="to" class="ml-auto inline-flex items-center gap-1 text-sm link no-underline! py-1">
        What’s in it<AppIcon name="right" class="w-4 h-4" />
      </RouterLink>
    </div>

    <template v-if="score">
      <div class="flex items-center gap-4 sm:gap-5">
        <ScoreRing :value="headline" :color="color" :track="track" :size="120" :label="`${label} score, 7-day average`" />
        <ul class="flex flex-col gap-2.5 text-[0.95rem] min-w-0">
          <li class="flex items-start gap-2">
            <AppIcon :name="dir ?? 'flat'" class="w-[1.1rem] h-[1.1rem] mt-0.5 shrink-0 muted" />
            <span class="font-semibold">{{ changeWords(score.change_30d) }}</span>
          </li>
          <li class="flex items-start gap-2">
            <AppIcon name="chart" class="w-[1.1rem] h-[1.1rem] mt-0.5 shrink-0 muted" />
            <span>{{ trendWords(score.trend_per_month) }}</span>
          </li>
          <li class="flex items-start gap-2">
            <AppIcon name="clock" class="w-[1.1rem] h-[1.1rem] mt-0.5 shrink-0 muted" />
            <span>Data up to date: <strong class="tabular-nums">{{ pct(coverage) }}</strong></span>
          </li>
        </ul>
      </div>
      <p class="text-sm muted">{{ SCORE_ABOUT[kind] }} The ring shows the 7-day average.</p>
      <p v-if="coverage !== null && coverage < 70" class="notice text-sm">
        <AppIcon name="info" class="notice-icon" />
        <span>Some readings are missing or old. Missing data slowly lowers the score until new readings arrive.</span>
      </p>
    </template>
    <div v-else class="flex items-center gap-5">
      <ScoreRing :value="null" :color="color" :track="track" :label="`${label} score`" />
      <p class="muted">Not shared with you, or no data yet. It appears after the first nightly import.</p>
    </div>
  </section>
</template>
