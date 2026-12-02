"""Voice workflow contracts: explicit submission, no interruptions and owner isolation."""
import json
import time
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from test_main import app, client, inputs, register


def test_legacy_question_view_omits_hints_without_mutation():
    from app.modules.interviews.voice import view
    question = '你负责哪些部分（如后端、数据库）？'
    record = {'status': 'active', 'questions': [question],
              'turns': [{'id': 'turn', 'question': question, 'answer': '后端'}]}
    result = view(record)
    assert result['questions'] == ['你负责哪些部分？']
    assert result['turns'][0]['question'] == '你负责哪些部分？'
    assert record['turns'][0]['question'] == question


@pytest.fixture()
def voice(client, monkeypatch):
    from app.integrations import speech
    from app.modules.interviews import adaptive as adaptive_interview
    from app.modules.interviews import engine as interview_v2
    monkeypatch.setattr(interview_v2, 'prepare', lambda *args: {'scoring_version': adaptive_interview.SCORING_VERSION, 'question_snapshots': [{'question': '请做一个简短的自我介绍。', 'topic': '自我介绍', 'module': adaptive_interview.INTERVIEW_MODULES[0]}]})
    monkeypatch.setenv('DASHSCOPE_API_KEY', 'voice-test-secret')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'model-test-secret')
    monkeypatch.setenv('AI_PROVIDER', 'deepseek')
    monkeypatch.setattr(adaptive_interview, 'question', lambda *a, **k: adaptive_interview.QuestionDecision(
        action='ask', question='请介绍 SQL 项目的验证过程。', topic='项目验证'))
    monkeypatch.setattr(adaptive_interview, 'assess', lambda answer, *a, **k: {
        'score': 75, 'clarity': 3, 'method': 3, 'result': 3, 'evidence': answer,
        'suggestion': '补充结果证据', 'resume_gap_note': ''})
    monkeypatch.setattr(adaptive_interview, 'summary', lambda *a, **k: {
        'average': 75 if a[0] else None, 'suggestions': [], 'early_end': a[-1]})

    class Recognition:
        def __init__(self, config):
            self.audio = bytearray()
        async def start(self, on_text):
            self.on_text = on_text
        async def send(self, data):
            self.audio.extend(data)
            await self.on_text('我用 SQL 验证了项目结果。', False)
        async def finish(self):
            await self.on_text('我用 SQL 验证了项目结果。', True)
        async def close(self):
            pass

    async def synthesize(text, config):
        yield b'\x00\x00' * 1600

    monkeypatch.setattr(speech, 'Recognition', Recognition)
    monkeypatch.setattr(speech, 'synthesize', synthesize)
    register(client)
    _, version, job = inputs(client)
    response = client.post('/api/v1/interviews', json={
        'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model',
        'interaction': 'voice', 'voice_consent': True})
    assert response.status_code == 201, response.text
    return response.json()


def control(ws, event, **fields):
    ws.send_json({'type': event, 'event_id': str(uuid4()), **fields})


def test_voice_interview_starts_with_self_introduction_and_can_be_saved_or_discarded(client, voice):
    interview_id = voice['id']
    assert voice['questions'][0] == '请做一个简短的自我介绍。'
    assert voice['topics'][0] == '自我介绍'
    assert voice['modules'][0] == '自我介绍与求职动机'

    root = f'/api/v1/interviews/{interview_id}'
    saved = client.post(root + '/exit', json={'action': 'save'})
    assert saved.status_code == 200, saved.text
    assert saved.json()['status'] == 'active'
    assert saved.json()['resumable'] is True
    state = client.get(root + '/voice-state').json()
    assert state['transcript'] == ''
    assert state['interview']['turns'] == []

    discarded = client.post(root + '/exit', json={'action': 'discard'})
    assert discarded.status_code == 200, discarded.text
    assert client.get(root).status_code == 404


def test_opening_uses_candidate_name_when_available_and_falls_back_safely():
    from app.modules.interviews.voice import opening_message
    job = {'title': '数据分析师'}
    assert opening_message({'content': {'personal': {'name': '王明'}}}, job).startswith('欢迎 王明 参加')
    assert opening_message({'content': {'personal': {}}}, job).startswith('欢迎 同学 参加')


def test_user_completing_interview_reviews_submitted_answers_without_closing(client, voice):
    root = f"/api/v1/interviews/{voice['id']}"
    response = client.post(root + '/exit', json={'action': 'complete'})
    assert response.status_code == 200, response.text
    assert response.json()['status'] == 'reviewing'
    assert response.json()['completion_reason'] == 'user'
    assert response.json()['pending_closing'] is False
    assert response.json()['turns'] == []


def until(ws, kind):
    for _ in range(30):
        message = ws.receive()
        if message.get('text'):
            event = json.loads(message['text'])
            if event['type'] == 'error' and kind != 'error':
                raise AssertionError(f'Unexpected voice event while waiting for {kind}: {event}')
            if event['type'] == kind:
                return event
    raise AssertionError(f'Missing event {kind}')


def connect(client, interview):
    root = f"/api/v1/interviews/{interview['id']}"
    response = client.post(root + '/voice-session', json={'consent': True})
    assert response.status_code == 200, response.text
    return root, response.json()


def finish_opening_and_first_question(ws):
    control(ws, 'play', question_index=0)
    assert until(ws, 'audio_start')['purpose'] == 'opening'
    assert until(ws, 'audio_end')['purpose'] == 'opening'
    control(ws, 'playback_started')
    control(ws, 'playback_finished')
    assert until(ws, 'audio_start')['purpose'] == 'question'
    assert until(ws, 'audio_end')['purpose'] == 'question'
    control(ws, 'playback_started')
    control(ws, 'playback_finished')
    until(ws, 'listening')


def wait_interview(client, root, predicate):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        data = client.get(root).json()
        if predicate(data):
            return data
        time.sleep(.03)
    raise AssertionError(f'Interview did not reach expected state: {data}')


def test_voice_requires_consent_and_missing_configuration_is_explicit(client, monkeypatch):
    register(client)
    _, version, job = inputs(client)
    data = {'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model', 'interaction': 'voice'}
    assert client.post('/api/v1/interviews', json=data).status_code == 422
    monkeypatch.delenv('DASHSCOPE_API_KEY', raising=False)
    response = client.post('/api/v1/interviews', json={**data, 'voice_consent': True})
    assert response.status_code == 503
    assert '语音' in response.text


def test_interview_accepts_unconfirmed_inputs_with_text_and_keeps_snapshots(client, monkeypatch):
    register(client)
    resume = client.post('/api/v1/resumes/text', json={'name': '项目简历', 'text': '我使用 Java 完成课程项目。'}).json()
    version = resume['versions'][0]
    job = client.post('/api/v1/jobs', json={'title': 'Java 开发', 'description': '负责 Java 服务开发。'}).json()
    assert version['status'] == 'needs_confirmation'
    assert job['status'] == 'needs_confirmation'
    monkeypatch.setenv('DASHSCOPE_API_KEY', 'voice-test-secret')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'model-test-secret')
    monkeypatch.setenv('AI_PROVIDER', 'deepseek')
    from app.modules.interviews import engine as interview_v2
    monkeypatch.setattr(interview_v2.llm, 'generate', lambda schema, *a: schema(adaptations=[], focus=['经历']))
    payload = {'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'model',
               'interaction': 'voice', 'voice_consent': True}
    response = client.post('/api/v1/interviews', json=payload)
    assert response.status_code == 201, response.text
    interview = response.json()
    assert interview['resume_snapshot']['status'] == 'needs_confirmation'
    assert interview['job_snapshot']['status'] == 'needs_confirmation'
    assert interview['resume_snapshot']['text'] == version['text']
    assert interview['job_snapshot']['description'] == job['description']
    text_interview = client.post('/api/v1/interviews', json={
        'resume_version_id': version['id'], 'job_id': job['id'], 'mode': 'rules',
    })
    assert text_interview.status_code == 201, text_interview.text
    assert client.post('/api/v1/matches', json=payload).status_code == 409
    assert client.get('/api/v1/resumes').json()[0]['versions'][0]['status'] == 'needs_confirmation'
    assert client.get('/api/v1/jobs').json()[0]['status'] == 'needs_confirmation'


def test_voice_only_submits_after_answer_end_and_rejects_interruption(client, voice):
    root, connection = connect(client, voice)
    assert 'voice-test-secret' not in json.dumps(connection)
    with client.websocket_connect(connection['url'], subprotocols=connection['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        until(ws, 'ready')
        control(ws, 'play', question_index=0)
        assert until(ws, 'audio_start')['purpose'] == 'opening'
        assert until(ws, 'audio_end')['purpose'] == 'opening'
        control(ws, 'listen')
        assert until(ws, 'error')['code'] == 'invalid_state'
        control(ws, 'playback_started')
        control(ws, 'playback_finished')
        assert until(ws, 'audio_start')['purpose'] == 'question'
        until(ws, 'audio_end')
        control(ws, 'playback_started')
        control(ws, 'playback_finished')
        until(ws, 'listening')
        ws.send_bytes(b'\x00\x00' * 1600)
        until(ws, 'transcript')
        assert client.get(root).json()['turns'] == []
        control(ws, 'answer_end', submission_id='one-answer', question_index=0)
        until(ws, 'answer_saved')
    current = client.get(root).json()
    assert len(current['turns']) == 1
    assert current['turns'][0]['answer'] == '我用 SQL 验证了项目结果。'
    assert client.get(root + '/review').json()['turns'][0]['module'] == '自我介绍与求职动机'
    assert 'feedback' not in current['turns'][0]
    assert client.post(root + '/answers', json={'answer': '绕过语音状态机', 'question_index': 1}).status_code == 409


def test_voice_ticket_is_one_use_owner_scoped_and_origin_checked(client, voice):
    root, connection = connect(client, voice)
    with client.websocket_connect(connection['url'], subprotocols=connection['protocols'], headers={'origin': 'https://untrusted.invalid'}) as ws:
        assert ws.receive()['type'] == 'websocket.close'
    with client.websocket_connect(connection['url'], subprotocols=connection['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        until(ws, 'ready')
    with client.websocket_connect(connection['url'], subprotocols=connection['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        assert ws.receive()['type'] == 'websocket.close'
    other = TestClient(client.app)
    register(other, 'other-voice-owner')
    assert other.get(root + '/voice-state').status_code == 404
    assert other.post(root + '/voice-session', json={'consent': True}).status_code == 404


def test_pause_keeps_draft_in_live_session_but_never_persists_it(client, voice):
    root, connection = connect(client, voice)
    with client.websocket_connect(connection['url'], subprotocols=connection['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        until(ws, 'ready')
        finish_opening_and_first_question(ws)
        assert client.get(root + '/voice-state').json()['clock_running'] is True
        ws.send_bytes(b'\x00\x00' * 1600)
        until(ws, 'transcript')
        control(ws, 'pause')
        until(ws, 'paused')
        state = client.get(root + '/voice-state').json()
        assert state['state'] == 'paused' and state['transcript'] == ''
        assert state['clock_running'] is False
        assert client.get(root).json()['turns'] == []
        control(ws, 'revise_draft', text='我使用 SQL 对比优化前后的结果。')
        until(ws, 'transcript')
        control(ws, 'resume')
        until(ws, 'listening')
        assert client.get(root + '/voice-state').json()['clock_running'] is True
        assert client.get(root).json()['turns'] == []


def test_idempotent_submission_reconnect_revision_and_review(client, voice):
    root, connection = connect(client, voice)
    with client.websocket_connect(connection['url'], subprotocols=connection['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        until(ws, 'ready')
        control(ws, 'text_answer', text='我通过 SQL 对比验证结果。', submission_id='stable-id', question_index=0)
        until(ws, 'answer_saved')
        control(ws, 'text_answer', text='重复提交不应创建新回答', submission_id='stable-id', question_index=0)
        until(ws, 'answer_saved')
        current = wait_interview(client, root, lambda d: not d.get('pending_question'))
        assert len(current['turns']) == 1
        assert current['turns'][0]['answer'] == '我通过 SQL 对比验证结果。'
    root, second = connect(client, voice)
    with client.websocket_connect(second['url'], subprotocols=second['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        until(ws, 'ready')
        current = client.get(root).json()
        turn = current['turns'][-1]
        response = client.patch(root + '/turns/' + turn['id'] + '/transcript', json={'text': '我通过 SQL 对比前后指标，验证项目结果。'})
        assert response.status_code == 200, response.text
        assert 'feedback' not in response.json()['turns'][0]
        control(ws, 'text_answer', text='迟到的上一轮提交', submission_id='old-round', question_index=0)
        assert until(ws, 'error')['code'] == 'invalid_state'
        control(ws, 'finish')
        until(ws, 'interview')
        finished = wait_interview(client, root, lambda d: d['status'] == 'completed')
        assert finished['turns'][0]['feedback']['evidence'] == '我通过 SQL 对比前后指标，验证项目结果。'
        assert finished['turns'][0]['revisions'][0]['text'] == '我通过 SQL 对比验证结果。'
        assert finished['summary']['early_end'] is True


def test_natural_finish_plays_closing_before_review(client, monkeypatch, voice):
    from app.modules.interviews import adaptive as adaptive_interview
    from app.modules.interviews.adaptive import QuestionDecision

    monkeypatch.setattr(adaptive_interview, 'question', lambda *args, **kwargs: QuestionDecision(action='finish'))
    root, connection = connect(client, voice)
    with client.websocket_connect(connection['url'], subprotocols=connection['protocols'], headers={'origin': 'http://127.0.0.1:5173'}) as ws:
        until(ws, 'ready')
        finish_opening_and_first_question(ws)
        control(ws, 'text_answer', text='我在项目中完成自我介绍。', submission_id='self-introduction', question_index=0)
        until(ws, 'answer_saved')
        current = wait_interview(client, root, lambda value: value.get('pending_closing'))
        assert current['status'] == 'active'
        control(ws, 'play_closing')
        assert until(ws, 'audio_start')['purpose'] == 'closing'
        until(ws, 'audio_end')
        control(ws, 'playback_started')
        control(ws, 'closing_finished')
        reviewed = wait_interview(client, root, lambda value: value['status'] == 'completed')
        assert reviewed['completion_reason'] == 'natural'
        assert len(reviewed['turns']) == 1


def test_voice_clock_runs_through_ai_waits_and_stops_only_on_pause_or_disconnect():
    from app.modules.interviews.voice import initial_state
    from app.modules.interviews.voice import settle
    state = initial_state()
    state.update(state='speaking', clock_running=True, last_tick=100)
    settle(state, 103)
    state['state'] = 'synthesizing'
    settle(state, 110)
    state['state'] = 'generating'
    settle(state, 111)
    state['state'] = 'listening'
    settle(state, 112)
    state.update(state='paused', clock_running=False)
    settle(state, 120)
    state.update(state='listening', clock_running=True)
    settle(state, 140)  # lease lost; cannot trust the intervening time.
    assert state['elapsed_seconds'] == 12


def test_interviewer_context_omits_contact_details_but_keeps_project_evidence():
    from app.modules.interviews.adaptive import context
    result = context({'title': 'SQL 开发', 'description': '联系 hr@example.com', 'requirements': []},
                     {'text': '电话 13811111111 邮箱 user@example.com；项目使用 SQL 验证结果。',
                      'content': {'projects': [{'description': '使用 SQL', 'phone': '13911111111'}]}})
    payload = json.dumps(result, ensure_ascii=False)
    assert '13811111111' not in payload and '13911111111' not in payload and '@example.com' not in payload
    assert '项目使用 SQL 验证结果' in payload


def test_restart_recovers_pending_roles_and_account_deletion_cleans_voice_records(client, voice):
    from app.database import Resource
    from app.modules.interviews.voice import Coordinator
    root, connection = connect(client, voice)
    with client.app.state.sessions() as session:
        record = session.get(Resource, voice['id'])
        data = dict(record.payload)
        data['turns'] = [{'id': str(uuid4()), 'question': data['questions'][0], 'topic': data['topics'][0],
                          'answer': '我使用 SQL 对比指标。', 'assessment_status': 'pending', 'weight': 1, 'revision': 1}]
        data.update(status='reviewing', question_index=1, pending_finish=True, early_end=True)
        record.payload = data
        session.commit()
    # A new coordinator discovers intent from the DB, without the original socket or process task.
    restarted = Coordinator(client.app.state.sessions)
    restarted.work(voice['id'], 'assess')
    restarted.work(voice['id'], 'summary')
    finished = client.get(root).json()
    assert finished['status'] == 'completed' and finished['summary']['average'] == 75
    assert client.delete('/api/v1/auth/account').status_code == 204
    assert client.get(root + '/voice-state').status_code == 401


def test_voice_migration_round_trip_preserves_existing_account(tmp_path, monkeypatch):
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, text, inspect
    url = f"sqlite:///{(tmp_path / 'voice-migration.db').as_posix()}"
    monkeypatch.setenv('DATABASE_URL', url)
    config = Config(str(Path(__file__).resolve().parents[1] / 'alembic.ini'))
    command.upgrade(config, '0004')
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(text("INSERT INTO users (id,email,name,password_hash,is_admin) VALUES ('old-user','old-account','原有用户','existing',0)"))
    command.upgrade(config, 'head')
    assert {'voice_sessions', 'voice_submissions'} <= set(inspect(engine).get_table_names())
    command.downgrade(config, '0004')
    assert not {'voice_sessions', 'voice_submissions'} & set(inspect(engine).get_table_names())
    with engine.connect() as connection:
        assert connection.execute(text("SELECT name FROM users WHERE id='old-user'")).scalar() == '原有用户'
    engine.dispose()

@pytest.mark.parametrize('action', ['discard', 'complete'])
def test_exit_recovers_from_ai_error_and_respects_foreign_keys(client, voice, action):
    from sqlalchemy import event
    from app.database import Resource, VoiceSession
    @event.listens_for(client.app.state.engine, 'checkout')
    def foreign_keys(connection, *_):
        connection.execute('PRAGMA foreign_keys=ON')
    rid=voice['id']
    with client.app.state.sessions() as session:
        record=session.get(Resource,rid)
        record.payload={**record.payload,'voice_error':'question_failed','voice_error_code':'validation'}
        session.commit()
    result=client.post(f'/api/v1/interviews/{rid}/exit',json={'action':action})
    assert result.status_code==200
    if action=='discard':
        with client.app.state.sessions() as session:
            assert session.get(Resource,rid) is None
            assert session.get(VoiceSession,rid) is None
    else:
        assert result.json()['status']=='reviewing'
        assert not result.json().get('voice_error')
