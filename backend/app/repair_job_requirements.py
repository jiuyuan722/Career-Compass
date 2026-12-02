"""Auditable, resumable requirement repair. Dry run unless --apply is supplied."""
import argparse
import json
from pathlib import Path

from sqlalchemy import select

from .database import Resource, SharedJob, database, now
from app.modules.matching.engine import digest
from app.modules.matching.engine import prepare_job
from app.core.config import load_project_env


def repair(sessions, backup=None, batch_size=50):
    counts = dict(scanned=0, updated=0, unchanged=0, manual=0, conflicts=0, needs_review=0, insufficient=0)
    for model in (SharedJob, Resource):
        cursor = ''
        while True:
            with sessions() as session:
                query = select(model).where(model.id > cursor).order_by(model.id).limit(batch_size)
                if model is Resource:
                    query = query.where(Resource.kind == 'job')
                rows = [(r.id, r.payload) for r in session.scalars(query)]
            if not rows:
                break
            cursor = rows[-1][0]
            for row_id, original in rows:
                counts['scanned'] += 1
                if original.get('matching_profile_origin') == 'manual':
                    counts['manual'] += 1
                    continue
                effective = {**original.get('source_snapshot', {}), **original} if model is Resource else original
                prepared = prepare_job(effective, original)
                # Target metadata remains exactly as stored; repair only contracts.
                changed = {**original, **{k: v for k, v in prepared.items() if k.startswith('matching_profile')}}
                if changed == original:
                    counts['unchanged'] += 1
                    continue
                status = changed['matching_profile_status']
                if status in {'needs_review', 'insufficient'}:
                    counts[status] += 1
                if backup is not None:
                    with sessions.begin() as session:
                        row = session.scalar(select(model).where(model.id == row_id).with_for_update())
                        if not row or digest(row.payload) != digest(original):
                            counts['conflicts'] += 1
                            continue
                        record = {'table': model.__tablename__, 'id': row_id, 'before': original, 'after_hash': digest(changed)}
                        # Flush the rollback record before committing each small transaction.
                        with Path(backup).open('a', encoding='utf-8') as stream:
                            stream.write(json.dumps(record, ensure_ascii=False) + '\n')
                            stream.flush()
                            import os
                            os.fsync(stream.fileno())
                        row.payload = changed
                        if model is SharedJob:
                            row.updated_at = now()
                counts['updated'] += 1
    return counts


def rollback(sessions, backup):
    counts = dict(restored=0, conflicts=0)
    for line in reversed(Path(backup).read_text(encoding='utf-8').splitlines()):
        record = json.loads(line)
        model = {'shared_jobs': SharedJob, 'resources': Resource}[record['table']]
        with sessions.begin() as session:
            row = session.scalar(select(model).where(model.id == record['id']).with_for_update())
            if not row or digest(row.payload) != record['after_hash']:
                counts['conflicts'] += 1
                continue
            row.payload = record['before']
            if model is SharedJob:
                row.updated_at = now()
            counts['restored'] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(__doc__)
    parser.add_argument('--apply', action='store_true')
    parser.add_argument('--backup', type=Path)
    parser.add_argument('--rollback', type=Path)
    args = parser.parse_args()
    if args.apply and not args.backup:
        parser.error('--apply requires --backup')
    load_project_env()
    engine, sessions = database()
    try:
        result = rollback(sessions, args.rollback) if args.rollback else repair(sessions, args.backup if args.apply else None)
        print(json.dumps(result))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
