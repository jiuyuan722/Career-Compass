"""Exercise the vendor protocol through an actual local WebSocket connection."""
import asyncio
import base64
import json

from test_main import app, client, register
from websockets.asyncio.server import serve

from app.integrations.speech import Recognition
from app.integrations.speech import SpeechConfig
from app.integrations.speech import public_config
from app.integrations.speech import synthesize


def test_selected_qwen_models_are_public_without_exposing_the_key(monkeypatch):
    monkeypatch.setenv('DASHSCOPE_API_KEY', 'synthetic-key')
    monkeypatch.delenv('SPEECH_ASR_MODEL', raising=False)
    monkeypatch.delenv('SPEECH_TTS_MODEL', raising=False)
    monkeypatch.delenv('SPEECH_TTS_VOICE', raising=False)
    result = public_config()
    assert result['asr_model'] == 'qwen-audio-3.1-asr-flash-streaming'
    assert result['tts_model'] == 'qwen-audio-3.1-tts-flash'
    assert 'synthetic-key' not in json.dumps(result)


def test_streaming_recognition_merges_sentences_and_finalizes_only_when_requested():
    async def exercise():
        captured = []
        async def provider(ws):
            assert ws.request.headers['Authorization'] == 'Bearer synthetic-key'
            start = json.loads(await ws.recv())
            assert start['header']['action'] == 'run-task'
            assert start['payload']['model'] == 'qwen-audio-3.1-asr-flash-streaming'
            assert start['payload']['parameters'] == {'format': 'pcm', 'sample_rate': 16000}
            await ws.send(json.dumps({'header': {'event': 'task-started'}}))
            assert await ws.recv() == b'\x00\x00' * 1600
            for sentence in [
                {'begin_time': 0, 'text': '我用', 'sentence_end': False},
                {'begin_time': 0, 'text': '我用 SQL。', 'sentence_end': True},
                {'begin_time': 0, 'text': '我用 SQL。', 'sentence_end': True},
                {'heartbeat': True, 'text': '', 'sentence_end': False},
                {'begin_time': 500, 'text': '验证结果。', 'sentence_end': True},
            ]:
                await ws.send(json.dumps({'header': {'event': 'result-generated'}, 'payload': {'output': {'sentence': sentence}}}))
            finish = json.loads(await ws.recv())
            assert finish['header']['action'] == 'finish-task'
            assert finish['header']['task_id'] == start['header']['task_id']
            await ws.send(json.dumps({'header': {'event': 'task-finished'}}))
        async with serve(provider, '127.0.0.1', 0) as server:
            config = SpeechConfig('synthetic-key', f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}')
            recognition = Recognition(config)
            async def text(value, final):
                captured.append((value, final))
            try:
                await recognition.start(text)
                await recognition.send(b'\x00\x00' * 1600)
                await recognition.finish()
            finally:
                await recognition.close()
        assert captured[-1] == ('我用 SQL。验证结果。', True)
        assert not any(final for _, final in captured[:-1])
    asyncio.run(exercise())


def test_tts_delivers_pcm_chunks_before_task_completion():
    async def exercise():
        async def provider(ws):
            start = json.loads(await ws.recv())
            assert start['payload']['model'] == 'qwen-audio-3.1-tts-flash'
            assert start['payload']['parameters']['voice'] == 'anmingyuan_v3.1'
            assert start['payload']['parameters']['format'] == 'pcm'
            await ws.send(json.dumps({'header': {'event': 'task-started'}}))
            text = json.loads(await ws.recv())
            assert text['payload']['input']['text'] == '请介绍项目。'
            assert json.loads(await ws.recv())['header']['action'] == 'finish-task'
            await ws.send(b'\x01\x00' * 80)
            await ws.send(b'\x02\x00' * 80)
            await ws.send(json.dumps({'header': {'event': 'task-finished'}}))
        async with serve(provider, '127.0.0.1', 0) as server:
            config = SpeechConfig('synthetic-key', f'ws://127.0.0.1:{server.sockets[0].getsockname()[1]}')
            chunks = [chunk async for chunk in synthesize('请介绍项目。', config)]
        assert chunks == [b'\x01\x00' * 80, b'\x02\x00' * 80]
    asyncio.run(exercise())


def test_authenticated_preflight_tests_tts_and_returns_asr_transcript(client, monkeypatch):
    from app.integrations import speech
    from app.integrations.speech import SpeechConfig

    register(client, 'speech-preflight')
    config = SpeechConfig('synthetic-key')
    monkeypatch.setattr(speech, 'resolve', lambda: config)

    async def synthesize(text, resolved):
        assert text == speech.PREFLIGHT_TTS_TEXT
        assert resolved is config
        yield b'\x01\x00' * 160

    class RecognitionStub:
        def __init__(self, resolved):
            assert resolved is config
            self.audio = bytearray()

        async def start(self, on_text):
            self.on_text = on_text

        async def send(self, data):
            self.audio.extend(data)

        async def finish(self):
            assert self.audio == b'\x02\x00' * 1600
            await self.on_text('我听到了测试语音。', True)

        async def close(self):
            pass

    monkeypatch.setattr(speech, 'synthesize', synthesize)
    monkeypatch.setattr(speech, 'Recognition', RecognitionStub)

    tts = client.post('/api/v1/speech/preflight/tts')
    assert tts.status_code == 200
    assert tts.json()['sample_rate'] == 16000
    assert base64.b64decode(tts.json()['audio_base64']) == b'\x01\x00' * 160

    audio = b'\x02\x00' * 1600
    asr = client.post('/api/v1/speech/preflight/asr', content=audio,
                      headers={'content-type': 'application/octet-stream'})
    assert asr.status_code == 200
    assert asr.json() == {'transcript': '我听到了测试语音。'}


def test_preflight_asr_rejects_missing_or_oversized_audio(client, monkeypatch):
    from app.integrations import speech
    from app.integrations.speech import SpeechConfig

    register(client, 'speech-invalid-audio')
    monkeypatch.setattr(speech, 'resolve', lambda: SpeechConfig('synthetic-key'))
    assert client.post('/api/v1/speech/preflight/asr', content=b'\x00\x00').status_code == 422
    assert client.post('/api/v1/speech/preflight/asr', content=b'\x00' * 320002).status_code == 413
