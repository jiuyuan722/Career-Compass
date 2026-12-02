"""Precompute catalogue vectors without collecting or updating source jobs."""
from app.core.config import load_project_env
from .database import database, SharedJob
from app.modules.matching.engine import index_jobs
from sqlalchemy import select


def main():
    load_project_env()
    engine, sessions = database()
    try:
        with sessions() as session:
            jobs = [{**r.payload, 'id': r.id} for r in session.scalars(select(SharedJob)) if r.payload.get('description', '').strip()]
        for start in range(0, len(jobs), 50):
            with sessions() as session:
                changed = index_jobs(session, jobs[start:start + 50])
                session.commit()
            print(f'{min(start + 50, len(jobs))}/{len(jobs)} processed, {changed} updated', flush=True)
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
