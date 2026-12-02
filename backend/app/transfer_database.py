"""Copy a migrated SQLite workspace to an empty, migrated PostgreSQL database.

Run with the application stopped. Credentials are read from environment, never printed.
"""
import json
import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import create_engine, select, func

from app.core import model_registry  # noqa: F401 -- standalone transfer needs complete metadata
from app.core.database import Base


def canonical(row):
    return json.dumps(dict(row), sort_keys=True, ensure_ascii=False, separators=(',', ':'))


def transfer(source_path, target_url, backup_dir, *, quarantine_orphans=False):
    source_path = Path(source_path).resolve(strict=True)
    if not target_url.startswith('postgresql'):
        raise ValueError('Target must be PostgreSQL')
    backup_dir = Path(backup_dir)
    backup_dir.mkdir(parents=True, exist_ok=True)
    backup = backup_dir / f"career-{datetime.now(timezone.utc):%Y%m%dT%H%M%S%fZ}.db"
    with sqlite3.connect(source_path) as source, sqlite3.connect(backup) as dest:
        source.backup(dest)
    with sqlite3.connect(backup) as check:
        violations = check.execute('PRAGMA foreign_key_check').fetchall()
        if violations and not quarantine_orphans:
            raise ValueError('Source contains orphan records; inspect backup before explicit quarantine')
        if violations:
            check.row_factory = sqlite3.Row
            archived = []
            for table_name, row_id, _, _ in violations:
                if table_name not in {'voice_sessions', 'voice_submissions'}:
                    raise ValueError('Unsupported orphan table; manual inspection required')
                row = check.execute(f'SELECT * FROM {table_name} WHERE rowid=?', (row_id,)).fetchone()
                archived.append({'table': table_name, 'rowid': row_id, 'data': dict(row)})
            backup.with_suffix('.orphans.json').write_text(json.dumps(archived, ensure_ascii=False), encoding='utf-8')
    source_engine = create_engine(f'sqlite:///{backup.as_posix()}')
    target_engine = create_engine(target_url)
    # A failed import must never print SQL parameter values (personal data).
    target_engine.hide_parameters = True
    counts = {}
    try:
        with source_engine.connect() as src, target_engine.begin() as dst:
            source_revision = src.exec_driver_sql('SELECT version_num FROM alembic_version').scalar_one()
            target_revision = dst.exec_driver_sql('SELECT version_num FROM alembic_version').scalar_one()
            if source_revision != target_revision:
                raise ValueError('Source and target migration revisions differ')
            # Bootstrap lock data from Alembic is the only permitted target content.
            for table in Base.metadata.sorted_tables:
                existing = dst.execute(select(func.count()).select_from(table)).scalar_one()
                if existing and table.name != 'question_catalogue_lock':
                    raise ValueError(f'Target table is not empty: {table.name}')
            dst.execute(Base.metadata.tables['question_catalogue_lock'].delete())
            for table in Base.metadata.sorted_tables:
                rows = list(src.execute(select(table)).mappings())
                if quarantine_orphans and table.name in {'voice_sessions', 'voice_submissions'}:
                    valid_resources = set(src.execute(select(Base.metadata.tables['resources'].c.id)).scalars())
                    valid_users = set(src.execute(select(Base.metadata.tables['users'].c.id)).scalars())
                    rows = [r for r in rows if r['interview_id'] in valid_resources and ('owner_id' not in r or r['owner_id'] in valid_users)]
                for offset in range(0, len(rows), 200):
                    dst.execute(table.insert(), [dict(row) for row in rows[offset:offset + 200]])
                copied = list(dst.execute(select(table)).mappings())
                if sorted(map(canonical, rows)) != sorted(map(canonical, copied)):
                    raise ValueError(f'Content verification failed: {table.name}')
                counts[table.name] = len(rows)
        return {'backup': str(backup), 'counts': counts, 'quarantined': len(violations)}
    finally:
        source_engine.dispose()
        target_engine.dispose()


if __name__ == '__main__':
    import argparse
    from app.core.config import load_project_env
    load_project_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source', type=Path, required=True)
    parser.add_argument('--backup-dir', type=Path, required=True)
    parser.add_argument('--quarantine-orphans', action='store_true')
    args = parser.parse_args()
    print(json.dumps(transfer(args.source, os.environ['DATABASE_URL'], args.backup_dir, quarantine_orphans=args.quarantine_orphans), ensure_ascii=False))
