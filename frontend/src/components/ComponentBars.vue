<script setup lang="ts">
// Component values as bars (0-100) with their weight, coverage and where the number came from.
// Click a row for the inputs behind it.
import { ref } from 'vue'
import { num, pct } from '@/lib/format'
import type { ComponentResult } from '@/types'

defineProps<{ components: ComponentResult[]; color: string }>()
const open = ref<string | null>(null)
const SOURCE: Record<string, string> = { formula: 'formula', ai: 'AI rating', none: 'no data' }
</script>

<template>
  <section class="card">
    <h2 class="mb-3">Components today</h2>
    <p v-if="!components.length" class="muted">No components yet.</p>
    <ul class="flex flex-col gap-3">
      <li v-for="c in components" :key="c.key">
        <button type="button" class="w-full text-left" :aria-expanded="open === c.key" @click="open = open === c.key ? null : c.key">
          <div class="flex items-baseline justify-between text-sm">
            <span class="font-semibold">{{ c.label }} <span class="muted font-normal">· weight {{ c.weight }}</span></span>
            <span class="tabular-nums"><strong>{{ num(c.value) }}</strong><span class="muted"> · coverage {{ pct(c.coverage * 100) }} · {{ SOURCE[c.source] ?? c.source }}</span></span>
          </div>
          <div class="h-2.5 mt-1 rounded" style="background: var(--band)">
            <div class="h-2.5 rounded" :style="{ width: `${Math.max(2, c.value)}%`, background: color }"></div>
          </div>
        </button>
        <table v-if="open === c.key" class="w-full text-sm mt-2">
          <thead>
            <tr class="muted text-left">
              <th class="font-normal">Input</th>
              <th class="font-normal text-right">Measured</th>
              <th class="font-normal text-right">Score</th>
              <th class="font-normal text-right">Freshness</th>
              <th class="font-normal text-right">Counts as</th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="i in c.inputs" :key="i.key" class="border-t align-top" style="border-color: var(--grid)">
              <td class="py-1 pr-2">
                {{ i.label }}
                <div class="muted text-xs">{{ i.reference }}<template v-if="i.note"> · {{ i.note }}</template></div>
              </td>
              <td class="py-1 text-right tabular-nums">{{ i.raw === null ? '–' : num(i.raw, 1) }}<template v-if="i.raw_2 !== null">/{{ num(i.raw_2, 0) }}</template></td>
              <td class="py-1 text-right tabular-nums">{{ num(i.score) }}</td>
              <td class="py-1 text-right tabular-nums">{{ pct(i.freshness * 100) }}<div v-if="i.age_days" class="muted text-xs">{{ i.age_days }} d old</div></td>
              <td class="py-1 text-right tabular-nums">{{ num(i.value) }}</td>
            </tr>
          </tbody>
        </table>
      </li>
    </ul>
  </section>
</template>
