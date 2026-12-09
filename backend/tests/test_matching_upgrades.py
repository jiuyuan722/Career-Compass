"""Regression tests for resume-job matching upgrades (BM25, skill aliases, denoising, hard-conflict prefilter, tailoring)."""
from types import SimpleNamespace

from app.core.database import Base, database
from app.modules.matching import engine as matching_engine
from app.modules.matching import skills as matching_skills


def test_skill_alias_normalization_and_bm25_idf_ranking():
    # K8s / PG / TS 应归一化命中 Kubernetes / PostgreSQL / TypeScript，且高区分度技能高于停用词
    query = '熟练使用 K8s、PG 和 TS 开发微服务后端'
    docs = [
        ('generic', '负责团队协作与日常工作，具备良好沟通能力与项目经验，完成领导交办任务'),
        ('target', '岗位要求：熟悉 Kubernetes 容器编排、PostgreSQL 数据库优化、TypeScript 与分布式架构'),
    ]
    scores = matching_skills.bm25_scores(query, docs)
    assert scores['target'] > scores['generic']
    assert scores['target'] > 0


def test_resume_embedding_text_strips_contacts_and_focuses_core_sections():
    resume = {
        'text': '电话：13800138000 邮箱：test@example.com 个人模板说明',
        'content': {
            'personal': {'name': '张三', 'phone': '13800138000', 'email': 'test@example.com', 'identity': '应届毕业生'},
            'skills': [{'title': 'Python / FastAPI / PostgreSQL'}],
            'projects': [{'title': '订单系统', 'role': '后端开发', 'description': 'Redis 缓存优化 QPS 提升 50%'}],
            'education': [{'organization': '郑州大学', 'degree': '本科', 'major': '软件工程'}],
            'advantages': '逻辑清晰，注重工程质量',
        },
    }
    cleaned = matching_skills.resume_embedding_text(resume)
    assert '13800138000' not in cleaned
    assert 'test@example.com' not in cleaned
    assert 'Python / FastAPI / PostgreSQL' in cleaned
    assert '订单系统' in cleaned
    assert '郑州大学' in cleaned


def test_hard_conflict_prefilter_blocks_education_and_experience_mismatch_without_llm(tmp_path, monkeypatch):
    engine, sessions = database(f"sqlite:///{(tmp_path / 'prefilter.db').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        resume = {
            'id': 'ver-1',
            'text': '应届毕业生，本科学历，软件工程专业，熟悉 Python 和 FastAPI。',
            'content': {
                'personal': {'identity': '应届毕业生'},
                'education': [{'degree': '本科', 'major': '软件工程'}],
                'work': [],
            },
        }
        profile = matching_engine.Profile(
            job_type='experienced',
            type_evidence='5年以上后端开发经验',
            requirements=[
                matching_engine.Requirement(
                    label='硕士及以上学历',
                    source='硕士及以上学历',
                    dimension='education',
                    importance='core',
                    objective=True,
                    hard=True,
                ),
                matching_engine.Requirement(
                    label='熟悉 Python',
                    source='熟悉 Python',
                    dimension='skill',
                    importance='core',
                ),
            ],
        )
        job = {
            'id': 'job-phd',
            'title': '高级算法工程师',
            'description': '硕士及以上学历，5年以上后端开发经验，熟悉 Python。',
            'matching_profile': profile.model_dump(),
            'matching_profile_version': matching_engine.PROFILE_VERSION,
            'matching_profile_hash': matching_engine.digest(matching_engine.job_text({
                'title': '高级算法工程师',
                'description': '硕士及以上学历，5年以上后端开发经验，熟悉 Python。',
            })),
        }

        llm_called = {'count': 0}

        def fail_if_called(*args, **kwargs):
            llm_called['count'] += 1
            raise AssertionError('LLM should not be called when hard conflict is prefiltered')

        monkeypatch.setattr(matching_engine.llm, 'resolve', lambda *a, **kw: SimpleNamespace(metadata=lambda: {'provider': 'mock', 'model': 'mock'}, base_url='http://mock'))
        monkeypatch.setattr(matching_engine, 'assess', fail_if_called)

        with sessions() as session:
            results = matching_engine.match_many(session, [job], resume, 'user-1', single=False)
        assert results == []
        assert llm_called['count'] == 0
    finally:
        engine.dispose()


def test_tailor_resume_verifies_original_quotes_and_prevents_fabrication(monkeypatch):
    resume = {'text': '参与校园二手交易平台开发，使用 FastAPI 编写商品查询接口。'}
    job = {'title': 'Python 后端工程师', 'company': '星河科技', 'description': '熟悉 FastAPI、Redis 缓存优化与单元测试。'}
    items = [
        {'requirement': '熟悉 FastAPI 性能优化', 'category': 'skill', 'status': 'partial', 'importance': 'core', 'resume_evidence': '使用 FastAPI 编写商品查询接口', 'explanation': '缺少性能指标'},
        {'requirement': '熟悉 Redis 缓存', 'category': 'skill', 'status': 'missing_evidence', 'importance': 'core', 'resume_evidence': '', 'explanation': '未提及 Redis'},
    ]
    fake_output = matching_engine.TailorOutput(
        rewrites=[
            matching_engine.TailorRewrite(
                requirement='熟悉 FastAPI 性能优化',
                original_quote='使用 FastAPI 编写商品查询接口',
                suggested_rewrite='基于 FastAPI 设计并实现商品查询接口，通过[补充实际优化手段如索引/分页]提升查询响应效率。',
                reason='突出接口设计与可量化的性能优化结果',
            ),
            matching_engine.TailorRewrite(
                requirement='幻觉原句测试',
                original_quote='这段话根本不在简历原文中',
                suggested_rewrite='仅保留建议表达',
                reason='验证不存在的原句会被清空',
            ),
        ],
        gap_tips=['简历中尚未体现 Redis 缓存实践，建议补充真实项目中的缓存设计与失效处理经历。'],
    )
    monkeypatch.setattr(matching_engine.llm, 'generate', lambda *args, **kwargs: fake_output)
    result = matching_engine.tailor_resume(resume, job, items, config=SimpleNamespace())
    assert result['rewrites'][0]['original_quote'] == '使用 FastAPI 编写商品查询接口'
    assert result['rewrites'][1]['original_quote'] == ''
    assert len(result['gap_tips']) == 1


def test_job_cleaning_strips_html_placeholders_boilerplate_and_builds_denoised_embedding():
    dirty_job = {
        'id': 'job-dirty',
        'title': '数据采集工程师',
        'company': '某大型科技集团简介一万字',
        'education': '本科',
        'major': '不限',
        'experience': '其他',
        'description': (
            '<p><span style="text-align: justify; line-height:150%">'
            '1. 负责公司大数据平台采集与清洗工具开发；'
            '2. 熟悉 MySQL 或 PostgreSQL 数据库；'
            '3. 具备良好的沟通能力与抗压能力；'
            '工资待遇：18K-30K，五险一金，周末双休。'
            '</span></p>'
        ),
    }
    prepared = matching_engine.prepare_job(dirty_job)
    assert '<p>' not in prepared['description']
    assert 'text-align' not in prepared['description']
    labels = [r['label'] for r in prepared['matching_profile']['requirements']]
    assert any('大数据平台' in label for label in labels)
    assert any('MySQL' in label and 'PostgreSQL' in label for label in labels)
    assert not any('其他' == label for label in labels)
    assert not any('工资待遇' in label or '五险一金' in label for label in labels)
    assert not any('抗压能力' in label for label in labels)

    embed = matching_skills.job_embedding_text(prepared)
    assert '数据采集工程师' in embed
    assert '某大型科技集团简介' not in embed
    assert '五险一金' not in embed
    assert '其他' not in embed


def test_cross_line_evidence_and_deterministic_objective_scoring():
    resume = {
        'text': '硕士学历，计算机技术专业。\n使用 FastAPI 与 Redis 重构检索接口。\n平均响应时间从 420ms 降至 90ms。',
        'content': {
            'personal': {'identity': '应届毕业生'},
            'education': [{'degree': '硕士', 'major': '计算机技术'}],
        },
    }
    edu_req = matching_engine.Requirement(
        label='本科及以上学历',
        source='本科及以上学历',
        dimension='education',
        importance='normal',
        objective=True,
        hard=True,
    )
    resolved = matching_skills.evaluate_objective_requirement(resume, edu_req)
    assert resolved is not None and resolved['score'] == 100 and resolved['status'] == 'matched'

    profile = matching_engine.Profile(
        job_type='graduate',
        requirements=[
            matching_engine.Requirement(label='熟悉 FastAPI 性能优化', source='熟悉 FastAPI 性能优化', dimension='skill', importance='core'),
        ],
    )
    scored = matching_engine.score(
        resume,
        profile,
        matching_engine.Assessment(
            items=[
                matching_engine.Judgment(
                    index=0,
                    score=100,
                    status='matched',
                    evidence_indices=[1, 2],
                    explanation='FastAPI 结合 Redis 将耗时降至 90ms',
                )
            ]
        ),
    )
    assert scored['priority_score'] == 100
    assert 'FastAPI' in scored['items'][0]['resume_evidence']
    assert '90ms' in scored['items'][0]['resume_evidence']

    # 客观项模型偶发输出 85/25 时应自动对齐到 100/60，避免整批匹配失败
    obj_profile = matching_engine.Profile(
        job_type='graduate',
        requirements=[
            matching_engine.Requirement(label='计算机相关专业', source='计算机相关专业', dimension='education', importance='normal', objective=True),
            matching_engine.Requirement(label='熟悉 FastAPI', source='熟悉 FastAPI', dimension='skill', importance='core'),
        ],
    )
    snapped = matching_engine.score(
        resume,
        obj_profile,
        matching_engine.Assessment(
            items=[
                matching_engine.Judgment(index=0, score=85, status='matched', evidence_index=0, explanation='专业匹配'),
                matching_engine.Judgment(index=1, score=85, status='matched', evidence_index=1, explanation='项目匹配'),
            ]
        ),
    )
    assert snapped['items'][0]['score'] == 100


def test_general_job_database_is_always_excluded():
    from app.modules.jobs.service import Service as JobsService

    svc = JobsService(None)
    assert svc.catalogue_visible({'status': 'published', 'active': True, 'database_name': '综合就业数据库'}) is False
    assert svc.catalogue_visible({'status': 'published', 'active': True, 'database_name': '郑州大学就业数据库'}) is True


def test_resume_hard_profile_and_hard_threshold_prefiltering():
    bachelor_resume = {
        'text': '应届毕业生，本科学历，软件工程专业。',
        'content': {'personal': {'identity': '应届毕业生'}, 'education': [{'degree': '本科'}], 'work': []},
    }
    master_resume = {
        'text': '应届毕业生，硕士学历，计算机技术专业。',
        'content': {'personal': {'identity': '应届毕业生'}, 'education': [{'degree': '硕士'}], 'work': []},
    }
    bachelor_hard = matching_skills.extract_resume_hard_profile(bachelor_resume)
    master_hard = matching_skills.extract_resume_hard_profile(master_resume)

    master_job = matching_skills.extract_job_hard_thresholds({'education': '硕士', 'experience': '不限'})
    prefer_master_job = matching_skills.extract_job_hard_thresholds({'education': '硕士优先', 'experience': '不限'})
    senior_job = matching_skills.extract_job_hard_thresholds({'education': '本科', 'experience': '3-5年'})

    assert matching_skills.passes_hard_thresholds(bachelor_hard, master_job) is False
    assert matching_skills.passes_hard_thresholds(master_hard, master_job) is True
    assert matching_skills.passes_hard_thresholds(bachelor_hard, prefer_master_job) is True
    assert matching_skills.passes_hard_thresholds(bachelor_hard, senior_job) is False


def test_catalogue_cache_reuses_bm25_index_and_invalidates_on_update(tmp_path):
    from app.modules.jobs.models import SharedJob

    engine, sessions = database(f"sqlite:///{(tmp_path / 'cat_cache.db').as_posix()}")
    Base.metadata.create_all(engine)
    matching_engine.invalidate_catalogue_cache()
    try:
        with sessions() as session:
            session.add(SharedJob(
                id='j-1', source_key='j-1', created_at='2026-01-01T00:00:00Z', updated_at='2026-01-01T00:00:00Z',
                payload=matching_engine.prepare_job({'id': 'j-1', 'title': 'Python后端', 'database_name': '郑州大学就业数据库', 'education': '本科', 'description': '熟悉 FastAPI 和 PostgreSQL', 'status': 'published', 'active': True}),
            ))
            session.add(SharedJob(
                id='j-gen', source_key='j-gen', created_at='2026-01-01T00:00:00Z', updated_at='2026-01-01T00:00:00Z',
                payload={'id': 'j-gen', 'title': '综合库岗位', 'database_name': '综合就业数据库', 'status': 'published', 'active': True},
            ))
            session.commit()

            first = matching_engine.get_catalogue_cache(session, force_enable=True)
            second = matching_engine.get_catalogue_cache(session, force_enable=True)
            assert first is second
            assert [j['id'] for j in first['jobs']] == ['j-1']
            scores = matching_skills.bm25_scores_from_index('FastAPI PostgreSQL', first['bm25_index'])
            assert scores.get('j-1', 0.0) > 0

            row = session.get(SharedJob, 'j-1')
            row.updated_at = '2026-01-02T00:00:00Z'
            session.commit()
            third = matching_engine.get_catalogue_cache(session, force_enable=True)
            assert third is not first
    finally:
        matching_engine.invalidate_catalogue_cache()
        engine.dispose()
