"""Upgrade and downgrade an existing pre-admin workspace without rewriting user data."""
from pathlib import Path
from uuid import uuid4
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text
from fastapi.testclient import TestClient
from app.main import create_app
from app.modules.auth.security import password_hash


def test_admin_migration_preserves_old_accounts_and_catalogue(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path/'existing.db').as_posix()}"
    monkeypatch.setenv('DATABASE_URL', url)
    monkeypatch.setenv('AUTO_CREATE_SCHEMA', 'false')
    config = Config(str(Path(__file__).resolve().parents[1]/'alembic.ini'))
    command.upgrade(config, '0006')
    engine = create_engine(url)
    user_id = str(uuid4())
    with engine.begin() as conn:
        conn.execute(text('INSERT INTO users (id,email,name,password_hash,is_admin) VALUES (:id,:email,:name,:password,0)'),
                     {'id': user_id, 'email': 'migration-student', 'name': '原有学生', 'password': password_hash('migration-password-123')})
    command.upgrade(config, 'head')
    with engine.connect() as conn:
        row = conn.execute(text('SELECT id,enabled,must_change_password,created_at,last_login_at FROM users')).one()
        assert tuple(row) == (user_id, 1, 0, None, None)
    assert {'admin_audits', 'question_imports', 'question_catalogue_lock'} <= set(inspect(engine).get_table_names())
    with TestClient(create_app(url, tmp_path/'files')) as client:
        response = client.post('/api/v1/auth/login', json={'username': 'migration-student', 'password': 'migration-password-123'})
        assert response.status_code == 200 and response.json()['id'] == user_id
        assert client.get('/api/v1/resumes').status_code == 200
    command.downgrade(config, '0006')
    assert 'enabled' not in {c['name'] for c in inspect(engine).get_columns('users')}
    assert 'admin_audits' not in inspect(engine).get_table_names()
    with engine.connect() as conn:
        assert conn.execute(text('SELECT id FROM users')).scalar() == user_id
    command.upgrade(config, 'head')
    engine.dispose()
