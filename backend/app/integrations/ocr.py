"""Local-only RapidOCR inference. Model preparation is a separate command."""
import hashlib
import io
import json
import os
import threading
import warnings
from pathlib import Path

from fastapi import HTTPException
from PIL import Image, ImageOps

from app.core.database import DATA_DIR

MAX_PIXELS = 12_000_000
MAX_PAGES = 10
_lock = threading.Lock()
_engine = None
_engine_dir = None

class OCRError(Exception):
    pass

def model_dir():
    return Path(os.getenv('OCR_MODEL_DIR', str(DATA_DIR / 'ocr-models'))).resolve()

def check_image_size(width, height):
    if width * height > MAX_PIXELS:
        raise OCRError('图片超过 1200 万像素，请缩小后上传')

def image_data(raw, suffix=None):
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as image:
                expected = {'.png': 'PNG', '.jpg': 'JPEG', '.jpeg': 'JPEG'}
                if image.format not in {'PNG', 'JPEG'} or (suffix and image.format != expected[suffix]):
                    raise OCRError('图片内容与 PNG/JPEG 格式不一致')
                check_image_size(*image.size)
                image.load()
                return ImageOps.exif_transpose(image).convert('RGB')
    except OCRError:
        raise
    except Exception as exc:
        raise OCRError('图片损坏或尺寸过大，请更换文件') from exc

def check_image(raw, suffix):
    try:
        image_data(raw, suffix)
    except OCRError as exc:
        raise HTTPException(415, str(exc)) from exc

def local_params():
    root = model_dir()
    try:
        manifest = json.loads((root / 'manifest.json').read_text(encoding='utf-8'))
        params = manifest['params']
        for key in ('Det.model_path', 'Cls.model_path', 'Rec.model_path'):
            path = root / params[key]
            if not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != manifest['sha256'][params[key]]:
                raise ValueError('missing model')
            params[key] = str(path)
        return params
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise OCRError('本地 OCR 模型未准备好，请在 backend 目录运行 python -m app.prepare_ocr 后重试；也可手动录入。') from exc

def recognize(source: bytes | Image.Image):
    global _engine, _engine_dir
    if isinstance(source, Image.Image):
        check_image_size(*source.size)
        image = source
    else:
        image = image_data(source)
    if not _lock.acquire(blocking=False):
        raise OCRError('OCR 正在处理其他文件，请稍后重试或手动录入。')
    try:
        params = local_params()
        root = str(model_dir())
        if _engine is None or _engine_dir != root:
            from rapidocr import EngineType, ModelType, OCRVersion, RapidOCR
            enums = {'engine_type': EngineType, 'model_type': ModelType, 'ocr_version': OCRVersion}
            params = {key: enums[key.split('.')[-1]](value) if key.split('.')[-1] in enums else value for key, value in params.items()}
            _engine = RapidOCR(params=params)
            _engine_dir = root
        result = _engine(image)
        texts = result.txts if result.txts is not None else []
        scores = result.scores if result.scores is not None else []
        lines = [{'text': str(text), 'confidence': float(score)} for text, score in zip(texts, scores)]
        return {'text': '\n'.join(line['text'] for line in lines), 'lines': lines}
    except OCRError:
        raise
    except Exception as exc:
        raise OCRError('本地 OCR 识别失败，请检查模型与依赖，或手动录入。') from exc
    finally:
        _lock.release()
