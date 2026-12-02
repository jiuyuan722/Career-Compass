"""Independent, resumable company job catalogue import; never changes the app DB."""
import argparse
import json
import time
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import create_engine, select, text

from .database import DATA_DIR, SharedJob, database, now
from app.modules.matching.engine import prepare_job
from app.modules.matching.engine import stored_profile
from app.core.config import load_project_env
from .sources import company_careers as sources

ARCHIVE = '郑州大学就业数据库'
COMBINED = '综合就业数据库'


def catalogue_database(base_url, name):
    if base_url.get_backend_name() != 'postgresql':
        raise ValueError('独立岗位库需要PostgreSQL')
    admin = create_engine(base_url.set(database='postgres'), isolation_level='AUTOCOMMIT')
    try:
        with admin.connect() as conn:
            if not conn.scalar(text('SELECT 1 FROM pg_database WHERE datname=:name'), {'name': name}):
                conn.exec_driver_sql('CREATE DATABASE ' + conn.dialect.identifier_preparer.quote(name))
    finally:
        admin.dispose()
    engine, sessions = database(base_url.set(database=name).render_as_string(hide_password=False))
    SharedJob.__table__.create(engine, checkfirst=True)
    return engine, sessions


def save_job(session, job, library=COMBINED):
    existing = session.scalar(select(SharedJob).where(SharedJob.source_key == job['source_key']))
    stamp = now()
    payload = {**job, 'id': existing.id if existing else str(uuid4()), 'database_name': library,
               'collected_at': existing.payload.get('collected_at', stamp) if existing else stamp,
               'last_checked_at': stamp, 'revision': existing.payload.get('revision', 0) + 1 if existing else 1}
    # Preserve explicit administrative review on repeated imports.
    if existing:
        payload['status'] = existing.payload.get('status', 'needs_review')
    payload = prepare_job(payload, existing.payload if existing else None)
    stored_profile(payload)
    if existing:
        existing.payload, existing.updated_at = payload, stamp
    else:
        session.add(SharedJob(id=payload['id'], source_key=payload['source_key'], payload=payload,
                              created_at=stamp, updated_at=stamp))
    return not bool(existing)


def archive_zzu(source_sessions, destination_sessions):
    count = 0
    with source_sessions() as source, destination_sessions.begin() as destination:
        for row in source.scalars(select(SharedJob)):
            if not (row.source_key.startswith('zzu:') or 'job.zzu.edu.cn' in row.payload.get('source_url', '')):
                continue
            existing = destination.get(SharedJob, row.id)
            data = {**row.payload, 'database_name': ARCHIVE}
            if existing:
                existing.payload = data
            else:
                destination.add(SharedJob(id=row.id, source_key=row.source_key, created_at=row.created_at,
                                         updated_at=row.updated_at, payload=data))
            count += 1
    return count


def activate_catalogue(source_sessions, app_sessions):
    """Publish a validated catalogue snapshot without moving personal data."""
    count = 0
    with source_sessions() as source, app_sessions.begin() as destination:
        for old in destination.scalars(select(SharedJob)):
            if old.source_key.startswith('zzu:'):
                old.payload = {**old.payload, 'database_name': ARCHIVE}
        for row in source.scalars(select(SharedJob)):
            stored_profile(row.payload)
            split_jd = row.payload.get('responsibilities_text') and row.payload.get('requirements_text')
            complete_jd = row.payload.get('jd_validation') == 'public_complete_text' and len(row.payload.get('description', '')) >= 60
            if not (split_jd or complete_jd):
                continue
            payload = {**row.payload, 'status': 'published', 'review_method': 'validated_company_import',
                       'reviewed_at': now(), 'database_name': COMBINED}
            existing = destination.scalar(select(SharedJob).where(SharedJob.source_key == row.source_key))
            if existing:
                if existing.payload.get('admin_edited'):
                    continue
                payload['id'] = existing.id
                existing.payload, existing.updated_at = payload, now()
            else:
                destination.add(SharedJob(id=row.id, source_key=row.source_key, payload=payload,
                                         created_at=row.created_at, updated_at=row.updated_at))
            count += 1
    return count


def collect(sessions, client, *, limit=100, delay=.5, output=None, selected=('tencent', 'netease')):
    report = {'database_name': COMBINED, 'started_at': now(), 'status': 'running', 'sources': {}}
    def emit():
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            temp = output.with_suffix('.tmp')
            temp.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
            for attempt in range(5):
                try:
                    temp.replace(output)
                    break
                except PermissionError:
                    if attempt == 4:
                        raise
                    time.sleep(.1)
    try:
        for source in selected:
            stats = {'source_total': 0, 'processed': 0, 'inserted': 0, 'updated': 0, 'failed': [], 'pages': 0}
            report['sources'][source] = stats
            page, seen = 1, set()
            while not limit or stats['processed'] < limit:
                listing = sources.tencent_page if source == 'tencent' else sources.netease_page
                rows, total = listing(client, page, **({'work_type': '1'} if source == 'netease_intern' else {}))
                stats['source_total'], stats['pages'] = total, page
                if not rows:
                    break
                new_ids = 0
                for raw in rows:
                    if limit and stats['processed'] >= limit:
                        break
                    post_id = str(raw.get('PostId') if source == 'tencent' else raw.get('id'))
                    if post_id in seen:
                        continue
                    seen.add(post_id)
                    new_ids += 1
                    stats['processed'] += 1
                    try:
                        if source == 'tencent':
                            time.sleep(delay)
                            job = sources.tencent_detail(client, post_id)
                        else:
                            job = sources.netease_job(raw)
                        with sessions.begin() as session:
                            added = save_job(session, job)
                        stats['inserted' if added else 'updated'] += 1
                    except (httpx.HTTPError, ValueError, KeyError) as exc:
                        stats['failed'].append({'source_job_id': post_id, 'reason': type(exc).__name__})
                    emit()
                if not new_ids:
                    raise ValueError('岗位分页重复，停止采集')
                if page * 20 >= total:
                    break
                page += 1
                time.sleep(delay)
            stats['coverage'] = 'all_listed' if len(seen) >= stats['source_total'] else 'limited_batch'
            emit()
        report['status'] = 'completed_with_errors' if any(s['failed'] for s in report['sources'].values()) else 'completed'
    except (Exception, KeyboardInterrupt) as exc:
        report['status'], report['error'] = 'incomplete', type(exc).__name__
        raise
    finally:
        report['finished_at'] = now()
        emit()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--limit', type=int, default=100, help='每个来源上限，0表示全部')
    parser.add_argument('--delay', type=float, default=.5)
    parser.add_argument('--sources', nargs='+', choices=['tencent', 'netease', 'netease_intern'], default=['tencent', 'netease', 'netease_intern'])
    parser.add_argument('--activate', action='store_true', help='同步校验通过的岗位到项目共享库')
    args = parser.parse_args()
    if args.limit < 0 or args.delay < .25:
        parser.error('limit须非负，delay至少0.25秒')
    load_project_env()
    engine, sessions = database()
    archive_engine, archive_sessions = catalogue_database(engine.url, ARCHIVE)
    combined_engine, combined_sessions = catalogue_database(engine.url, COMBINED)
    try:
        archived = archive_zzu(sessions, archive_sessions)
        print(json.dumps({'archive_name': ARCHIVE, 'archived_jobs': archived}, ensure_ascii=True), flush=True)
        with httpx.Client(timeout=30, follow_redirects=True, headers={'User-Agent': 'CareerCompass/1.0'}) as client:
            report = collect(combined_sessions, client, limit=args.limit, delay=args.delay,
                             selected=args.sources, output=DATA_DIR / 'imports/company-catalogue.json')
        print(json.dumps(report, ensure_ascii=True), flush=True)
        if args.activate:
            print(json.dumps({'activated': activate_catalogue(combined_sessions, sessions)}), flush=True)
    finally:
        for item in (engine, archive_engine, combined_engine):
            item.dispose()


if __name__ == '__main__':
    main()
