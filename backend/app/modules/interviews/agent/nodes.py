"""Collaborative LangGraph node implementations for Planner, Interviewer, Evaluator, and Coach."""
import time
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field

from app.integrations import llm
from app.mcp.client import MCPToolbox
from app.mcp.tools import infer_job_family
from app.modules.interviews import adaptive as legacy
from app.modules.interviews import engine as v2
from app.modules.interviews.agent.prompts import (
    COACH_PROMPT,
    EVALUATOR_PROMPT,
    INTERVIEWER_ASK_PROMPT,
    INTERVIEWER_DECIDE_PROMPT,
    PLANNER_PROMPT,
)
from app.modules.interviews.agent.state import AGENT_VERSION, PROBE_LEVELS, build_project_cards


class RouteDecision(BaseModel):
    action: Literal['ask', 'finish'] = 'ask'
    tool: Literal['none', 'search_question_bank', 'get_resume_section'] = 'none'
    tool_query: str = Field(default='', max_length=200)
    tool_section: str = Field(default='projects', max_length=40)
    target_module: str = Field(default=v2.MODULES[1], max_length=80)
    target_project_id: str | None = None
    next_probe_depth: int = Field(default=1, ge=1, le=3)
    rationale: str = Field(default='', max_length=300)


class AgentEvaluation(BaseModel):
    scores: list[v2.IndicatorScore] = Field(default_factory=list, max_length=18)
    suggestion: str = Field(default='', max_length=1000)
    next_probe_hint: str = Field(default='', max_length=400)
    fact_check_query: str = Field(default='', max_length=160)


class AgentCoachReview(BaseModel):
    strengths: list[str] = Field(default_factory=list, max_length=3)
    improvements: list[str] = Field(default_factory=list, max_length=3)
    suggestions: list[str] = Field(default_factory=list, max_length=3)
    recurring_issues: list[str] = Field(default_factory=list, max_length=4)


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


def make_nodes(toolbox: MCPToolbox, config):
    """绑定当前场次的 MCP 工具箱与模型配置，构造 LangGraph 节点函数。"""

    def planner_node(state: dict) -> dict:
        started = time.monotonic()
        job = state['job_snapshot']
        resume = state['resume_snapshot']
        family = infer_job_family(job)
        memory = toolbox.get_candidate_memory(family)
        gaps_info = toolbox.get_job_matching_gaps()
        project_cards = build_project_cards(resume)

        # 可选外部搜索预研目标公司/岗位背景（仅发公司名与岗位名，绝不发学生隐私；失败自动降级为空）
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
            'memory_sessions': memory.get('session_count', 0),
            'gaps_count': len(gaps_info.get('gaps', [])),
            'company_brief_used': bool(company_brief),
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
            'tool_calls': list(toolbox.traces),
        }
        return {
            'job_family': family,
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

    def interviewer_decide_node(state: dict) -> dict:
        started = time.monotonic()
        turns = state.get('turns') or []
        rubric = state.get('rubric') or v2.rubric()
        covered = _covered_indicator_ids(state)
        remaining_ids = [i['id'] for i in rubric if i['id'] not in covered]
        max_turns = int(state.get('max_turns') or 16)
        max_depth = int(state.get('max_probe_depth') or 3)
        current_depth = int(state.get('probe_depth') or 1)

        if not remaining_ids or len(turns) >= max_turns:
            trace = {
                'agent': 'interviewer_decide',
                'action': 'finish',
                'rationale': '核心指标已覆盖或达到最大轮次上限',
                'duration_ms': round((time.monotonic() - started) * 1000, 1),
            }
            return {
                'should_finish': True,
                'pending_tool_call': None,
                'next_question': {'action': 'finish'},
                'agent_trace': _append_trace(state, trace),
            }

        decision = llm.generate(
            RouteDecision,
            INTERVIEWER_DECIDE_PROMPT,
            {
                'job_title': state['job_snapshot'].get('title', ''),
                'remaining_indicators': [i for i in rubric if i['id'] in remaining_ids][:8],
                'focus_indicators': state.get('focus_indicators', []),
                'project_cards': state.get('project_cards', []),
                'current_module': state.get('current_module', v2.MODULES[0]),
                'current_topic': state.get('current_topic', ''),
                'current_project_id': state.get('current_project_id'),
                'probe_depth': current_depth,
                'max_probe_depth': max_depth,
                'probe_level_guide': PROBE_LEVELS,
                'next_probe_hint': state.get('next_probe_hint', ''),
                'recent_turns': [
                    {'module': t.get('module'), 'topic': t.get('topic'), 'question': t.get('question'), 'answer': t.get('answer', '')[:600]}
                    for t in turns[-3:]
                ],
                'turn_count': len(turns),
                'max_turns': max_turns,
            },
            config,
        )

        # 硬约束：追问层级不得超过上限，强制切换新考点
        next_depth = decision.next_probe_depth
        if current_depth >= max_depth and decision.target_module == state.get('current_module') and decision.tool == 'none':
            next_depth = 1

        if decision.action == 'finish' and len(turns) >= 4:
            trace = {
                'agent': 'interviewer_decide',
                'action': 'finish',
                'rationale': decision.rationale,
                'duration_ms': round((time.monotonic() - started) * 1000, 1),
            }
            return {
                'should_finish': True,
                'pending_tool_call': None,
                'next_question': {'action': 'finish'},
                'agent_trace': _append_trace(state, trace),
            }

        tool_call = None
        if decision.tool != 'none':
            tool_call = {
                'tool': decision.tool,
                'query': decision.tool_query,
                'section': decision.tool_section,
                'module': decision.target_module,
            }
        trace = {
            'agent': 'interviewer_decide',
            'action': 'ask',
            'tool': decision.tool,
            'probe_depth': next_depth,
            'target_module': decision.target_module,
            'rationale': decision.rationale,
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
        }
        return {
            'should_finish': False,
            'pending_tool_call': tool_call,
            'current_module': decision.target_module if decision.target_module in v2.MODULES else v2.MODULES[1],
            'current_project_id': decision.target_project_id,
            'probe_depth': next_depth,
            'agent_trace': _append_trace(state, trace),
        }

    def tool_dispatch_node(state: dict) -> dict:
        call = state.get('pending_tool_call') or {}
        tool_name = call.get('tool')
        result = None
        if tool_name == 'search_question_bank':
            used_ids = [q.get('bank_question_id') for q in (state.get('question_snapshots') or []) if q.get('bank_question_id')]
            job_title = str(state['job_snapshot'].get('title') or '')
            result = toolbox.search_question_bank(
                job_keywords=[job_title] if job_title else [],
                module=call.get('module', ''),
                query_text=call.get('query', ''),
                exclude_ids=used_ids,
                limit=4,
            )
        elif tool_name == 'get_resume_section':
            result = toolbox.get_resume_section(call.get('section', 'projects'))
        return {'tool_result': result, 'pending_tool_call': None}

    def interviewer_ask_node(state: dict) -> dict:
        started = time.monotonic()
        rubric = state.get('rubric') or v2.rubric()
        covered = _covered_indicator_ids(state)
        remaining = [i for i in rubric if i['id'] not in covered]
        valid_ids = {i['id'] for i in rubric}
        depth = int(state.get('probe_depth') or 1)
        turns = state.get('turns') or []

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
                        'probe_depth': depth,
                        'probe_level_desc': PROBE_LEVELS.get(depth, PROBE_LEVELS[1]),
                        'next_probe_hint': state.get('next_probe_hint', ''),
                        'project_cards': state.get('project_cards', []),
                        'current_project_id': state.get('current_project_id'),
                        'remaining_indicators': remaining[:8],
                        'tool_result': state.get('tool_result'),
                        'recent_turns': [
                            {'module': t.get('module'), 'topic': t.get('topic'), 'question': t.get('question'), 'answer': t.get('answer', '')[:600]}
                            for t in turns[-4:]
                        ],
                        'validation_feedback': feedback,
                    },
                    config,
                )
                if candidate.action == 'finish':
                    return {'should_finish': True, 'next_question': {'action': 'finish'}}
                if not candidate.question.strip() or not candidate.topic.strip():
                    raise HTTPException(502, '问题和主题不能为空。')
                clean_ids = [ind for ind in candidate.indicator_ids if ind in valid_ids]
                if not clean_ids:
                    clean_ids = [remaining[0]['id']] if remaining else ['knowledge']
                anchors = list(candidate.anchors) if len(candidate.anchors) == 5 else list(v2.ANCHORS)
                module = candidate.module if candidate.module in v2.MODULES else state.get('current_module', v2.MODULES[1])
                question_obj = {
                    'action': 'ask',
                    'question': legacy.question_text(candidate.question),
                    'module': module,
                    'topic': candidate.topic.strip(),
                    'indicator_ids': clean_ids[:5],
                    'reference_answer': candidate.reference_answer.strip(),
                    'reference_points': list(candidate.reference_points)[:10],
                    'anchors': anchors,
                    'source': 'bank' if isinstance(state.get('tool_result'), list) and state.get('tool_result') else 'generated',
                    'followup': bool(candidate.followup or depth > 1),
                    'followup_count': max(0, depth - 1),
                    'probe_depth': depth,
                    'project_id': state.get('current_project_id'),
                }
                break
            except (llm.ModelError, HTTPException) as exc:
                if attempt == 2:
                    raise
                feedback = str(getattr(exc, 'detail', exc))

        trace = {
            'agent': 'interviewer_ask',
            'action': 'ask',
            'module': question_obj['module'],
            'topic': question_obj['topic'],
            'probe_depth': depth,
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
            'tool_calls': list(toolbox.traces),
        }
        return {
            'next_question': question_obj,
            'current_module': question_obj['module'],
            'current_topic': question_obj['topic'],
            'next_probe_hint': '',
            'tool_result': None,
            'agent_trace': _append_trace(state, trace),
        }

    def evaluator_node(state: dict) -> dict:
        started = time.monotonic()
        index = int(state.get('target_turn_index', 0))
        turns = state.get('turns') or []
        snapshots = state.get('question_snapshots') or []
        turn = turns[index]
        snapshot = snapshots[index]
        if turn.get('kind') == 'reverse':
            return {
                'turn_assessment': {'scores': [], 'suggestion': '', 'next_probe_hint': ''},
                'next_probe_hint': '',
            }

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
                    'fact_check_query': candidate.fact_check_query.strip(),
                }
                break
            except (llm.ModelError, HTTPException) as exc:
                if attempt == 2:
                    raise
                feedback = str(getattr(exc, 'detail', exc))

        # 后台异步事实核验（绝不阻塞前台语音；未配置或超时自动跳过）
        fact_notes = list(state.get('fact_check_notes') or [])
        if eval_result['fact_check_query']:
            verified = toolbox.call_external('tech_docs', eval_result['fact_check_query']) or toolbox.call_external('web_search', eval_result['fact_check_query'])
            if verified:
                fact_notes.append({
                    'turn_id': turn['id'],
                    'query': eval_result['fact_check_query'],
                    'reference': verified[:600],
                })

        trace = {
            'agent': 'evaluator',
            'turn_index': index,
            'scored_indicators': [s['indicator_id'] for s in eval_result['scores']],
            'has_probe_hint': bool(eval_result['next_probe_hint']),
            'fact_checked': bool(eval_result['fact_check_query']),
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
        'interviewer_decide': interviewer_decide_node,
        'tool_dispatch': tool_dispatch_node,
        'interviewer_ask': interviewer_ask_node,
        'evaluator': evaluator_node,
        'coach_memory': coach_memory_node,
    }
