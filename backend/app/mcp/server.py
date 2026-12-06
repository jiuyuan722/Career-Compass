"""Project-internal standard FastMCP server (mountable at /mcp or standalone)."""
import os
import secrets

from app.mcp import tools as mcp_tools

try:
    from fastmcp import FastMCP
except Exception:  # pragma: no cover - optional runtime fallback
    FastMCP = None


def build_mcp_server(sessions):
    """构建标准 FastMCP Server 实例，暴露 5 个内部求职与面试工具。"""
    if FastMCP is None:
        return None
    server = FastMCP('career-compass-mcp')

    @server.tool()
    def search_question_bank(
        job_keywords: list[str] | None = None,
        module: str = '',
        query_text: str = '',
        exclude_ids: list[str] | None = None,
        limit: int = 5,
    ) -> list[dict]:
        """检索面试题库，支持岗位关键词与语义词元混合排序。"""
        return mcp_tools.search_question_bank(
            sessions,
            job_keywords=job_keywords,
            module=module,
            query_text=query_text,
            exclude_ids=exclude_ids,
            limit=limit,
        )

    @server.tool()
    def get_resume_section(owner_id: str, resume_version_id: str, section: str = 'projects') -> dict:
        """按用户与简历版本读取指定简历区块（projects/work/skills/education/advantages）。"""
        return mcp_tools.get_resume_section(sessions, owner_id, resume_version_id, section)

    @server.tool()
    def get_job_matching_gaps(owner_id: str, resume_version_id: str, job_id: str) -> dict:
        """获取简历与目标岗位之间尚未覆盖的核心岗位要求。"""
        return mcp_tools.get_job_matching_gaps(sessions, owner_id, resume_version_id, job_id)

    @server.tool()
    def get_candidate_memory(owner_id: str, job_family: str) -> dict:
        """读取候选人在该岗位方向的历史面试薄弱指标与常见问题。"""
        return mcp_tools.get_candidate_memory(sessions, owner_id, job_family)

    @server.tool()
    def save_candidate_memory(
        owner_id: str,
        job_family: str,
        indicator_scores: list[dict] | None = None,
        recurring_issues: list[str] | None = None,
    ) -> dict:
        """将本场面试的薄弱指标与常见问题写入跨场次记忆。"""
        return mcp_tools.save_candidate_memory(
            sessions,
            owner_id=owner_id,
            job_family=job_family,
            indicator_scores=indicator_scores,
            recurring_issues=recurring_issues,
        )

    return server


def mount_internal_mcp(app, sessions):
    """在 FastAPI 中挂载受内部 Token 保护的 /mcp 端点；依赖缺失时静默跳过。"""
    server = build_mcp_server(sessions)
    if server is None:
        return None
    token = os.getenv('MCP_INTERNAL_TOKEN', '').strip() or secrets.token_urlsafe(24)
    app.state.mcp_internal_token = token
    app.state.mcp_server = server
    try:
        http_app = server.http_app(path='/')
    except Exception:  # pragma: no cover - version compatibility guard
        return server

    async def guarded_mcp(scope, receive, send):
        if scope.get('type') == 'http':
            headers = {k.decode('latin1').lower(): v.decode('latin1') for k, v in scope.get('headers', [])}
            if headers.get('x-mcp-token') != token:
                await send({
                    'type': 'http.response.start',
                    'status': 403,
                    'headers': [(b'content-type', b'application/json')],
                })
                await send({'type': 'http.response.body', 'body': b'{"detail":"MCP access forbidden"}'})
                return
        await http_app(scope, receive, send)

    app.mount('/mcp', guarded_mcp)
    return server
