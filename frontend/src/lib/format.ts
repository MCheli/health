import type { Point } from '@/types'

export function num(v: number | null | undefined, digits = 0): string {
  if (v === null || v === undefined || Number.isNaN(v)) return '–'
  return v.toLocaleString(undefined, { maximumFractionDigits: digits, minimumFractionDigits: digits })
}

export function signed(v: number | null | undefined, digits = 1): string {
  if (v === null || v === undefined) return '–'
  const s = num(Math.abs(v), digits)
  return v > 0 ? `+${s}` : v < 0 ? `−${s}` : s
}

export function pct(v: number | null | undefined): string {
  return v === null || v === undefined ? '–' : `${Math.round(v)}%`
}

export function shortDate(iso: string): string {
  const d = new Date(iso + 'T12:00:00')
  return d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function longDate(iso: string): string {
  const d = new Date(iso + 'T12:00:00')
  return d.toLocaleDateString(undefined, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })
}

/** Trailing n-day mean of a daily series (by date, gaps allowed). */
export function rolling(points: Point[], days = 7): Point[] {
  const out: Point[] = []
  const ms = 86400000
  for (let i = 0; i < points.length; i++) {
    const end = new Date(points[i]![0]).getTime()
    let sum = 0
    let n = 0
    for (let j = i; j >= 0; j--) {
      const t = new Date(points[j]![0]).getTime()
      if (end - t >= days * ms) break
      sum += points[j]![1]
      n++
    }
    out.push([points[i]![0], sum / n])
  }
  return out
}

export const METRIC_LABELS: Record<string, string> = {
  steps: 'Steps', distance_km: 'Distance (km)', flights: 'Flights climbed', active_kcal: 'Active energy (kcal)',
  exercise_min: 'Exercise (min)', stand_hours: 'Stand hours', daylight_min: 'Time in daylight (min)',
  resting_hr: 'Resting heart rate (bpm)', walking_hr: 'Walking heart rate (bpm)', hrv_sdnn: 'HRV SDNN (ms)',
  hrv_rmssd: 'HRV RMSSD (ms)', spo2: 'Blood oxygen (%)', respiratory_rate: 'Respiratory rate',
  wrist_temp_delta: 'Wrist temperature Δ (°C)', weight_lb: 'Weight (lb)', body_fat_pct: 'Body fat (%)', bmi: 'BMI',
  lean_mass_lb: 'Lean mass (lb)', vo2_max: 'VO2 max', six_minute_walk_m: 'Six-minute walk (m)',
  sleep_hours: 'Sleep (h)', workouts: 'Workouts', workout_min: 'Workout minutes', strength_sessions: 'Strength session',
  first_movement_min: 'First movement (min after midnight)', last_movement_min: 'Last movement (min after midnight)',
  watch_worn: 'Watch worn', mindful_min: 'Mindful minutes', msg_messages: 'Messages', msg_people: 'People messaged',
  msg_two_way: 'Two-way conversations', msg_sent_share: 'Share of messages sent', msg_direct_conversations: 'Direct conversations',
  msg_group_conversations: 'Group conversations', away_hours: 'Hours away from home', named_place_hours: "Hours at friends'/family's places",
  presence_hours: 'Presence known (h)', screen_min: 'Screen time (min)', late_screen_min: 'Late-night screen time (min)',
  tasks_created: 'Tasks added', tasks_completed: 'Tasks done', tasks_canceled: 'Tasks canceled', tasks_pushed: 'Tasks pushed',
  tasks_open_personal: 'Open personal tasks', speech_lines: 'Speech lines heard', speech_minutes: 'Minutes with speech',
  outside_min: 'Time outside (min)', outside_daylight_min: 'Outside: Watch daylight (min)',
  outside_walk_min: 'Outside: walking while out (min)', outside_home_min: 'Outside: at home (min)',
  outside_workout_min: 'Outside: outdoor workouts (min)', outing_hours: 'Hours out, not at work',
  in_bed_hours: 'Night in bed (h, house sensors)', bedtime_min: 'Bedtime (min after noon)',
  wake_min: 'Wake time (min after midnight)', chores_open: 'Open camera chores',
  chores_oldest_days: 'Oldest open camera chore (days)', chores_waiting_days: 'Days the open camera chores have waited (total)',
}

/** Rounds to a whole number of points, never "−0". */
function points(v: number): number {
  return Math.round(Math.abs(v))
}

/** "Up 4 over 30 days", "Down 2 over 30 days", "Steady over 30 days". */
export function changeWords(v: number | null | undefined, days = 30): string {
  if (v === null || v === undefined) return `Not enough history for a ${days}-day change yet`
  const n = points(v)
  if (n === 0) return `Steady over ${days} days`
  return `${v > 0 ? 'Up' : 'Down'} ${n} over ${days} days`
}

/** Direction of a change, for the arrow beside it. */
export function direction(v: number | null | undefined): 'up' | 'down' | 'flat' | null {
  if (v === null || v === undefined) return null
  return points(v) === 0 ? 'flat' : v > 0 ? 'up' : 'down'
}

/** The 90-day trend in points per month, in words. */
export function trendWords(perMonth: number | null | undefined): string {
  if (perMonth === null || perMonth === undefined) return 'Not enough history for a trend yet'
  const n = points(perMonth)
  if (n === 0) return 'Holding steady lately (90 days)'
  return `${perMonth > 0 ? 'Rising' : 'Easing'} about ${n} a month lately (90 days)`
}

/** "today", "yesterday", "5 days ago". */
export function ageWords(days: number | null | undefined): string {
  if (days === null || days === undefined) return 'never'
  if (days <= 0) return 'today'
  if (days === 1) return 'yesterday'
  return `${days} days ago`
}

/** "Good morning" / "Good afternoon" / "Good evening" for a local hour. */
export function greeting(hour = new Date().getHours()): string {
  return hour < 5 ? 'Good evening' : hour < 12 ? 'Good morning' : hour < 18 ? 'Good afternoon' : 'Good evening'
}
