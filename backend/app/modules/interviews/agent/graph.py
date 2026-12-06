"""LangGraph StateGraph assembly with PostgresSaver / MemorySaver checkpointing."""
import os
from contextlib import nullcontext

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph

from app.mcp.client import MCPToolbox
from app.modules.interviews.agent.nodes import make_nodes
from app.modules.interviews.agent.state import AGENT_VERSION, InterviewAgentState

try:
    from langgraph.checkpoint.postgres import PostgresSaver
except Exception:  # pragma: no cover - optional dependency fallback
    PostgresSaver = None

_memory_saver = MemorySaver()


def _postgres_url(sessions) -> str | None:
    bind = sessions.kw.get('bind') if hasattr(sessions, 'kw') else None
    if bind is None or bind.dialect.name != 'postgresql':
        return None
    raw = os.getenv('DATABASE_URL', '').strip()
    if raw.startswith('postgresql+psycopg://'):
        return 'postgresql://' + raw[len('postgresql+psycopg://'):]
    if raw.startswith('postgresql://'):
        return raw
    return None


def _route_entry(state: dict) -> str:
    mode = state.get('mode')
    if mode == 'plan':
        return 'planner'
    if mode == 'evaluate':
        return 'evaluator'
    if mode == 'summarize':
        return 'coach_memory'
    return 'interviewer_decide'


def _route_after_decide(state: dict) -> str:
    if state.get('should_finish'):
        return END
    if state.get('pending_tool_call'):
        return 'tool_dispatch'
    return 'interviewer_ask'


def build_interview_graph(toolbox: MCPToolbox, config, checkpointer=None):
    """构建并编译多智能体面试 StateGraph。"""
    nodes = make_nodes(toolbox, config)
    builder = StateGraph(InterviewAgentState)
    for name, fn in nodes.items():
        builder.add_node(name, fn)

    builder.add_conditional_edges(
        START,
        _route_entry,
        {
            'planner': 'planner',
            'interviewer_decide': 'interviewer_decide',
            'evaluator': 'evaluator',
            'coach_memory': 'coach_memory',
        },
    )
    builder.add_edge('planner', END)
    builder.add_conditional_edges(
        'interviewer_decide',
        _route_after_decide,
        {
            'tool_dispatch': 'tool_dispatch',
            'interviewer_ask': 'interviewer_ask',
            END: END,
        },
    )
    builder.add_edge('tool_dispatch', 'interviewer_ask')
    builder.add_edge('interviewer_ask', END)
    builder.add_edge('evaluator', END)
    builder.add_edge('coach_memory', END)
    return builder.compile(checkpointer=checkpointer or _memory_saver)


def _invoke_with_checkpoint(sessions, interview_id: str, toolbox: MCPToolbox, config, state_input: dict) -> dict:
    pg_url = _postgres_url(sessions)
    thread_cfg = {'configurable': {'thread_id': str(interview_id)}}
    if pg_url and PostgresSaver is not None:
        try:
            with PostgresSaver.from_conn_string(pg_url) as saver:
                saver.setup()
                graph = build_interview_graph(toolbox, config, checkpointer=saver)
                return graph.invoke(state_input, config=thread_cfg)
        except Exception:
            pass
    with nullcontext():
        graph = build_interview_graph(toolbox, config, checkpointer=_memory_saver)
        return graph.invoke(state_input, config=thread_cfg)


def prepare(sessions, owner_id: str, interview_id: str, job: dict, resume: dict, config) -> dict:
    """运行 Planner Agent，生成冻结量表、项目卡、历史弱项策略与首题。"""
    toolbox = MCPToolbox(sessions, owner_id, resume.get('id', ''), job.get('id', ''))
    result = _invoke_with_checkpoint(
        sessions,
        interview_id,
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
            'agent_trace': [],
        },
    )
    return {
        'scoring_version': AGENT_VERSION,
        'prompt_version': 'interview-agent-v3',
        'job_family': result['job_family'],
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
    }


def ask(sessions, owner_id: str, record: dict, config) -> dict:
    """运行 Interviewer Agent（含内部 MCP 工具路由），返回下一题或自然结束指令。"""
    toolbox = MCPToolbox(sessions, owner_id, record.get('resume_version_id', ''), record.get('job_id', ''))
    result = _invoke_with_checkpoint(
        sessions,
        record['id'],
        toolbox,
        config,
        {
            'mode': 'ask',
            'interview_id': record['id'],
            'owner_id': owner_id,
            'resume_version_id': record.get('resume_version_id', ''),
            'job_id': record.get('job_id', ''),
            'job_family': record.get('job_family', 'general'),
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
            'agent_trace': record.get('agent_trace', []),
        },
    )
    return {
        'question': result.get('next_question') or {'action': 'finish'},
        'probe_depth': result.get('probe_depth', 1),
        'current_project_id': result.get('current_project_id'),
        'next_probe_hint': result.get('next_probe_hint', ''),
        'agent_trace': result.get('agent_trace', []),
    }


def evaluate_turn(sessions, owner_id: str, record: dict, turn_index: int, config) -> dict:
    """运行 Evaluator Agent（后台异步评分、证据核验与生成追问线索）。"""
    toolbox = MCPToolbox(sessions, owner_id, record.get('resume_version_id', ''), record.get('job_id', ''))
    result = _invoke_with_checkpoint(
        sessions,
        record['id'],
        toolbox,
        config,
        {
            'mode': 'evaluate',
            'interview_id': record['id'],
            'owner_id': owner_id,
            'resume_version_id': record.get('resume_version_id', ''),
            'job_id': record.get('job_id', ''),
            'job_snapshot': record['job_snapshot'],
            'resume_snapshot': record['resume_snapshot'],
            'rubric': record['rubric'],
            'turns': record.get('turns', []),
            'question_snapshots': record.get('question_snapshots', []),
            'target_turn_index': turn_index,
            'fact_check_notes': record.get('fact_check_notes', []),
            'agent_trace': record.get('agent_trace', []),
        },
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
        record['id'],
        toolbox,
        config,
        {
            'mode': 'summarize',
            'interview_id': record['id'],
            'owner_id': owner_id,
            'resume_version_id': record.get('resume_version_id', ''),
            'job_id': record.get('job_id', ''),
            'job_family': record.get('job_family', 'general'),
            'job_snapshot': record['job_snapshot'],
            'resume_snapshot': record['resume_snapshot'],
            'rubric': record['rubric'],
            'turns': record.get('turns', []),
            'question_snapshots': record.get('question_snapshots', []),
            'final_assessment': record.get('final_assessment'),
            'fact_check_notes': record.get('fact_check_notes', []),
            'agent_trace': record.get('agent_trace', []),
        },
    )
    return {
        'final_assessment': result.get('final_assessment'),
        'summary': {**(result.get('summary') or {}), 'early_end': record.get('early_end', False)},
        'agent_trace': result.get('agent_trace', []),
    }
