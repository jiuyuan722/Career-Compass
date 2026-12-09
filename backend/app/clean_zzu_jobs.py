"""离线清洗郑大就业库岗位数据、禁用综合就业数据库，并仅为有效郑大岗位重建去噪向量索引。"""
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import time

import httpx
from sqlalchemy import delete, select, text

from app.database import database
from dotenv import load_dotenv
from app.modules.jobs.models import SharedJob
from app.modules.matching import engine as job_matching
from app.modules.matching.models import MatchingArtifact
from app.modules.matching.skills import job_embedding_text


def clean_and_rebuild(*, rebuild_vectors: bool = True, workers: int = 6) -> dict:
    load_dotenv('.env')
    engine, sessions = database()
    started = time.perf_counter()
    disabled_general = 0
    cleaned_zzu = 0
    html_cleaned = 0
    eligible_jobs: list[dict] = []

    try:
        with sessions() as session:
            rows = list(session.scalars(select(SharedJob)))
            for row in rows:
                payload = dict(row.payload or {})
                if payload.get('database_name') == '综合就业数据库':
                    if payload.get('active') or payload.get('status') != 'inactive':
                        payload['active'] = False
                        payload['status'] = 'inactive'
                        row.payload = payload
                        disabled_general += 1
                    continue

                before_desc = str(payload.get('description') or '')
                updated = job_matching.prepare_job(payload, payload)
                if updated.get('description', '') != before_desc:
                    html_cleaned += 1
                if updated != row.payload:
                    row.payload = updated
                    cleaned_zzu += 1

                if (
                    updated.get('status') == 'published'
                    and updated.get('active')
                    and updated.get('description_quality') not in {'missing', 'obfuscated', 'needs_review'}
                    and updated.get('matching_profile_status') == 'ready'
                ):
                    eligible_jobs.append({**updated, 'id': row.id})

            # 清理失效的推荐/重排缓存，确保下次匹配直接生效
            session.execute(
                delete(MatchingArtifact).where(
                    MatchingArtifact.kind.in_(['recommendation', 'recommendation_snapshot', 'rerank'])
                )
            )
            session.commit()

        eligible_ids = {j['id'] for j in eligible_jobs}
        removed_vectors = 0
        indexed_vectors = 0

        if rebuild_vectors and engine.dialect.name == 'postgresql':
            model = job_matching.embedding_model()
            with sessions() as session:
                existing = {
                    r.job_id: (r.content_hash, r.model)
                    for r in session.execute(text('SELECT job_id, content_hash, model FROM job_vectors'))
                }
                stale_ids = [jid for jid in existing if jid not in eligible_ids]
                if stale_ids:
                    session.execute(
                        text('DELETE FROM job_vectors WHERE job_id = ANY(:ids)'),
                        {'ids': stale_ids},
                    )
                    removed_vectors = len(stale_ids)
                session.commit()

            pending = []
            for job in eligible_jobs:
                embed_text = job_embedding_text(job)
                if not embed_text:
                    continue
                content_hash = job_matching.digest(['job-vec-v2', embed_text])
                if existing.get(job['id']) != (content_hash, model):
                    pending.append((job['id'], embed_text[:1800], content_hash))

            batches = [pending[i:i + 10] for i in range(0, len(pending), 10)]
            if batches:
                def embed_batch(batch):
                    with httpx.Client(timeout=60) as client:
                        vecs = job_matching.embeddings([item[1] for item in batch], client=client)
                    return [(item[0], item[2], vec) for item, vec in zip(batch, vecs)]

                results = []
                with ThreadPoolExecutor(max_workers=max(1, min(8, workers))) as pool:
                    futures = [pool.submit(embed_batch, b) for b in batches]
                    done_count = 0
                    for fut in as_completed(futures):
                        results.extend(fut.result())
                        done_count += 1
                        if done_count % 50 == 0 or done_count == len(batches):
                            print(f'[clean_zzu_jobs] 向量进度: {done_count}/{len(batches)} 批 ({len(results)} 条)', flush=True)

                with sessions() as session:
                    for jid, content_hash, vec in results:
                        session.execute(
                            text(
                                'INSERT INTO job_vectors(job_id,content_hash,model,embedding) '
                                'VALUES (:id,:hash,:model,CAST(:vector AS vector)) '
                                'ON CONFLICT(job_id) DO UPDATE SET '
                                'content_hash=excluded.content_hash,model=excluded.model,embedding=excluded.embedding'
                            ),
                            {'id': jid, 'hash': content_hash, 'model': model, 'vector': json.dumps(vec)},
                        )
                    session.commit()
                indexed_vectors = len(results)

        return {
            'disabled_general_jobs': disabled_general,
            'cleaned_zzu_jobs': cleaned_zzu,
            'html_cleaned_jobs': html_cleaned,
            'eligible_zzu_jobs': len(eligible_jobs),
            'removed_stale_vectors': removed_vectors,
            'rebuilt_vectors': indexed_vectors,
            'elapsed_seconds': round(time.perf_counter() - started, 2),
        }
    finally:
        engine.dispose()


if __name__ == '__main__':
    summary = clean_and_rebuild()
    print('=== 清洗与向量重建完成 ===')
    print(json.dumps(summary, ensure_ascii=False, indent=2))
