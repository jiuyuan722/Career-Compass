from io import BytesIO
import base64
from PIL import Image
from test_main import app, client, register


def test_profile_persists_avatar_and_account_change_requires_password(client):
    register(client)
    image = BytesIO(); Image.new('RGB', (32,32), 'green').save(image, format='JPEG')
    avatar = 'data:image/jpeg;base64,' + base64.b64encode(image.getvalue()).decode()
    payload = {'name':'新姓名', 'username':'student@example.com', 'avatar':avatar}
    response = client.patch('/api/v1/auth/profile', json=payload)
    assert response.status_code == 200, response.text
    assert client.get('/api/v1/auth/me').json()['avatar'] == avatar
    assert client.patch('/api/v1/auth/profile', json={**payload, 'username':'new-account'}).status_code == 403
    response = client.patch('/api/v1/auth/profile', json={**payload, 'username':'new-account', 'current_password':'test-password-123'})
    assert response.status_code == 200
    client.post('/api/v1/auth/logout')
    assert client.post('/api/v1/auth/login', json={'username':'student@example.com','password':'test-password-123'}).status_code == 401
    assert client.post('/api/v1/auth/login', json={'username':'new-account','password':'test-password-123'}).status_code == 200
    assert client.get('/api/v1/auth/me').json()['name'] == '新姓名'


def test_profile_rejects_invalid_avatar_and_duplicate_account(client):
    register(client, 'existing-account')
    client.post('/api/v1/auth/logout')
    register(client)
    payload = {'name':'学生', 'username':'student@example.com'}
    assert client.patch('/api/v1/auth/profile', json={**payload,'avatar':'data:image/svg+xml;base64,PHN2Zz4='}).status_code == 422
    assert client.patch('/api/v1/auth/profile', json={**payload,'name':'   '}).status_code == 422
    assert client.patch('/api/v1/auth/profile', json={**payload,'username':'existing-account','current_password':'test-password-123'}).status_code == 409
    client.post('/api/v1/auth/logout')
    assert client.patch('/api/v1/auth/profile', json=payload).status_code == 401


def test_personal_info_is_owner_scoped_validated_and_persistent(client):
    register(client)
    payload = {'name':'王同学','age':22,'gender':'男','university':'郑州大学','education':'本科'}
    assert client.patch('/api/v1/auth/personal-info',json=payload).status_code == 200
    assert client.get('/api/v1/auth/me').json()['personal_info']['university'] == '郑州大学'
    assert client.patch('/api/v1/auth/personal-info',json={**payload,'age':-1}).status_code == 422
    assert client.patch('/api/v1/auth/personal-info',json={**payload,'gender':'invalid'}).status_code == 422
    client.post('/api/v1/auth/logout')
    register(client,'another-student')
    assert client.get('/api/v1/auth/me').json()['personal_info'] == {}
    client.post('/api/v1/auth/logout')
    assert client.patch('/api/v1/auth/personal-info',json=payload).status_code == 401
