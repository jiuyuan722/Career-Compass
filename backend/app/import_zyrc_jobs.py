"""Follow public 中原人才网 pagination; retain only readable individual JDs."""
import json
import time
from concurrent.futures import ThreadPoolExecutor

import httpx
from sqlalchemy import select

from .database import database, SharedJob, DATA_DIR
from .import_company_jobs import catalogue_database, COMBINED, save_job
from app.core.config import load_project_env
from .sources import zyrc


def collect(sessions, client, output):
    report = {'inserted': 0, 'rejected': 0, 'pages': 0, 'errors': [], 'status': 'running'}
    with sessions() as session:
        known = set(session.scalars(select(SharedJob.source_key)))
    url, visited = zyrc.BASE+'/personjob/index', set()
    def fetch(link):
        time.sleep(.5)
        try:
            r = client.get(link)
            r.raise_for_status()
            return zyrc.parse_detail(link, r.content.decode('utf8')), None
        except (httpx.HTTPError, ValueError) as exc:
            return None, {'url': link, 'error': str(exc)[:160]}
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            while url and url not in visited:
                visited.add(url)
                response = client.get(url)
                response.raise_for_status()
                links, url = zyrc.listing(response.content.decode('utf8'))
                if not links:
                    raise ValueError('中原人才网列表结构变化')
                report['pages'] += 1
                pending = [link for link in links if 'zyrc:'+link.split('/')[-2] not in known]
                for job, error in pool.map(fetch, pending):
                    if error:
                        report['rejected'] += 1
                        report['errors'].append(error)
                        continue
                    with sessions.begin() as session:
                        report['inserted'] += int(save_job(session, job))
                    known.add(job['source_key'])
                output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
                print(json.dumps({k:v for k,v in report.items() if k != 'errors'}), flush=True)
                time.sleep(.5)
        report['status'] = 'completed'
    except (Exception, KeyboardInterrupt):
        report['status'] = 'incomplete'
        raise
    finally:
        output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf8')
    return report


def main():
    load_project_env()
    engine, _ = database()
    catalogue, sessions = catalogue_database(engine.url, COMBINED)
    output = DATA_DIR/'imports/zyrc-catalogue.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with httpx.Client(timeout=35, follow_redirects=True, headers={'User-Agent': 'CareerCompass/1.0'}) as client:
            collect(sessions, client, output)
    finally:
        catalogue.dispose()
        engine.dispose()


if __name__ == '__main__':
    main()
