"""Load local development settings without overriding deployment environment variables."""
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ENV = Path(__file__).resolve().parents[3] / '.env'


def load_project_env(path: Path = PROJECT_ENV) -> bool:
    """从项目根目录加载环境配置，保留部署环境中已经显式设置的变量。"""
    return load_dotenv(path, override=False)
