"""One-shot, resumable Zhengzhou University catalogue import. Never schedules updates."""
import argparse
import json
import os
import re
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from threading import Lock
from pathlib import Path
from uuid import uuid4

import httpx
from sqlalchemy import select

from .database import DATA_DIR, SharedJob, database, now
from app.modules.matching.engine import prepare_job
from .sources import zzu
from .sources.font_text import map_from_index, reference_index


class _PacedClient:
    def __init__(self, client, delay):
        self.client, self.delay = client, delay
        self.lock = Lock()
        self.next_request = 0

    def get(self, url):
        with self.lock:
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + self.delay
        return self.client.get(url)


def run_import(sessions, client, *, reference_font=None, delay=0.25, progress=None, manifest_path=None):
    report = {'status': 'running', 'pages': {}, 'discovered': 0, 'details_complete': 0,
              'unreadable': 0, 'unavailable': 0, 'failed': 0, 'default_review': 'approved'}
    emit = progress or (lambda report: None)
    index = reference_index(reference_font) if reference_font else {}
    font_maps = {}
    font_lock = Lock()
    client = _PacedClient(client, delay)
    source_keys = set()
    try:
        if manifest_path and manifest_path.exists():
            manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
            source_keys = set(manifest['source_keys'])
            report['pages'] = manifest['pages']
            report['discovered'] = len(source_keys)
            emit(dict(report))
        else:
            for category in zzu.CATEGORIES:
                report['pages'][category] = 0
                for jobs in zzu.listing_pages(category, client, delay=0):
                    with sessions.begin() as session:
                        for incoming in jobs:
                            source_keys.add(incoming['source_key'])
                            row = session.scalar(select(SharedJob).where(SharedJob.source_key == incoming['source_key']))
                            if row is None:
                                job_id, stamp = str(uuid4()), now()
                                payload = {**incoming, 'id': job_id, 'revision': 1, 'status': 'published',
                                           'review_method': 'initial_batch_default', 'reviewed_at': stamp,
                                           'collected_at': stamp, 'import_batch': 'zzu-initial-static'}
                                session.add(SharedJob(id=job_id, source_key=incoming['source_key'], created_at=stamp, updated_at=stamp, payload=prepare_job(payload)))
                            elif not row.payload.get('review_method') and not row.payload.get('admin_edited'):
                                row.payload = {**row.payload, 'status': 'published', 'review_method': 'initial_batch_default', 'reviewed_at': now()}
                    report['pages'][category] += 1
                    report['discovered'] = len(source_keys)
                    emit(dict(report))
            if manifest_path:
                manifest_path.write_text(json.dumps({'pages': report['pages'], 'source_keys': sorted(source_keys), 'captured_at': now()}, ensure_ascii=False), encoding='utf-8')
        # Read detail pages only once. Restarting the command resumes missing details.
        with sessions() as session:
            pending = [(row.id, row.payload) for row in session.scalars(select(SharedJob)) if row.source_key in source_keys]
        def fetch_detail(item):
            job_id, job = item
            response = client.get(job['source_url'])
            stamp = now()
            page = '' if response.status_code in {404, 410} else zzu._page_text(response)
            unavailable = f'http_{response.status_code}' if response.status_code in {404, 410} else zzu.detail_unavailable(page)
            if unavailable:
                changes = {'active': False, 'status': 'inactive', 'description_quality': 'missing', 'availability_reason': unavailable}
            else:
                mapping = {}
                if index:
                    for path in set(re.findall(r"url\(['\"]?(/static/enfonts/[\w.-]+\.ttf)['\"]?\)", page)):
                        with font_lock:
                            if path not in font_maps:
                                font_response = client.get(zzu.BASE_URL + path)
                                font_response.raise_for_status()
                                font_maps[path] = map_from_index(font_response.content, index)
                        for cp, target in font_maps[path].items():
                            if cp in mapping and mapping[cp] != target:
                                raise ValueError('ambiguous font character on source page')
                            mapping[cp] = target
                description, quality = zzu.parse_detail(page, mapping)
                changes = {'description': description, 'description_quality': quality, 'active': True,
                           'font_restoration': 'exact-glyph-match' if mapping else 'none', **zzu.parse_detail_metadata(page)}
            return job_id, stamp, changes
        remaining = []
        for item in pending:
            job = item[1]
            if job.get('detail_imported'):
                report['details_complete'] += 1
                report['unreadable'] += job.get('description_quality') != 'plain'
                report['unavailable'] += not job.get('active', True)
            else:
                remaining.append(item)
        with ThreadPoolExecutor(max_workers=3) as pool:
            # Keep at most three requests in flight, all sharing the same global rate limiter.
            items = iter(remaining)
            futures = set()
            for _ in range(3):
                item = next(items, None)
                if item is not None:
                    futures.add(pool.submit(fetch_detail, item))
            while futures:
                done, futures = wait(futures, return_when=FIRST_COMPLETED)
                results = [future.result() for future in done]
                with sessions.begin() as session:
                    for job_id, stamp, changes in results:
                        row = session.get(SharedJob, job_id)
                        current = row.payload
                        if current.get('admin_edited'):
                            for field in ('description', 'description_quality', 'major', 'industry', 'job_function', 'experience'):
                                changes.pop(field, None)
                        row.payload = {**current, **changes, 'detail_imported': True, 'last_checked_at': stamp,
                                       'revision': current.get('revision', 1) + 1}
                        row.payload = prepare_job(row.payload, current)
                        row.updated_at = stamp
                        report['details_complete'] += 1
                        report['unreadable'] += row.payload.get('description_quality') != 'plain'
                        report['unavailable'] += not row.payload.get('active', True)
                if report['details_complete'] % 30 < len(results):
                    emit(dict(report))
                for _ in results:
                    item = next(items, None)
                    if item is not None:
                        futures.add(pool.submit(fetch_detail, item))
        report['status'] = 'completed'
    except (Exception, KeyboardInterrupt) as error:
        report['status'] = 'incomplete'
        report['failed'] = 1
        report['error'] = str(error)[:500]
        emit(dict(report))
        raise
    emit(dict(report))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--reference-font', default=os.getenv('ZZU_REFERENCE_FONT', 'C:/Windows/Fonts/simsun.ttc'))
    parser.add_argument('--delay', type=float, default=0.25)
    args = parser.parse_args()
    if args.delay < 0.1:
        parser.error('delay must be at least 0.1 seconds')
    font = Path(args.reference_font)
    engine, sessions = database()
    report_path = DATA_DIR / 'imports/zzu-static-import-progress.json'
    report_path.parent.mkdir(parents=True, exist_ok=True)
    def progress(report):
        snapshot = {**report, 'recorded_at': now()}
        temporary = report_path.with_suffix('.tmp')
        temporary.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(report_path)
        print(json.dumps(snapshot, ensure_ascii=True), flush=True)
    try:
        with httpx.Client(timeout=30, headers={'User-Agent': zzu.USER_AGENT}) as client:
            run_import(sessions, client, reference_font=font.read_bytes() if font.exists() else None,
                       delay=args.delay, progress=progress, manifest_path=report_path.with_name('zzu-initial-manifest.json'))
    finally:
        engine.dispose()


if __name__ == '__main__':
    main()
