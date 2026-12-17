<script setup lang="ts">
// A time-series line chart in plain SVG: one y-axis, 2px lines, a crosshair that snaps to the
// nearest day with one tooltip for every series, a legend for 2+ series, optional dashed
// markers (scoring config changes) and shaded reference bands, and a table view.
// The SVG is drawn at the width it's shown at (measured), so axis text stays readable on phones.
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { num, shortDate } from '@/lib/format'
import type { Point } from '@/types'

export interface ChartSeries {
  key: string
  label: string
  color: string
  points: Point[]
  dots?: boolean
}
export interface Band {
  from: number
  to: number
  label: string
}

const props = withDefaults(
  defineProps<{
    title: string
    subtitle?: string
    empty?: string
    series: ChartSeries[]
    yMin?: number
    yMax?: number
    unit?: string
    digits?: number
    markers?: { day: string; label: string }[]
    bands?: Band[]
    height?: number
  }>(),
  { unit: '', digits: 0, markers: () => [], bands: () => [], height: 220 },
)

const box = ref<HTMLElement | null>(null)
const width = ref(640)
const W = computed(() => Math.max(260, Math.round(width.value)))
const PAD = { l: 38, r: 14, t: 12, b: 26 }
let observer: ResizeObserver | null = null
onMounted(() => {
  if (!box.value) return
  width.value = box.value.clientWidth || width.value
  if (typeof ResizeObserver !== 'undefined') {
    observer = new ResizeObserver(([e]) => {
      if (e) width.value = e.contentRect.width
    })
    observer.observe(box.value)
  }
})
onBeforeUnmount(() => observer?.disconnect())
const showTable = ref(false)
const hover = ref<number | null>(null)

const days = computed(() => {
  const set = new Set<string>()
  for (const s of props.series) for (const [d] of s.points) set.add(d)
  return [...set].sort()
})
const t0 = computed(() => (days.value.length ? Date.parse(days.value[0]!) : 0))
const t1 = computed(() => (days.value.length ? Date.parse(days.value[days.value.length - 1]!) : 1))
const extent = computed(() => {
  const vals = props.series.flatMap((s) => s.points.map((p) => p[1]))
  let lo = props.yMin ?? (vals.length ? Math.min(...vals) : 0)
  let hi = props.yMax ?? (vals.length ? Math.max(...vals) : 1)
  if (props.yMin === undefined || props.yMax === undefined) {
    const pad = (hi - lo) * 0.08 || 1
    if (props.yMin === undefined) lo -= pad
    if (props.yMax === undefined) hi += pad
  }
  return [lo, hi] as const
})
const H = computed(() => props.height)
function x(day: string) {
  const span = t1.value - t0.value || 1
  return PAD.l + ((Date.parse(day) - t0.value) / span) * (W.value - PAD.l - PAD.r)
}
function y(v: number) {
  const [lo, hi] = extent.value
  return PAD.t + (1 - (v - lo) / (hi - lo || 1)) * (H.value - PAD.t - PAD.b)
}
function path(points: Point[]) {
  let d = ''
  let prev: number | null = null
  for (const [day, v] of points) {
    const t = Date.parse(day)
    const gap = prev !== null && t - prev > 3 * 86400000
    d += `${d && !gap ? 'L' : 'M'}${x(day).toFixed(1)},${y(v).toFixed(1)}`
    prev = t
  }
  return d
}
const ticks = computed(() => {
  const [lo, hi] = extent.value
  const step = niceStep((hi - lo) / 4)
  const out: number[] = []
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(+v.toFixed(6))
  return out
})
function niceStep(raw: number) {
  const p = Math.pow(10, Math.floor(Math.log10(raw || 1)))
  const n = raw / p
  return (n < 1.5 ? 1 : n < 3.5 ? 2 : n < 7.5 ? 5 : 10) * p
}
// Date labels evenly spaced in time (not by row), so irregular readings don't bunch them up.
const xTicks = computed(() => {
  const list = days.value
  if (list.length < 2) return list
  const n = W.value < 480 ? 4 : 6
  const out: string[] = []
  for (let i = 0; i < n; i++) {
    const t = t0.value + ((t1.value - t0.value) * i) / (n - 1)
    const d = new Date(t).toISOString().slice(0, 10)
    if (!out.includes(d)) out.push(d)
  }
  return out
})

// A single line gets its latest value written at its end.
const last = computed(() => (props.series.length === 1 ? (props.series[0]!.points.at(-1) ?? null) : null))
const lookup = computed(() => props.series.map((s) => new Map(s.points)))
function onMove(ev: PointerEvent) {
  const svg = ev.currentTarget as SVGSVGElement
  const rect = svg.getBoundingClientRect()
  const px = ((ev.clientX - rect.left) / rect.width) * W.value
  let best = 0
  let bestD = Infinity
  days.value.forEach((d, i) => {
    const dist = Math.abs(x(d) - px)
    if (dist < bestD) {
      bestD = dist
      best = i
    }
  })
  hover.value = days.value.length ? best : null
}
const hoverDay = computed(() => (hover.value === null ? null : days.value[hover.value]!))
const tooltipLeft = computed(() => (hoverDay.value ? (x(hoverDay.value) / W.value) * 100 : 0))
</script>

<template>
  <figure class="card flex flex-col">
    <figcaption class="flex items-start justify-between gap-3 mb-2">
      <div class="min-w-0">
        <h2 class="text-[1.05rem]!">{{ title }}</h2>
        <p v-if="subtitle" class="text-sm muted">{{ subtitle }}</p>
      </div>
      <button v-if="days.length" class="btn-quiet btn-sm shrink-0" type="button" :aria-pressed="showTable" @click="showTable = !showTable">
        {{ showTable ? 'Chart' : 'Table' }}
      </button>
    </figcaption>
    <div v-if="series.length > 1 && days.length" class="flex flex-wrap gap-x-4 gap-y-1 text-sm mb-2" aria-label="Legend">
      <span v-for="s in series" :key="s.key" class="inline-flex items-center gap-1.5">
        <span class="inline-block w-4 h-[3px] rounded" :style="{ background: s.color }"></span>{{ s.label }}
      </span>
    </div>
    <div ref="box" class="w-full">
    <div v-if="!days.length" class="panel my-2 py-8! flex flex-col items-center gap-1 text-center">
      <svg viewBox="0 0 24 24" class="w-6 h-6 muted" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 19h16M6 15l4-5 3 3 5-7" /></svg>
      <p class="muted text-sm">{{ empty ?? 'No readings yet.' }}</p>
    </div>
    <div v-else-if="!showTable" class="relative">
      <svg
        :viewBox="`0 0 ${W} ${H}`"
        class="block w-full h-auto touch-pan-y select-none"
        role="img"
        :aria-label="title"
        @pointermove="onMove"
        @pointerleave="hover = null"
      >
        <rect
          v-for="b in bands"
          :key="b.label"
          :x="PAD.l"
          :width="W - PAD.l - PAD.r"
          :y="y(Math.min(b.to, extent[1]))"
          :height="Math.max(0, y(Math.max(b.from, extent[0])) - y(Math.min(b.to, extent[1])))"
          fill="var(--band)"
          opacity="0.7"
        />
        <text
          v-for="b in bands"
          :key="'l' + b.label"
          :x="W - PAD.r - 4"
          :y="y(Math.min(b.to, extent[1])) + 12"
          text-anchor="end"
          font-size="12"
          fill="var(--text-secondary)"
        >
          {{ b.label }}
        </text>
        <g font-size="12" fill="var(--text-secondary)">
          <template v-for="t in ticks" :key="t">
            <line :x1="PAD.l" :x2="W - PAD.r" :y1="y(t)" :y2="y(t)" stroke="var(--grid)" stroke-width="1" />
            <text :x="PAD.l - 6" :y="y(t) + 4" text-anchor="end">{{ num(t, t % 1 ? 1 : 0) }}</text>
          </template>
          <text v-for="(d, i) in xTicks" :key="d" :x="x(d)" :y="H - 6" :text-anchor="i === 0 ? 'start' : i === xTicks.length - 1 ? 'end' : 'middle'">{{ shortDate(d) }}</text>
        </g>
        <g v-for="m in markers" :key="m.day">
          <line
            :x1="x(m.day)"
            :x2="x(m.day)"
            :y1="PAD.t"
            :y2="H - PAD.b"
            stroke="var(--text-secondary)"
            stroke-dasharray="3 3"
            stroke-width="1"
          />
          <text :x="x(m.day) + 3" :y="PAD.t + 10" font-size="12" fill="var(--text-secondary)">{{ m.label }}</text>
        </g>
        <g v-for="s in series" :key="s.key">
          <path :d="path(s.points)" fill="none" :stroke="s.color" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" />
          <template v-if="s.dots || s.points.length < 40">
            <circle
              v-for="[d, v] in s.points"
              :key="d"
              :cx="x(d)"
              :cy="y(v)"
              r="4"
              :fill="s.color"
              stroke="var(--surface-1)"
              stroke-width="2"
            />
          </template>
        </g>
        <g v-if="last && !hoverDay">
          <circle :cx="x(last[0])" :cy="y(last[1])" r="4.5" :fill="series[0]!.color" stroke="var(--surface-1)" stroke-width="2" />
          <text
            :x="x(last[0]) - 2"
            :y="y(last[1]) < PAD.t + 22 ? y(last[1]) + 20 : y(last[1]) - 10"
            text-anchor="end"
            font-size="12"
            font-weight="700"
            fill="var(--text-primary)"
            paint-order="stroke"
            stroke="var(--surface-1)"
            stroke-width="4"
          >
            {{ num(last[1], digits) + unit }}
          </text>
        </g>
        <g v-if="hoverDay">
          <line :x1="x(hoverDay)" :x2="x(hoverDay)" :y1="PAD.t" :y2="H - PAD.b" stroke="var(--text-secondary)" stroke-width="1" />
          <template v-for="(s, i) in series" :key="s.key">
            <circle
              v-if="lookup[i]!.has(hoverDay)"
              :cx="x(hoverDay)"
              :cy="y(lookup[i]!.get(hoverDay)!)"
              r="5"
              :fill="s.color"
              stroke="var(--surface-1)"
              stroke-width="2"
            />
          </template>
        </g>
      </svg>
      <div
        v-if="hoverDay"
        class="absolute top-0 pointer-events-none card py-1.5! px-2.5! rounded-xl! text-sm"
        :style="{ left: `clamp(0px, calc(${tooltipLeft}% - 80px), calc(100% - 170px))`, width: '170px' }"
      >
        <div class="muted">{{ shortDate(hoverDay) }}</div>
        <div v-for="(s, i) in series" :key="s.key" class="flex items-center gap-1.5">
          <span class="inline-block w-2.5 h-2.5 rounded-full" :style="{ background: s.color }"></span>
          <strong>{{ lookup[i]!.has(hoverDay) ? num(lookup[i]!.get(hoverDay)!, digits) + unit : '–' }}</strong>
          <span class="muted truncate">{{ s.label }}</span>
        </div>
      </div>
    </div>
    <div v-else class="max-h-72 overflow-auto">
      <table class="data">
        <thead>
          <tr>
            <th>Day</th>
            <th v-for="s in series" :key="s.key" class="text-right">{{ s.label }}</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="d in [...days].reverse()" :key="d">
            <td>{{ shortDate(d) }}, {{ d.slice(0, 4) }}</td>
            <td v-for="(s, i) in series" :key="s.key" class="text-right tabular-nums">
              {{ lookup[i]!.has(d) ? num(lookup[i]!.get(d)!, digits) : '–' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
    </div>
  </figure>
</template>
