# health

A private, self-hosted health dashboard. It turns data a household already collects (Apple Health
via Health Auto Export, plus a few daily-life signals) into **two scores out of 100, physical and
mental**, and shows how they change over a long period. Google sign-in, an allowlist, per-person
read-only sharing, and an MCP endpoint so Claude can write a nightly review.

> The scores describe trends in the owner's own data. They are descriptive, **not a diagnosis
> or medical advice**.

**Public code, private data.** Everything in this repo is code, the scoring method, published
reference ranges and synthetic test data. Real readings, scores, the owner's address and any
personal goals live only in the app's database and the deployment's secrets.

## What it does

- **Importer** (`backend/app/importer`) reads one folder per day of raw dumps: Apple Health
  `health.json`, and from the messaging, Home Assistant, screen-time, task and house-transcript
  dumps **counts only** (people messaged, two-way conversations, share of messages sent, hours
  away, minutes of speech...). Message text, other people's names, place names and transcript
  text are read in memory to count and never stored. Apple's *State of Mind* is imported when it
  appears in the export; until then the site says "No mood logged yet". The chore tracker's
  daily camera pass rates each room's tidiness 0–100 (`home-tidiness.json`); the importer stores
  the mean of the messier half of the rooms (with 4 rooms, the two lowest) as the day's Home
  rating, with only room counts as evidence, plus the number of open camera chores and the oldest
  one's age as daily metrics.
- **Derived signals** (`backend/app/importer/derived.py`), combining sources, numbers only:
  - *True zeros:* on a day the Watch was worn and the steps synced, daylight, exercise, flights
    and stand hours with no samples are 0, not missing. Timing's "empty" days are unknown (it
    can't tell a day without a Mac from a day it didn't sync).
  - *Presence:* zones that overlap home (found from the data: passed through on the way out on
    3+ days, or `HEALTH_IMPORT_HA_NEAR_HOME_PLACES`) count as home while indoor motion goes on and
    overnight. `outing_hours` is time away that isn't at work.
  - *Time outside* (`outside_min`): the largest of the Watch's time in daylight, outdoor
    workouts, walking while out (steps in the away part of each hour at 100 a minute) and moving
    about at home while the indoor sensors are quiet.
  - *The night from the house* (`in_bed_hours`, `bedtime_min`, `wake_min`), credited to the
    morning: from the last activity outside the bedroom/bathroom (indoor motion, messages sent,
    the Macs) to the first in the morning; unknown on nights away. Sensors in the bed area match
    `HEALTH_IMPORT_HA_BED_AREA`. Apple sleep (`sleep_hours`) is counted once, on the morning a
    night ends.
- **Scoring** (`backend/app/scoring`): weighted components scored against published references
  (ACE body-fat categories, Cooper Institute VO2 max norms, 2025 AHA/ACC blood pressure
  categories, WHO activity guidelines, AASM sleep, WHO-5), with freshness decay so missing data
  costs points:

  ```
  value = c × score + (1 − c) × floor,   c = 0.5 ^ (max(0, age_days − grace) / half_life_days)
  ```

  `grace` (`freshness_grace_days`, default 1): a day's data arrives that night, so a day-old
  value isn't faded. A week with no tasks added or done is "kept up" (`zero_over_zero`).

  Coverage (weighted freshness) is shown beside every score. Soft parts (connection, home,
  engagement) take an AI rating against a written rubric; the AI may move each total by at most
  ±5 points, with its reason. The config is **versioned in the database**; the owner edits it on
  the Settings page and history is recomputed under the new version (the chart marks the day).
  `scoring/defaults.py` is the shipped default.
- **Pages:** Today (both scores as 0–100 rings, the 30-day change and 90-day trend in plain
  words, how up to date the data is, the long chart, and under the nightly note the recent
  increases and decreases of each score: `backend/app/scoring/movers.py`), Physical, Mental, Check-in (weekly WHO-5
  and a "Log my mood" shortcut button), Day by day, How it works, Sharing (allowlist, four
  sharing switches per person, optional end date, visit log), Settings, and a public `/privacy`
  page. Every score part has a one-line explanation (`frontend/src/lib/explain.ts`).
- **Look:** a calm health journal: warm paper surfaces, light and dark mode, Fraunces for
  headings and score numbers and Figtree for text (self-hosted from `@fontsource-variable`, SIL
  OFL 1.1, licence texts in `frontend/public/fonts/`). The score colours (teal for physical, clay
  for mental) pass colour-blind separation and contrast checks in both modes. Phone first, with a
  favicon, apple-touch-icon and web manifest so it can live on a home screen; motion stops under
  reduced-motion.
- **MCP** at `/mcp` (owner only, its own OAuth 2.1 via the vendored
  [mcp-oauth](https://github.com/MCheli/mcp-oauth)): `health_overview`, `health_day`,
  `health_range`, `health_rubric`, `health_import_status`, `health_rate`, `health_review`,
  `health_propose_config` (a proposal waits for the owner on the Settings page).

## Stack

FastAPI, SQLAlchemy 2 (async) + Alembic, Authlib (Google), Postgres 18; Vue 3 + Vite +
TypeScript + Tailwind, charts in plain SVG. Python via uv, Node via pnpm. One container serves
the API and the built frontend; the importer runs from the same image.

## Run it locally

```bash
make setup      # uv sync + pnpm install
cp .env.example .env
make seed       # Postgres in Docker + 400 days of synthetic data for owner@example.com
make dev        # API on :8001, Vite on :5173
make test       # backend (pytest, Postgres in Docker) and frontend (Vitest)
```

Without Google credentials the sign-in button is hidden; for local poking, mint a session with
`app.core.security.create_session_token` for the seeded owner.

### Synthetic data

`python -m app.seed --raw /tmp/synthetic-raw --owner owner@example.com --days 400 --import`
writes a fake dump tree in the real layout (seeded random numbers around generic population
values, people called "Synthetic Person N") and runs the real importer on it. Tests and CI use the
same generator; no real day is ever copied into the repo.

## Configuration (environment, `HEALTH_` prefix)

| Variable | Meaning |
|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://...` |
| `JWT_SECRET` | session signing key, 32+ characters in production |
| `OWNER_EMAILS` | Google addresses that own data here (set in the deployment, never in git) |
| `GOOGLE_CLIENT_ID` / `_SECRET` / `_REDIRECT_URI` | Google OAuth web client; `<origin>/api/auth/google/callback` |
| `PUBLIC_URL` | public origin (MCP issuer) |
| `COOKIE_SECURE`, `ENV=production`, `ALLOWED_ORIGINS`, `TIMEZONE` | the usual |
| `IMPORT_RAW`, `IMPORT_OWNER`, `IMPORT_HA_PERSON`, `IMPORT_HA_EXCLUDE_PLACES`, `IMPORT_DAYS` | importer |

Production refuses to start with the public defaults (dev JWT secret, default DB password,
insecure cookies, no owner).

## Credits

WHO-5 Well-Being Index © World Health Organization, 1998, used under
[CC BY-NC-SA 3.0 IGO](https://creativecommons.org/licenses/by-nc-sa/3.0/igo/) for personal,
non-commercial use. The code is MIT licensed (`LICENSE`); the WHO-5 text keeps its own licence.

## Related

- [mcp-oauth](https://github.com/MCheli/mcp-oauth): the OAuth server the MCP endpoint vendors.
- [knowledge](https://github.com/MCheli/knowledge) and [tasks](https://github.com/MCheli/tasks):
  sibling apps built the same way.

Built by [Mark Cheli](https://www.markcheli.com).
