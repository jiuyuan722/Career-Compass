import json

import pytest

from app.database import Base, SharedJob, database
from app.import_job_summaries import apply_entries, read_entries, sync_catalogue


@pytest.fixture
def store(tmp_path):
    engine, sessions = database('sqlite:///' + str(tmp_path / 'import.db'))
    Base.metadata.create_all(engine)
    with sessions.begin() as session:
        session.add(SharedJob(id='one', source_key='one', payload={'description': '负责开发系统，熟悉Java'}))
    yield sessions
    engine.dispose()


def entry(**changes):
    return {'id': 'one', 'description': '负责开发系统，熟悉Java', 'duties': [{'text': '开发系统', 'source': '负责开发系统'}], 'qualifications': [{'text': '熟悉Java', 'source': '熟悉Java'}], **changes}


def file(tmp_path, records):
    path = tmp_path / 'summaries.jsonl'
    path.write_text('\n'.join(json.dumps(record, ensure_ascii=False) for record in records), encoding='utf-8')
    return path


def test_import_backups_idempotent_and_never_calls_api(store, tmp_path, monkeypatch):
    from app.integrations import llm
    monkeypatch.setattr(llm, 'generate', lambda *_: pytest.fail('import must not call model'))
    entries = read_entries(file(tmp_path, [entry()]))
    backup = tmp_path / 'backup.json'
    assert apply_entries(store, entries, backup)['saved'] == 1
    assert json.loads(backup.read_text(encoding='utf-8'))[0]['id'] == 'one'
    assert apply_entries(store, entries, tmp_path / 'unused.json')['already_ready'] == 1
    with store() as session:
        state = session.get(SharedJob, 'one').payload['card_summary']
        assert state['generation_method'] == 'assistant_reviewed'
        assert state['duties'][0]['text'] == '开发系统'


def test_stale_jd_not_overwritten(store, tmp_path):
    entries = read_entries(file(tmp_path, [entry(description='旧JD', duties=[], qualifications=[])]))
    assert apply_entries(store, entries, tmp_path / 'backup.json')['stale'] == 1


@pytest.mark.parametrize('records', [[entry(), entry()], [entry(duties=[{'text': '开发', 'source': '不存在'}])], [entry(duties=[{'text': '开发', 'source': '负责开发系统'}] * 3)]])
def test_invalid_entries_are_rejected(tmp_path, records):
    with pytest.raises(ValueError):
        read_entries(file(tmp_path, records))


def test_backup_failure_rolls_back(store, tmp_path):
    backup = tmp_path / 'existing.json'
    backup.write_text('preserve', encoding='utf-8')
    entries = read_entries(file(tmp_path, [entry()]))
    with pytest.raises(FileExistsError):
        apply_entries(store, entries, backup)
    with store() as session:
        assert session.get(SharedJob, 'one').payload['card_summary']['status'] == 'pending'


def test_archive_sync_requires_identical_jd_and_preserves_source(store, tmp_path):
    entries = read_entries(file(tmp_path, [entry()]))
    apply_entries(store, entries, tmp_path / 'backup.json')
    engine, target = database('sqlite:///' + str(tmp_path / 'archive.db'))
    Base.metadata.create_all(engine)
    try:
        with target.begin() as session:
            session.add(SharedJob(id='archive-id', source_key='one', payload={'description': '负责开发系统，熟悉Java', 'company': '原公司'}))
        assert sync_catalogue(store, target) == 1
        assert sync_catalogue(store, target) == 0
        with target.begin() as session:
            row = session.get(SharedJob, 'archive-id')
            assert row.payload['company'] == '原公司'
            assert row.payload['card_summary']['status'] == 'ready'
            row.payload = {**row.payload, 'description': '另一份JD'}
        assert sync_catalogue(store, target) == 0
    finally:
        engine.dispose()
