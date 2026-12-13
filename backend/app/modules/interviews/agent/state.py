"""Shared LangGraph state schema, project card builder, and probe level definitions."""
import os
from typing import Annotated, Any, TypedDict

from langchain_core.messages import BaseMessage
from langgraph.graph.message import add_messages

AGENT_VERSION = 'agent-v3'

PROBE_LEVELS = {
    1: 'L1 事实与概念理解（核实基本职责、做法与核心概念）',
    2: 'L2 方案对比与决策权衡（追问为什么选此方案、量化效果与个人贡献）',
    3: 'L3 边界异常与复盘（追问高并发/失败故障/资源约束下的取舍与复盘）',
}


def is_agent_enabled() -> bool:
    """检查当前环境是否启用 agent-v3 面试智能体引擎。"""
    return os.getenv('INTERVIEW_ENGINE', 'agent-v3').strip().lower() == AGENT_VERSION


def is_agent_record(record: dict | None) -> bool:
    return bool(record) and record.get('scoring_version') == AGENT_VERSION


def build_project_cards(resume: dict) -> list[dict]:
    """将简历中的项目与实习经历拆分为独立项目卡，防止多轮深挖时串项。"""
    content = (resume or {}).get('content') or {}
    cards: list[dict] = []
    for section, kind in (('projects', 'project'), ('work', 'work')):
        entries = content.get(section) or []
        if not isinstance(entries, list):
            continue
        for idx, entry in enumerate(entries[:6]):
            if not isinstance(entry, dict):
                continue
            title = str(entry.get('title') or entry.get('organization') or '').strip()
            desc = str(entry.get('description') or '').strip()
            if not title and not desc:
                continue
            cards.append({
                'project_id': f'{kind}-{idx + 1}',
                'kind': kind,
                'title': title[:120] or f'经历{idx + 1}',
                'organization': str(entry.get('organization') or '')[:120],
                'role': str(entry.get('role') or '')[:100],
                'summary': desc[:320],
                'probed_levels': 0,
            })
    return cards


class InterviewAgentState(TypedDict, total=False):
    # 执行模式路由：plan | ask | evaluate | summarize
    mode: str

    # 上下文与隔离标识
    interview_id: str
    owner_id: str
    resume_version_id: str
    job_id: str
    job_family: str
    skill_id: str
    skill_name: str

    # 规划与实体级防串项档案
    job_snapshot: dict[str, Any]
    resume_snapshot: dict[str, Any]
    rubric: list[dict[str, Any]]
    plan: dict[str, Any]
    focus_indicators: list[str]
    company_brief: str
    job_gaps: list[dict[str, Any]]
    candidate_memory: dict[str, Any]
    project_cards: list[dict[str, Any]]

    # 动态追问控制（L1 -> L2 -> L3）
    current_module: str
    current_topic: str
    current_project_id: str | None
    probe_depth: int
    max_probe_depth: int
    max_turns: int

    # 对话与 ReAct 工具循环态
    messages: Annotated[list[BaseMessage], add_messages]
    tool_steps: int
    max_tool_steps: int
    turns: list[dict[str, Any]]
    question_snapshots: list[dict[str, Any]]
    target_turn_index: int

    # 输出结果
    next_question: dict[str, Any] | None
    turn_assessment: dict[str, Any] | None
    next_probe_hint: str
    fact_check_notes: list[dict[str, Any]]
    final_assessment: dict[str, Any] | None
    summary: dict[str, Any] | None
    should_finish: bool

    # 可观测轨迹
    agent_trace: list[dict[str, Any]]
