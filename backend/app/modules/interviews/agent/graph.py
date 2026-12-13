"""LangGraph Hybrid StateGraph: macro workflow guardrails + inner ReAct ToolNode loops."""
import os
from contextlib import nullcontext

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.prebuilt import ToolNode

from app.mcp.client import MCPToolbox
from app.mcp.tools import infer_job_family
from app.modules.interviews import engine as v2
from app.modules.interviews.agent.nodes import make_nodes
from app.modules.interviews.agent.skills_loader import get_skill_meta, resolve_skill_id
from app.modules.interviews.agent.state import AGENT_VERSION, InterviewAgentState, build_project_cards

try:
    from langgraph.checkpoint.postgres import PostgresSaver
except Exception:  # pragma: no cover - optional dependency fallback
    PostgresSaver = None

_memory_saver = MemorySaver()
_pg_setup_urls: set[str] = set()
_pg_disabled_urls: set[str] = set()


def _postgres_url(sessions) -> str | None:
    bind = sessions.kw.get('bind') if hasattr(sessions, 'kw') else None
    if bind is None or bind.dialect.name != 'postgresql':
        return None
    raw = os.getenv('DATABASE_URL', '').strip()
    if raw.startswith('postgresql+psycopg://'):
        raw = 'postgresql://' + raw[len('postgresql+psycopg://'):]
    if not raw.startswith('postgresql://'):
        return None
    if 'connect_timeout=' not in raw:
        raw += ('&' if '?' in raw else '?') + 'connect_timeout=3'
    if 'options=' not in raw:
        raw += '&options=-c%20lock_timeout%3D3000'
    return raw


def _route_entry(state: dict) -> str:
    mode = state.get('mode')
    if mode == 'plan':
        return 'planner'
    if mode == 'evaluate':
        return 'evaluator_reason'
    if mode == 'summarize':
        return 'coach_memory'
    return 'interviewer_reason'


def _has_tool_calls(state: dict) -> bool:
    messages = state.get('messages') or []
    if not messages:
        return False
    return bool(getattr(messages[-1], 'tool_calls', None))


def _route_interviewer(state: dict) -> str:
    if state.get('should_finish') or state.get('next_question'):
        return END
    if _has_tool_calls(state):
        return 'interviewer_tools'
    return 'interviewer_finalize'


def _route_evaluator(state: dict) -> str:
    if _has_tool_calls(state):
        return 'evaluator_tools'
    return 'evaluator_finalize'


def build_interview_graph(toolbox: MCPToolbox, config, checkpointer=None, chat_model=None):
    """构建 Hybrid 多智能体面试图：宏观阶段路由 + 内部 Agent ⇄ ToolNode 真 ReAct 闭环。"""
    nodes = make_nodes(toolbox, config, chat_model=chat_model)
    interviewer_tool_node = ToolNode(nodes.pop('_interviewer_tools'))
    evaluator_tool_node = ToolNode(nodes.pop('_evaluator_tools'))

    builder = StateGraph(InterviewAgentState)
    for name, fn in nodes.items():
        builder.add_node(name, fn)
    builder.add_node('interviewer_tools', interviewer_tool_node)
    builder.add_node('evaluator_tools', evaluator_tool_node)

    builder.add_conditional_edges(
        START,
        _route_entry,
        {
            'planner': 'planner',
            'interviewer_reason': 'interviewer_reason',
            'evaluator_reason': 'evaluator_reason',
            'coach_memory': 'coach_memory',
        },
    )
    builder.add_edge('planner', END)

    # 前台面试官 ReAct 闭环：interviewer_reason ⇄ interviewer_tools -> interviewer_finalize -> END
    builder.add_conditional_edges(
        'interviewer_reason',
        _route_interviewer,
        {
            'interviewer_tools': 'interviewer_tools',
            'interviewer_finalize': 'interviewer_finalize',
            END: END,
        },
    )
    builder.add_edge('interviewer_tools', 'interviewer_reason')
    builder.add_edge('interviewer_finalize', END)

    # 后台评估员 ReAct 闭环：evaluator_reason ⇄ evaluator_tools -> evaluator_finalize -> END
    builder.add_conditional_edges(
        'evaluator_reason',
        _route_evaluator,
        {
            'evaluator_tools': 'evaluator_tools',
            'evaluator_finalize': 'evaluator_finalize',
        },
    )
    builder.add_edge('evaluator_tools', 'evaluator_reason')
    builder.add_edge('evaluator_finalize', END)

    builder.add_edge('coach_memory', END)
    return builder.compile(checkpointer=checkpointer or _memory_saver)


def ensure_checkpoint_setup(sessions) -> bool:
    """在应用启动时（无活跃请求事务）初始化 PostgresSaver 表结构，避免请求内 DDL 自死锁。"""
    pg_url = _postgres_url(sessions)
    if not pg_url or PostgresSaver is None or pg_url in _pg_disabled_urls:
        return False
    if pg_url in _pg_setup_urls:
        return True
    try:
        with PostgresSaver.from_conn_string(pg_url) as saver:
            saver.setup()
        _pg_setup_urls.add(pg_url)
        return True
    except Exception:
        _pg_disabled_urls.add(pg_url)
        return False


def _invoke_with_checkpoint(
    sessions,
    thread_id: str,
    toolbox: MCPToolbox,
    config,
    state_input: dict,
    chat_model=None,
) -> dict:
    pg_url = _postgres_url(sessions)
    thread_cfg = {'configurable': {'thread_id': str(thread_id)}}
    if pg_url and PostgresSaver is not None and pg_url not in _pg_disabled_urls:
        try:
            with PostgresSaver.from_conn_string(pg_url) as saver:
                if pg_url not in _pg_setup_urls:
                    saver.setup()
                    _pg_setup_urls.add(pg_url)
                graph = build_interview_graph(toolbox, config, checkpointer=saver, chat_model=chat_model)
                return graph.invoke(state_input, config=thread_cfg)
        except Exception:
            _pg_disabled_urls.add(pg_url)
    with nullcontext():
        graph = build_interview_graph(toolbox, config, checkpointer=_memory_saver, chat_model=chat_model)
        return graph.invoke(state_input, config=thread_cfg)


def prepare_fast(job: dict, resume: dict) -> dict:
    """毫秒级开局初始化：零模型调用立即返回固定首题与岗位 Skill 绑定，Planner 交由后台在自我介绍期间异步预热。"""
    family = infer_job_family(job)
    skill_id = resolve_skill_id(job, family)
    skill_meta = get_skill_meta(skill_id)
    first = {
        'action': 'ask',
        'question': '请做一个简短的自我介绍。',
        'module': v2.MODULES[0],
        'topic': '自我介绍',
        'indicator_ids': ['introduction'],
        'reference_answer': '',
        'reference_points': ['内容清晰度', '个人经历', '岗位相关性'],
        'anchors': list(v2.ANCHORS),
        'source': 'generated',
        'followup': False,
        'followup_count': 0,
        'probe_depth': 1,
    }
    return {
        'scoring_version': AGENT_VERSION,
        'prompt_version': 'interview-agent-v3-react',
        'job_family': family,
        'skill_id': skill_id,
        'skill_name': skill_meta['name'],
        'rubric': v2.rubric(),
        'plan': {'adaptations': [], 'focus': []},
        'focus_indicators': [],
        'company_brief': '',
        'project_cards': build_project_cards(resume),
        'question_snapshots': [first],
        'probe_depth': 1,
        'max_probe_depth': 3,
        'max_turns': 16,
        'next_probe_hint': '',
        'fact_check_notes': [],
        'agent_trace': [{'agent': 'prepare_fast', 'job_family': family, 'skill_id': skill_id, 'skill_name': skill_meta['name']}],
        'pending_plan': True,
    }


def prepare(sessions, owner_id: str, interview_id: str, job: dict, resume: dict, config) -> dict:
    """运行 Planner Agent，生成冻结量表、项目卡、历史弱项策略、岗位 Skill 与首题。"""
    toolbox = MCPToolbox(sessions, owner_id, resume.get('id', ''), job.get('id', ''))
    result = _invoke_with_checkpoint(
        sessions,
        f'{interview_id}:plan',
        toolbox,
        config,
        {
            'mode': 'plan',
            'interview_id': interview_id,
            'owner_id': owner_id,
            'resume_version_id': resume.get('id', ''),
            'job_id': job.get('id', ''),
            'job_snapshot': job,
            'resume_snapshot': resume,
            'turns': [],
            'messages': [],
            'tool_steps': 0,
            'agent_trace': [],
        },
    )
    return {
        'scoring_version': AGENT_VERSION,
        'prompt_version': 'interview-agent-v3-react',
        'job_family': result['job_family'],
        'skill_id': result.get('skill_id') or resolve_skill_id(job, result['job_family']),
        'skill_name': result.get('skill_name') or get_skill_meta(resolve_skill_id(job, result['job_family']))['name'],
        'rubric': result['rubric'],
        'plan': result['plan'],
        'focus_indicators': result.get('focus_indicators', []),
        'company_brief': result.get('company_brief', ''),
        'project_cards': result.get('project_cards', []),
        'question_snapshots': result['question_snapshots'],
        'probe_depth': result.get('probe_depth', 1),
        'max_probe_depth': result.get('max_probe_depth', 3),
        'max_turns': result.get('max_turns', 16),
        'next_probe_hint': '',
        'fact_check_notes': [],
        'agent_trace': result.get('agent_trace', []),
        'pending_plan': False,
    }


def ask(sessions, owner_id: str, record: dict, config, chat_model=None) -> dict:
    """运行 Interviewer ReAct 闭环（最多 2 步内部工具调用），返回下一题或自然结束指令。"""
    toolbox = MCPToolbox(sessions, owner_id, record.get('resume_version_id', ''), record.get('job_id', ''))
    turn_idx = len(record.get('turns', []))
    result = _invoke_with_checkpoint(
        sessions,
        f"{record['id']}:ask:{turn_idx}",
        toolbox,
        config,
        {
            'mode': 'ask',
            'interview_id': record['id'],
            'owner_id': owner_id,
            'resume_version_id': record.get('resume_version_id', ''),
            'job_id': record.get('job_id', ''),
            'job_family': record.get('job_family', 'general'),
            'skill_id': record.get('skill_id') or resolve_skill_id(record['job_snapshot'], record.get('job_family')),
            'skill_name': record.get('skill_name', ''),
            'job_snapshot': record['job_snapshot'],
            'resume_snapshot': record['resume_snapshot'],
            'rubric': record['rubric'],
            'focus_indicators': record.get('focus_indicators', []),
            'project_cards': record.get('project_cards', []),
            'turns': record.get('turns', []),
            'question_snapshots': record.get('question_snapshots', []),
            'current_module': (record.get('modules') or ['自我介绍与求职动机'])[-1],
            'current_topic': (record.get('topics') or ['自我介绍'])[-1],
            'current_project_id': record.get('current_project_id'),
            'probe_depth': record.get('probe_depth', 1),
            'max_probe_depth': record.get('max_probe_depth', 3),
            'max_turns': record.get('max_turns', 16),
            'next_probe_hint': record.get('next_probe_hint', ''),
            'messages': [],
            'tool_steps': 0,
            'max_tool_steps': 2,
            'agent_trace': record.get('agent_trace', []),
        },
        chat_model=chat_model,
    )
    return {
        'question': result.get('next_question') or {'action': 'finish'},
        'probe_depth': result.get('probe_depth', 1),
        'current_project_id': result.get('current_project_id'),
        'next_probe_hint': result.get('next_probe_hint', ''),
        'agent_trace': result.get('agent_trace', []),
    }


def evaluate_turn(sessions, owner_id: str, record: dict, turn_index: int, config, chat_model=None) -> dict:
    """运行 Evaluator ReAct 闭环（最多 3 步核验工具调用），返回评分、追问线索与核验笔记。"""
    toolbox = MCPToolbox(sessions, owner_id, record.get('resume_version_id', ''), record.get('job_id', ''))
    result = _invoke_with_checkpoint(
        sessions,
        f"{record['id']}:eval:{turn_index}",
        toolbox,
        config,
        {
            'mode': 'evaluate',
            'interview_id': record['id'],
            'owner_id': owner_id,
            'resume_version_id': record.get('resume_version_id', ''),
            'job_id': record.get('job_id', ''),
            'job_family': record.get('job_family', 'general'),
            'skill_id': record.get('skill_id') or resolve_skill_id(record['job_snapshot'], record.get('job_family')),
            'skill_name': record.get('skill_name', ''),
            'job_snapshot': record['job_snapshot'],
            'resume_snapshot': record['resume_snapshot'],
            'rubric': record['rubric'],
            'turns': record.get('turns', []),
            'question_snapshots': record.get('question_snapshots', []),
            'target_turn_index': turn_index,
            'fact_check_notes': record.get('fact_check_notes', []),
            'messages': [],
            'tool_steps': 0,
            'max_tool_steps': 3,
            'agent_trace': record.get('agent_trace', []),
        },
        chat_model=chat_model,
    )
    return {
        'feedback': result.get('turn_assessment') or {'scores': [], 'suggestion': ''},
        'next_probe_hint': result.get('next_probe_hint', ''),
        'fact_check_notes': result.get('fact_check_notes', []),
        'agent_trace': result.get('agent_trace', []),
    }


def summarize_and_remember(sessions, owner_id: str, record: dict, config) -> dict:
    """运行 Coach & Memory Agent（最终 18 项评分、复盘报告与跨场弱项记忆沉淀）。"""
    toolbox = MCPToolbox(sessions, owner_id, record.get('resume_version_id', ''), record.get('job_id', ''))
    result = _invoke_with_checkpoint(
        sessions,
        f"{record['id']}:summary",
        toolbox,
        config,
        {
            'mode': 'summarize',
            'interview_id': record['id'],
            'owner_id': owner_id,
            'resume_version_id': record.get('resume_version_id', ''),
            'job_id': record.get('job_id', ''),
            'job_family': record.get('job_family', 'general'),
            'skill_id': record.get('skill_id') or resolve_skill_id(record['job_snapshot'], record.get('job_family')),
            'skill_name': record.get('skill_name', ''),
            'job_snapshot': record['job_snapshot'],
            'resume_snapshot': record['resume_snapshot'],
            'rubric': record['rubric'],
            'turns': record.get('turns', []),
            'question_snapshots': record.get('question_snapshots', []),
            'final_assessment': record.get('final_assessment'),
            'fact_check_notes': record.get('fact_check_notes', []),
            'messages': [],
            'tool_steps': 0,
            'agent_trace': record.get('agent_trace', []),
        },
    )
    return {
        'final_assessment': result.get('final_assessment'),
        'summary': {**(result.get('summary') or {}), 'early_end': record.get('early_end', False)},
        'agent_trace': result.get('agent_trace', []),
    }
