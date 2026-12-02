"""Bounded multi-occupation collection, resumable by persisted source keys."""
import argparse
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import select, func

from .database import SharedJob, database, DATA_DIR, now
from .import_company_jobs import catalogue_database, COMBINED, save_job, activate_catalogue
from app.core.config import load_project_env
from .sources import ncss


def collect(sessions, client, target=5000, output=None, delay=.5):
    with sessions() as session:
        existing = list(session.scalars(select(SharedJob)))
    seen = {r.source_key for r in existing}
    signatures = {(r.payload['company'], r.payload['title'], r.payload.get('location', ''), r.payload['description']) for r in existing}
    report = dict(started_at=now(), status='running', initial=len(existing), inserted=0,
                  rejected=0, duplicates=0, errors=[], queries={})
    def current_count():
        with sessions() as session:
            return session.scalar(select(func.count()).select_from(SharedJob))
    def emit():
        if output:
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    def fetch(raw):
        time.sleep(delay)
        try:
            return ncss.detail(client, raw), None
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            return None, str(exc)[:180]
    try:
        # Round robin prevents the first occupation from filling the catalogue.
        with ThreadPoolExecutor(max_workers=3) as pool:
            exhausted = set()
            for number in range(1, 11):
                for query in ncss.QUERIES:
                    if current_count() >= target:
                        report['status'] = 'completed'
                        return report
                    if query in exhausted:
                        continue
                    time.sleep(delay)
                    try:
                        rows, pages = ncss.page(client, query, number)
                    except (httpx.HTTPError, ValueError, KeyError) as exc:
                        report['errors'].append({'query': query, 'page': number, 'error': str(exc)[:180]})
                        emit()
                        continue
                    if number >= min(pages, 10) or not rows:
                        exhausted.add(query)
                    report['queries'][query] = number
                    pending = []
                    for raw in rows:
                        key = 'ncss:' + str(raw.get('jobId'))
                        if key in seen:
                            report['duplicates'] += 1
                            continue
                        seen.add(key)
                        pending.append(raw)
                    remaining = target - current_count()
                    for raw, (job, error) in zip(pending, pool.map(fetch, pending)):
                        if not job:
                            report['rejected'] += 1
                            if len(report['errors']) < 200:
                                report['errors'].append({'job': raw.get('jobId'), 'error': error})
                            continue
                        signature = (job['company'], job['title'], job.get('location', ''), job['description'])
                        if signature in signatures:
                            report['duplicates'] += 1
                            continue
                        if remaining <= 0:
                            break
                        with sessions.begin() as session:
                            added = save_job(session, job)
                        signatures.add(signature)
                        report['inserted'] += int(added)
                        remaining -= int(added)
                    emit()
                    print(json.dumps({'query': query, 'page': number, 'total': len(existing) + report['inserted'], 'rejected': report['rejected']}, ensure_ascii=True), flush=True)
        report['status'] = 'sources_exhausted'
    except (Exception, KeyboardInterrupt):
        report['status'] = 'incomplete'
        raise
    finally:
        report['finished_at'] = now()
        emit()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', type=int, default=5000)
    parser.add_argument('--activate', action='store_true')
    args = parser.parse_args()
    load_project_env()
    engine, app_sessions = database()
    catalogue, sessions = catalogue_database(engine.url, COMBINED)
    try:
        with httpx.Client(timeout=35, follow_redirects=True, headers={'User-Agent': 'CareerCompass/1.0'}) as client:
            report = collect(sessions, client, args.target, DATA_DIR/'imports/diverse-catalogue.json')
        print(json.dumps(report, ensure_ascii=True), flush=True)
        if args.activate:
            print(json.dumps({'activated': activate_catalogue(sessions, app_sessions)}), flush=True)
    finally:
        catalogue.dispose()
        engine.dispose()


if __name__ == '__main__':
    main()
