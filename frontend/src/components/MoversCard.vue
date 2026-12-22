<script setup lang="ts">
// Under last night's note: what pushed each score up and what pulled it down lately, in points of
// that score, and why. The points come from the stored scores (backend/app/scoring/movers.py), so
// the two columns add up to the score's own move.
import { computed } from 'vue'
import AppIcon from '@/components/AppIcon.vue'
import { MOVER_TAGS } from '@/lib/explain'
import { num, shortDate, signed } from '@/lib/format'
import type { Movers, ScoreMovers } from '@/types'

const props = defineProps<{ movers: Movers | null }>()

const KINDS = [
  { key: 'physical', label: 'Physical' },
  { key: 'mental', label: 'Mental' },
] as const
const SIDES = [
  { key: 'increases', title: 'Recent increases', icon: 'up', empty: 'Nothing pushed it up this week.' },
  { key: 'decreases', title: 'Recent decreases', icon: 'down', empty: 'Nothing pulled it down this week.' },
] as const

const scores = computed(() =>
  KINDS.flatMap((k) => {
    const s: ScoreMovers | undefined = props.movers?.[k.key]
    return s ? [{ ...k, ...s }] : []
  }),
)
const tagged = computed(() => scores.value.some((s) => [...s.increases.items, ...s.decreases.items].some((i) => MOVER_TAGS[i.kind])))

function move(s: ScoreMovers): string {
  if (s.change === 0) return `Steady at ${num(s.now, 1)}`
  return `${s.change > 0 ? 'Up' : 'Down'} ${num(Math.abs(s.change), 1)}, from ${num(s.before, 1)} to ${num(s.now, 1)}`
}
</script>

<template>
  <section class="card" aria-labelledby="movers-title">
    <h2 id="movers-title">What moved your scores</h2>
    <template v-if="movers && scores.length">
      <p class="text-sm muted mt-1">
        The 7-day average now ({{ shortDate(movers.periods.from) }} to {{ shortDate(movers.periods.to) }}) against a week earlier
        ({{ shortDate(movers.periods.before_from) }} to {{ shortDate(movers.periods.before_to) }}), in points of the score.
      </p>
      <section v-for="s in scores" :key="s.key" class="rule mt-4 pt-4" :aria-labelledby="`movers-${s.key}`">
        <div class="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <h3 :id="`movers-${s.key}`" class="flex items-center gap-2">
            <span class="inline-block w-2.5 h-2.5 rounded-full" :style="{ background: `var(--series-${s.key})` }" aria-hidden="true"></span>
            {{ s.label }}
          </h3>
          <p class="text-sm tabular-nums">{{ move(s) }}</p>
        </div>
        <p v-if="s.measured" class="text-sm muted tabular-nums mt-1">
          Your own readings: {{ signed(s.change - s.measured) }}. How the score is measured: {{ signed(s.measured) }}.
        </p>
        <div class="grid gap-3 md:gap-4 md:grid-cols-2 mt-3">
          <div v-for="side in SIDES" :key="side.key" class="panel min-w-0">
            <h4 class="flex items-center gap-1.5 font-semibold text-[0.95rem]">
              <AppIcon :name="side.icon" class="w-4 h-4 shrink-0 muted" />{{ side.title }}
              <span v-if="s[side.key].items.length" class="ml-auto tabular-nums">{{ signed(s[side.key].total) }}</span>
            </h4>
            <p v-if="!s[side.key].items.length" class="text-sm muted mt-1.5">{{ side.empty }}</p>
            <ul v-else class="flex flex-col">
              <li v-for="(i, n) in s[side.key].items" :key="n" class="py-2.5" :class="n ? 'rule' : ''">
                <div class="flex items-baseline gap-2">
                  <span class="flex flex-wrap items-baseline gap-x-2 gap-y-1 min-w-0">
                    <span class="font-semibold text-[0.95rem]">{{ i.label }}</span>
                    <span v-if="MOVER_TAGS[i.kind]" class="chip shrink-0" style="background: var(--surface-1)">{{ MOVER_TAGS[i.kind] }}</span>
                  </span>
                  <span class="ml-auto font-semibold tabular-nums text-[0.95rem]">{{ signed(i.points) }}</span>
                </div>
                <p class="text-sm muted mt-0.5">{{ i.why }}</p>
              </li>
              <li v-if="s[side.key].smaller" class="rule py-2.5 text-sm muted flex gap-2">
                <span>{{ s[side.key].smaller!.count }} smaller changes together</span>
                <span class="ml-auto tabular-nums">{{ signed(s[side.key].smaller!.points) }}</span>
              </li>
            </ul>
          </div>
        </div>
      </section>
      <p v-if="tagged" class="text-sm muted mt-4">A tag marks a move that comes from how the score is measured, not from a change in you.</p>
    </template>
    <p v-else class="muted mt-2">Not enough history yet. This fills in after 14 days of scores in a row.</p>
  </section>
</template>
