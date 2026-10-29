"""Run browser checks with explicitly owned Windows test-server processes."""
from pathlib import Path
import os
import shutil
import subprocess
import sys
import time
import urllib.request

root = Path(__file__).resolve().parents[2]
front = root / 'frontend'
python = root / '.venv/Scripts/python.exe'
node = shutil.which('node')
env = os.environ.copy()
env.update(
    DATABASE_URL='sqlite:///' + (root / 'backend/data/e2e-job-expectations-v4/career.db').as_posix(),
    DATA_DIR=str(root / 'backend/data/e2e-job-expectations-v4'), AUTO_CREATE_SCHEMA='true',
    OLLAMA_MODEL='', SHARED_JOBS_ENABLED='true', ZZU_PUBLICATION_ENABLED='false',
    ALLOWED_ORIGINS='http://127.0.0.1:5174', API_PROXY_TARGET='http://127.0.0.1:8001',
    PLAYWRIGHT_CHANNEL='chrome',
)
env['PATH'] = str(python.parent) + os.pathsep + env['PATH']
config = front / '.playwright-managed.config.ts'
if config.exists():
    raise RuntimeError('Temporary test config already exists; inspect it before retrying')
config.write_text("import base from './playwright.config';\nexport default { ...base, webServer: undefined };\n", encoding='utf-8')
processes = []
try:
    for command, cwd in [
        ([str(python), '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8001'], root / 'backend'),
        ([node, 'node_modules/vite/bin/vite.js', '--port', '5174', '--strictPort'], front),
    ]:
        processes.append(subprocess.Popen(command, cwd=cwd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW))
    for url in ['http://127.0.0.1:8001/api/v1/health', 'http://127.0.0.1:5174']:
        for attempt in range(100):
            if any(process.poll() is not None for process in processes):
                raise RuntimeError('Test server exited before checks; verify test ports are free')
            try:
                urllib.request.urlopen(url, timeout=1).close()
                break
            except Exception:
                time.sleep(.2)
        else:
            raise RuntimeError('Test server startup failed')
    result = subprocess.run([node, 'node_modules/@playwright/test/cli.js', 'test', '--config', '.playwright-managed.config.ts', *sys.argv[1:]], cwd=front, env=env, timeout=180)
    print('PLAYWRIGHT_EXIT_CODE=' + str(result.returncode), flush=True)
    raise SystemExit(result.returncode)
finally:
    for process in reversed(processes):
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
    config.unlink(missing_ok=True)
