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
