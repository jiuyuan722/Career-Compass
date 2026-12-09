"""LangChain ChatModel factory for ReAct tool-calling interview agents."""
from urllib.parse import urlsplit

import httpx
from langchain_openai import ChatOpenAI

from app.integrations import llm


def build_chat_model(config=None):
    """基于项目统一 llm.ModelConfig 构建支持原生 bind_tools 的 LangChain ChatOpenAI。
    若传入的 config 非标准 ModelConfig（如单测 Fake 对象），直接透传以便测试注入。"""
    if config is not None and hasattr(config, 'bind_tools'):
        return config
    resolved = config if isinstance(config, llm.ModelConfig) else llm.resolve()
    if resolved.provider != 'deepseek':
        # Ollama / 其他兼容 OpenAI 接口时尝试指向 /v1；若不可用调用侧自动降级
        base_url = resolved.base_url.rstrip('/') + '/v1'
        api_key = resolved.key or 'ollama'
    else:
        base_url = resolved.base_url.rstrip('/')
        if not base_url.endswith('/v1'):
            base_url = base_url + '/v1'
        api_key = resolved.key

    local = urlsplit(base_url).hostname in {'127.0.0.1', 'localhost', '::1'}
    http_client = httpx.Client(
        timeout=httpx.Timeout(resolved.timeout, connect=min(10, resolved.timeout)),
        trust_env=not local,
    )
    return ChatOpenAI(
        model=resolved.model,
        api_key=api_key,
        base_url=base_url,
        temperature=0,
        max_retries=1,
        http_client=http_client,
    )
