"""DashScope duplex audio adapters. Provider credentials never cross this boundary."""
import asyncio
import json
import os
from dataclasses import dataclass, field
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import HTTPException
from websockets.asyncio.client import connect

PREFLIGHT_TTS_TEXT = '语音检测通过，请朗读屏幕上的测试句。'


@dataclass(frozen=True)
class SpeechConfig:
    key: str = field(repr=False)
    url: str = 'wss://dashscope.aliyuncs.com/api-ws/v1/inference'
    asr: str = 'qwen-audio-3.1-asr-flash-streaming'
    tts: str = 'qwen-audio-3.1-tts-flash'
    voice: str = 'anmingyuan_v3.1'
    timeout: float = 20


def resolve():
    """读取百炼语音配置并校验 WSS 地址，密钥仅在后端适配器内使用。"""
    key = os.getenv('DASHSCOPE_API_KEY', '').strip()
    workspace = os.getenv('DASHSCOPE_WORKSPACE_ID', '').strip()
    default = f'wss://{workspace}.cn-beijing.maas.aliyuncs.com/api-ws/v1/inference' if workspace else SpeechConfig.url
    url = os.getenv('DASHSCOPE_SPEECH_URL', default).strip()
    parsed = urlsplit(url)
    if not key:
        raise HTTPException(503, '语音服务尚未配置，请在后端设置 DASHSCOPE_API_KEY。')
    if parsed.scheme != 'wss' or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise HTTPException(503, '语音服务地址配置无效。')
    return SpeechConfig(key, url, os.getenv('SPEECH_ASR_MODEL', SpeechConfig.asr),
                        os.getenv('SPEECH_TTS_MODEL', SpeechConfig.tts),
                        os.getenv('SPEECH_TTS_VOICE', SpeechConfig.voice))


def public_config():
    try:
        config = resolve()
        return {'configured': True, 'provider': 'dashscope', 'asr_model': config.asr, 'tts_model': config.tts}
    except HTTPException:
        return {'configured': False, 'provider': 'dashscope'}


def command(action, task_id, payload):
    return json.dumps({'header': {'action': action, 'task_id': task_id, 'streaming': 'duplex'}, 'payload': payload})


async def open_task(config, task_id, task, function, model, parameters):
    """建立带后端认证头的百炼 WebSocket 任务，处理协议初始化。"""
    ws = await connect(config.url, additional_headers={'Authorization': 'Bearer ' + config.key},
                       open_timeout=10, max_size=1024 * 1024, max_queue=16, proxy=None)
    try:
        await ws.send(command('run-task', task_id, {'task_group': 'audio', 'task': task, 'function': function,
                                                  'model': model, 'parameters': parameters, 'input': {}}))
        event = json.loads(await asyncio.wait_for(ws.recv(), config.timeout))
        if (event.get('header') or {}).get('event') != 'task-started':
            raise RuntimeError('语音服务启动失败，请检查模型权限、地域和余额。')
        return ws
    except BaseException:
        await ws.close()
        raise


class Recognition:
    def __init__(self, config):
        self.config = config
        self.id = uuid4().hex
        self.ws = None
        self.reader = None
        self.completed = {}
        self.partial = ''

    async def start(self, on_text):
        self.ws = await open_task(self.config, self.id, 'asr', 'recognition', self.config.asr,
                                  {'format': 'pcm', 'sample_rate': 16000})
        async def receive():
            while True:
                message = await self.ws.recv()
                if isinstance(message, bytes):
                    continue
                data = json.loads(message)
                event = (data.get('header') or {}).get('event')
                if event == 'task-failed':
                    raise RuntimeError('语音识别失败，请重试。')
                if event == 'task-finished':
                    await on_text(''.join(self.completed.values()) + self.partial, True)
                    return
                sentence = ((data.get('payload') or {}).get('output') or {}).get('sentence') or {}
                if sentence.get('heartbeat'):
                    continue
                if 'text' in sentence:
                    text = sentence['text']
                    if sentence.get('sentence_end'):
                        self.completed[str(sentence.get('sentence_id', sentence.get('begin_time', len(self.completed))))] = text
                        self.partial = ''
                    else:
                        self.partial = text
                    await on_text(''.join(self.completed.values()) + self.partial, False)
        self.reader = asyncio.create_task(receive())

    async def send(self, data):
        if self.reader and self.reader.done():
            await self.reader
            raise RuntimeError('语音识别连接已结束，请重新连接。')
        await self.ws.send(data)

    async def finish(self):
        if self.ws:
            await self.ws.send(command('finish-task', self.id, {'input': {}}))
            await asyncio.wait_for(self.reader, self.config.timeout)
            await self.ws.close()

    async def close(self):
        if self.reader and not self.reader.done():
            self.reader.cancel()
        if self.reader:
            await asyncio.gather(self.reader, return_exceptions=True)
        if self.ws:
            await self.ws.close()


async def synthesize(text, config):
    """流式合成 PCM 音频块，供浏览器播报及语音连通性检测使用。"""
    task_id = uuid4().hex
    ws = await open_task(config, task_id, 'tts', 'SpeechSynthesizer', config.tts,
                         {'text_type': 'PlainText', 'voice': config.voice, 'format': 'pcm',
                          'sample_rate': 16000, 'volume': 50, 'rate': 1, 'pitch': 1})
    try:
        await ws.send(command('continue-task', task_id, {'input': {'text': text}}))
        await ws.send(command('finish-task', task_id, {'input': {}}))
        async with asyncio.timeout(60):
            async for message in ws:
                if isinstance(message, bytes):
                    yield message
                else:
                    event = (json.loads(message).get('header') or {}).get('event')
                    if event == 'task-finished':
                        return
                    if event == 'task-failed':
                        raise RuntimeError('语音播报失败，请重试。')
        raise RuntimeError('语音播报连接提前结束。')
    finally:
        await ws.close()


async def recognize_audio(pcm, config):
    """将音频交给真实 ASR 并汇总识别结果，供检测和语音会话使用。"""
    recognition = Recognition(config)
    transcript = ''

    async def receive(text, final):
        nonlocal transcript
        if final:
            transcript = text

    try:
        async with asyncio.timeout(max(config.timeout * 2, 30)):
            await recognition.start(receive)
            for offset in range(0, len(pcm), 3200):
                await recognition.send(pcm[offset:offset + 3200])
            await recognition.finish()
        return transcript.strip()
    finally:
        await recognition.close()
