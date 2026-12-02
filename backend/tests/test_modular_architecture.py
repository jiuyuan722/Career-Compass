"""Contract and isolation regressions for the business-module extraction."""
import ast
import json
import subprocess
import sys
from pathlib import Path

from app.core.database import Base
from app.main import create_app
from fastapi.testclient import TestClient


def test_modularization_preserves_api_and_database_contract(tmp_path):
    app = create_app('sqlite:///' + (tmp_path / 'contract.db').as_posix(), tmp_path / 'files')
    spec = app.openapi()
    paths = {
        path: {
            method: {key: value for key, value in operation.items()
                     if key in ('operationId', 'parameters', 'requestBody', 'responses')}
            for method, operation in methods.items()
        }
        for path, methods in spec['paths'].items()
    }
    tables = {
        table.name: {
            column.name: {
                'type': str(column.type), 'nullable': column.nullable,
                'primary_key': column.primary_key,
                'foreign_keys': sorted(foreign.target_fullname for foreign in column.foreign_keys),
            }
            for column in table.columns
        }
        for table in Base.metadata.sorted_tables
    }
    contract = (Path(__file__).parent / 'fixtures/architecture_contract.json').read_text(encoding='utf-8')
    # Pydantic qualifies the two same-named Requirement types by their owning module.
    # Compare the schema bodies and references after the intentional relocation.
    contract = contract.replace('app__job_matching__Requirement', 'app__modules__matching__engine__Requirement')
    contract = contract.replace('app__main__Requirement', 'app__modules__jobs__schemas__Requirement')
    expected = json.loads(contract)
    assert paths == expected['paths']
    assert spec['components']['schemas'] == expected['schemas']
    assert tables == expected['tables']
    app.state.engine.dispose()


def test_two_application_instances_keep_storage_and_authentication_isolated(tmp_path):
    first = create_app('sqlite:///' + (tmp_path / 'first.db').as_posix(), tmp_path / 'first-files')
    second = create_app('sqlite:///' + (tmp_path / 'second.db').as_posix(), tmp_path / 'second-files')
    account = {'username': 'isolated-user', 'password': 'test-password-123', 'name': '测试同学'}
    with TestClient(first) as a, TestClient(second) as b:
        assert a.post('/api/v1/auth/register', json=account).status_code == 201
        assert b.post('/api/v1/auth/login', json=account).status_code == 401
        resume = a.post('/api/v1/resumes/text', json={'name': '测试简历', 'text': 'Java 后端开发项目'} )
        assert resume.status_code == 201
        assert b.post('/api/v1/auth/register', json=account).status_code == 201
        assert b.get('/api/v1/resumes').json() == []
        assert len(a.get('/api/v1/resumes').json()) == 1


def test_composition_root_contains_no_business_routes_or_request_schemas():
    main_file = Path(__file__).parents[1] / 'app/main.py'
    tree = ast.parse(main_file.read_text(encoding='utf-8'))
    assert not any(isinstance(node, ast.ClassDef) for node in tree.body)
    for node in ast.walk(tree):
        for decorator in getattr(node, 'decorator_list', []):
            if isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute):
                assert decorator.func.attr not in {'get', 'post', 'patch', 'put', 'delete', 'websocket'}


def test_transfer_command_registers_models_without_starting_the_web_app():
    result = subprocess.run(
        [sys.executable, '-c',
         'import json, sys; from app.transfer_database import Base; '
         'print(json.dumps(sorted(Base.metadata.tables))); '
         'assert "app.main" not in sys.modules'],
        cwd=Path(__file__).parents[1], capture_output=True, text=True, timeout=30,
    )
    assert result.returncode == 0, result.stderr
    contract = json.loads((Path(__file__).parent / 'fixtures/architecture_contract.json').read_text(encoding='utf-8'))
    assert json.loads(result.stdout) == sorted(contract['tables'])
