// One plain sentence per score and per score part, keyed like the scoring config
// (backend/app/scoring/defaults.py). A part the config adds later just shows without one.

export const SCORE_ABOUT: Record<string, string> = {
  physical: 'How your body is doing: build, heart and fitness, blood pressure, recovery and how much you move.',
  mental: 'How life is going: how you say you feel, time with people, getting outside, home and daily rhythm.',
}

export const COMPONENT_ABOUT: Record<string, string> = {
  body_composition: 'Body fat and weight, compared with published healthy ranges.',
  cardio_fitness: 'VO2 max and heart rate at rest and while walking: how fit your heart and lungs are.',
  blood_pressure_vitals: 'Your recent blood pressure average and blood oxygen, against the standard categories.',
  recovery: 'Heart rate variability against your own normal, plus how long you sleep.',
  activity_strength: 'Exercise minutes, strength sessions and steps over the last week.',
  self_report: 'Your own answers: State of Mind entries and the weekly WHO-5 check-in.',
  connection: 'Contact with friends and family, counted from messages and visits (never their content).',
  outdoors: 'Daylight, time away from home and steps outside.',
  home: 'How the home is keeping up: the messier rooms in the daily camera pass and the backlog of chores it has open: how many and how long they have waited.',
  rhythm: 'A steady day: regular mornings, little late-night screen time and enough sleep.',
  engagement: 'Projects, hobbies and learning, and the tone of the day, rated by AI against a written guide.',
}

export const SOURCE_WORDS: Record<string, string> = {
  formula: 'From your readings',
  ai: 'AI rating',
  none: 'No data',
}

/** Causes of a score's move that aren't a change in the person; a plain reading has no tag. */
export const MOVER_TAGS: Record<string, string> = {
  new_data: 'New data',
  old_data: 'Old data',
  source: 'Measured differently',
  adjustment: 'Nightly review',
  scoring: 'New scoring',
}
