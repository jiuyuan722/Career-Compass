import { defineConfig } from '@playwright/test'
import { resolve } from 'node:path'

const backendDir = resolve('../backend')
const dataDir = resolve(backendDir, 'data/e2e-job-expectations-v4')
const databaseUrl = `sqlite:///${resolve(dataDir, 'career.db').replaceAll('\\', '/')}`
export default defineConfig({
  testDir: './tests', fullyParallel: false, workers: 1, timeout: 60000,
  use: { baseURL: 'http://127.0.0.1:5174', headless: true, trace: 'retain-on-failure', channel: process.env.PLAYWRIGHT_CHANNEL || undefined },
  webServer: [
    { command: 'python tests/deepseek_stub.py --port 8012', cwd: backendDir, url: 'http://127.0.0.1:8012/health', reuseExistingServer: false },
    { command: 'python -m uvicorn app.main:app --host 127.0.0.1 --port 8001', cwd: backendDir, url: 'http://127.0.0.1:8001/api/v1/health', reuseExistingServer: false, env: { DATABASE_URL: databaseUrl, DATA_DIR: dataDir, OCR_MODEL_DIR: resolve(backendDir, 'data/ocr-models'), AUTO_CREATE_SCHEMA: 'true', AI_PROVIDER: 'deepseek', DEEPSEEK_API_KEY: 'browser-test-key', DEEPSEEK_MODEL: 'browser-test-model', DEEPSEEK_BASE_URL: 'http://127.0.0.1:8012', OLLAMA_MODEL: '', SHARED_JOBS_ENABLED: 'true', ZZU_PUBLICATION_ENABLED: 'false', ALLOWED_ORIGINS: 'http://127.0.0.1:5174' } },
    { command: 'npm run dev -- --port 5174', url: 'http://127.0.0.1:5174', reuseExistingServer: false, env: { API_PROXY_TARGET: 'http://127.0.0.1:8001' } },
  ],
})
