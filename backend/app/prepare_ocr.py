"""Explicit local model provisioning: python -m app.prepare_ocr."""
import hashlib
import json
import shutil
from importlib.metadata import version
from pathlib import Path

from app.integrations.ocr import model_dir

MODELS = {
    'Det': 'PP-OCRv6_det_small.onnx',
    'Cls': 'ch_ppocr_mobile_v2.0_cls_mobile.onnx',
    'Rec': 'PP-OCRv6_rec_small.onnx',
}

def main():
    import rapidocr
    import onnxruntime as ort
    root = model_dir()
    root.mkdir(parents=True, exist_ok=True)
    bundled = Path(rapidocr.__file__).parent / 'models'
    if any(not (bundled / name).is_file() for name in MODELS.values()):
        raise SystemExit('RapidOCR wheel lacks bundled models. Reinstall rapidocr==3.10.0 before provisioning.')
    params = {
        'Global.log_level': 'warning',
        'Det.engine_type': 'onnxruntime', 'Cls.engine_type': 'onnxruntime', 'Rec.engine_type': 'onnxruntime',
        'Det.ocr_version': 'PP-OCRv6', 'Det.model_type': 'small',
        'Rec.ocr_version': 'PP-OCRv6', 'Rec.model_type': 'small',
        'Cls.ocr_version': 'PP-OCRv4', 'Cls.model_type': 'mobile',
        'EngineConfig.onnxruntime.intra_op_num_threads': 2,
        'EngineConfig.onnxruntime.inter_op_num_threads': 1,
    }
    checksums = {}
    for stage, name in MODELS.items():
        path = root / name
        shutil.copyfile(bundled / name, path)
        checksums[name] = hashlib.sha256(path.read_bytes()).hexdigest()
        params[f'{stage}.model_path'] = name
    options = ort.SessionOptions()
    options.intra_op_num_threads = 2
    session = ort.InferenceSession(str(root / MODELS['Rec']), sess_options=options, providers=['CPUExecutionProvider'])
    if 'character' not in session.get_modelmeta().custom_metadata_map:
        raise SystemExit('Recognition model has no embedded dictionary; refusing an online fallback.')
    manifest = {'rapidocr': version('rapidocr'), 'onnxruntime': version('onnxruntime'), 'params': params, 'sha256': checksums, 'source': 'Models bundled with rapidocr==3.10.0; https://github.com/RapidAI/RapidOCR', 'license_reference': 'https://rapidai.github.io/RapidOCRDocs/main/model_licenses/'}
    temporary = root / 'manifest.json.tmp'
    temporary.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    temporary.replace(root / 'manifest.json')
    print(f'Local OCR models ready: {root}')
    print('CPUExecutionProvider; embedded dictionary; no model download during requests.')

if __name__ == '__main__':
    main()
