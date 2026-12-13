"""面试模块：协调规划、提问、回答、评分、语音和复盘。"""
import asyncio
import hashlib
import json
import os
import secrets
import time
from contextlib import aclosing, suppress
from copy import deepcopy
from typing import Literal
from uuid import UUID, uuid4

from fastapi import Depends, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.common.models import Resource
from app.core.database import now
from app.integrations import llm, speech
from app.modules.auth.models import LoginSession
from app.modules.interviews import adaptive as adaptive_interview
from app.modules.interviews import engine as interview_v2
from app.modules.interviews.agent import AGENT_VERSION, is_agent_record
from app.modules.interviews.agent import graph as interview_agent_graph
from app.modules.interviews.models import VoiceSession, VoiceSubmission
from app.modules.users.models import User

LEASE_SECONDS = 8
# 生成、播报、回答均属于有效面试时间；暂停通过 clock_running 控制，不靠题目时长截断。
ACTIVE_STATES = {'ready', 'synthesizing', 'speaking', 'listening', 'finalizing', 'generating'}


def opening_message(resume_snapshot, job_snapshot):
    personal = resume_snapshot.get('content', {}).get('personal', {})
    candidate = personal.get('name') or '同学'
    position = job_snapshot.get('title') or '目标岗位'
    return f'欢迎 {candidate} 参加职途领航模拟面试。本次面试将围绕 {position} 和你选择的简历展开。面试现在开始。'


class Consent(BaseModel):
    consent: bool = False


class ExitChoice(BaseModel):
    action: Literal['complete', 'save', 'discard']


def initial_state():
    """创建语音传输状态；转写草稿与已提交回答分开维护。"""
    return {'state': 'ready', 'clock_running': False, 'connection': '', 'generation': 0, 'last_tick': 0,
            'elapsed_seconds': 0, 'transcript': '', 'prefix': '', 'audio_bytes': 0,
            'question_index': 0, 'played_index': -1, 'receipts': [], 'seq': 0,
            'revisions': [], 'opening_spoken': False, 'playback_purpose': '',
            'usage': {'input_bytes': 0, 'tts_characters': 0}}


def settle(data, stamp):
    """结算本次有效计时；仅在时钟运行且心跳间隔不超过租约时累加，避免计入离线时间。"""
    previous = data.get('last_tick', 0)
    running = data.get('clock_running', data['state'] in ACTIVE_STATES)
    if running and data['state'] not in {'disconnected', 'finished'} and previous and 0 <= stamp - previous <= LEASE_SECONDS:
        data['elapsed_seconds'] = round(data['elapsed_seconds'] + stamp - previous, 3)
    data['last_tick'] = stamp


def view(record):
    if interview_v2.enabled(record):
        return interview_v2.public(record)
    result = deepcopy(record)
    result['questions'] = [adaptive_interview.question_text(text) for text in result.get('questions', [])]
    if result['status'] != 'completed':
        result['turns'] = [{'id': turn['id'], 'question': turn['question'], 'answer': turn['answer'],
                            'assessment_status': turn.get('assessment_status', 'pending')} for turn in result['turns']]
    for turn in result.get('turns', []):
        if 'question' in turn:
            turn['question'] = adaptive_interview.question_text(turn['question'])
    return result


class Coordinator:
    """持久化任务意图，再调用外部模型；写回前重读记录，避免慢响应覆盖新的用户操作。"""
    def __init__(self, sessions):
        self.sessions = sessions
        self.jobs = {}
        self.stopping = False
        self._wake = asyncio.Event()
        self._loop = None

    def wake(self):
        """提交回答后立即唤醒调度器，消除 0.5 秒轮询空等。"""
        if self._loop and not self._loop.is_closed():
            with suppress(RuntimeError):
                self._loop.call_soon_threadsafe(self._wake.set)

    def candidates(self):
        with self.sessions() as session:
            return list(session.scalars(select(Resource.id).where(
                Resource.kind == 'interview',
                Resource.payload['status'].as_string() != 'completed',
                Resource.payload['voice_error'].as_string().is_(None),
                (Resource.id.in_(select(VoiceSession.interview_id))) |
                (Resource.payload['scoring_version'].as_string().in_([interview_v2.VERSION, AGENT_VERSION])))))

    async def run(self):
        """事件驱动 + 兜底周期调度逐题评估、下一题和总结角色，每场次同一角色只保留一个活动任务。"""
        self._loop = asyncio.get_running_loop()
        try:
            while True:
                self._wake.clear()
                active_ids = set(await asyncio.to_thread(self.candidates))
                for key in [k for k, task in self.jobs.items() if task.done() and k[0] not in active_ids]:
                    self.jobs.pop(key, None)
                for rid in active_ids:
                    for role in ('plan', 'assess', 'question', 'summary'):
                        key = (rid, role)
                        if key not in self.jobs or self.jobs[key].done():
                            self.jobs[key] = asyncio.create_task(asyncio.to_thread(self.work, rid, role))
                with suppress(asyncio.TimeoutError):
                    await asyncio.wait_for(self._wake.wait(), timeout=.5)
        finally:
            self.stopping = True
            await asyncio.gather(*self.jobs.values(), return_exceptions=True)

    def work_v2(self, rid, role, current, owner_id=''):
        """执行一个可恢复的 V2 / agent-v3 阶段。
        - agent-v3：快慢双脑真正并行，question 无需等待 assess 完成即可立即出题；仅 summary 等待全部评估完成。
        - evidence-v2：保持原有串行等待语义。"""
        turns = current['turns']
        if current.get('voice_error') or current['status'] == 'completed':
            return
        agent_mode = is_agent_record(current)
        if role == 'plan':
            if not agent_mode or not current.get('pending_plan'):
                return
            try:
                config = llm.resolve({'provider': current['provider'], 'model': current['model']})
                planned = interview_agent_graph.prepare(
                    self.sessions, owner_id, rid, current['job_snapshot'], current['resume_snapshot'], config
                )
            except Exception:
                # 后台 Planner 偶发失败时保留 prepare_fast 默认量表与 Skill，不阻断面试进行
                planned = None
            if self.stopping:
                return
            for _ in range(4):
                try:
                    with self.sessions() as session:
                        record = session.get(Resource, rid)
                        if not record:
                            return
                        latest = deepcopy(record.payload)
                        if not latest.get('pending_plan'):
                            return
                        if planned:
                            latest.update(
                                job_family=planned['job_family'],
                                skill_id=planned['skill_id'],
                                skill_name=planned['skill_name'],
                                rubric=planned['rubric'],
                                plan=planned['plan'],
                                focus_indicators=planned.get('focus_indicators', []),
                                company_brief=planned.get('company_brief', ''),
                                project_cards=planned.get('project_cards', []),
                            )
                            if planned.get('agent_trace'):
                                latest['agent_trace'] = ((latest.get('agent_trace') or []) + planned['agent_trace'])[-60:]
                        latest['pending_plan'] = False
                        record.payload = latest
                        session.commit()
                    self.wake()
                    return
                except StaleDataError:
                    continue
            return
        if agent_mode and current.get('pending_plan'):
            # 若用户在自我介绍阶段极速提交，等待后台 Planner 落库后再评估/出题，避免竞态
            return
        index = next((i for i, t in enumerate(turns) if t.get('assessment_status') == 'pending'), None)
        if role == 'assess' and index is None:
            return
        if role == 'question' and (
            not current.get('pending_question')
            or (not agent_mode and index is not None)
            or current['status'] != 'active'
            or current.get('pending_finish')
        ):
            return
        if role == 'summary' and (not current.get('pending_finish') or index is not None):
            return
        try:
            config = llm.resolve({'provider': current['provider'], 'model': current['model']})
            agent_meta = {}
            if agent_mode:
                if role == 'assess':
                    agent_meta = interview_agent_graph.evaluate_turn(self.sessions, owner_id, current, index, config)
                    result = agent_meta['feedback']
                elif role == 'question':
                    agent_meta = interview_agent_graph.ask(self.sessions, owner_id, current, config)
                    result = agent_meta['question']
                else:
                    agent_meta = interview_agent_graph.summarize_and_remember(self.sessions, owner_id, current, config)
                    result = agent_meta['summary']
            else:
                if role == 'assess':
                    result = interview_v2.assess(current, index, config)
                elif role == 'question':
                    result = interview_v2.ask(current, current['target_minutes'] * 60 - current['elapsed_seconds'], config)
                elif 'final_assessment' not in current:
                    result = interview_v2.final_assessment(current, config)
                else:
                    result = interview_v2.summary(current, config)
            if self.stopping:
                return
            for _ in range(4):
                try:
                    with self.sessions() as session:
                        record = session.get(Resource, rid)
                        if not record:
                            return
                        latest = deepcopy(record.payload)
                        if agent_mode:
                            # 字段级无冲突校验：允许 assess 与 question 并行写回而不互相丢弃
                            if latest['status'] != current['status']:
                                return
                            if role == 'assess':
                                if len(latest['turns']) <= index or latest['turns'][index].get('id') != turns[index].get('id'):
                                    return
                                if latest['turns'][index].get('assessment_status') != 'pending':
                                    return
                            elif role == 'question':
                                if len(latest['turns']) != len(turns) or not latest.get('pending_question') or latest.get('pending_finish'):
                                    return
                            else:
                                if len(latest['turns']) != len(turns) or not latest.get('pending_finish'):
                                    return
                        else:
                            # Never let an old provider response revive or replace newer work.
                            if latest['turns'] != turns or latest['status'] != current['status']:
                                return
                        if agent_mode and agent_meta.get('agent_trace'):
                            base_len = len(current.get('agent_trace') or [])
                            new_entries = agent_meta['agent_trace'][base_len:]
                            latest['agent_trace'] = ((latest.get('agent_trace') or []) + new_entries)[-60:]
                        if role == 'assess':
                            latest['turns'][index].update(feedback=result, assessment_status='done', weight=1)
                            if agent_mode:
                                if agent_meta.get('next_probe_hint'):
                                    latest['next_probe_hint'] = agent_meta['next_probe_hint']
                                if agent_meta.get('fact_check_notes'):
                                    latest['fact_check_notes'] = agent_meta['fact_check_notes']
                        elif role == 'question':
                            if not latest.get('pending_question') or latest.get('pending_finish'):
                                return
                            latest['pending_question'] = False
                            if agent_mode:
                                latest['probe_depth'] = agent_meta.get('probe_depth', latest.get('probe_depth', 1))
                                latest['current_project_id'] = agent_meta.get('current_project_id')
                                if latest.get('next_probe_hint') == current.get('next_probe_hint'):
                                    latest['next_probe_hint'] = agent_meta.get('next_probe_hint', '')
                            if result['action'] == 'finish':
                                if latest.get('interaction') == 'voice':
                                    latest.update(pending_closing=True, completion_reason='natural', early_end=False,
                                                  reverse_response=result.get('reverse_response', ''))
                                else:
                                    latest.update(status='reviewing', pending_finish=True, early_end=False,
                                                  reverse_response=result.get('reverse_response', ''))
                            else:
                                latest['question_snapshots'].append(result)
                                for key, field in [('questions', 'question'), ('topics', 'topic'), ('modules', 'module')]:
                                    latest[key].append(result[field])
                        else:
                            if not latest.get('pending_finish'):
                                return
                            if agent_mode:
                                latest.update(
                                    final_assessment=agent_meta.get('final_assessment'),
                                    summary=result,
                                    status='completed',
                                    pending_finish=False,
                                )
                            elif 'final_assessment' not in current:
                                latest['final_assessment'] = result
                            else:
                                latest.update(summary=result, status='completed', pending_finish=False)
                        record.payload = latest
                        session.commit()
                    return
                except StaleDataError:
                    continue
        except Exception as error:
            with self.sessions() as session:
                record = session.get(Resource, rid)
                if record and record.payload['turns'] == turns and record.payload['status'] == current['status']:
                    code = error.code if isinstance(error, llm.ModelError) else 'validation' if isinstance(error, HTTPException) else 'internal'
                    messages = {
                        'timeout': '模型响应超时，请稍后重试。',
                        'authentication': '模型认证失败，请联系管理员检查配置。',
                        'quota': '模型额度不足，请联系管理员。',
                        'rate_limited': '模型请求过于频繁，请稍后重试。',
                        'validation': '模型连续返回不符合提问或评分规则的内容，请重试。',
                    }
                    record.payload = {**record.payload, 'voice_error': f'{role}_failed',
                                      'voice_error_code': code,
                                      'voice_error_message': messages.get(code, '模型处理暂未成功，请重试。')}
                    with suppress(StaleDataError):
                        session.commit()

    def work(self, rid, role):
        try:
            with self.sessions() as session:
                record = session.get(Resource, rid)
                if not record:
                    return
                current = deepcopy(record.payload)
                owner_id = record.owner_id
                voice = session.get(VoiceSession, rid)
                elapsed = voice.payload['elapsed_seconds'] if voice else current.get('elapsed_seconds', 0)
            if interview_v2.enabled(current):
                return self.work_v2(rid, role, current, owner_id)
            turns = current['turns']
            if current.get('voice_error'):
                return
            index = next((i for i, t in enumerate(turns) if t.get('assessment_status') == 'pending'), None)
            if role == 'assess' and index is None:
                return
            if role == 'question' and not current.get('pending_question'):
                return
            if role == 'summary' and (not current.get('pending_finish') or any(t.get('assessment_status') != 'done' for t in turns)):
                return
            config = llm.resolve({'provider': current['provider'], 'model': current['model']})
            if role == 'assess':
                turn = turns[index]
                result = adaptive_interview.assess(turn['answer'], turn['question'], turn['topic'],
                                                   current['job_snapshot'], current['resume_snapshot'], config)
            elif role == 'question':
                low = bool(current.get('switch_topic') and turns and current['switch_topic'] == turns[-1]['topic']) or (len(turns) >= 2 and all(t.get('feedback', {}).get('score', 100) < 60 for t in turns[-2:]) and turns[-1]['topic'] == turns[-2]['topic'])
                result = adaptive_interview.question(current['job_snapshot'], current['resume_snapshot'], turns,
                                                      current['target_minutes'] * 60 - elapsed, config, low)
            else:
                result = adaptive_interview.summary(turns, current['job_snapshot'], current['resume_snapshot'],
                                                     config, current.get('early_end', False))
            if self.stopping:
                return
            # A response can race another role, but must never overwrite its newer result.
            for _ in range(4):
                try:
                    with self.sessions() as session:
                        record = session.get(Resource, rid)
                        if not record:
                            return
                        latest = deepcopy(record.payload)
                        if role == 'assess':
                            if index >= len(latest['turns']) or latest['turns'][index].get('revision', 1) != turn.get('revision', 1):
                                return
                            latest['turns'][index].update(feedback=result, assessment_status='done')
                            # Recompute weights after asynchronous assessments arrive, in turn order.
                            latest.pop('switch_topic', None)
                            for i, item in enumerate(latest['turns']):
                                previous = latest['turns'][i - 1] if i else {}
                                repeated = (item.get('feedback', {}).get('score', 100) < 60 and
                                            previous.get('feedback', {}).get('score', 100) < 60 and previous.get('topic') == item['topic'])
                                item['weight'] = 1.5 if repeated else 1
                                if repeated and latest['topics'][-1] == item['topic']:
                                    latest['switch_topic'] = item['topic']
                        elif role == 'question':
                            if not latest.get('pending_question') or latest['question_index'] != current['question_index']:
                                return
                            latest['pending_question'] = False
                            if result.action == 'finish':
                                latest.update(status='active', pending_finish=False, pending_closing=True,
                                              completion_reason='natural', early_end=False)
                            else:
                                latest['questions'].append(result.question)
                                latest['topics'].append(result.topic)
                                latest.setdefault('modules', []).append(result.module)
                                if latest.get('switch_topic') and result.topic != latest['switch_topic']:
                                    latest.pop('switch_topic', None)
                        else:
                            # Never publish a review generated from stale/revised answers.
                            if latest['turns'] != turns or not latest.get('pending_finish'):
                                return
                            latest.update(summary=result, status='completed', pending_finish=False)
                        record.payload = latest
                        session.commit()
                    return
                except StaleDataError:
                    continue
        except Exception:
            # Do not persist raw provider exceptions, which may contain credentials or user data.
            with self.sessions() as session:
                record = session.get(Resource, rid)
                if record:
                    record.payload = {**record.payload, 'voice_error': f'{role}_failed'}
                    with suppress(StaleDataError):
                        session.commit()


def install(app, current_user, db):
    sessions = app.state.sessions
    def owned(session, owner_id, rid):
        record = session.get(Resource, str(rid))
        if not record or record.owner_id != owner_id or record.kind != 'interview':
            raise HTTPException(404, '面试不存在')
        if record.payload.get('interaction') != 'voice':
            raise HTTPException(409, '当前会话不是语音面试')
        return record

    @app.post('/api/v1/interviews/{rid}/voice-session')
    def ticket(rid: UUID, payload: Consent, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = owned(session, user.id, rid)
        if not payload.consent:
            raise HTTPException(422, '请先同意语音服务处理本次音频。')
        if record.payload['status'] == 'completed':
            raise HTTPException(409, '面试已结束')
        active = session.scalars(select(VoiceSession).where(VoiceSession.owner_id == user.id)).all()
        if any(row.interview_id != str(rid) and row.payload['state'] in ACTIVE_STATES and
               time.time() - row.payload.get('last_tick', 0) <= LEASE_SECONDS for row in active):
            raise HTTPException(409, '已有其他语音面试正在进行，请先暂停或结束。')
        speech.resolve()
        row = session.get(VoiceSession, str(rid))
        token = secrets.token_urlsafe(32)
        if not row:
            row = VoiceSession(interview_id=str(rid), owner_id=user.id, payload=initial_state(), ticket_expires=0)
            session.add(row)
        else:
            row.payload = {**row.payload, 'transcript': ''}
        row.ticket_hash = hashlib.sha256(token.encode()).hexdigest()
        row.ticket_expires = time.time() + 60
        # The ticket is a WebSocket subprotocol, not a query parameter that access logs retain.
        return {'url': f'/api/v1/interviews/{rid}/voice', 'protocols': ['career-voice', token],
                'expires_in': 60, 'sample_rate': 16000, 'format': 'pcm_s16le'}

    @app.get('/api/v1/interviews/{rid}/voice-state')
    def checkpoint(rid: UUID, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = owned(session, user.id, rid)
        row = session.get(VoiceSession, str(rid))
        state = deepcopy(row.payload) if row else initial_state()
        if time.time() - state['last_tick'] > LEASE_SECONDS and state['state'] in ACTIVE_STATES:
            state['state'] = 'disconnected'
        state['transcript'] = ''
        return {**state, 'interview': view(record.payload)}

    @app.post('/api/v1/interviews/{rid}/exit')
    def exit_interview(rid: UUID, payload: ExitChoice, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = owned(session, user.id, rid)
        if record.payload['status'] == 'completed':
            raise HTTPException(409, '面试已结束。')
        row = session.get(VoiceSession, str(rid))
        if payload.action == 'discard':
            session.execute(delete(VoiceSubmission).where(VoiceSubmission.interview_id == str(rid)))
            session.execute(delete(VoiceSession).where(VoiceSession.interview_id == str(rid)))
            session.delete(record)
            return {'action': 'discarded', 'id': str(rid)}
        data = deepcopy(record.payload)
        if not row:
            row = VoiceSession(interview_id=str(rid), owner_id=user.id, payload=initial_state(), ticket_expires=0)
            session.add(row)
        checkpoint = deepcopy(row.payload)
        settle(checkpoint, time.time())
        checkpoint.update(state='finished' if payload.action == 'complete' else 'paused',
                          clock_running=False, connection='', transcript='', last_tick=0, generation=checkpoint.get('generation', 0) + 1)
        data['elapsed_seconds'] = checkpoint['elapsed_seconds']
        if payload.action == 'save':
            checkpoint['played_index'] = data['question_index'] - 1
        row.payload, row.ticket_hash, row.ticket_expires = checkpoint, None, 0
        if payload.action == 'save':
            data['resumable'] = True
            data['completion_reason'] = None
            record.payload = data
            return view(data)
        for key in ('voice_error', 'voice_error_code', 'voice_error_message'):
            data.pop(key, None)
        data.update(status='reviewing', pending_finish=True, pending_question=False, pending_closing=False,
                    completion_reason='user', early_end=True, resumable=False,
                    elapsed_seconds=checkpoint['elapsed_seconds'])
        record.payload = data
        return view(data)

    @app.patch('/api/v1/interviews/{rid}/turns/{turn_id}/transcript')
    def revise(rid: UUID, turn_id: UUID, payload: dict, user=Depends(current_user, scope='function'), session=Depends(db, scope='function')):
        record = owned(session, user.id, rid)
        if interview_v2.enabled(record.payload):
            raise HTTPException(409, '已提交回答不可修改，请在提交前暂停编辑当前转写。')
        row = session.get(VoiceSession, str(rid))
        if not row or row.payload['state'] != 'paused' or record.payload['status'] != 'active' or record.payload.get('pending_question'):
            raise HTTPException(409, '请在下一道问题准备完成后暂停，再修正上一条转写。')
        text = payload.get('text')
        if not isinstance(text, str) or not text.strip() or len(text) > 10000:
            raise HTTPException(422, '转写必须为 1～10000 字')
        data = deepcopy(record.payload)
        if not data['turns'] or data['turns'][-1]['id'] != str(turn_id):
            raise HTTPException(409, '仅允许修正最近一条回答。')
        turn = data['turns'][-1]
        turn.setdefault('revisions', []).append({'text': turn['answer'], 'at': now()})
        turn.update(answer=text.strip(), revision=turn.get('revision', 1) + 1, assessment_status='pending', weight=1)
        turn.pop('feedback', None)
        data.pop('voice_error', None)
        data.pop('voice_error_code', None)
        data.pop('voice_error_message', None)
        record.payload = data
        return view(data)

    @app.websocket('/api/v1/interviews/{rid}/voice')
    async def socket(ws: WebSocket, rid: UUID):
        protocols = ws.scope.get('subprotocols', [])
        await ws.accept(subprotocol='career-voice' if 'career-voice' in protocols else None)
        origin = ws.headers.get('origin', '')
        allowed = set(os.getenv('ALLOWED_ORIGINS', 'http://127.0.0.1:5173,http://localhost:5173').split(','))
        if not origin or origin not in allowed:
            await ws.close(4403)
            return
        connection = str(uuid4())
        token = protocols[1] if len(protocols) == 2 and protocols[0] == 'career-voice' else ''
        try:
            with sessions() as session:
                login = session.get(LoginSession, hashlib.sha256(ws.cookies.get('career_session', '').encode()).hexdigest())
                if not login or login.expires_at <= now():
                    raise HTTPException(401)
                user = session.get(User, login.owner_id)
                if not user or user.is_admin or not user.enabled or user.must_change_password:
                    raise HTTPException(403)
                record = owned(session, user.id, rid)
                row = session.get(VoiceSession, str(rid))
                if not row or not token or row.ticket_expires < time.time() or not secrets.compare_digest(row.ticket_hash or '', hashlib.sha256(token.encode()).hexdigest()):
                    raise HTTPException(401)
                data = deepcopy(row.payload)
                settle(data, time.time())
                data.update(connection=connection, state='paused', clock_running=False, generation=data['generation'] + 1)
                row.payload, row.ticket_hash = data, None
                session.commit()
                owner_id = user.id
        except (HTTPException, StaleDataError):
            await ws.close(4401)
            return
        config = speech.resolve()
        recognition = None
        draft_transcript = ''
        notices = None
        send_lock = asyncio.Lock()
        last_message = time.monotonic()
        window, window_bytes, window_events = last_message, 0, 0
        stopped = False

        def access(change=None, submission_id=None):
            with sessions() as session:
                active_login = session.get(LoginSession, hashlib.sha256(ws.cookies.get('career_session', '').encode()).hexdigest())
                if not active_login or active_login.expires_at <= now() or active_login.owner_id != owner_id:
                    raise HTTPException(401, '登录已失效，请重新登录。')
                record = owned(session, owner_id, rid)
                row = session.get(VoiceSession, str(rid))
                if row.payload['connection'] != connection:
                    raise HTTPException(409, '会话已在其他页面连接，请重新连接。')
                data = deepcopy(row.payload)
                if submission_id and session.get(VoiceSubmission, (str(rid), submission_id)):
                    return data, deepcopy(record.payload)
                if change:
                    # Background transcription must not renew a dead client's heartbeat lease.
                    if time.monotonic() - last_message <= LEASE_SECONDS:
                        settle(data, time.time())
                    change(data, record)
                    if submission_id:
                        turn = record.payload['turns'][-1]
                        session.add(VoiceSubmission(interview_id=str(rid), submission_id=submission_id,
                            question_index=record.payload['question_index'] - 1, turn_id=turn['id']))
                    data['seq'] += 1
                    row.payload = data
                    session.commit()
                return data, deepcopy(record.payload)

        async def emit(kind, **fields):
            async with send_lock:
                await ws.send_json({'type': kind, **fields})

        async def stop_recognition(final=False):
            nonlocal recognition
            if recognition:
                instance, recognition = recognition, None
                try:
                    if final:
                        await instance.finish()
                finally:
                    await instance.close()

        async def listen(text_mode=False):
            nonlocal recognition, draft_transcript
            data, current = access()
            if current.get('pending_question') or current['status'] != 'active':
                raise HTTPException(409, '面试官正在准备问题。')
            if data['played_index'] != current['question_index']:
                raise HTTPException(409, '请先听完当前问题。')
            if text_mode:
                data, _ = access(lambda d, r: d.update(state='listening'))
                await emit('listening', transcript=draft_transcript)
                return
            prefix = draft_transcript
            async def transcript(text, final):
                nonlocal draft_transcript
                text = (prefix + text).strip()
                if len(text) > 10000:
                    raise HTTPException(422, '回答超过 10000 字，请分段作答。')
                draft_transcript = text
                await emit('transcript', text=text, final=final)
            recognition = speech.Recognition(config)
            try:
                await recognition.start(transcript)
                data, _ = access(lambda d, r: d.update(state='listening'))
                await emit('listening', transcript=draft_transcript)
            except BaseException:
                await stop_recognition()
                raise

        async def updates():
            previous = ''
            while not stopped:
                await asyncio.sleep(.35)
                try:
                    data, current = access()
                    if time.monotonic() - last_message > LEASE_SECONDS:
                        access(lambda d, r: d.update(state='disconnected'))
                        await stop_recognition()
                        await ws.close(4408)
                        return
                    fingerprint = json.dumps(view(current), ensure_ascii=False)
                    if fingerprint != previous:
                        if data['state'] == 'generating' and not current.get('pending_question'):
                            data, current = access(lambda d, r: d.update(state='paused'))
                        previous = fingerprint
                        await emit('interview', interview=view(current), elapsed_seconds=data['elapsed_seconds'])
                except (HTTPException, StaleDataError):
                    await ws.close(4409)
                    return

        async def handle(event):
            nonlocal draft_transcript
            kind = event.get('type')
            data, current = access()
            if kind == 'heartbeat':
                data, _ = access(lambda d, r: None)
                await emit('heartbeat', elapsed_seconds=data['elapsed_seconds'], clock_running=data.get('clock_running', False), state=data['state'])
                return
            if kind == 'play':
                if data['state'] not in {'paused', 'ready', 'generating'} or current.get('pending_question') or current.get('pending_closing') or current['status'] != 'active':
                    raise HTTPException(409, '当前不能播报问题。')
                if event.get('question_index') != current['question_index']:
                    raise HTTPException(409, '当前问题已更新。')
                opening = current['question_index'] == 0 and not current['turns'] and not data.get('opening_spoken')
                question_text = adaptive_interview.question_text(current['questions'][current['question_index']])
                if opening:
                    question_text = opening_message(current['resume_snapshot'], current['job_snapshot'])
                purpose = 'opening' if opening else 'question'
                def begin_audio(d, r):
                    if d['usage']['tts_characters'] >= 60000:
                        raise HTTPException(422, '本场语音播报达到用量上限，请结束面试。')
                    d.update(state='synthesizing', clock_running=True, audio_complete=False, playback_purpose=purpose)
                    d['usage']['tts_characters'] += len(question_text)
                access(begin_audio)
                await emit('audio_start', sample_rate=16000, generation=data['generation'], purpose=purpose,
                           text=question_text if opening else '')
                total = 0
                async with aclosing(speech.synthesize(question_text, config)) as stream:
                    async for chunk in stream:
                        # Check ownership on every chunk; an older connection must not keep playing.
                        latest, _ = access()
                        if latest['state'] not in {'synthesizing', 'speaking'}:
                            return
                        total += len(chunk)
                        if total > 16000 * 2 * 120:
                            raise HTTPException(422, '问题播报过长。')
                        async with send_lock:
                            await ws.send_bytes(chunk)
                access(lambda d, r: d.update(audio_duration=total / 32000, audio_complete=True))
                await emit('audio_end', purpose=purpose)
            elif kind == 'text_closing':
                if not current.get('pending_closing') or current['status'] != 'active':
                    raise HTTPException(409, '当前面试尚未进入自然结束。')
                text = current.get('reverse_response', '') + '感谢你参加职途领航模拟面试。本次面试已结束，请查看复盘与建议。'
                access(lambda d, r: d.update(state='ready', playback_purpose='closing_text'))
                await emit('question_text', purpose='closing', question=text)
            elif kind == 'text_closing_finished':
                if not current.get('pending_closing') or data.get('playback_purpose') != 'closing_text':
                    raise HTTPException(409, '结束语尚未显示。')
                def finish_text(d, record):
                    d.update(state='finished', playback_purpose='')
                    record.payload = {**record.payload, 'status': 'reviewing', 'pending_finish': True,
                                      'pending_closing': False, 'completion_reason': 'natural', 'early_end': False,
                                      'elapsed_seconds': d['elapsed_seconds']}
                _, current = access(finish_text)
                await emit('interview', interview=view(current))
            elif kind == 'play_closing':
                if not current.get('pending_closing') or current['status'] != 'active':
                    raise HTTPException(409, '当前面试尚未进入自然结束。')
                closing_text = '感谢你参加本次职途领航模拟面试。本场面试到此结束，你可以查看本次回答的复盘与建议。'
                if interview_v2.enabled(current) and current.get('reverse_response'):
                    closing_text = current['reverse_response'] + '。' + closing_text
                def begin_closing(d, r):
                    d.update(state='synthesizing', audio_complete=False)
                    d['usage']['tts_characters'] += len(closing_text)
                access(begin_closing)
                await emit('audio_start', sample_rate=16000, generation=data['generation'], purpose='closing')
                total = 0
                try:
                    async with aclosing(speech.synthesize(closing_text, config)) as stream:
                        async for chunk in stream:
                            latest, _ = access()
                            if latest['state'] not in {'synthesizing', 'speaking'}:
                                return
                            total += len(chunk)
                            if total > 16000 * 2 * 30:
                                raise HTTPException(422, '结束语播报过长。')
                            async with send_lock:
                                await ws.send_bytes(chunk)
                except Exception:
                    def skip_closing(d, record):
                        d.update(state='finished', audio_complete=False)
                        record.payload = {**record.payload, 'status': 'reviewing', 'pending_finish': True,
                                          'pending_closing': False, 'completion_reason': 'natural', 'early_end': False}
                    _, current = access(skip_closing)
                    await emit('closing_skipped', interview=view(current))
                    return
                access(lambda d, r: d.update(audio_duration=total / 32000, audio_complete=True))
                await emit('audio_end', purpose='closing')
            elif kind == 'text_question':
                if data['state'] not in {'paused', 'ready', 'generating'} or current.get('pending_question') or current.get('pending_closing') or current['status'] != 'active':
                    raise HTTPException(409, '当前不能显示问题。')
                if event.get('question_index') != current['question_index']:
                    raise HTTPException(409, '当前问题已更新。')
                access(lambda d, r: d.update(clock_running=True))
                opening = current['question_index'] == 0 and not current['turns'] and not data.get('opening_spoken')
                if opening:
                    text = opening_message(current['resume_snapshot'], current['job_snapshot'])
                    access(lambda d, r: d.update(state='ready', playback_purpose='opening', audio_complete=True, audio_duration=0))
                    await emit('question_text', question=text, purpose='opening')
                    return
                access(lambda d, r: d.update(state='ready', played_index=current['question_index'], playback_purpose='question', audio_complete=True, audio_duration=0))
                await emit('question_text', question=adaptive_interview.question_text(current['questions'][current['question_index']]), purpose='question')
                await listen()
            elif kind == 'opening_finished':
                if data['state'] != 'ready' or data.get('playback_purpose') != 'opening' or event.get('text_mode') is not True or not data.get('audio_complete'):
                    raise HTTPException(409, '开场提示尚未显示完成。')
                access(lambda d, r: d.update(opening_spoken=True, playback_purpose=''))
                await handle({'type': 'text_question', 'question_index': current['question_index']})
            elif kind == 'closing_finished':
                if not current.get('pending_closing') or current['status'] != 'active' or data['state'] != 'speaking':
                    raise HTTPException(409, '结束语尚未完成播报。')
                if not data.get('audio_complete') or time.time() - data.get('playback_at', time.time()) + .15 < data.get('audio_duration', 0):
                    raise HTTPException(409, '请等待结束语播报完成。')
                def complete_naturally(d, record):
                    d.update(state='finished', audio_complete=False)
                    record.payload = {**record.payload, 'status': 'reviewing', 'pending_finish': True,
                                      'pending_closing': False, 'completion_reason': 'natural', 'early_end': False,
                                      'elapsed_seconds': d['elapsed_seconds']}
                _, current = access(complete_naturally)
                await emit('interview', interview=view(current))
            elif kind == 'playback_started':
                if data['state'] != 'synthesizing':
                    raise HTTPException(409, '没有待播放的问题。')
                access(lambda d, r: d.update(state='speaking', playback_at=time.time()))
            elif kind == 'playback_finished':
                if data['state'] != 'speaking':
                    raise HTTPException(409, '当前问题未播放。')
                if not data.get('audio_complete') or time.time() - data.get('playback_at', time.time()) + .15 < data.get('audio_duration', 0):
                    raise HTTPException(409, '请等待当前问题完整播报。')
                if data.get('playback_purpose') == 'opening':
                    access(lambda d, r: d.update(state='ready', opening_spoken=True, playback_purpose=''))
                    if event.get('text_mode') is True:
                        await handle({'type': 'text_question', 'question_index': current['question_index']})
                    else:
                        await handle({'type': 'play', 'question_index': current['question_index']})
                    return
                access(lambda d, r: d.update(state='ready', played_index=current['question_index'], playback_purpose=''))
                await listen(event.get('text_mode') is True)
            elif kind in {'resume', 'listen'}:
                if data['state'] not in {'paused', 'ready'} and not (data['state'] == 'generating' and not data.get('clock_running')):
                    raise HTTPException(409, '请等当前问题播报完成。')
                access(lambda d, r: d.update(clock_running=True))
                if current.get('pending_question'):
                    access(lambda d, r: d.update(state='generating'))
                    await emit('interview', interview=view(current), elapsed_seconds=data['elapsed_seconds'])
                    return
                if data['played_index'] != current['question_index']:
                    await handle({'type': 'play', 'question_index': current['question_index']})
                else:
                    await listen(event.get('text_mode') is True)
            elif kind == 'pause':
                # Pause is allowed even during playback; resuming replays that question.
                access(lambda d, r: d.update(state='paused', clock_running=False))
                await emit('paused')
                await stop_recognition(final=False)
            elif kind == 'revise_draft':
                text = event.get('text')
                if data['state'] != 'paused' or not isinstance(text, str) or len(text) > 10000:
                    raise HTTPException(409, '请暂停后修改转写，最多 10000 字。')
                draft_transcript = text.strip()
                await emit('transcript', text=draft_transcript, final=True)
            elif kind in {'answer_end', 'text_answer'}:
                submission = event.get('submission_id')
                if not isinstance(submission, str) or not 1 <= len(submission) <= 80:
                    raise HTTPException(422, '回答提交标识无效。')
                if submission in data['receipts']:
                    await emit('answer_saved', interview=view(current))
                    return
                if event.get('question_index') != current['question_index']:
                    raise HTTPException(409, '当前问题已更新，请刷新会话。')
                if data['state'] not in ({'listening', 'paused'} if kind == 'text_answer' else {'listening'}) or current['status'] != 'active' or current.get('pending_question'):
                    raise HTTPException(409, '当前不能提交回答。')
                access(lambda d, r: d.update(state='finalizing'))
                await stop_recognition(final=kind == 'answer_end')
                if kind == 'text_answer':
                    text = event.get('text')
                    if not isinstance(text, str) or not text.strip() or len(text) > 10000:
                        access(lambda d, r: d.update(state='paused'))
                        raise HTTPException(422, '文字回答必须为 1～10000 字。')
                    draft_transcript = text.strip()
                if not draft_transcript.strip():
                    access(lambda d, r: d.update(state='paused'))
                    raise HTTPException(422, '尚未识别到回答，请继续作答。')
                def save(d, record):
                    if not draft_transcript.strip():
                        d['state'] = 'paused'
                        raise HTTPException(422, '尚未识别到回答，请继续作答。')
                    updated = deepcopy(record.payload)
                    index = updated['question_index']
                    updated['turns'].append({'id': str(uuid4()), 'question': updated['questions'][index],
                        'module': (updated.get('modules') or ['未分类'] * len(updated['questions']))[index],
                        'topic': updated['topics'][index], 'answer': draft_transcript.strip(),
                        'assessment_status': 'pending', 'weight': 1, 'revision': 1})
                    if interview_v2.enabled(updated):
                        updated['turns'][-1]['kind'] = updated['question_snapshots'][index].get('kind', 'question')
                    updated.update(question_index=index + 1, pending_question=True, elapsed_seconds=d['elapsed_seconds'])
                    record.payload = updated
                    d.update(state='generating', transcript='', audio_bytes=0, receipts=(d['receipts'] + [submission])[-200:])
                _, current = access(save, submission_id=submission)
                draft_transcript = ''
                coordinator = getattr(ws.app.state, 'coordinator', None)
                if coordinator is not None:
                    coordinator.wake()
                await emit('answer_saved', interview=view(current))
            elif kind == 'finish':
                if current.get('pending_question'):
                    raise HTTPException(409, '请等待当前问题生成完成后结束。')
                await stop_recognition()
                def finish(d, record):
                    if record.payload['status'] != 'active':
                        raise HTTPException(409, '面试已经结束。')
                    d['state'] = 'finished'
                    record.payload = {**record.payload, 'status': 'reviewing', 'pending_finish': True,
                                      'pending_closing': False, 'completion_reason': 'user', 'early_end': True,
                                      'elapsed_seconds': d['elapsed_seconds']}
                _, current = access(finish)
                await emit('interview', interview=view(current))
            elif kind == 'extend':
                def extend(d, record):
                    if record.payload['status'] != 'active':
                        raise HTTPException(409, '面试已经结束。')
                    record.payload = {**record.payload, 'target_minutes': min(180, record.payload['target_minutes'] + 10)}
                _, current = access(extend)
                await emit('interview', interview=view(current))
            elif kind == 'retry':
                def retry(d, record):
                    updated = deepcopy(record.payload)
                    updated.pop('voice_error', None)
                    updated.pop('voice_error_code', None)
                    updated.pop('voice_error_message', None)
                    record.payload = updated
                    d['state'] = 'paused'
                access(retry)
                await emit('paused')
            else:
                raise HTTPException(409, '不支持此操作。')

        async def safely(event):
            try:
                await handle(event)
            except (HTTPException, StaleDataError, IntegrityError) as error:
                with suppress(Exception):
                    access(lambda d, r: d.update(state='paused') if d.get('state') == 'finalizing' else None)
                await emit('error', code='invalid_state', message=error.detail if isinstance(error, HTTPException) else '会话已更新，请重连。')
            except Exception:
                with suppress(Exception):
                    access(lambda d, r: d.update(state='paused'))
                    await stop_recognition()
                    await emit('error', code='speech_failed', message='语音服务异常，请检查权限、地域和余额后重连。')

        try:
            data, current = access()
            await emit('ready', **data, interview=view(current))
            notices = asyncio.create_task(updates())
            operations = set()
            operation = None
            while True:
                message = await ws.receive()
                if message['type'] == 'websocket.disconnect':
                    break
                last_message = time.monotonic()
                if last_message - window >= 1:
                    window, window_bytes, window_events = last_message, 0, 0
                data, current = access()
                if message.get('bytes') is not None:
                    audio = message['bytes']
                    window_bytes += len(audio)
                    if len(audio) > 16384 or len(audio) % 2 or window_bytes > 128000:
                        await emit('error', code='invalid_audio', message='音频格式或发送速率超限。')
                        continue
                    if data['state'] != 'listening' or not recognition:
                        await emit('error', code='invalid_state', message='请等待问题播报结束后回答。')
                        continue
                    max_bytes = int(os.getenv('SPEECH_MAX_AUDIO_MINUTES', '120')) * 60 * 32000
                    if data['usage']['input_bytes'] + len(audio) > max_bytes:
                        await stop_recognition()
                        access(lambda d, r: d.update(state='paused'))
                        await emit('error', code='limit_reached', message='本场语音时长达到上限，请结束面试。')
                        continue
                    if data['audio_bytes'] + len(audio) > 600 * 32000:
                        await stop_recognition()
                        access(lambda d, r: d.update(state='paused'))
                        await emit('error', code='answer_limit', message='本次回答超过 10 分钟，已暂停录音，请先提交。')
                        continue
                    def used(d, r):
                        d['audio_bytes'] += len(audio)
                        d['usage']['input_bytes'] += len(audio)
                    access(used)
                    try:
                        await asyncio.wait_for(recognition.send(audio), 5)
                    except HTTPException as exc:
                        await stop_recognition()
                        access(lambda d, r: d.update(state='paused'))
                        await emit('error', code='answer_limit', message=exc.detail)
                    continue
                raw = message.get('text', '')
                window_events += 1
                if len(raw) > 16000 or window_events > 30:
                    await emit('error', code='rate_limited', message='控制事件过大或过于频繁。')
                    continue
                try:
                    event = json.loads(raw)
                    if not isinstance(event, dict):
                        raise ValueError()
                except (ValueError, TypeError):
                    await emit('error', code='invalid_event', message='控制事件格式无效。')
                    continue
                if event.get('type') == 'heartbeat':
                    await safely(event)
                elif event.get('type') == 'playback_started':
                    # These must remain responsive while TTS streams or ASR finalizes.
                    await safely(event)
                elif event.get('type') == 'pause':
                    pause_task = asyncio.create_task(safely(event))
                    operations.add(pause_task)
                    pause_task.add_done_callback(operations.discard)
                elif operation and not operation.done():
                    await emit('error', code='busy', message='正在处理上一操作，请稍候。')
                else:
                    operation = asyncio.create_task(safely(event))
                    operations.add(operation)
                    operation.add_done_callback(operations.discard)
        except (WebSocketDisconnect, HTTPException, StaleDataError):
            pass
        except Exception:
            with suppress(Exception):
                await emit('error', code='speech_failed', message='语音连接异常，已保存文字草稿，请重新连接。')
        finally:
            stopped = True
            if notices:
                notices.cancel()
                await asyncio.gather(notices, return_exceptions=True)
            for task in locals().get('operations', set()):
                task.cancel()
            await asyncio.gather(*locals().get('operations', set()), return_exceptions=True)
            with suppress(Exception):
                await stop_recognition()
                draft_transcript = ''
                def checkpoint_exit(d, record):
                    d.update(state='disconnected', connection='', transcript='')
                    if record.payload['status'] == 'active':
                        d['played_index'] = record.payload['question_index'] - 1
                        record.payload = {**record.payload, 'resumable': True}
                access(checkpoint_exit)
            with suppress(Exception):
                await ws.close()
