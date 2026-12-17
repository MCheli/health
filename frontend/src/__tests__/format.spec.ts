import { describe, expect, it } from 'vitest'
import { ageWords, changeWords, direction, greeting, pct, rolling, signed, trendWords } from '@/lib/format'

describe('format', () => {
  it('signs changes', () => {
    expect(signed(2.345)).toBe('+2.3')
    expect(signed(-1)).toBe('−1.0')
    expect(signed(null)).toBe('–')
    expect(pct(41.6)).toBe('42%')
  })
  it('rolls a 7-day mean over dates, not rows', () => {
    const pts: [string, number][] = [
      ['2026-01-01', 10],
      ['2026-01-02', 20],
      ['2026-01-10', 30],
    ]
    expect(rolling(pts).map((p) => p[1])).toEqual([10, 15, 30])
  })
})

describe('plain words', () => {
  it('describes a 30-day change', () => {
    expect(changeWords(3.2)).toBe('Up 3 over 30 days')
    expect(changeWords(-2.6)).toBe('Down 3 over 30 days')
    expect(changeWords(0.4)).toBe('Steady over 30 days')
    expect(changeWords(-0.4)).toBe('Steady over 30 days')
    expect(changeWords(null)).toMatch(/Not enough history/)
    expect(direction(-0.4)).toBe('flat')
    expect(direction(5)).toBe('up')
    expect(direction(undefined)).toBeNull()
  })
  it('describes a monthly trend', () => {
    expect(trendWords(3.4)).toBe('Rising about 3 a month lately (90 days)')
    expect(trendWords(-1.5)).toBe('Easing about 2 a month lately (90 days)')
    expect(trendWords(0.2)).toBe('Holding steady lately (90 days)')
  })
  it('says how old a reading is', () => {
    expect(ageWords(0)).toBe('today')
    expect(ageWords(1)).toBe('yesterday')
    expect(ageWords(9)).toBe('9 days ago')
    expect(ageWords(null)).toBe('never')
  })
  it('greets by the hour', () => {
    expect(greeting(8)).toBe('Good morning')
    expect(greeting(14)).toBe('Good afternoon')
    expect(greeting(21)).toBe('Good evening')
  })
})
