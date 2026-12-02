import os
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.config import PROJECT_ENV
from app.core.config import load_project_env


def test_project_env_path_does_not_depend_on_current_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    assert PROJECT_ENV == Path(__file__).resolve().parents[2] / '.env'


def test_local_env_supplies_missing_keys_without_overriding_explicit_settings(monkeypatch, tmp_path):
    source = tmp_path / '.env'
    source.write_text('DEEPSEEK_API_KEY=local-model-key\nDASHSCOPE_API_KEY=local-speech-key\n', encoding='utf-8')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'deployment-key')
    previous = os.environ.pop('DASHSCOPE_API_KEY', None)
    try:
        assert load_project_env(source)
        assert os.environ['DEEPSEEK_API_KEY'] == 'deployment-key'
        assert os.environ['DASHSCOPE_API_KEY'] == 'local-speech-key'
        assert not load_project_env(tmp_path / 'missing.env')
    finally:
        os.environ.pop('DASHSCOPE_API_KEY', None)
        if previous is not None:
            os.environ['DASHSCOPE_API_KEY'] = previous


def test_database_settings_loaded_before_engine_creation(monkeypatch, tmp_path):
    from app import main
    from app.database import database
    url = f"sqlite:///{(tmp_path / 'configured.db').as_posix()}"
    monkeypatch.delenv('DATABASE_URL', raising=False)
    monkeypatch.setattr(main.local_env, 'load_project_env', lambda: monkeypatch.setenv('DATABASE_URL', url))
    seen = []
    def configured_database(explicit=None):
        seen.append(os.environ.get('DATABASE_URL'))
        return database(explicit)
    monkeypatch.setattr(main, 'database', configured_database)
    app = main.create_app()
    assert seen == [url]
    assert app is not None


def test_default_app_loads_local_env_on_startup_but_isolated_app_does_not(monkeypatch, tmp_path):
    monkeypatch.setenv('AUTO_CREATE_SCHEMA', 'true')
    from app import main
    from app.database import database

    source = tmp_path / '.env'
    source.write_text('DEEPSEEK_API_KEY=automatic-model-key\nDASHSCOPE_API_KEY=automatic-speech-key\n', encoding='utf-8')
    previous = {key: os.environ.pop(key, None) for key in ('DEEPSEEK_API_KEY', 'DASHSCOPE_API_KEY')}
    monkeypatch.setattr(main.local_env, 'load_project_env', lambda: load_project_env(source))
    monkeypatch.setattr(main, 'database', lambda url=None: database(f"sqlite:///{(tmp_path / 'default.db').as_posix()}"))
    try:
        with TestClient(main.create_app()) as client:
            assert client.get('/api/v1/health').status_code == 200
            assert os.environ['DEEPSEEK_API_KEY'] == 'automatic-model-key'
            assert os.environ['DASHSCOPE_API_KEY'] == 'automatic-speech-key'

        monkeypatch.setattr(main.local_env, 'load_project_env', lambda: (_ for _ in ()).throw(AssertionError('loaded local credentials')))
        with TestClient(main.create_app('sqlite:///' + (tmp_path / 'isolated.db').as_posix(), tmp_path / 'files')) as client:
            assert client.get('/api/v1/health').status_code == 200
    finally:
        for key, value in previous.items():
            os.environ.pop(key, None)
            if value is not None:
                os.environ[key] = value
