"""Resumable AI summary backfill; no source crawling or JD changes."""
import argparse
import json
from sqlalchemy import func, select
from .database import SharedJob, database
from app.modules.jobs.summaries import process
from app.core.config import load_project_env


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--limit', type=int, default=100)
    parser.add_argument('--concurrency', type=int, default=4)
    parser.add_argument('--catalogue')
    parser.add_argument('--retry-failed', action='store_true')
    args = parser.parse_args()
    load_project_env()
    engine, sessions = database()
    if args.catalogue:
        from .import_company_jobs import catalogue_database
        base = engine.url
        engine.dispose()
        engine, sessions = catalogue_database(base, args.catalogue)
    try:
        print(json.dumps(process(sessions, args.limit, args.concurrency, args.retry_failed, initialize=True)), flush=True)
        with sessions() as session:
            statuses = {}
            for row in session.scalars(select(SharedJob)):
                status = row.payload.get('card_summary', {}).get('status', 'uninitialized')
                statuses[status] = statuses.get(status, 0) + 1
            print(json.dumps(statuses), flush=True)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
