"""One-shot reconciliation against complete public full-time and internship lists."""
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import select

from .database import SharedJob, database, DATA_DIR, now
from .import_jobs import _PacedClient
from .import_company_jobs import ARCHIVE, catalogue_database
from app.modules.matching.engine import prepare_job
from app.core.config import load_project_env
from .sources import zzu
from .sources.font_text import reference_index, map_from_index
from uuid import uuid4


def reconcile(sessions, listing, removals):
    """Only explicit source unavailability permits physical deletion."""
    stamp = now()
    stats = {'inserted': 0, 'updated': 0, 'deleted': 0}
    with sessions.begin() as session:
        for key in removals:
            if key in listing or not key.startswith('zzu:'):
                raise ValueError('拒绝删除当前在列或其他来源的岗位')
            row = session.scalar(select(SharedJob).where(SharedJob.source_key == key))
            if row:
                session.delete(row)
                stats['deleted'] += 1
        for key, incoming in listing.items():
            row = session.scalar(select(SharedJob).where(SharedJob.source_key == key))
            if row:
                original = row.payload
                fields = {k:v for k,v in incoming.items() if v not in ('', None) and k not in {
                    'id', 'status', 'active', 'description_quality', 'collected_at', 'last_checked_at'}}
                if original.get('admin_edited'):
                    fields = {k:v for k,v in fields.items() if k in {'source_key', 'source_url', 'source_job_id'}}
                payload = {**original, **fields, 'active': True, 'last_checked_at': stamp,
                           'database_name': ARCHIVE, 'revision': original.get('revision', 1)+1}
                if incoming.get('description') and incoming.get('description_quality') == 'plain' and original.get('status') == 'inactive' and not original.get('admin_edited'):
                    payload.update(status='published', description_quality='plain', availability_reason='')
                row.payload = prepare_job(payload, original)
                row.updated_at = stamp
                stats['updated'] += 1
            elif incoming.get('description') and incoming.get('description_quality') == 'plain':
                identity = incoming.get('id') or str(uuid4())
                payload = prepare_job({**incoming, 'id': identity, 'database_name': ARCHIVE,
                                       'status': 'published', 'active': True, 'collected_at': stamp,
                                       'last_checked_at': stamp, 'revision': 1,
                                       'review_method': 'validated_zzu_refresh'})
                session.add(SharedJob(id=identity, source_key=key, payload=payload, created_at=stamp, updated_at=stamp))
                stats['inserted'] += 1
    return stats


def discover(client, emit):
    listing, counts = {}, {}
    for category in zzu.CATEGORIES:
        counts[category] = 0
        for jobs in zzu.listing_pages(category, client, delay=0):
            for job in jobs:
                listing[job['source_key']] = job
            counts[category] += 1
            emit({'phase': 'listing', 'pages': counts, 'current_jobs': len(listing)})
    if not listing:
        raise ValueError('空列表不得触发删除')
    return listing, counts


def inspect_missing(client, jobs, progress=None):
    removed, retained, errors = {}, [], []
    def check(job):
        try:
            r = client.get(job['source_url'])
            if r.status_code in {404, 410}:
                return job['source_key'], f'http_{r.status_code}'
            page = zzu._page_text(r)
            reason = zzu.detail_unavailable(page)
            if reason:
                return job['source_key'], reason
            # Validate a real JD before classifying as reachable, never treat login as removal.
            zzu.parse_detail(page)
            return job['source_key'], ''
        except (httpx.HTTPError, ValueError) as exc:
            return job['source_key'], 'uncertain:'+type(exc).__name__
    with ThreadPoolExecutor(max_workers=3) as pool:
        for key, reason in pool.map(check, jobs):
            if reason.startswith('uncertain:'):
                errors.append({'key': key, 'reason': reason})
            elif reason:
                removed[key] = reason
            else:
                retained.append(key)
            if progress and (len(removed)+len(retained)+len(errors)) % 50 == 0:
                progress({'phase': 'verify_missing', 'checked_missing': len(removed)+len(retained)+len(errors),
                          'confirmed_removed_count': len(removed), 'uncertain_count': len(errors)})
    return removed, retained, errors


def main():
    load_project_env()
    engine, sessions = database()
    archive_engine, archive_sessions = catalogue_database(engine.url, ARCHIVE)
    report_path = DATA_DIR/'imports/zzu-refresh.json'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report = {'started_at': now(), 'status': 'running'}
    def emit(data):
        report.update(data)
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
        print(json.dumps(data, ensure_ascii=True), flush=True)
    try:
        with httpx.Client(timeout=30, follow_redirects=True, headers={'User-Agent': zzu.USER_AGENT}) as http:
            client = _PacedClient(http, .25)
            manifest = report_path.with_name('zzu-refresh-manifest.json')
            fresh = manifest.exists() and datetime.now(timezone.utc).timestamp()-manifest.stat().st_mtime < 3600
            if fresh:
                saved = json.loads(manifest.read_text(encoding='utf8'))
                listing, pages = saved['jobs'], saved['pages']
            else:
                listing, pages = discover(client, emit)
                manifest.write_text(json.dumps({'jobs': listing, 'pages': pages, 'captured_at': now()}, ensure_ascii=False), encoding='utf8')
            with sessions() as session:
                old = {r.source_key:r.payload for r in session.scalars(select(SharedJob)) if r.source_key.startswith('zzu:')}
            missing = [job for key, job in old.items() if key not in listing]
            emit({'phase': 'verify_missing', 'current_jobs': len(listing), 'missing_from_lists': len(missing), 'new_listed': len(set(listing)-set(old))})
            removed, retained, errors = inspect_missing(client, missing, emit)
            emit({'confirmed_removals': removed, 'unlisted_but_reachable': retained, 'uncertain': errors})
            index = reference_index(Path('C:/Windows/Fonts/simsun.ttc').read_bytes())
            fonts = {}
            new_errors = []
            recover = {key for key in listing if key in old and old[key].get('status') == 'inactive' and not old[key].get('admin_edited')}
            for number, key in enumerate(sorted((set(listing)-set(old)) | recover), 1):
                job = listing[key]
                try:
                    response = client.get(job['source_url'])
                    page = zzu._page_text(response)
                    if zzu.detail_unavailable(page):
                        raise ValueError('岗位详情已不可用')
                    mapping = {}
                    for path in set(re.findall(r"url\(['\"]?(/static/enfonts/[\w.-]+\.ttf)['\"]?\)", page)):
                        if path not in fonts:
                            r = client.get(zzu.BASE_URL+path)
                            r.raise_for_status()
                            fonts[path] = map_from_index(r.content, index)
                        mapping.update(fonts[path])
                    description, quality = zzu.parse_detail(page, mapping)
                    if not description or quality != 'plain':
                        raise ValueError('JD缺失或存在未还原字符')
                    listing[key] = {**job, 'id': str(uuid4()), 'description': description,
                                    'description_quality': quality, 'detail_imported': True,
                                    'font_restoration': 'exact-glyph-match' if mapping else 'none',
                                    **zzu.parse_detail_metadata(page)}
                except (httpx.HTTPError, ValueError) as exc:
                    new_errors.append({'key': key, 'error': str(exc)[:150]})
                if number % 10 == 0:
                    emit({'phase': 'new_details', 'processed_new': number, 'new_errors': new_errors})
            # Reconcile only after both lists and missing-job checks complete.
            emit({'phase': 'apply', 'new_errors': new_errors})
            emit({'app_changes': reconcile(sessions, listing, removed)})
            emit({'archive_changes': reconcile(archive_sessions, listing, removed)})
            emit({'status': 'completed', 'finished_at': now()})
    except (Exception, KeyboardInterrupt) as exc:
        emit({'status': 'incomplete', 'error': type(exc).__name__})
        raise
    finally:
        archive_engine.dispose()
        engine.dispose()


if __name__ == '__main__':
    main()
