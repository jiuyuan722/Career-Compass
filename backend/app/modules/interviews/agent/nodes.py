"""Collaborative LangGraph ReAct + structured-finalization nodes for interview agents."""
import json
import time

from typing import Literal

from fastapi import HTTPException
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field

from app.integrations import llm
from app.mcp.client import MCPToolbox
from app.mcp.tools import infer_job_family
from app.modules.interviews import adaptive as legacy
from app.modules.interviews import engine as v2
from app.modules.interviews.agent.model import build_chat_model
from app.modules.interviews.agent.prompts import (
    COACH_PROMPT,
    EVALUATOR_PROMPT,
    EVALUATOR_REACT_PROMPT,
    INTERVIEWER_ASK_PROMPT,
    INTERVIEWER_DECIDE_PROMPT,
    PLANNER_PROMPT,
)
from app.modules.interviews.agent.skills_loader import get_skill_meta, get_skill_section, resolve_skill_id
from app.modules.interviews.agent.state import AGENT_VERSION, PROBE_LEVELS, build_project_cards


class AgentEvaluation(BaseModel):
    scores: list[v2.IndicatorScore] = Field(default_factory=list, max_length=18)
    suggestion: str = Field(default='', max_length=1000)
    next_probe_hint: str = Field(default='', max_length=400)


class AgentCoachReview(BaseModel):
    strengths: list[str] = Field(default_factory=list, max_length=3)
    improvements: list[str] = Field(default_factory=list, max_length=3)
    suggestions: list[str] = Field(default_factory=list, max_length=3)
    recurring_issues: list[str] = Field(default_factory=list, max_length=4)


class FastQuestionArgs(BaseModel):
    action: Literal['ask', 'finish'] = 'ask'
    question: str = Field(default='', max_length=500, description='简洁自然的口语化中文问题，不带括号提示')
    module: str = Field(default=v2.MODULES[1], max_length=80)
    topic: str = Field(default='', max_length=120)
    indicator_ids: list[str] = Field(default_factory=list, max_length=5)
    followup: bool = False


def _make_emit_question_tool() -> StructuredTool:
    return StructuredTool.from_function(
        func=lambda **kwargs: 'ok',
        name='emit_question',
        description='信息充足时一步输出最终面试问题（或结束面试），省去额外推理往返；无需填写冗长参考答案与锚点。',
        args_schema=FastQuestionArgs,
    )


def _build_fast_question(args: dict, state: dict, observations: list[dict]) -> dict | None:
    """校验 emit_question 参数并自动补齐默认锚点/题库参考答案，实现前台轻量化直出。"""
    try:
        parsed = FastQuestionArgs.model_validate(args or {})
    except Exception:
        return None
    turns = state.get('turns') or []
    if parsed.action == 'finish':
        return {'action': 'finish'} if len(turns) >= 4 else None
    if not parsed.question.strip() or not parsed.topic.strip():
        return None

    rubric = state.get('rubric') or v2.rubric()
    valid_ids = {i['id'] for i in rubric}
    covered = _covered_indicator_ids(state)
    remaining = [i for i in rubric if i['id'] not in covered]
    clean_ids = [ind for ind in parsed.indicator_ids if ind in valid_ids]
    if not clean_ids:
        clean_ids = [remaining[0]['id']] if remaining else ['knowledge']

    module = parsed.module if parsed.module in v2.MODULES else state.get('current_module', v2.MODULES[1])
    current_depth = int(state.get('probe_depth') or 1)
    max_depth = int(state.get('max_probe_depth') or 3)
    next_depth = current_depth + 1 if (parsed.followup and current_depth < max_depth) else 1

    # 若之前查过题库，自动复用首条匹配题库的参考答案与锚点；否则用默认 5 档锚点（零额外 Token 耗时）
    bank_hit = None
    for obs in observations:
        if obs['tool'] == 'search_question_bank':
            try:
                loaded = json.loads(obs['content'])
                if isinstance(loaded, list) and loaded and isinstance(loaded[0], dict):
                    bank_hit = loaded[0]
                    break
            except Exception:
                pass

    anchors = list(bank_hit.get('anchors') or []) if bank_hit else []
    if len(anchors) != 5:
        anchors = list(v2.ANCHORS)
    return {
        'action': 'ask',
        'question': legacy.question_text(parsed.question),
        'module': module,
        'topic': parsed.topic.strip(),
        'indicator_ids': clean_ids[:5],
        'reference_answer': str(bank_hit.get('reference_answer') or '')[:1200] if bank_hit else '',
        'reference_points': list(bank_hit.get('reference_points') or [])[:10] if bank_hit else [],
        'anchors': anchors,
        'source': 'bank' if bank_hit else 'generated',
        'followup': bool(parsed.followup or next_depth > 1),
        'followup_count': max(0, next_depth - 1),
        'probe_depth': next_depth,
        'project_id': state.get('current_project_id'),
    }


def _append_trace(state: dict, entry: dict) -> list[dict]:
    traces = list(state.get('agent_trace') or [])
    traces.append(entry)
    return traces[-60:]


def _covered_indicator_ids(state: dict) -> set[str]:
    covered: set[str] = set()
    for turn in state.get('turns') or []:
        if turn.get('assessment_status') == 'done':
            for item in (turn.get('feedback') or {}).get('scores', []):
                covered.add(item['indicator_id'])
    return covered


def _extract_observations(messages: list) -> list[dict]:
    """从 ReAct 消息流中提取每一步工具观测结果（ToolMessage）。"""
    observations: list[dict] = []
    for msg in messages or []:
        if isinstance(msg, ToolMessage):
            content = msg.content if isinstance(msg.content, str) else json.dumps(msg.content, ensure_ascii=False)
            observations.append({
                'tool': getattr(msg, 'name', '') or 'tool',
                'content': content[:2000],
            })
    return observations


def _latest_ai_thought(messages: list) -> str:
    for msg in reversed(messages or []):
        if isinstance(msg, AIMessage) and not getattr(msg, 'tool_calls', None):
            return str(msg.content or '')[:1000]
    return ''


def make_nodes(toolbox: MCPToolbox, config, chat_model=None):
    """绑定当前场次的 MCP 工具箱、模型配置与 LangChain ChatModel，构造 ReAct 节点。"""
    interviewer_tools = toolbox.as_langchain_tools('interviewer')
    interviewer_bound_tools = [*interviewer_tools, _make_emit_question_tool()]
    evaluator_tools = toolbox.as_langchain_tools('evaluator')

    def _get_bound_model(tools):
        model = chat_model if chat_model is not None else build_chat_model(config)
        return model.bind_tools(tools)

    def planner_node(state: dict) -> dict:
        started = time.monotonic()
        job = state['job_snapshot']
        resume = state['resume_snapshot']
        family = infer_job_family(job)
        skill_id = state.get('skill_id') or resolve_skill_id(job, family)
        skill_meta = get_skill_meta(skill_id)
        skill_name = skill_meta['name']
        memory = toolbox.get_candidate_memory(family)
        gaps_info = toolbox.get_job_matching_gaps()
        project_cards = build_project_cards(resume)

        company = str(job.get('company') or '').strip()
        title = str(job.get('title') or '').strip()
        company_brief = ''
        if company or title:
            company_brief = toolbox.call_external('web_search', f'{company} {title} 主营业务 面试考察重点'.strip())

        items = v2.rubric()
        plan = llm.generate(
            v2.InterviewPlan,
            PLANNER_PROMPT,
            {
                **legacy.context(job, resume),
                'indicators': items,
                'candidate_memory': memory,
                'job_gaps': gaps_info.get('gaps', []),
                'company_brief': company_brief[:1200],
                'role_skill': {'id': skill_id, 'name': skill_name, 'focus_guide': get_skill_section(skill_id, 'interviewer')},
            },
            config,
        )
        valid_ids = {i['id'] for i in items}
        descriptions = {}
        for item in plan.adaptations:
            if item.id in valid_ids and item.id not in descriptions:
                descriptions[item.id] = item.description
        for item in items:
            item['description'] = descriptions.get(item['id'], item['label'])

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
        trace = {
            'agent': 'planner',
            'action': 'plan',
            'job_family': family,
            'skill_id': skill_id,
            'memory_sessions': memory.get('session_count', 0),
            'gaps_count': len(gaps_info.get('gaps', [])),
            'company_brief_used': bool(company_brief),
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
            'tool_calls': list(toolbox.traces),
        }
        return {
            'job_family': family,
            'skill_id': skill_id,
            'skill_name': skill_name,
            'rubric': items,
            'plan': plan.model_dump(),
            'focus_indicators': list(plan.focus),
            'company_brief': company_brief[:1200],
            'job_gaps': gaps_info.get('gaps', []),
            'candidate_memory': memory,
            'project_cards': project_cards,
            'question_snapshots': [first],
            'current_module': v2.MODULES[0],
            'current_topic': '自我介绍',
            'probe_depth': 1,
            'max_probe_depth': 3,
            'max_turns': 16,
            'agent_trace': _append_trace(state, trace),
        }

    def interviewer_reason_node(state: dict) -> dict:
        """ReAct 思考节点：使用 ChatOpenAI.bind_tools 自主决策工具调用，并在 ToolNode 返回后持续反思。"""
        started = time.monotonic()
        turns = state.get('turns') or []
        rubric = state.get('rubric') or v2.rubric()
        covered = _covered_indicator_ids(state)
        remaining_ids = [i['id'] for i in rubric if i['id'] not in covered]
        max_turns = int(state.get('max_turns') or 16)
        current_steps = int(state.get('tool_steps') or 0)
        max_steps = int(state.get('max_tool_steps') or 2)

        if not remaining_ids or len(turns) >= max_turns:
            trace = {
                'agent': 'interviewer_reason',
                'action': 'finish',
                'step': current_steps,
                'rationale': '核心指标已覆盖或达到最大轮次上限',
                'duration_ms': round((time.monotonic() - started) * 1000, 1),
            }
            return {
                'should_finish': True,
                'next_question': {'action': 'finish'},
                'agent_trace': _append_trace(state, trace),
            }

        existing = list(state.get('messages') or [])
        if not existing:
            skill_id = state.get('skill_id') or resolve_skill_id(state.get('job_snapshot'), state.get('job_family'))
            skill_guide = get_skill_section(skill_id, 'interviewer')
            context_payload = {
                'job_title': state['job_snapshot'].get('title', ''),
                'role_skill_guide': skill_guide,
                'remaining_indicators': [i for i in rubric if i['id'] in remaining_ids][:8],
                'focus_indicators': state.get('focus_indicators', []),
                'project_cards': state.get('project_cards', []),
                'current_module': state.get('current_module', v2.MODULES[0]),
                'current_topic': state.get('current_topic', ''),
                'current_project_id': state.get('current_project_id'),
                'probe_depth': int(state.get('probe_depth') or 1),
                'max_probe_depth': int(state.get('max_probe_depth') or 3),
                'probe_level_guide': PROBE_LEVELS,
                'next_probe_hint': state.get('next_probe_hint', ''),
                'recent_turns': [
                    {'module': t.get('module'), 'topic': t.get('topic'), 'question': t.get('question'), 'answer': t.get('answer', '')[:600]}
                    for t in turns[-3:]
                ],
                'turn_count': len(turns),
                'max_turns': max_turns,
            }
            seed_messages = [
                SystemMessage(content=INTERVIEWER_DECIDE_PROMPT),
                HumanMessage(content=json.dumps(context_payload, ensure_ascii=False)),
            ]
        else:
            seed_messages = []

        prompt_messages = seed_messages + existing
        try:
            response = _get_bound_model(interviewer_bound_tools).invoke(prompt_messages)
        except Exception as exc:
            response = AIMessage(content=f'工具决策降级直接出题（{type(exc).__name__}）')

        tool_calls = list(getattr(response, 'tool_calls', None) or [])
        emit_call = next((tc for tc in tool_calls if tc.get('name') == 'emit_question'), None)
        if emit_call is not None:
            observations = _extract_observations(existing)
            fast_q = _build_fast_question(emit_call.get('args'), state, observations)
            if fast_q is not None:
                trace = {
                    'agent': 'interviewer_reason',
                    'step': current_steps + 1,
                    'action': fast_q['action'],
                    'fast_emit': True,
                    'tool_calls': ['emit_question'],
                    'duration_ms': round((time.monotonic() - started) * 1000, 1),
                    'mcp_calls': list(toolbox.traces),
                }
                if fast_q['action'] == 'finish':
                    return {
                        'should_finish': True,
                        'next_question': fast_q,
                        'messages': [*seed_messages, AIMessage(content='finish')],
                        'agent_trace': _append_trace(state, trace),
                    }
                return {
                    'should_finish': False,
                    'next_question': fast_q,
                    'current_module': fast_q['module'],
                    'current_topic': fast_q['topic'],
                    'probe_depth': fast_q['probe_depth'],
                    'next_probe_hint': '',
                    'messages': [*seed_messages, AIMessage(content=fast_q['question'])],
                    'agent_trace': _append_trace(state, trace),
                }
            # emit_question 参数校验未通过则剥离并走 finalize 兜底
            response = AIMessage(content=str(response.content or '快路径出题参数不完整，转结构化收口。'))
            tool_calls = []

        reached_limit = current_steps >= max_steps
        if reached_limit and tool_calls:
            # 超过步数预算时剥离多余工具调用，强制进入 Finalize 收口
            response = AIMessage(content=str(response.content or '已达到本轮工具步数上限，基于已有信息收口出题。'))
            tool_calls = []

        next_steps = current_steps + (1 if tool_calls else 0)
        trace = {
            'agent': 'interviewer_reason',
            'step': current_steps + 1,
            'tool_calls': [tc.get('name') for tc in tool_calls],
            'reached_budget': reached_limit,
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
        }
        return {
            'should_finish': False,
            'messages': [*seed_messages, response],
            'tool_steps': next_steps,
            'agent_trace': _append_trace(state, trace),
        }

    def interviewer_finalize_node(state: dict) -> dict:
        """基于完整 ReAct 工具观测结果（ToolMessages）与推理总结，生成严格结构化面试问题。"""
        started = time.monotonic()
        rubric = state.get('rubric') or v2.rubric()
        covered = _covered_indicator_ids(state)
        remaining = [i for i in rubric if i['id'] not in covered]
        valid_ids = {i['id'] for i in rubric}
        current_depth = int(state.get('probe_depth') or 1)
        max_depth = int(state.get('max_probe_depth') or 3)
        turns = state.get('turns') or []
        observations = _extract_observations(state.get('messages') or [])
        thought = _latest_ai_thought(state.get('messages') or [])

        feedback = ''
        question_obj = None
        for attempt in range(3):
            try:
                candidate = llm.generate(
                    v2.Question,
                    INTERVIEWER_ASK_PROMPT,
                    {
                        'job': {'title': state['job_snapshot'].get('title', ''), 'company': state['job_snapshot'].get('company', '')},
                        'target_module': state.get('current_module', v2.MODULES[1]),
                        'probe_depth': current_depth,
                        'max_probe_depth': max_depth,
                        'probe_level_desc': PROBE_LEVELS.get(current_depth, PROBE_LEVELS[1]),
                        'next_probe_hint': state.get('next_probe_hint', ''),
                        'project_cards': state.get('project_cards', []),
                        'current_project_id': state.get('current_project_id'),
                        'remaining_indicators': remaining[:8],
                        'react_thought': thought,
                        'tool_observations': observations,
                        'recent_turns': [
                            {'module': t.get('module'), 'topic': t.get('topic'), 'question': t.get('question'), 'answer': t.get('answer', '')[:600]}
                            for t in turns[-4:]
                        ],
                        'validation_feedback': feedback,
                    },
                    config,
                )
                if candidate.action == 'finish' and len(turns) >= 4:
                    return {'should_finish': True, 'next_question': {'action': 'finish'}}
                if not candidate.question.strip() or not candidate.topic.strip():
                    raise HTTPException(502, '问题和主题不能为空。')
                clean_ids = [ind for ind in candidate.indicator_ids if ind in valid_ids]
                if not clean_ids:
                    clean_ids = [remaining[0]['id']] if remaining else ['knowledge']
                anchors = list(candidate.anchors) if len(candidate.anchors) == 5 else list(v2.ANCHORS)
                module = candidate.module if candidate.module in v2.MODULES else state.get('current_module', v2.MODULES[1])

                # 三层追问递进与上限防死循环
                if candidate.followup and current_depth < max_depth:
                    next_depth = current_depth + 1
                else:
                    next_depth = 1

                used_bank = any(
                    obs['tool'] == 'search_question_bank' and obs['content'].strip() not in {'', '[]'}
                    for obs in observations
                )
                question_obj = {
                    'action': 'ask',
                    'question': legacy.question_text(candidate.question),
                    'module': module,
                    'topic': candidate.topic.strip(),
                    'indicator_ids': clean_ids[:5],
                    'reference_answer': candidate.reference_answer.strip(),
                    'reference_points': list(candidate.reference_points)[:10],
                    'anchors': anchors,
                    'source': 'bank' if used_bank else 'generated',
                    'followup': bool(candidate.followup or next_depth > 1),
                    'followup_count': max(0, next_depth - 1),
                    'probe_depth': next_depth,
                    'project_id': state.get('current_project_id'),
                }
                break
            except (llm.ModelError, HTTPException) as exc:
                if attempt == 2:
                    raise
                feedback = str(getattr(exc, 'detail', exc))

        trace = {
            'agent': 'interviewer_finalize',
            'action': 'ask',
            'module': question_obj['module'],
            'topic': question_obj['topic'],
            'probe_depth': question_obj['probe_depth'],
            'react_tool_steps': int(state.get('tool_steps') or 0),
            'observations_count': len(observations),
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
            'tool_calls': list(toolbox.traces),
        }
        return {
            'next_question': question_obj,
            'current_module': question_obj['module'],
            'current_topic': question_obj['topic'],
            'probe_depth': question_obj['probe_depth'],
            'next_probe_hint': '',
            'agent_trace': _append_trace(state, trace),
        }

    def evaluator_reason_node(state: dict) -> dict:
        """后台评估督导 ReAct 思考节点：自主调用简历核对与外部文档/搜索 MCP 做事实核验。"""
        started = time.monotonic()
        index = int(state.get('target_turn_index', 0))
        turns = state.get('turns') or []
        snapshots = state.get('question_snapshots') or []
        turn = turns[index]
        if turn.get('kind') == 'reverse':
            return {
                'turn_assessment': {'scores': [], 'suggestion': ''},
                'next_probe_hint': '',
            }

        current_steps = int(state.get('tool_steps') or 0)
        max_steps = int(state.get('max_tool_steps') or 3)
        existing = list(state.get('messages') or [])
        if not existing:
            seed_messages = [
                SystemMessage(content=EVALUATOR_REACT_PROMPT),
                HumanMessage(content=json.dumps({
                    'job_title': state['job_snapshot'].get('title', ''),
                    'question': turn['question'],
                    'answer': turn['answer'],
                    'indicators': snapshots[index].get('indicator_ids', []),
                }, ensure_ascii=False)),
            ]
        else:
            seed_messages = []

        try:
            response = _get_bound_model(evaluator_tools).invoke(seed_messages + existing)
        except Exception as exc:
            response = AIMessage(content=f'评估核验降级直接评分（{type(exc).__name__}）')

        tool_calls = list(getattr(response, 'tool_calls', None) or [])
        reached_limit = current_steps >= max_steps
        if reached_limit and tool_calls:
            response = AIMessage(content=str(response.content or '已达到评估工具步数上限，直接进入评分。'))
            tool_calls = []

        trace = {
            'agent': 'evaluator_reason',
            'step': current_steps + 1,
            'tool_calls': [tc.get('name') for tc in tool_calls],
            'reached_budget': reached_limit,
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
        }
        return {
            'messages': [*seed_messages, response],
            'tool_steps': current_steps + (1 if tool_calls else 0),
            'agent_trace': _append_trace(state, trace),
        }

    def evaluator_finalize_node(state: dict) -> dict:
        """消费 ReAct 事实核验结果，按 18 项指标严格打分并执行原文证据硬校验。"""
        started = time.monotonic()
        index = int(state.get('target_turn_index', 0))
        turns = state.get('turns') or []
        snapshots = state.get('question_snapshots') or []
        turn = turns[index]
        snapshot = snapshots[index]
        if turn.get('kind') == 'reverse':
            return {'turn_assessment': {'scores': [], 'suggestion': ''}, 'next_probe_hint': ''}

        observations = _extract_observations(state.get('messages') or [])
        thought = _latest_ai_thought(state.get('messages') or [])
        allowed_ids = set(snapshot.get('indicator_ids') or [])
        feedback = ''
        eval_result = None
        for attempt in range(3):
            try:
                candidate = llm.generate(
                    AgentEvaluation,
                    EVALUATOR_PROMPT,
                    {
                        'job': {'title': state['job_snapshot'].get('title', ''), 'description': state['job_snapshot'].get('description', '')[:4000]},
                        'question_snapshot': snapshot,
                        'turn': {'id': turn['id'], 'question': turn['question'], 'answer': turn['answer']},
                        'allowed_indicators': [i for i in (state.get('rubric') or []) if i['id'] in allowed_ids],
                        'role_rubric_guide': get_skill_section(
                            state.get('skill_id') or resolve_skill_id(state.get('job_snapshot'), state.get('job_family')),
                            'evaluator',
                        ),
                        'react_thought': thought,
                        'fact_check_observations': observations,
                        'validation_feedback': feedback,
                    },
                    config,
                )
                seen_ids = set()
                validated_scores = []
                for score in candidate.scores:
                    if score.indicator_id not in allowed_ids or score.indicator_id in seen_ids:
                        raise HTTPException(502, '评分指标不在本题范围内或重复。')
                    seen_ids.add(score.indicator_id)
                    quotes = set()
                    for ev in score.evidence:
                        if ev.turn_id != turn['id'] or ev.quote not in turn['answer'] or ev.quote in quotes:
                            raise HTTPException(502, '评分证据必须引用当前回答连续原文。')
                        quotes.add(ev.quote)
                    validated_scores.append(score.model_dump())
                eval_result = {
                    'scores': validated_scores,
                    'suggestion': candidate.suggestion.strip(),
                    'next_probe_hint': candidate.next_probe_hint.strip(),
                }
                break
            except (llm.ModelError, HTTPException) as exc:
                if attempt == 2:
                    raise
                feedback = str(getattr(exc, 'detail', exc))

        fact_notes = list(state.get('fact_check_notes') or [])
        for obs in observations:
            if obs['tool'] in {'search_tech_docs', 'search_web_knowledge'}:
                fact_notes.append({
                    'turn_id': turn['id'],
                    'tool': obs['tool'],
                    'reference': obs['content'][:600],
                })

        trace = {
            'agent': 'evaluator_finalize',
            'turn_index': index,
            'scored_indicators': [s['indicator_id'] for s in eval_result['scores']],
            'has_probe_hint': bool(eval_result['next_probe_hint']),
            'react_tool_steps': int(state.get('tool_steps') or 0),
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
            'tool_calls': list(toolbox.traces),
        }
        return {
            'turn_assessment': {
                'scores': eval_result['scores'],
                'suggestion': eval_result['suggestion'],
            },
            'next_probe_hint': eval_result['next_probe_hint'],
            'fact_check_notes': fact_notes[-10:],
            'agent_trace': _append_trace(state, trace),
        }

    def coach_memory_node(state: dict) -> dict:
        started = time.monotonic()
        record_view = {
            'job_snapshot': state['job_snapshot'],
            'resume_snapshot': state['resume_snapshot'],
            'rubric': state['rubric'],
            'question_snapshots': state['question_snapshots'],
            'turns': state['turns'],
            'scoring_version': AGENT_VERSION,
        }
        final_scores = state.get('final_assessment') or v2.final_assessment(record_view, config)
        evidence_turns = [t for t in state['turns'] if t.get('kind') != 'reverse']
        if not evidence_turns:
            summary_data = {**final_scores, 'strengths': [], 'improvements': [], 'suggestions': []}
            return {'final_assessment': final_scores, 'summary': summary_data}

        weakest = sorted(
            [i for i in final_scores.get('indicators', []) if i.get('raw_score') is not None],
            key=lambda x: x['raw_score'],
        )[:2]
        study_refs = ''
        if weakest:
            query = f"{state['job_snapshot'].get('title', '')} {' '.join(i['label'] for i in weakest)} 面试提升要点"
            study_refs = toolbox.call_external('web_search', query)

        coach = llm.generate(
            AgentCoachReview,
            COACH_PROMPT,
            {
                'job': state['job_snapshot'],
                'turns': evidence_turns,
                'assessment': final_scores,
                'fact_check_notes': state.get('fact_check_notes', []),
                'study_references': study_refs[:1000],
                'role_coach_guide': get_skill_section(
                    state.get('skill_id') or resolve_skill_id(state.get('job_snapshot'), state.get('job_family')),
                    'coach',
                ),
            },
            config,
        )
        family = state.get('job_family') or infer_job_family(state['job_snapshot'])
        toolbox.save_candidate_memory(
            job_family=family,
            indicator_scores=final_scores.get('indicators', []),
            recurring_issues=coach.recurring_issues,
        )
        summary_data = {
            **final_scores,
            'strengths': coach.strengths,
            'improvements': coach.improvements,
            'suggestions': coach.suggestions,
        }
        trace = {
            'agent': 'coach_memory',
            'job_family': family,
            'memory_updated': True,
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
            'tool_calls': list(toolbox.traces),
        }
        return {
            'final_assessment': final_scores,
            'summary': summary_data,
            'agent_trace': _append_trace(state, trace),
        }

    return {
        'planner': planner_node,
        'interviewer_reason': interviewer_reason_node,
        'interviewer_finalize': interviewer_finalize_node,
        'evaluator_reason': evaluator_reason_node,
        'evaluator_finalize': evaluator_finalize_node,
        'coach_memory': coach_memory_node,
        '_interviewer_tools': interviewer_tools,
        '_evaluator_tools': evaluator_tools,
    }
