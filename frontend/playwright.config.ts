import { defineConfig } from '@playwright/test'
import { resolve } from 'node:path'
import { existsSync } from 'node:fs'

const backendDir = resolve('../backend')
const dataDir = process.env.E2E_DATA_DIR || resolve(backendDir, 'data/e2e-job-expectations-v4')
const databaseUrl = `sqlite:///${resolve(dataDir, 'career.db').replaceAll('\\', '/')}`
const stubPort = Number(process.env.E2E_STUB_PORT || 8012)
const apiPort = Number(process.env.E2E_API_PORT || 8001)
const webPort = Number(process.env.E2E_WEB_PORT || 5174)
const localPython = resolve(process.platform === 'win32' ? '../.venv/Scripts/python.exe' : '../.venv/bin/python')
const python = process.env.E2E_PYTHON || (existsSync(localPython) ? localPython : 'python')
export default defineConfig({
  testDir: './tests', fullyParallel: false, workers: 1, timeout: 60000,
  use: { baseURL: `http://127.0.0.1:${webPort}`, headless: true, trace: 'retain-on-failure', channel: process.env.PLAYWRIGHT_CHANNEL || undefined },
  webServer: process.env.E2E_EXTERNAL_SERVERS ? [] : [
    { command: `"${python}" tests/deepseek_stub.py --port ${stubPort}`, cwd: backendDir, url: `http://127.0.0.1:${stubPort}/health`, reuseExistingServer: false },
    { command: `"${python}" -m uvicorn app.main:app --host 127.0.0.1 --port ${apiPort}`, cwd: backendDir, url: `http://127.0.0.1:${apiPort}/api/v1/health`, reuseExistingServer: false, env: { DATABASE_URL: databaseUrl, DATA_DIR: dataDir, OCR_MODEL_DIR: resolve(backendDir, 'data/ocr-models'), AUTO_CREATE_SCHEMA: 'true', AI_PROVIDER: 'deepseek', DEEPSEEK_API_KEY: 'browser-test-key', DEEPSEEK_MODEL: 'browser-test-model', DEEPSEEK_BASE_URL: `http://127.0.0.1:${stubPort}`, OLLAMA_MODEL: '', SHARED_JOBS_ENABLED: 'true', ZZU_PUBLICATION_ENABLED: 'false', ALLOWED_ORIGINS: `http://127.0.0.1:${webPort}` } },
    { command: `npm run dev -- --port ${webPort}`, url: `http://127.0.0.1:${webPort}`, reuseExistingServer: false, env: { API_PROXY_TARGET: `http://127.0.0.1:${apiPort}` } },
  ],
})
