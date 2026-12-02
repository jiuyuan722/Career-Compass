"""Import assistant-authored, source-grounded summaries without model calls."""
import argparse
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from .database import DATA_DIR, SharedJob, database, now
from app.modules.jobs.summaries import Summary
from app.modules.jobs.summaries import fingerprint
from app.modules.jobs.summaries import prepare
from app.core.config import load_project_env


class Entry(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str
    description: str
    duties: list[dict]
    qualifications: list[dict]


def read_entries(path):
    source = Path(path).read_text(encoding='utf-8-sig')
    records = json.loads(source) if source.lstrip().startswith('[') else [json.loads(line) for line in source.splitlines() if line.strip()]
    entries, seen = [], set()
    for record in records:
        entry = Entry.model_validate(record)
        if entry.id in seen:
            raise ValueError('重复岗位ID：' + entry.id)
        if any(len(points) > 2 for points in (entry.duties, entry.qualifications)):
            raise ValueError('每部分最多两条：' + entry.id)
        summary = Summary(key=entry.id, duties=entry.duties, qualifications=entry.qualifications)
        if any(point.source not in entry.description for point in summary.duties + summary.qualifications):
            raise ValueError('摘要引用不属于当前JD：' + entry.id)
        entries.append((entry, summary))
        seen.add(entry.id)
    return entries


def apply_entries(sessions, entries, backup_path):
    counts = {'saved': 0, 'already_ready': 0, 'stale': 0, 'missing': 0}
    backup = []
    with sessions.begin() as session:
        for entry, summary in entries:
            row = session.get(SharedJob, entry.id, with_for_update=True)
            if row is None:
                counts['missing'] += 1
                continue
            if row.payload.get('description') != entry.description:
                counts['stale'] += 1
                continue
            data = prepare(row.payload)
            if data['card_summary']['status'] == 'ready':
                counts['already_ready'] += 1
                continue
            if data['card_summary']['status'] == 'unavailable':
                counts['stale'] += 1
                continue
            backup.append({'id': row.id, 'source_key': row.source_key, 'card_summary': row.payload.get('card_summary')})
            data['card_summary'] = {**data['card_summary'], **summary.model_dump(exclude={'key'}), 'status': 'ready', 'error': '', 'updated_at': now(), 'generation_method': 'assistant_reviewed'}
            row.payload = data
            counts['saved'] += 1
        # Failure to persist the recovery file aborts the database transaction.
        if backup:
            path = Path(backup_path)
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open('x', encoding='utf-8') as stream:
                json.dump(backup, stream, ensure_ascii=False, indent=2)
    return counts


def sync_catalogue(source_sessions, destination_sessions):
    with source_sessions() as session:
        prepared = {row.source_key: row.payload for row in session.scalars(select(SharedJob)) if row.payload.get('card_summary', {}).get('status') == 'ready'}
    count = 0
    with destination_sessions.begin() as session:
        for row in session.scalars(select(SharedJob)):
            source = prepared.get(row.source_key)
            if source and fingerprint(source) == fingerprint(row.payload) and source['card_summary'] != row.payload.get('card_summary'):
                row.payload = {**row.payload, 'card_summary': source['card_summary']}
                count += 1
    return count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('files', nargs='+')
    parser.add_argument('--sync-archives', action='store_true')
    args = parser.parse_args()
    # Validate every complete file before performing writes.
    batches = [(path, read_entries(path)) for path in args.files]
    load_project_env()
    engine, sessions = database()
    try:
        for path, entries in batches:
            from uuid import uuid4
            backup = DATA_DIR / 'backups' / ('assistant-summaries-' + uuid4().hex + '.json')
            print(json.dumps({'file': path, **apply_entries(sessions, entries, backup)}), flush=True)
        if args.sync_archives:
            from .import_company_jobs import catalogue_database, ARCHIVE, COMBINED
            for name in (ARCHIVE, COMBINED):
                archive_engine, archive_sessions = catalogue_database(engine.url, name)
                try:
                    print(json.dumps({'catalogue': name, 'synced': sync_catalogue(sessions, archive_sessions)}), flush=True)
                finally:
                    archive_engine.dispose()
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
