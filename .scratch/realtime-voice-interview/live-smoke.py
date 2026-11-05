"""Small live DashScope check using the ignored local .env; no personal data."""
import asyncio
import os
import sys
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))

from app import speech  # noqa: E402


async def check():
    for name, value in dotenv_values(ROOT / '.env').items():
        if value is not None:
            os.environ[name] = value
    config = speech.resolve()
    text = '你好，欢迎参加模拟面试。请介绍你自己。'
    audio = bytearray()
    chunks = 0
    async for chunk in speech.synthesize(text, config):
        audio.extend(chunk)
        chunks += 1
    print(f'TTS: {chunks} chunks, {len(audio)} bytes of PCM')
    if not audio or len(audio) % 2:
        raise RuntimeError('TTS returned no usable PCM audio')

    recognition = speech.Recognition(config)
    final = ''

    async def on_text(value, complete):
        nonlocal final
        if complete:
            final = value

    try:
        await recognition.start(on_text)
        for offset in range(0, len(audio), 3200):
            await recognition.send(bytes(audio[offset:offset + 3200]))
            await asyncio.sleep(min(0.1, len(audio[offset:offset + 3200]) / 32000))
        await recognition.finish()
    finally:
        await recognition.close()
    if '你好' not in final or '面试' not in final:
        raise RuntimeError('ASR missed the expected meaning')
    print('ASR: recognized the expected greeting and interview topic')


if __name__ == '__main__':
    try:
        asyncio.run(check())
    except Exception as error:
        # Provider exception messages may include request details; keep this output credential-free.
        print(f'Live smoke failed: {type(error).__name__}')
        raise SystemExit(1) from None
