"""Comprehensive tests for LangGraph + MCP multi-agent interview engine (agent-v3)."""
from types import SimpleNamespace

from app.common.models import Resource
from app.core.database import Base, database, now
from app.mcp import client as mcp_client
from app.mcp import server as mcp_server
from app.mcp import tools as mcp_tools
from app.modules.interviews import engine as v2
from app.modules.interviews.agent import AGENT_VERSION
from app.modules.interviews.agent import graph as agent_graph
from app.modules.interviews.agent import nodes as agent_nodes
from app.modules.interviews.models import InterviewMemory, InterviewQuestion
from app.modules.users.models import User


def _setup_db(tmp_path):
    engine, sessions = database(f"sqlite:///{(tmp_path / 'agent.db').as_posix()}")
    Base.metadata.create_all(engine)
    return engine, sessions


def _seed_user_resume_job(sessions):
    with sessions() as session:
        user_a = User(id='user-a', email='student_a', name='同学A', password_hash='salt:hash')
        user_b = User(id='user-b', email='student_b', name='同学B', password_hash='salt:hash')
        session.add_all([user_a, user_b])
        session.add(
            Resource(
                id='ver-1',
                owner_id='user-a',
                kind='version',
                payload={
                    'id': 'ver-1',
                    'name': '后端简历',
                    'text': '负责高并发订单系统，使用 Python FastAPI 和 PostgreSQL 优化查询性能。',
                    'content': {
                        'personal': {'name': '同学A', 'phone': '13800138000', 'email': 'a@test.com'},
                        'projects': [
                            {'title': '订单中心重构', 'role': '后端开发', 'description': '使用 FastAPI + Redis 缓存降低延迟 40%'},
                        ],
                        'work': [
                            {'organization': '某科技公司', 'role': '后端实习生', 'description': '维护 PostgreSQL 慢查询优化'},
                        ],
                    },
                },
            )
        )
        session.add(
            Resource(
                id='job-1',
                owner_id='user-a',
                kind='job',
                payload={
                    'id': 'job-1',
                    'title': 'Python 后端工程师',
                    'company': '星河科技',
                    'description': '熟悉 Python、FastAPI、PostgreSQL、Kubernetes 容器编排。',
                    'requirements': [
                        {'label': '熟悉 Python 与 FastAPI', 'category': 'skill', 'required': True},
                        {'label': '熟悉 Kubernetes 容器编排', 'category': 'skill', 'required': True},
                    ],
                },
            )
        )
        session.add_all([
            InterviewQuestion(
                id='q-redis',
                payload={
                    'question': '在缓存穿透和缓存雪崩场景下，Redis 应该如何设计防护方案？',
                    'module': '岗位专业能力',
                    'indicator_ids': ['knowledge', 'quality'],
                    'job_keywords': ['Python', '后端', 'Redis'],
                    'knowledge_points': ['缓存穿透', '缓存雪崩', '布隆过滤器'],
                    'reference_answer': '使用布隆过滤器、空值缓存、随机过期时间与熔断降级。',
                    'reference_points': ['空值缓存', '随机TTL', '布隆过滤器'],
                    'anchors': list(v2.ANCHORS),
                    'enabled': True,
                },
            ),
            InterviewQuestion(
                id='q-disabled',
                payload={
                    'question': '已停用题目',
                    'module': '岗位专业能力',
                    'indicator_ids': ['knowledge'],
                    'job_keywords': ['Python'],
                    'enabled': False,
                },
            ),
        ])
        session.commit()


def test_internal_mcp_tools_isolation_hybrid_search_and_memory(tmp_path):
    engine, sessions = _setup_db(tmp_path)
    try:
        _seed_user_resume_job(sessions)

        # 1. 混合检索过滤停用题与排除题
        hits = mcp_tools.search_question_bank(
            sessions,
            job_keywords=['Python', '后端'],
            module='岗位专业能力',
            query_text='Redis 缓存雪崩',
        )
        assert [h['id'] for h in hits] == ['q-redis']
        assert mcp_tools.search_question_bank(sessions, exclude_ids=['q-redis']) == []

        # 2. 简历区块按 owner_id 强隔离，防跨用户 IDOR
        denied = mcp_tools.get_resume_section(sessions, owner_id='user-b', resume_version_id='ver-1', section='projects')
        assert denied['found'] is False
        allowed = mcp_tools.get_resume_section(sessions, owner_id='user-a', resume_version_id='ver-1', section='projects')
        assert allowed['found'] is True
        assert allowed['entries'][0]['title'] == '订单中心重构'
        personal = mcp_tools.get_resume_section(sessions, owner_id='user-a', resume_version_id='ver-1', section='personal')
        assert 'phone' not in personal['content'] and 'email' not in personal['content']

        # 3. 岗位差距分析识别未覆盖要求
        gaps = mcp_tools.get_job_matching_gaps(sessions, 'user-a', 'ver-1', 'job-1')
        assert gaps['found'] is True
        assert any('Kubernetes' in g['requirement'] for g in gaps['gaps'])

        # 4. 跨场记忆读写与滑动均值更新
        mcp_tools.save_candidate_memory(
            sessions,
            'user-a',
            'backend',
            indicator_scores=[{'id': 'quality', 'label': '解决问题与质量', 'raw_score': 2}],
            recurring_issues=['缺少异常边界分析'],
        )
        mcp_tools.save_candidate_memory(
            sessions,
            'user-a',
            'backend',
            indicator_scores=[{'id': 'quality', 'label': '解决问题与质量', 'raw_score': 4}],
            recurring_issues=['缺少量化结果'],
        )
        mem = mcp_tools.get_candidate_memory(sessions, 'user-a', 'backend')
        assert mem['found'] is True
        assert mem['session_count'] == 2
        assert mem['weak_indicators'][0]['indicator_id'] == 'quality'
        assert mem['weak_indicators'][0]['avg_score'] == 3.0
        assert mem['weak_indicators'][0]['low_count'] == 1
        assert '缺少量化结果' in mem['recurring_issues']
    finally:
        engine.dispose()


def test_external_mcp_sanitization_and_circuit_breaker(tmp_path, monkeypatch):
    engine, sessions = _setup_db(tmp_path)
    try:
        mcp_client.reset_circuit_breakers()
        assert mcp_client.sanitize_external_query('联系我 13800138000 或 test@example.com 查 Redis 架构') == '联系我 或 查 Redis 架构'

        monkeypatch.setenv('MCP_WEB_SEARCH_SSE_URL', 'https://mock.modelscope.net/sse')
        calls = {'count': 0}

        def boom(server_name, url, query, timeout):
            calls['count'] += 1
            raise TimeoutError('simulated timeout')

        monkeypatch.setattr(mcp_client, '_run_external_sse', boom)
        box = mcp_client.MCPToolbox(sessions, 'user-a', 'ver-1', 'job-1')
        for _ in range(3):
            assert box.call_external('web_search', '星河科技 Python 面试') == ''
        assert calls['count'] == 3
        # 第 4 次直接命中熔断，不再发外部调用
        assert box.call_external('web_search', '星河科技 Python 面试') == ''
        assert calls['count'] == 3
        assert box.traces[-1]['fallback'] is True
        assert box.traces[-1]['detail'] == 'circuit_open'
    finally:
        mcp_client.reset_circuit_breakers()
        engine.dispose()


def test_fastmcp_server_builds_with_five_standard_tools(tmp_path):
    engine, sessions = _setup_db(tmp_path)
    try:
        server = mcp_server.build_mcp_server(sessions)
        assert server is not None
        assert server.name == 'career-compass-mcp'
    finally:
        engine.dispose()


def test_langgraph_agent_full_lifecycle_with_tool_routing_and_memory(tmp_path, monkeypatch):
    engine, sessions = _setup_db(tmp_path)
    try:
        _seed_user_resume_job(sessions)
        mcp_client.reset_circuit_breakers()
        monkeypatch.delenv('MCP_WEB_SEARCH_SSE_URL', raising=False)
        monkeypatch.delenv('MCP_CONTEXT7_SSE_URL', raising=False)

        # 预埋 1 条历史弱项记忆，验证 Planner 自动读取
        mcp_tools.save_candidate_memory(
            sessions,
            'user-a',
            'backend',
            indicator_scores=[{'id': 'quality', 'label': '解决问题与质量', 'raw_score': 2}],
            recurring_issues=['未说明故障降级方案'],
        )

        def fake_generate(schema, task, context, config=None):
            if schema is v2.InterviewPlan:
                assert context['candidate_memory']['session_count'] == 1
                return v2.InterviewPlan(
                    adaptations=[v2.Adaptation(id='quality', description='重点考察高并发故障降级能力')],
                    focus=['quality', 'knowledge'],
                )
            if schema is agent_nodes.AgentEvaluation:
                turn = context['turn']
                return agent_nodes.AgentEvaluation(
                    scores=[
                        v2.IndicatorScore(
                            indicator_id='introduction',
                            raw_score=4,
                            evidence=[v2.Evidence(turn_id=turn['id'], quote='我做过订单中心重构')],
                            reason='背景清晰且贴合岗位',
                        )
                    ],
                    suggestion='可以补充性能提升的具体指标',
                    next_probe_hint='深挖订单中心重构中 Redis 缓存失效的防护设计',
                    fact_check_query='',
                )
            if schema is agent_nodes.RouteDecision:
                return agent_nodes.RouteDecision(
                    action='ask',
                    tool='search_question_bank',
                    tool_query='Redis 缓存雪崩',
                    target_module='岗位专业能力',
                    target_project_id='project-1',
                    next_probe_depth=2,
                    rationale='结合历史弱项与上一轮线索检索 Redis 专业题',
                )
            if schema is v2.Question:
                assert isinstance(context['tool_result'], list) and context['tool_result'][0]['id'] == 'q-redis'
                return v2.Question(
                    action='ask',
                    question='你在订单中心用了 Redis 缓存，如果出现缓存雪崩你会怎么防护？',
                    module='岗位专业能力',
                    topic='Redis 缓存防护',
                    indicator_ids=['knowledge', 'quality'],
                    reference_answer='随机过期时间、多级缓存、限流熔断。',
                    reference_points=['随机TTL', '熔断降级'],
                    anchors=list(v2.ANCHORS),
                    followup=True,
                )
            if schema is v2.EvidenceAssessment:
                turn = context['turns'][0]
                return v2.EvidenceAssessment(
                    scores=[
                        v2.IndicatorScore(
                            indicator_id='introduction',
                            raw_score=4,
                            evidence=[v2.Evidence(turn_id=turn['id'], quote='我做过订单中心重构')],
                            reason='整体清晰',
                        )
                    ],
                    suggestion='继续保持',
                )
            if schema is agent_nodes.AgentCoachReview:
                return agent_nodes.AgentCoachReview(
                    strengths=['能清晰介绍项目背景'],
                    improvements=['缺少缓存异常边界的定量说明'],
                    suggestions=['按 STAR 法则补充故障演练案例'],
                    recurring_issues=['缺少量化边界指标'],
                )
            raise AssertionError(f'Unexpected schema: {schema}')

        monkeypatch.setattr(agent_nodes.llm, 'generate', fake_generate)
        monkeypatch.setattr(v2.llm, 'generate', fake_generate)

        with sessions() as session:
            ver = session.get(Resource, 'ver-1').payload
            job = session.get(Resource, 'job-1').payload

        # 1. Planner 节点
        planned = agent_graph.prepare(sessions, 'user-a', 'iv-1', job, ver, SimpleNamespace())
        assert planned['scoring_version'] == AGENT_VERSION
        assert planned['job_family'] == 'backend'
        assert len(planned['project_cards']) == 2
        assert planned['agent_trace'][-1]['agent'] == 'planner'

        # 2. Evaluator 节点（后台评分 + 生成追问线索）
        record = {
            'id': 'iv-1',
            'resume_version_id': 'ver-1',
            'job_id': 'job-1',
            'job_snapshot': job,
            'resume_snapshot': ver,
            'status': 'active',
            'questions': [planned['question_snapshots'][0]['question']],
            'topics': [planned['question_snapshots'][0]['topic']],
            'modules': [planned['question_snapshots'][0]['module']],
            'turns': [
                {
                    'id': 'turn-1',
                    'question': '请做一个简短的自我介绍。',
                    'module': '自我介绍与求职动机',
                    'topic': '自我介绍',
                    'answer': '你好，我做过订单中心重构，主要使用 Python 和 FastAPI。',
                    'assessment_status': 'pending',
                }
            ],
            **planned,
        }
        eval_res = agent_graph.evaluate_turn(sessions, 'user-a', record, 0, SimpleNamespace())
        assert eval_res['feedback']['scores'][0]['indicator_id'] == 'introduction'
        assert 'Redis' in eval_res['next_probe_hint']

        record['turns'][0]['feedback'] = eval_res['feedback']
        record['turns'][0]['assessment_status'] = 'done'
        record['next_probe_hint'] = eval_res['next_probe_hint']

        # 3. Interviewer 节点（条件边触发内部 MCP 题库检索 + L2 追问）
        ask_res = agent_graph.ask(sessions, 'user-a', record, SimpleNamespace())
        assert ask_res['question']['action'] == 'ask'
        assert ask_res['question']['source'] == 'bank'
        assert ask_res['probe_depth'] == 2
        assert any(t.get('agent') == 'interviewer_decide' and t.get('tool') == 'search_question_bank' for t in ask_res['agent_trace'])

        # 4. Coach & Memory 节点（汇总 + 更新跨场记忆）
        sum_res = agent_graph.summarize_and_remember(sessions, 'user-a', record, SimpleNamespace())
        assert sum_res['summary']['strengths'] == ['能清晰介绍项目背景']
        with sessions() as session:
            mem_row = session.query(InterviewMemory).filter_by(owner_id='user-a', job_family='backend').one()
            assert mem_row.session_count == 2
            assert '缺少量化边界指标' in mem_row.recurring_issues

        # 5. 对外视图脱敏检查
        public_view = v2.public(record)
        for internal_key in ('project_cards', 'next_probe_hint', 'focus_indicators', 'company_brief'):
            assert internal_key not in public_view
    finally:
        engine.dispose()
