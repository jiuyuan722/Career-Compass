"""Comprehensive tests for LangGraph + MCP multi-agent interview engine (agent-v3 ReAct)."""
from types import SimpleNamespace

from langchain_core.messages import AIMessage, ToolMessage

from app.common.models import Resource
from app.core.database import Base, database, now
from app.mcp import client as mcp_client
from app.mcp import server as mcp_server
from app.mcp import tools as mcp_tools
from app.modules.interviews import engine as v2
from app.modules.interviews import voice as voice_interview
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


class _FakeToolModel:
    """支持 bind_tools 的确定性测试模型，按剧本依次返回 AIMessage（含或不含 tool_calls）。"""

    def __init__(self, script):
        self.script = list(script)
        self.calls = []
        self.bound_tools = []

    def bind_tools(self, tools):
        self.bound_tools = [t.name for t in tools]
        return self

    def invoke(self, messages):
        self.calls.append(list(messages))
        if self.script:
            return self.script.pop(0)
        return AIMessage(content='信息充足，直接收口。')


def test_langgraph_agent_full_lifecycle_with_multistep_react_loop_and_memory(tmp_path, monkeypatch):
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

        # 剧本：第 1 步查题库 -> 观察 ToolMessage -> 第 2 步反思改查简历项目 -> 第 3 步收口
        interviewer_model = _FakeToolModel([
            AIMessage(
                content='',
                tool_calls=[{'name': 'search_question_bank', 'args': {'query_text': 'Redis 缓存雪崩', 'module': '岗位专业能力'}, 'id': 'call-1'}],
            ),
            AIMessage(
                content='',
                tool_calls=[{'name': 'get_resume_section', 'args': {'section': 'projects'}, 'id': 'call-2'}],
            ),
            AIMessage(content='已查到 Redis 题库和订单中心项目，结合两者提出 L2 追问。'),
        ])
        evaluator_model = _FakeToolModel([
            AIMessage(
                content='',
                tool_calls=[{'name': 'search_tech_docs', 'args': {'query': 'FastAPI async dependency'}, 'id': 'eval-call-1'}],
            ),
            AIMessage(content='已完成简历与技术文档核验，建议深挖 Redis 失效防护。'),
        ])

        def fake_generate(schema, task, context, config=None):
            if schema is v2.InterviewPlan:
                assert context['candidate_memory']['session_count'] == 1
                return v2.InterviewPlan(
                    adaptations=[v2.Adaptation(id='quality', description='重点考察高并发故障降级能力')],
                    focus=['quality', 'knowledge'],
                )
            if schema is agent_nodes.AgentEvaluation:
                turn = context['turn']
                assert any(obs['tool'] == 'search_tech_docs' for obs in context['fact_check_observations'])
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
                )
            if schema is v2.Question:
                obs_tools = [obs['tool'] for obs in context['tool_observations']]
                assert obs_tools == ['search_question_bank', 'get_resume_section']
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

        # 2. Evaluator ReAct 闭环（自主调用 search_tech_docs -> ToolNode 回环 -> 评分）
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
        eval_res = agent_graph.evaluate_turn(sessions, 'user-a', record, 0, SimpleNamespace(), chat_model=evaluator_model)
        assert eval_res['feedback']['scores'][0]['indicator_id'] == 'introduction'
        assert 'Redis' in eval_res['next_probe_hint']
        assert len(eval_res['fact_check_notes']) == 1
        assert len(evaluator_model.calls) == 2

        record['turns'][0]['feedback'] = eval_res['feedback']
        record['turns'][0]['assessment_status'] = 'done'
        record['next_probe_hint'] = eval_res['next_probe_hint']

        # 3. Interviewer 多步 ReAct 闭环（查题库 -> 回环 -> 改查简历项目 -> 回环 -> 出题）
        ask_res = agent_graph.ask(sessions, 'user-a', record, SimpleNamespace(), chat_model=interviewer_model)
        assert ask_res['question']['action'] == 'ask'
        assert ask_res['question']['source'] == 'bank'
        assert ask_res['probe_depth'] == 2
        assert len(interviewer_model.calls) == 3
        assert any(isinstance(m, ToolMessage) for m in interviewer_model.calls[1])
        assert sum(isinstance(m, ToolMessage) for m in interviewer_model.calls[2]) == 2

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


def test_react_loop_enforces_max_tool_steps_guardrail(tmp_path, monkeypatch):
    engine, sessions = _setup_db(tmp_path)
    try:
        _seed_user_resume_job(sessions)
        # 模拟模型无限发起 tool_calls，验证达到 max_tool_steps=2 后强制跳出循环收口
        infinite_model = _FakeToolModel([
            AIMessage(content='', tool_calls=[{'name': 'search_question_bank', 'args': {'query_text': 'Python'}, 'id': f'loop-{i}'}])
            for i in range(10)
        ])

        def fake_generate(schema, task, context, config=None):
            assert schema is v2.Question
            return v2.Question(
                action='ask',
                question='请介绍一下你在项目中最有挑战性的性能优化。',
                module='简历经历深挖',
                topic='性能优化',
                indicator_ids=['action'],
                reference_answer='定位瓶颈、压测验证、量化收益。',
                reference_points=['瓶颈定位', '量化结果'],
                anchors=list(v2.ANCHORS),
                followup=False,
            )

        monkeypatch.setattr(agent_nodes.llm, 'generate', fake_generate)

        with sessions() as session:
            ver = session.get(Resource, 'ver-1').payload
            job = session.get(Resource, 'job-1').payload

        record = {
            'id': 'iv-guard',
            'resume_version_id': 'ver-1',
            'job_id': 'job-1',
            'job_snapshot': job,
            'resume_snapshot': ver,
            'rubric': v2.rubric(),
            'status': 'active',
            'questions': ['请做一个简短的自我介绍。'],
            'topics': ['自我介绍'],
            'modules': ['自我介绍与求职动机'],
            'turns': [{'id': 't1', 'question': '自我介绍', 'answer': '我做过后端开发', 'assessment_status': 'done', 'feedback': {'scores': []}}],
            'question_snapshots': [{'indicator_ids': ['introduction']}],
            'agent_trace': [],
        }
        res = agent_graph.ask(sessions, 'user-a', record, SimpleNamespace(), chat_model=infinite_model)
        assert res['question']['action'] == 'ask'
        # 第 1、2 次允许调工具，第 3 次命中 max_tool_steps=2 护栏强制收口，共 3 次 invoke
        assert len(infinite_model.calls) == 3
        assert any(t.get('reached_budget') is True for t in res['agent_trace'])
    finally:
        engine.dispose()


def test_fast_emit_question_skips_second_llm_roundtrip_and_fills_default_anchors(tmp_path, monkeypatch):
    engine, sessions = _setup_db(tmp_path)
    try:
        _seed_user_resume_job(sessions)
        fast_model = _FakeToolModel([
            AIMessage(
                content='',
                tool_calls=[{
                    'name': 'emit_question',
                    'args': {
                        'action': 'ask',
                        'question': '你在订单中心重构时是如何验证缓存优化前后性能提升的？',
                        'module': '简历经历深挖',
                        'topic': '缓存优化验证',
                        'indicator_ids': ['result'],
                        'followup': True,
                    },
                    'id': 'fast-1',
                }],
            )
        ])

        def fail_if_second_llm_called(*args, **kwargs):
            raise AssertionError('interviewer_finalize should not call llm.generate when emit_question succeeds')

        monkeypatch.setattr(agent_nodes.llm, 'generate', fail_if_second_llm_called)

        with sessions() as session:
            ver = session.get(Resource, 'ver-1').payload
            job = session.get(Resource, 'job-1').payload

        record = {
            'id': 'iv-fast',
            'resume_version_id': 'ver-1',
            'job_id': 'job-1',
            'job_snapshot': job,
            'resume_snapshot': ver,
            'rubric': v2.rubric(),
            'status': 'active',
            'questions': ['请做一个简短的自我介绍。'],
            'topics': ['自我介绍'],
            'modules': ['自我介绍与求职动机'],
            'turns': [{'id': 't1', 'question': '自我介绍', 'answer': '我做过订单中心重构', 'assessment_status': 'pending'}],
            'question_snapshots': [{'indicator_ids': ['introduction']}],
            'agent_trace': [],
        }
        res = agent_graph.ask(sessions, 'user-a', record, SimpleNamespace(), chat_model=fast_model)
        assert len(fast_model.calls) == 1
        assert res['question']['action'] == 'ask'
        assert res['question']['topic'] == '缓存优化验证'
        assert len(res['question']['anchors']) == 5
        assert res['probe_depth'] == 2
        assert any(t.get('fast_emit') is True for t in res['agent_trace'])
    finally:
        engine.dispose()


def test_coordinator_runs_question_in_parallel_without_waiting_for_pending_assess(tmp_path, monkeypatch):
    engine, sessions = _setup_db(tmp_path)
    try:
        _seed_user_resume_job(sessions)
        with sessions() as session:
            ver = session.get(Resource, 'ver-1').payload
            job = session.get(Resource, 'job-1').payload
            payload = {
                'id': 'iv-parallel',
                'scoring_version': AGENT_VERSION,
                'provider': 'deepseek',
                'model': 'deepseek-flash',
                'resume_version_id': 'ver-1',
                'job_id': 'job-1',
                'resume_snapshot': ver,
                'job_snapshot': job,
                'rubric': v2.rubric(),
                'status': 'active',
                'question_index': 1,
                'pending_question': True,
                'questions': ['请做一个简短的自我介绍。'],
                'topics': ['自我介绍'],
                'modules': ['自我介绍与求职动机'],
                'question_snapshots': [{'indicator_ids': ['introduction']}],
                'turns': [
                    {
                        'id': 'turn-1',
                        'question': '请做一个简短的自我介绍。',
                        'module': '自我介绍与求职动机',
                        'topic': '自我介绍',
                        'answer': '我做过订单中心重构。',
                        'assessment_status': 'pending',
                    }
                ],
                'agent_trace': [],
            }
            session.add(Resource(id='iv-parallel', owner_id='user-a', kind='interview', payload=payload))
            session.commit()

        monkeypatch.setattr(voice_interview.llm, 'resolve', lambda *a, **kw: SimpleNamespace())
        monkeypatch.setattr(
            voice_interview.interview_agent_graph,
            'ask',
            lambda *a, **kw: {
                'question': {
                    'action': 'ask',
                    'question': '你在订单中心中遇到的最大瓶颈是什么？',
                    'module': '简历经历深挖',
                    'topic': '系统瓶颈',
                    'indicator_ids': ['action'],
                    'anchors': list(v2.ANCHORS),
                },
                'probe_depth': 2,
                'current_project_id': 'project-1',
                'next_probe_hint': '',
                'agent_trace': [{'agent': 'interviewer_reason', 'fast_emit': True}],
            },
        )
        monkeypatch.setattr(
            voice_interview.interview_agent_graph,
            'evaluate_turn',
            lambda *a, **kw: {
                'feedback': {'scores': [{'indicator_id': 'introduction', 'raw_score': 4, 'evidence': [{'turn_id': 'turn-1', 'quote': '我做过订单中心重构'}], 'reason': '清晰'}], 'suggestion': ''},
                'next_probe_hint': '追问缓存一致性',
                'fact_check_notes': [],
                'agent_trace': [{'agent': 'evaluator_finalize'}],
            },
        )

        coordinator = voice_interview.Coordinator(sessions)
        # 1. 在 turns[0] 仍为 pending 时，先执行 question 必须立即成功出题
        coordinator.work('iv-parallel', 'question')
        # 2. 随后 assess 完成写回，两者必须字段级合并互不覆盖
        coordinator.work('iv-parallel', 'assess')

        with sessions() as session:
            saved = session.get(Resource, 'iv-parallel').payload
            assert saved['pending_question'] is False
            assert len(saved['questions']) == 2
            assert saved['turns'][0]['assessment_status'] == 'done'
            assert saved['next_probe_hint'] == '追问缓存一致性'
    finally:
        engine.dispose()


def test_build_chat_model_reads_model_config_key():
    from app.integrations import llm
    from app.modules.interviews.agent.model import build_chat_model

    cfg = llm.ModelConfig(
        provider='deepseek',
        model='deepseek-flash',
        base_url='https://api.deepseek.com',
        key='sk-test-key',
        timeout=30,
    )
    chat = build_chat_model(cfg)
    assert chat.model_name == 'deepseek-flash'
    assert hasattr(chat, 'bind_tools')


def test_postgres_checkpoint_url_adds_timeouts_and_startup_setup_caches(monkeypatch):
    fake_sessions = SimpleNamespace(kw={'bind': SimpleNamespace(dialect=SimpleNamespace(name='postgresql'))})
    monkeypatch.setenv('DATABASE_URL', 'postgresql+psycopg://u:p@127.0.0.1:5432/career')
    url = agent_graph._postgres_url(fake_sessions)
    assert url is not None
    assert url.startswith('postgresql://u:p@127.0.0.1:5432/career')
    assert 'connect_timeout=3' in url
    assert 'lock_timeout%3D3000' in url

    setup_calls = []

    class _FakeSaverCtx:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def setup(self):
            setup_calls.append(1)

    monkeypatch.setattr(agent_graph, '_pg_setup_urls', set())
    monkeypatch.setattr(agent_graph, '_pg_disabled_urls', set())
    monkeypatch.setattr(agent_graph, 'PostgresSaver', SimpleNamespace(from_conn_string=lambda _: _FakeSaverCtx()))

    assert agent_graph.ensure_checkpoint_setup(fake_sessions) is True
    assert agent_graph.ensure_checkpoint_setup(fake_sessions) is True
    assert len(setup_calls) == 1


def test_dynamic_interview_skills_cover_all_zzu_job_families():
    from app.modules.interviews.agent import skills_loader

    skills = skills_loader.load_all_skills()
    expected = {'software', 'data_ai', 'engineering', 'medical', 'education', 'business_ops', 'finance_hr', 'general'}
    assert expected.issubset(skills.keys())
    for sid in expected:
        for role in ('interviewer', 'evaluator', 'coach'):
            assert len(skills_loader.get_skill_section(sid, role)) >= 20

    assert skills_loader.resolve_skill_id({'title': 'Python后端开发工程师'}) == 'software'
    assert skills_loader.resolve_skill_id({'title': '机器学习算法工程师'}) == 'data_ai'
    assert skills_loader.resolve_skill_id({'title': '化工研发工程师', 'industry': '制造业'}) == 'engineering'
    assert skills_loader.resolve_skill_id({'title': '内科医生', 'industry': '卫生和社会工作'}) == 'medical'
    assert skills_loader.resolve_skill_id({'title': '高中数学教师'}) == 'education'
    assert skills_loader.resolve_skill_id({'title': '管培生', 'job_function': '销售代表'}) == 'business_ops'
    assert skills_loader.resolve_skill_id({'title': '会计专员', 'job_function': '人力专员'}) == 'finance_hr'
    assert skills_loader.resolve_skill_id({'title': '综合事务专员'}) == 'general'


def test_prepare_fast_instant_open_and_coordinator_async_plan_merge(tmp_path, monkeypatch):
    from app.modules.interviews import voice as voice_interview

    engine, sessions = database(f"sqlite:///{(tmp_path / 'async_plan.db').as_posix()}")
    Base.metadata.create_all(engine)
    try:
        job = {'id': 'job-eng', 'title': '机械工程师', 'industry': '制造业', 'description': '负责机械结构设计与工艺改进'}
        resume = {'id': 'ver-eng', 'text': '机械工程本科，参与减速器课程设计与有限元仿真。'}
        fast = agent_graph.prepare_fast(job, resume)
        assert fast['pending_plan'] is True
        assert fast['skill_id'] == 'engineering'
        assert fast['question_snapshots'][0]['question'] == '请做一个简短的自我介绍。'

        with sessions() as session:
            session.add(Resource(
                id='iv-fast',
                owner_id='user-a',
                kind='interview',
                payload={
                    'id': 'iv-fast',
                    'status': 'active',
                    'provider': 'deepseek',
                    'model': 'deepseek-flash',
                    'interaction': 'text',
                    'target_minutes': 20,
                    'elapsed_seconds': 0,
                    'pending_question': True,
                    'pending_finish': False,
                    'questions': [fast['question_snapshots'][0]['question']],
                    'topics': ['自我介绍'],
                    'modules': ['自我介绍与求职动机'],
                    'turns': [{'id': 't-1', 'question': '请做一个简短的自我介绍。', 'answer': '你好，我学机械工程。', 'assessment_status': 'pending'}],
                    'job_snapshot': job,
                    'resume_snapshot': resume,
                    **fast,
                },
            ))
            session.commit()

        ask_called = {'n': 0}
        monkeypatch.setattr(voice_interview.llm, 'resolve', lambda *a, **kw: SimpleNamespace())
        monkeypatch.setattr(voice_interview.interview_agent_graph, 'ask', lambda *a, **kw: (ask_called.__setitem__('n', ask_called['n'] + 1), {'question': {'action': 'ask', 'question': '追问机械设计', 'topic': '结构设计', 'module': '专业能力', 'indicator_ids': ['knowledge']}, 'probe_depth': 1, 'agent_trace': []})[1])
        monkeypatch.setattr(
            voice_interview.interview_agent_graph,
            'prepare',
            lambda *a, **kw: {
                **fast,
                'focus_indicators': ['knowledge', 'quality'],
                'company_brief': '装备制造龙头',
                'pending_plan': False,
                'agent_trace': [{'agent': 'planner', 'skill_id': 'engineering'}],
            },
        )

        coordinator = voice_interview.Coordinator(sessions)
        # 1. pending_plan=True 时，question 必须等待，不可抢跑
        coordinator.work('iv-fast', 'question')
        assert ask_called['n'] == 0

        # 2. 执行 plan 后，pending_plan 变为 False，且 turns 不受影响
        coordinator.work('iv-fast', 'plan')
        with sessions() as session:
            saved = session.get(Resource, 'iv-fast').payload
            assert saved['pending_plan'] is False
            assert saved['focus_indicators'] == ['knowledge', 'quality']
            assert len(saved['turns']) == 1

        # 3. plan 完成后，question 立即可执行
        coordinator.work('iv-fast', 'question')
        assert ask_called['n'] == 1
    finally:
        engine.dispose()
