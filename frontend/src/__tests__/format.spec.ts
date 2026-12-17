import { describe, expect, it } from 'vitest'
import { pct, rolling, signed } from '@/lib/format'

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
