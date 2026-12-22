export interface Access {
  owner_id: string
  owner_name: string
  is_self: boolean
  physical_score: boolean
  physical_details: boolean
  mental_score: boolean
  mental_details: boolean
}

export interface Me {
  email: string
  name: string | null
  is_owner: boolean
  access: Access[]
}

export interface ScoreBlock {
  day: string
  value: number
  coverage: number
  coverage_avg7: number | null
  avg7: number | null
  avg7_30_days_ago: number | null
  change_30d: number | null
  trend_per_month: number | null
}

export interface InputResult {
  key: string
  label: string
  weight: number
  raw: number | null
  raw_2: number | null
  score: number | null
  freshness: number
  value: number
  last_day: string | null
  age_days: number | null
  reference: string
  note: string
}

export interface ComponentResult {
  key: string
  label: string
  weight: number
  value: number
  coverage: number
  source: string
  inputs: InputResult[]
}

export type Point = [string, number]
export type SeriesMap = Record<string, Point[]>

export interface Mover {
  label: string
  points: number
  why: string
  kind: string
}

export interface MoverSide {
  total: number
  items: Mover[]
  smaller: { count: number; points: number } | null
}

/** Recent increases and decreases of one score: together they are now minus before. */
export interface ScoreMovers {
  now: number
  before: number
  change: number
  /** The part of the change that comes from how the score is measured. */
  measured: number
  increases: MoverSide
  decreases: MoverSide
}

export interface Movers {
  periods: { from: string; to: string; before_from: string; before_to: string }
  physical?: ScoreMovers
  mental?: ScoreMovers
}
