import sys
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest


@pytest.fixture(autouse=True)
def isolate_local_model_credentials(monkeypatch):
    # Default app construction loads .env before creating its engine. Tests must
    # explicitly configure model stubs instead of inheriting real credentials.
    for key in ('AI_PROVIDER', 'DEEPSEEK_API_KEY', 'DEEPSEEK_MODEL', 'DEEPSEEK_BASE_URL',
                'OLLAMA_MODEL', 'DASHSCOPE_API_KEY', 'JOB_CATALOGUE_NAME'):
        monkeypatch.delenv(key, raising=False)
