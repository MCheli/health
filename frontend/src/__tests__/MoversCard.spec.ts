import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import MoversCard from '@/components/MoversCard.vue'
import type { Movers } from '@/types'

// Made-up numbers, not anyone's data.
const none = { total: 0, items: [], smaller: null }
const MOVERS: Movers = {
  periods: { from: '2026-01-25', to: '2026-01-31', before_from: '2026-01-18', before_to: '2026-01-24' },
  physical: {
    now: 61.4, before: 60.2, change: 1.2, measured: 0.6,
    increases: {
      total: 2,
      items: [
        { label: 'Exercise', points: 1.1, why: 'Adding up to 150 minutes a week, up from 90 a week earlier.', kind: 'reading' },
        { label: 'Body fat', points: 0.6, why: 'First readings.', kind: 'new_data' },
      ],
      smaller: { count: 3, points: 0.3 },
    },
    decreases: { total: -0.8, items: [{ label: 'Steps', points: -0.8, why: 'Averaging 5,000 a day.', kind: 'reading' }], smaller: null },
  },
  mental: { now: 55, before: 55, change: 0, measured: 0, increases: none, decreases: none },
}

describe('MoversCard', () => {
  it('shows both columns per score with points, reasons and tags', () => {
    const w = mount(MoversCard, { props: { movers: MOVERS } })
    const text = w.text()
    expect(text).toContain('Up 1.2, from 60.2 to 61.4')
    expect(text).toContain('Your own readings: +0.6. How the score is measured: +0.6.')
    const [up, down] = w.findAll('.panel')
    expect(up!.text()).toContain('Recent increases +2.0')
    expect(up!.text()).toContain('Adding up to 150 minutes a week')
    expect(up!.text()).toContain('3 smaller changes together+0.3')
    expect(up!.findAll('.chip').map((c) => c.text())).toEqual(['New data'])
    expect(down!.text()).toContain('Recent decreases −0.8')
    expect(text).toContain('not from a change in you')
  })
  it('says so when nothing moved', () => {
    const w = mount(MoversCard, { props: { movers: { periods: MOVERS.periods, mental: MOVERS.mental } } })
    expect(w.text()).toContain('Steady at 55.0')
    expect(w.text()).toContain('Nothing pushed it up this week.')
    expect(w.text()).toContain('Nothing pulled it down this week.')
    expect(w.text()).not.toContain('Your own readings')
    expect(w.text()).not.toContain('Physical')
    expect(w.text()).not.toContain('not from a change in you')
  })
  it('waits for two weeks of scores', () => {
    expect(mount(MoversCard, { props: { movers: null } }).text()).toContain('Not enough history yet')
  })
})
