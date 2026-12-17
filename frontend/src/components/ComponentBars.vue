<script setup lang="ts">
// The parts of a score: one row each with a one-line explanation, its share of the score, a bar
// for today's value and a note when its data is missing or old. Tap a row for the readings
// behind it.
import AppIcon from '@/components/AppIcon.vue'
import { COMPONENT_ABOUT, SOURCE_WORDS } from '@/lib/explain'
import { ageWords, num, pct } from '@/lib/format'
import type { ComponentResult } from '@/types'
import { ref } from 'vue'

defineProps<{ components: ComponentResult[]; color: string; title?: string }>()
const open = ref<string | null>(null)
const STALE = 0.6
</script>

<template>
  <section class="card">
    <h2>{{ title ?? 'What goes into it' }}</h2>
    <p class="text-sm muted mt-1">Each part is scored 0–100 and counts for its share of the total. Tap one to see the readings behind it.</p>
    <p v-if="!components.length" class="muted mt-4">No parts scored yet. They appear after the first nightly import.</p>
    <ul class="flex flex-col mt-3">
      <li v-for="c in components" :key="c.key" class="rule first:border-t-0">
        <button
          type="button"
          class="w-full text-left py-3.5 flex flex-col gap-1.5 rounded-lg"
          :aria-expanded="open === c.key"
          :aria-controls="`part-${c.key}`"
          @click="open = open === c.key ? null : c.key"
        >
          <span class="flex items-baseline gap-2">
            <span class="font-semibold">{{ c.label }}</span>
            <span class="chip">{{ num(c.weight) }}% of score</span>
            <span class="ml-auto serif text-xl font-semibold tabular-nums">{{ c.source === 'none' ? '–' : num(c.value) }}</span>
          </span>
          <span v-if="COMPONENT_ABOUT[c.key]" class="text-sm muted">{{ COMPONENT_ABOUT[c.key] }}</span>
          <span class="flex items-center gap-3">
            <span class="h-2 flex-1 rounded-full overflow-hidden" style="background: var(--band)" aria-hidden="true">
              <span class="block h-2 rounded-full" :style="{ width: `${Math.max(2, Math.min(100, c.value))}%`, background: color }"></span>
            </span>
            <AppIcon name="right" class="w-4 h-4 muted transition-transform" :class="open === c.key ? 'rotate-90' : ''" />
          </span>
          <span v-if="c.source === 'none'" class="chip chip-note self-start">No data yet: this part counts as low until readings arrive</span>
          <span v-else-if="c.coverage < STALE" class="chip chip-note self-start">Data is getting old: that lowers this part until new readings arrive</span>
          <span v-else-if="c.source === 'ai'" class="chip self-start">{{ SOURCE_WORDS.ai }}</span>
        </button>
        <div v-if="open === c.key" :id="`part-${c.key}`" class="panel mb-3 overflow-x-auto">
          <table class="data">
            <thead>
              <tr>
                <th>Reading</th>
                <th class="text-right">Value</th>
                <th class="text-right">Score</th>
                <th class="text-right">Up to date</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="i in c.inputs" :key="i.key">
                <td class="min-w-40">
                  {{ i.label }}
                  <div class="muted text-xs mt-0.5">{{ i.reference }}<template v-if="i.note"> · {{ i.note }}</template></div>
                </td>
                <td class="text-right tabular-nums whitespace-nowrap">{{ i.raw === null ? '–' : num(i.raw, 1) }}<template v-if="i.raw_2 !== null">/{{ num(i.raw_2, 0) }}</template></td>
                <td class="text-right tabular-nums">{{ num(i.score) }}</td>
                <td class="text-right tabular-nums whitespace-nowrap">
                  {{ pct(i.freshness * 100) }}
                  <div class="muted text-xs">{{ i.age_days === null ? 'no reading' : ageWords(i.age_days) }}</div>
                </td>
              </tr>
            </tbody>
          </table>
          <p class="text-xs muted mt-2">“Up to date” fades as a reading gets older; an old or missing reading pulls the part toward a low floor.</p>
        </div>
      </li>
    </ul>
  </section>
</template>
