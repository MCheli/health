import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import ScoreCard from '@/components/ScoreCard.vue'
import type { ScoreBlock } from '@/types'

// Made-up numbers, not anyone's data.
const SCORE: ScoreBlock = {
  day: '2026-01-31', value: 60.2, coverage: 55, coverage_avg7: 52, avg7: 61.4,
  avg7_30_days_ago: 58.2, change_30d: 3.2, trend_per_month: -1.6,
}
const stubs = { RouterLink: { template: '<a><slot /></a>' } }

describe('ScoreCard', () => {
  it('shows the score as a ring and its change in plain words', () => {
    const w = mount(ScoreCard, { props: { kind: 'physical', label: 'Physical', score: SCORE, to: '/physical' }, global: { stubs } })
    expect(w.get('[role="img"]').attributes('aria-label')).toBe('Physical score, 7-day average: 61 out of 100')
    expect(w.text()).toContain('Up 3 over 30 days')
    expect(w.text()).toContain('Easing about 2 a month lately (90 days)')
    expect(w.text()).toContain('Data up to date: 52%')
    // Coverage under 70%: the card says missing data lowers the score.
    expect(w.text()).toContain('Missing data slowly lowers the score')
  })
  it('has a calm empty state', () => {
    const w = mount(ScoreCard, { props: { kind: 'mental', label: 'Mental', score: null }, global: { stubs } })
    expect(w.text()).toContain('no data yet')
    expect(w.get('[role="img"]').attributes('aria-label')).toBe('Mental score: no score yet')
  })
})
