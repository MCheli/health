"""CLI: python -m app.importer --raw /raw --owner owner@example.com [--all | --days N]

The owner and the Home Assistant person come from flags or the environment
(HEALTH_IMPORT_OWNER, HEALTH_IMPORT_HA_PERSON, HEALTH_IMPORT_HA_EXCLUDE_PLACES,
HEALTH_IMPORT_HA_NEAR_HOME_PLACES, HEALTH_IMPORT_HA_BED_AREA), never from
this repo. Prints counts only, never values.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os
import sys
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from app.config import settings
from app.db.session import AsyncSessionLocal, engine
from app.importer import ImportOptions, run_import


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="python -m app.importer", description=__doc__)
    p.add_argument("--raw", default=os.environ.get("HEALTH_IMPORT_RAW", "/raw"))
    p.add_argument("--owner", default=os.environ.get("HEALTH_IMPORT_OWNER") or next(iter(settings.owner_emails), None))
    g = p.add_mutually_exclusive_group()
    g.add_argument("--all", action="store_true", help="every day from the first Apple Health day")
    g.add_argument("--days", type=int, default=int(os.environ.get("HEALTH_IMPORT_DAYS", "30")))
    p.add_argument("--ha-person", default=os.environ.get("HEALTH_IMPORT_HA_PERSON") or None)
    p.add_argument("--ha-exclude-places", default=os.environ.get("HEALTH_IMPORT_HA_EXCLUDE_PLACES", "work"))
    # Empty: found from the data (zones passed through on the way out); a comma list overrides.
    p.add_argument("--ha-near-home-places", default=os.environ.get("HEALTH_IMPORT_HA_NEAR_HOME_PLACES", ""))
    p.add_argument(
        "--ha-bed-area",
        default=os.environ.get("HEALTH_IMPORT_HA_BED_AREA", "master_bedroom,bedroom_motion,master_bathroom"),
    )
    return p.parse_args(argv)


async def main(argv: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s :: %(message)s")
    args = parse_args(argv)
    if not args.owner:
        print("no owner: pass --owner or set HEALTH_IMPORT_OWNER / HEALTH_OWNER_EMAILS", file=sys.stderr)
        return 2
    raw = Path(args.raw)
    if not (raw / "iphone-health").is_dir():
        print(f"{raw}/iphone-health is missing", file=sys.stderr)
        return 2
    today = datetime.now(ZoneInfo(settings.TIMEZONE)).date()
    since: date | None = None if args.all else today - timedelta(days=max(args.days, 1) - 1)
    opts = ImportOptions(
        raw=raw,
        owner_email=args.owner,
        since=since,
        ha_person=args.ha_person,
        ha_exclude_places=tuple(p for p in args.ha_exclude_places.split(",") if p.strip()),
        ha_near_home_places=tuple(p.strip() for p in args.ha_near_home_places.split(",") if p.strip()),
        ha_bed_area=tuple(p.strip() for p in args.ha_bed_area.split(",") if p.strip()),
        timezone=settings.TIMEZONE,
    )
    async with AsyncSessionLocal() as db:
        run, _stats = await run_import(db, opts, today)
        await db.commit()
        print(json.dumps({"import_run": run.id, **run.stats}))
    await engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
