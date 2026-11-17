"""Exercise transactional transfer against an isolated PostgreSQL database."""
import os
import pytest
from sqlalchemy import create_engine, select
from app.database import Base, User, SharedJob, QuestionCatalogueLock, VoiceSession
from app.transfer_database import transfer


def test_reject_non_postgres_target(tmp_path):
    source = tmp_path / 'source.db'
    source.touch()
    with pytest.raises(ValueError, match='PostgreSQL'):
        transfer(source, 'sqlite:///target.db', tmp_path / 'backups')


def test_orphans_block_transfer_before_target_connection(tmp_path):
    import sqlite3
    source = tmp_path / 'source.db'
    with sqlite3.connect(source) as conn:
        conn.executescript('CREATE TABLE parents(id INTEGER PRIMARY KEY); CREATE TABLE children(id INTEGER PRIMARY KEY, parent_id INTEGER REFERENCES parents(id)); INSERT INTO children VALUES(1,99);')
    with pytest.raises(ValueError, match='orphan'):
        transfer(source, 'postgresql+psycopg://invalid', tmp_path / 'backups')
    assert len(list((tmp_path / 'backups').glob('*.db'))) == 1


@pytest.mark.skipif(not os.getenv('TEST_POSTGRES_URL'), reason='Requires isolated PostgreSQL')
def test_transfer_preserves_content_and_rejects_overwrite(tmp_path):
    from sqlalchemy import text
    url = os.environ['TEST_POSTGRES_URL']
    source = tmp_path / 'source.db'
    src = create_engine(f'sqlite:///{source.as_posix()}')
    dst = create_engine(url)
    Base.metadata.create_all(src)
    Base.metadata.create_all(dst)
    for engine in (src, dst):
        with engine.begin() as conn:
            conn.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)'))
            conn.execute(text("INSERT INTO alembic_version VALUES ('0010')"))
    try:
        with src.begin() as conn:
            conn.execute(User.__table__.insert(), dict(id='u1', email='学生', name='测试', password_hash='hash', is_admin=True, personal_info={'学校': '郑大'}))
            conn.execute(SharedJob.__table__.insert(), dict(id='j1', source_key='source:1', payload={'jd': 'Java\n开发', 'salary': None}))
            conn.execute(QuestionCatalogueLock.__table__.insert(), dict(id=1, value=7))
            conn.execute(VoiceSession.__table__.insert(), dict(interview_id='deleted-interview', owner_id='u1', ticket_expires=0, payload={'state': 'disconnected'}))
        with dst.begin() as conn:
            conn.execute(QuestionCatalogueLock.__table__.insert(), dict(id=1, value=0))
        with pytest.raises(ValueError, match='orphan'):
            transfer(source, url, tmp_path / 'backups')
        result = transfer(source, url, tmp_path / 'backups', quarantine_orphans=True)
        assert result['counts']['users'] == result['counts']['shared_jobs'] == 1
        assert os.path.isfile(result['backup'])
        assert result['quarantined'] == 1
        from pathlib import Path
        assert Path(result['backup']).with_suffix('.orphans.json').is_file()
        with dst.connect() as conn:
            assert conn.execute(select(User.personal_info)).scalar_one() == {'学校': '郑大'}
            assert conn.execute(select(QuestionCatalogueLock.value)).scalar_one() == 7
        with pytest.raises(ValueError, match='not empty'):
            transfer(source, url, tmp_path / 'backups', quarantine_orphans=True)
        with dst.connect() as conn:
            assert conn.execute(select(SharedJob.payload)).scalar_one()['jd'] == 'Java\n开发'
    finally:
        Base.metadata.drop_all(dst)
        with dst.begin() as conn:
            conn.execute(text('DROP TABLE alembic_version'))
        src.dispose()
        dst.dispose()
