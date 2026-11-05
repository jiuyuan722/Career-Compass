"""Load local development settings without overriding deployment environment variables."""
from pathlib import Path

from dotenv import load_dotenv


PROJECT_ENV = Path(__file__).resolve().parents[2] / '.env'


def load_project_env(path: Path = PROJECT_ENV) -> bool:
    return load_dotenv(path, override=False)
