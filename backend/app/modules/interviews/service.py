"""面试模块：协调规划、提问、回答、评分、语音和复盘。
应用服务负责业务流程；共享依赖由当前应用的 AppContext 注入。"""
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.common.context import AppContext

import base64
from contextlib import aclosing
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import delete
from sqlalchemy.orm.exc import StaleDataError

from app.integrations import llm as llm
from app.integrations import speech as speech
from app.modules.interviews import adaptive as adaptive_interview
from app.modules.interviews import engine as interview_v2
from app.modules.interviews import question_bank as interview_questions
from app.modules.interviews import voice as voice_interview
from app.modules.interviews.agent import graph as interview_agent_graph
from app.modules.interviews.agent import is_agent_enabled
from app.modules.interviews.models import VoiceSession, VoiceSubmission
from app.modules.interviews.schemas import (
    Answer,
    InterviewExtend,
    InterviewFinish,
    InterviewStart,
)
from app.modules.matching import legacy as analysis


class Service:
    def __init__(self, context: "AppContext"):
        self.context = context

    def interview_inputs(self, session, user, payload):
        version = self.context.resources.resource(session, user, payload.resume_version_id, 'version').payload
        job = self.context.resources.resource(session, user, payload.job_id, 'job').payload
        if not version.get('text', '').strip() or not job.get('description', '').strip():
            raise HTTPException(409, '简历或岗位缺少可用内容')
        return version, job

    async def speech_preflight_tts(self, user):
        config = speech.resolve()
        audio = bytearray()
        try:
            async with aclosing(speech.synthesize(speech.PREFLIGHT_TTS_TEXT, config)) as stream:
                async for chunk in stream:
                    audio.extend(chunk)
                    if len(audio) > 2 * 1024 * 1024:
                        raise HTTPException(503, '语音测试响应过大，请稍后重试。')
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, '语音播报服务暂不可用，请检查模型权限、地域和网络。') from None
        if not audio or len(audio) % 2:
            raise HTTPException(503, '语音播报服务未返回有效音频。')
        return {'sample_rate': 16000, 'audio_base64': base64.b64encode(audio).decode('ascii')}

    async def speech_preflight_asr(self, request: Request, user):
        pcm = await request.body()
        if len(pcm) > 320000:
            raise HTTPException(413, '设备检测录音不能超过 10 秒。')
        if len(pcm) < 3200 or len(pcm) % 2:
            raise HTTPException(422, '请朗读测试句后再提交检测。')
        try:
            transcript = await speech.recognize_audio(pcm, speech.resolve())
        except HTTPException:
            raise
        except Exception:
            raise HTTPException(503, '语音识别服务暂不可用，请检查模型权限、地域和网络。') from None
        return {'transcript': transcript}

    def start_interview(self, payload: InterviewStart, user, session):
        """校验所选简历、目标岗位与语音授权，创建固定快照的面试场次。"""
        if payload.interaction == 'voice':
            speech.resolve()
        version, job = self.interview_inputs(session, user, payload)
        model_config = llm.resolve() if payload.mode == 'model' else None
        if payload.mode == 'model':
            interview_id = str(uuid4())
            if is_agent_enabled():
                policy = interview_agent_graph.prepare_fast(job, version)
            else:
                policy = interview_v2.prepare(job, version, payload.target_minutes, model_config)
            first = policy['question_snapshots'][0]
            record = self.context.resources.put(session, user, 'interview', {
                'id': interview_id,
                'resume_version_id': version['id'], 'job_id': job['id'], 'resume_snapshot': version, 'job_snapshot': job,
                'interview_version': adaptive_interview.INTERVIEW_VERSION, 'status': 'active', 'question_index': 0,
                'questions': [first['question']], 'topics': [first['topic']], 'modules': [first['module']],
                'turns': [], 'target_minutes': payload.target_minutes, 'elapsed_seconds': 0, 'summary': None,
                'interaction': payload.interaction, **analysis.metadata(payload.mode, model_config), **policy,
                'bank_snapshots': interview_questions.matching(session, job),
            })
            if policy.get('pending_plan'):
                session.commit()
                if getattr(self.context, 'coordinator', None) is not None:
                    self.context.coordinator.wake()
            return interview_v2.public(record.payload)
        return self.context.resources.put(session, user, 'interview', {'resume_version_id': version['id'], 'job_id': job['id'], 'resume_snapshot': version, 'job_snapshot': job, 'status': 'active', 'question_index': 0, 'questions': analysis.questions(job, version, payload.mode, model_config), 'turns': [], 'followup_used': False, **analysis.metadata(payload.mode, model_config)}).payload

    def interview_view(self, payload):
        if interview_v2.enabled(payload):
            return interview_v2.public(payload)
        if payload.get('interaction') == 'voice':
            return voice_interview.view(payload)
        if payload.get('interview_version') == adaptive_interview.INTERVIEW_VERSION and payload['status'] == 'active':
            return {**payload, 'turns': [{'question': turn['question'], 'answer': turn['answer']} for turn in payload['turns']]}
        return payload

    def list_interviews(self, user, session):
        return [self.interview_view(r.payload) for r in self.context.resources.collection(session, user, 'interview')]

    def interview(self, interview_id: UUID, user, session):
        return self.interview_view(self.context.resources.resource(session, user, interview_id, 'interview').payload)

    def review_interview(self, interview_id: UUID, user, session):
        """读取场次复盘，未完整结束时按已有提交记录提供部分评价。"""
        current = self.context.resources.resource(session, user, interview_id, 'interview').payload
        if interview_v2.enabled(current):
            return interview_v2.public(current, review=True)
        turns = [{**turn} for turn in current['turns']]
        for turn in turns:
            if turn.get('assessment_status') not in (None, 'done'):
                turn.pop('feedback', None)
        result = {**current, 'turns': turns}
        if current['status'] != 'completed':
            assessed = [turn for turn in turns if turn.get('feedback')]
            weight = sum(turn.get('weight', 1) for turn in assessed)
            score = round(sum(turn['feedback']['score'] * turn.get('weight', 1) for turn in assessed) / weight) if weight else None
            result['summary'] = {
                'average': score, 'grade': adaptive_interview.grade(score) if score is not None else '未评价',
                'suggestions': list(dict.fromkeys(turn['feedback']['suggestion'] for turn in assessed if turn['feedback'].get('suggestion'))),
                'scoring_note': '阶段性评分仅汇总已提交且已评估的回答，未考察内容不计分。',
            }
        return result

    def delete_interview(self, interview_id: UUID, user, session):
        record = self.context.resources.resource(session, user, interview_id, 'interview')
        session.execute(delete(VoiceSubmission).where(VoiceSubmission.interview_id == str(interview_id)))
        session.execute(delete(VoiceSession).where(VoiceSession.interview_id == str(interview_id)))
        session.delete(record)

    def submit(self, interview_id: UUID, payload: Answer, user, session):
        """提交当前题答案并校验题目进度；V2 后续评分与出题由协调器异步处理。"""
        record = self.context.resources.resource(session, user, interview_id, 'interview')
        current = record.payload
        if current.get('interaction') == 'voice':
            raise HTTPException(409, '请使用语音会话的回答结束按钮提交。')
        if current['status'] != 'active' or current['question_index'] != payload.question_index:
            raise HTTPException(409, '当前问题已处理，请刷新会话')
        if not payload.answer.strip():
            raise HTTPException(422, '回答不能为空')
        if interview_v2.enabled(current):
            if current.get('pending_question') or current['question_index'] >= len(current['questions']):
                raise HTTPException(409, '请等待下一题准备完成')
            index = current['question_index']
            question = current['question_snapshots'][index]
            turn = {'id': str(uuid4()), 'question': question['question'], 'module': question['module'],
                    'topic': question['topic'], 'kind': question.get('kind', 'question'),
                    'answer': payload.answer.strip(), 'assessment_status': 'pending', 'revision': 1, 'weight': 1}
            record.payload = {**current, 'turns': current['turns'] + [turn], 'question_index': index + 1,
                              'pending_question': True, 'elapsed_seconds': current['elapsed_seconds'] + payload.active_seconds}
            try:
                session.commit()
            except StaleDataError:
                session.rollback()
                raise HTTPException(409, '当前问题已提交，请刷新会话') from None
            coordinator = getattr(self.context, 'coordinator', None)
            if coordinator is not None:
                coordinator.wake()
            return self.interview_view(record.payload)
        q = current['questions'][current['question_index']]
        model_config = llm.resolve({'provider': current.get('provider', 'ollama'), 'model': current.get('model')}) if current['engine'] == 'model' else None
        if current.get('interview_version') == adaptive_interview.INTERVIEW_VERSION:
            topic = current['topics'][current['question_index']]
            module = (current.get('modules') or ['未分类'] * len(current['questions']))[current['question_index']]
            result = adaptive_interview.assess(payload.answer, q, topic, current['job_snapshot'], current['resume_snapshot'], model_config)
            consecutive_low = adaptive_interview.repeated_low(current['turns'], topic, result['score'])
            turns = current['turns'] + [{'question': q, 'module': module, 'topic': topic, 'answer': payload.answer, 'feedback': result,
                                         'weight': 1.5 if consecutive_low else 1}]
            elapsed = round(current['elapsed_seconds'] + payload.active_seconds, 1)
            remaining = current['target_minutes'] * 60 - elapsed
            next_step = adaptive_interview.question(
                current['job_snapshot'], current['resume_snapshot'], turns, remaining, model_config, consecutive_low)
            completed = next_step.action == 'finish'
            questions, topics, modules = list(current['questions']), list(current['topics']), list(current.get('modules', []))
            if not completed:
                questions.append(next_step.question)
                topics.append(next_step.topic)
                modules.append(next_step.module)
            summary = adaptive_interview.summary(turns, current['job_snapshot'], current['resume_snapshot'], model_config, False) if completed else None
            record.payload = {**current, 'questions': questions, 'topics': topics, 'modules': modules, 'turns': turns,
                              'question_index': current['question_index'] + 1, 'elapsed_seconds': elapsed,
                              'status': 'completed' if completed else 'active', 'summary': summary}
            session.flush()
            return self.interview_view(record.payload)
        result = analysis.feedback(payload.answer, q, current['engine'], model_config)
        questions = list(current['questions'])
        followed = current['followup_used']
        # One adaptive clarification at most, bounded to four total questions.
        if not followed and result['score'] < 60:
            questions.insert(current['question_index'] + 1, result['followup'])
            followed = True
        turns = current['turns'] + [{'question': q, 'answer': payload.answer, 'feedback': result}]
        index = current['question_index'] + 1
        status = 'completed' if index >= len(questions) else 'active'
        summary = None
        if status == 'completed':
            summary = {'average': round(sum(t['feedback']['score'] for t in turns) / len(turns)), 'suggestions': list(dict.fromkeys(t['feedback']['suggestion'] for t in turns))}
        record.payload = {**current, 'questions': questions, 'turns': turns, 'question_index': index, 'status': status, 'followup_used': followed, 'summary': summary}
        session.flush()
        return self.interview_view(record.payload)

    def finish_interview(self, interview_id: UUID, payload: InterviewFinish, user, session):
        record = self.context.resources.resource(session, user, interview_id, 'interview')
        current = record.payload
        if current.get('interaction') == 'voice':
            raise HTTPException(409, '请在语音会话内结束面试。')
        if current.get('interview_version') != adaptive_interview.INTERVIEW_VERSION or current['status'] != 'active' or current['question_index'] != payload.question_index:
            raise HTTPException(409, '当前面试已更新，请刷新会话')
        if interview_v2.enabled(current):
            record.payload = {**current, 'status': 'reviewing', 'pending_finish': True, 'pending_question': False, 'early_end': True,
                              'elapsed_seconds': current['elapsed_seconds'] + payload.active_seconds}
            session.commit()
            return self.interview_view(record.payload)
        elapsed = round(current['elapsed_seconds'] + payload.active_seconds, 1)
        config = llm.resolve({'provider': current['provider'], 'model': current['model']}) if current['turns'] else None
        review = adaptive_interview.summary(current['turns'], current['job_snapshot'], current['resume_snapshot'], config,
                                            elapsed < current['target_minutes'] * 60)
        record.payload = {**current, 'status': 'completed', 'elapsed_seconds': elapsed, 'summary': review}
        session.flush()
        return self.interview_view(record.payload)

    def extend_interview(self, interview_id: UUID, payload: InterviewExtend, user, session):
        record = self.context.resources.resource(session, user, interview_id, 'interview')
        current = record.payload
        if current.get('interaction') == 'voice':
            raise HTTPException(409, '请在语音会话内延长面试。')
        if current.get('interview_version') != adaptive_interview.INTERVIEW_VERSION or current['status'] != 'active' or current['question_index'] != payload.question_index:
            raise HTTPException(409, '当前面试已更新，请刷新会话')
        record.payload = {**current, 'target_minutes': min(180, current['target_minutes'] + payload.minutes),
                          'elapsed_seconds': round(current['elapsed_seconds'] + payload.active_seconds, 1)}
        session.flush()
        return self.interview_view(record.payload)

    def export_interview(self, interview_id: UUID, user, session):
        return JSONResponse(self.interview_view(self.context.resources.resource(session, user, interview_id, 'interview').payload), headers={'Content-Disposition': f'attachment; filename="interview-{interview_id}.json"'})

    def retry_interview(self, interview_id: UUID, user, session):
        """清除可重试场次的错误标记，让协调器继续未完成阶段，保留已提交回答。"""
        record = self.context.resources.resource(session, user, interview_id, 'interview')
        if not interview_v2.enabled(record.payload) or record.payload['status'] == 'completed':
            raise HTTPException(409, '当前面试无需重试')
        data = dict(record.payload)
        data.pop('voice_error', None)
        data.pop('voice_error_code', None)
        data.pop('voice_error_message', None)
        record.payload = data
        session.flush()
        return self.interview_view(data)
