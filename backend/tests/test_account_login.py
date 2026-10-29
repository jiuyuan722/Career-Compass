from fastapi.testclient import TestClient

from app.database import User
from app.main import create_app


def test_username_login_requires_correct_role_and_keeps_admin_review_only(tmp_path):
    app = create_app(f"sqlite:///{(tmp_path / 'accounts.db').as_posix()}", tmp_path / 'files')
    with TestClient(app) as client:
        account = {'username': 'student_001', 'password': 'account-test-123', 'name': '测试同学'}
        response = client.post('/api/v1/auth/register', json=account)
        assert response.status_code == 201, response.text
        assert response.json()['username'] == 'student_001'
        assert response.json()['is_admin'] is False
        client.post('/api/v1/auth/logout')
        assert client.post('/api/v1/auth/login', json={**account, 'role': 'admin'}).status_code == 403
        assert client.get('/api/v1/auth/me').status_code == 401
        assert client.post('/api/v1/auth/login', json={**account, 'role': 'student'}).status_code == 200
        assert client.get('/api/v1/admin/jobs').status_code == 403
        with app.state.sessions() as session:
            user = session.query(User).filter_by(email='student_001').one()
            user.is_admin = True
            session.commit()
        client.post('/api/v1/auth/logout')
        assert client.post('/api/v1/auth/login', json={**account, 'role': 'student'}).status_code == 403
        assert client.post('/api/v1/auth/login', json={**account, 'role': 'admin'}).status_code == 200
        assert client.get('/api/v1/admin/jobs').status_code == 200
        assert client.get('/api/v1/resumes').status_code == 403
        assert client.post('/api/v1/auth/register', json={**account, 'username': 'fake_admin', 'role': 'admin'}).status_code == 403


def test_account_validation_and_case_insensitive_duplicates(tmp_path):
    app = create_app(f"sqlite:///{(tmp_path / 'validation.db').as_posix()}", tmp_path / 'files')
    with TestClient(app) as client:
        base = {'password': 'account-test-123', 'name': '学生'}
        assert client.post('/api/v1/auth/register', json={**base, 'username': ' Student_01 '}).status_code == 201
        assert client.post('/api/v1/auth/register', json={**base, 'username': 'student_01'}).status_code == 409
        assert client.post('/api/v1/auth/register', json={**base, 'username': 'bad account'}).status_code == 422
        assert client.post('/api/v1/auth/register', json={**base, 'username': '   '}).status_code == 422


def test_local_cli_creates_admin_without_public_registration_or_password_reset(tmp_path):
    import os
    import subprocess
    import sys
    from pathlib import Path
    database_url = f"sqlite:///{(tmp_path / 'admin-cli.db').as_posix()}"
    app = create_app(database_url, tmp_path / 'files')
    with TestClient(app) as client:
        env = {**os.environ, 'DATABASE_URL': database_url, 'CAREER_ADMIN_PASSWORD': 'cli-admin-test-123'}
        args = [sys.executable, '-m', 'app.admin', 'create', 'review_admin']
        backend = Path(__file__).resolve().parents[1]
        created = subprocess.run(args, cwd=backend, env=env, capture_output=True, text=True)
        assert created.returncode == 0, created.stderr
        assert 'cli-admin-test-123' not in created.stdout
        assert client.post('/api/v1/auth/login', json={'username': 'review_admin', 'password': 'cli-admin-test-123', 'role': 'admin'}).json()['is_admin'] is True
        duplicate = subprocess.run(args, cwd=backend, env={**env, 'CAREER_ADMIN_PASSWORD': 'replacement-password'}, capture_output=True, text=True)
        assert duplicate.returncode != 0
        assert client.post('/api/v1/auth/login', json={'username': 'review_admin', 'password': 'cli-admin-test-123', 'role': 'admin'}).status_code == 200
