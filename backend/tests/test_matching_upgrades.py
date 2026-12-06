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
