"""Bring the database up to date with db/init/*.sql.

The SQL files are written to be re-run safely (CREATE ... IF NOT EXISTS, ADD COLUMN IF NOT EXISTS,
views dropped and rebuilt), so an existing install picks up new tables and columns without losing
data. Docker's Postgres only runs these files on a brand-new database, so the scheduler runs this
at start-up; on Ubuntu, deploy/update.sh does the same with psql.

    python -m app.migrate
"""
import logging
from pathlib import Path

from . import db

log = logging.getLogger(__name__)
SQL_DIR = Path(__file__).resolve().parent.parent / "db" / "init"


def run():
    files = sorted(SQL_DIR.glob("*.sql"))
    with db.transaction() as cur:              # all or nothing
        for f in files:
            cur.execute(f.read_text())
    log.info("database schema up to date (%d files)", len(files))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    run()
