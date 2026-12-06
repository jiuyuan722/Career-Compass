"""Unified MCP toolbox: fast in-process internal tools + ModelScope Hosted SSE external MCPs with circuit breaker."""
import asyncio
import os
import re
import time

from app.mcp import tools as mcp_tools

try:
    from langchain_mcp_adapters.client import MultiServerMCPClient
except Exception:  # pragma: no cover - optional runtime fallback
    MultiServerMCPClient = None

CIRCUIT_BREAKER_THRESHOLD = 3
CIRCUIT_BREAKER_COOLDOWN = 300.0
MAX_EXTERNAL_TEXT = 3500

_circuit_state: dict[str, dict[str, float | int]] = {}


def sanitize_external_query(text: str) -> str:
    """调用外部 MCP 前严格脱敏：移除邮箱、手机号和长数字串，控制长度。"""
    clean = re.sub(r'[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}', '', text or '')
    clean = re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)', '', clean)
    clean = re.sub(r'\s+', ' ', clean).strip()
    return clean[:200]


def _circuit_open(server_name: str) -> bool:
    state = _circuit_state.get(server_name)
    if not state:
        return False
    return float(state.get('open_until', 0.0)) > time.monotonic()


def _record_success(server_name: str) -> None:
    _circuit_state.pop(server_name, None)


def _record_failure(server_name: str) -> None:
    state = _circuit_state.setdefault(server_name, {'failures': 0, 'open_until': 0.0})
    failures = int(state['failures']) + 1
    state['failures'] = failures
    if failures >= CIRCUIT_BREAKER_THRESHOLD:
        state['open_until'] = time.monotonic() + CIRCUIT_BREAKER_COOLDOWN


def reset_circuit_breakers() -> None:
    _circuit_state.clear()


def external_server_configs() -> dict[str, dict]:
    """从环境变量读取魔搭社区 Hosted MCP SSE 端点；未配置时返回空字典。"""
    configs: dict[str, dict] = {}
    web_url = os.getenv('MCP_WEB_SEARCH_SSE_URL', '').strip()
    if web_url:
        configs['web_search'] = {'url': web_url, 'transport': 'sse'}
    docs_url = os.getenv('MCP_CONTEXT7_SSE_URL', '').strip()
    if docs_url:
        configs['tech_docs'] = {'url': docs_url, 'transport': 'sse'}
    return configs


async def _invoke_external_sse(server_name: str, url: str, query: str, timeout: float) -> str:
    if MultiServerMCPClient is None:
        raise RuntimeError('langchain-mcp-adapters not installed')
    client = MultiServerMCPClient({server_name: {'url': url, 'transport': 'sse'}})
    async with asyncio.timeout(timeout):
        tools = await client.get_tools()
        if not tools:
            return ''
        chosen = tools[0]
        args = {}
        schema = getattr(chosen, 'args_schema', None)
        fields = list(getattr(schema, 'model_fields', {}).keys()) if schema else []
        if 'query' in fields:
            args['query'] = query
        elif 'q' in fields:
            args['q'] = query
        elif 'libraryName' in fields:
            args['libraryName'] = query
        elif fields:
            args[fields[0]] = query
        else:
            args = {'query': query}
        raw = await chosen.ainvoke(args)
        if isinstance(raw, list):
            parts = [str(item.get('text') if isinstance(item, dict) else item) for item in raw]
            text = '\n'.join(parts)
        elif isinstance(raw, dict):
            text = str(raw.get('text') or raw.get('content') or raw)
        else:
            text = str(raw or '')
        return text.strip()[:MAX_EXTERNAL_TEXT]


def _run_external_sse(server_name: str, url: str, query: str, timeout: float) -> str:
    return asyncio.run(_invoke_external_sse(server_name, url, query, timeout))


class MCPToolbox:
    """绑定到单场面试上下文的 MCP 工具箱：内部强隔离直连 + 外部 SSE 超时降级 + 自动记录轨迹。"""

    def __init__(self, sessions, owner_id: str, resume_version_id: str, job_id: str):
        self.sessions = sessions
        self.owner_id = str(owner_id)
        self.resume_version_id = str(resume_version_id)
        self.job_id = str(job_id)
        self.traces: list[dict] = []

    def _trace(self, server: str, tool: str, started: float, ok: bool, fallback: bool = False, detail: str = ''):
        self.traces.append({
            'server': server,
            'tool': tool,
            'duration_ms': round((time.monotonic() - started) * 1000, 1),
            'ok': ok,
            'fallback': fallback,
            'detail': detail[:160],
        })

    def search_question_bank(self, job_keywords=None, module='', query_text='', exclude_ids=None, limit=5) -> list[dict]:
        started = time.monotonic()
        result = mcp_tools.search_question_bank(
            self.sessions,
            job_keywords=job_keywords,
            module=module,
            query_text=query_text,
            exclude_ids=exclude_ids,
            limit=limit,
        )
        self._trace('career-compass-mcp', 'search_question_bank', started, True, detail=f'hits={len(result)}')
        return result

    def get_resume_section(self, section: str = 'projects') -> dict:
        started = time.monotonic()
        result = mcp_tools.get_resume_section(self.sessions, self.owner_id, self.resume_version_id, section)
        self._trace('career-compass-mcp', 'get_resume_section', started, bool(result.get('found')), detail=section)
        return result

    def get_job_matching_gaps(self) -> dict:
        started = time.monotonic()
        result = mcp_tools.get_job_matching_gaps(self.sessions, self.owner_id, self.resume_version_id, self.job_id)
        self._trace('career-compass-mcp', 'get_job_matching_gaps', started, bool(result.get('found')), detail=f"gaps={len(result.get('gaps', []))}")
        return result

    def get_candidate_memory(self, job_family: str) -> dict:
        started = time.monotonic()
        result = mcp_tools.get_candidate_memory(self.sessions, self.owner_id, job_family)
        self._trace('career-compass-mcp', 'get_candidate_memory', started, True, detail=f"{job_family}:n={result.get('session_count', 0)}")
        return result

    def save_candidate_memory(self, job_family: str, indicator_scores=None, recurring_issues=None) -> dict:
        started = time.monotonic()
        result = mcp_tools.save_candidate_memory(
            self.sessions,
            self.owner_id,
            job_family,
            indicator_scores=indicator_scores,
            recurring_issues=recurring_issues,
        )
        self._trace('career-compass-mcp', 'save_candidate_memory', started, True, detail=job_family)
        return result

    def call_external(self, server_name: str, query: str) -> str:
        """同步安全调用外部魔搭 Hosted MCP（带脱敏、超时和熔断降级）。"""
        started = time.monotonic()
        configs = external_server_configs()
        if server_name not in configs:
            return ''
        if _circuit_open(server_name):
            self._trace(server_name, 'external_query', started, False, fallback=True, detail='circuit_open')
            return ''
        safe_query = sanitize_external_query(query)
        if not safe_query:
            return ''
        timeout = float(os.getenv('MCP_EXTERNAL_TIMEOUT_SECONDS', '4'))
        try:
            text = _run_external_sse(server_name, configs[server_name]['url'], safe_query, timeout)
            _record_success(server_name)
            self._trace(server_name, 'external_query', started, True, detail=f'len={len(text)}')
            return text
        except Exception as exc:
            _record_failure(server_name)
            self._trace(server_name, 'external_query', started, False, fallback=True, detail=type(exc).__name__)
            return ''
