"""Exercise the migration through an existing workspace and the public API."""
import json
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.main import create_app
from app.modules.auth.security import password_hash


def test_upgrade_preserves_existing_account_and_personal_job(tmp_path, monkeypatch):
    url = f"sqlite:///{(tmp_path / 'existing.db').as_posix()}"
    monkeypatch.setenv('DATABASE_URL', url)
    monkeypatch.setenv('AUTO_CREATE_SCHEMA', 'false')
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    command.upgrade(config, '0003')
    owner_id, job_id = str(uuid4()), str(uuid4())
    job = {'id': job_id, 'title': '原有岗位', 'company': '原有企业', 'location': '郑州', 'description': 'SQL', 'requirements': [{'label': 'SQL', 'source': 'SQL', 'category': 'skill', 'required': True}], 'revision': 1, 'status': 'confirmed'}
    engine = create_engine(url)
    with engine.begin() as conn:
        conn.execute(text('INSERT INTO users (id, email, name, password_hash, is_admin) VALUES (:id, :email, :name, :password, 0)'), {'id': owner_id, 'email': 'existing-user', 'name': '原有用户', 'password': password_hash('test-password-123')})
        conn.execute(text('INSERT INTO resources (id, owner_id, kind, parent_id, created_at, payload, revision) VALUES (:id, :owner, :kind, NULL, :created, :payload, 1)'), {'id': job_id, 'owner': owner_id, 'kind': 'job', 'created': '2026-10-28T00:00:00Z', 'payload': json.dumps(job)})
    command.upgrade(config, 'head')
    with TestClient(create_app(url, tmp_path / 'files')) as client:
        assert client.post('/api/v1/auth/login', json={'username': 'existing-user', 'password': 'test-password-123'}).status_code == 200
        assert client.get('/api/v1/jobs').json() == [job]
        created = client.post('/api/v1/job-expectations', json={'filters': {'locations': ['郑州', '北京']}})
        assert created.status_code == 201, created.text
        assert client.get('/api/v1/job-expectations').json()[0]['filters']['locations'] == ['郑州', '北京']
    engine.dispose()
