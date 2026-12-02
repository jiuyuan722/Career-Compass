"""Backfill stored matching requirements without crawling or model calls.

Run from the repository root: python -m backend.app.backfill_job_requirements
"""
import json

from sqlalchemy import select

from .database import Resource, SharedJob, database
from app.modules.matching.engine import prepare_job
from app.core.config import load_project_env


def backfill(sessions):
    counts = {'shared_jobs': 0, 'targets': 0, 'updated': 0}
    with sessions.begin() as session:
        for model, label in ((SharedJob, 'shared_jobs'), (Resource, 'targets')):
            query = select(model)
            if model is Resource:
                query = query.where(Resource.kind == 'job')
            for row in session.scalars(query):
                counts[label] += 1
                # Old personal targets may store metadata only in their source
                # snapshot. Match exactly the effective job read by the API.
                data = {**row.payload.get('source_snapshot', {}), **row.payload} if model is Resource else row.payload
                prepared = prepare_job(data, row.payload)
                if prepared != row.payload:
                    row.payload = prepared
                    counts['updated'] += 1
    return counts


def main():
    load_project_env()
    engine, sessions = database()
    try:
        print(json.dumps(backfill(sessions)))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
