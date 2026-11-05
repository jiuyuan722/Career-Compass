import { test, expect } from '@playwright/test'

test('speech service failure blocks entering and does not create an interview', async ({ page }) => {
  const marker = Date.now()
  expect((await page.request.post('/api/v1/auth/register', {
    data: { username: `voice-unavailable-${marker}`, password: 'workflow-test-123' },
  })).ok()).toBe(true)
  const resume = await (await page.request.post('/api/v1/resumes/text', {
    data: { name: '语音测试简历', text: '我使用 SQL 分析课程项目。' },
  })).json()
  expect((await page.request.patch(`/api/v1/resume-versions/${resume.versions[0].id}`, {
    data: { name: '语音测试简历', text: '我使用 SQL 分析课程项目。' },
  })).ok()).toBe(true)
  expect((await page.request.post('/api/v1/jobs', {
    data: { title: '数据分析师', company: '测试企业', description: '使用 SQL 分析业务数据。', confirmed: true },
  })).ok()).toBe(true)
  await page.route('**/api/v1/config', async route => {
    const response = await route.fetch()
    await route.fulfill({ json: { ...await response.json(), speech: { configured: false } } })
  })

  await page.goto('/')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '模拟面试' }).click()
  await page.getByRole('button', { name: '开始面试' }).click()
  await page.getByLabel('我同意百炼处理本次语音测试与面试音频；系统只保存文字，不保存原始录音。').check()
  await page.getByRole('button', { name: '检查麦克风与网络' }).click()
  await expect(page.getByRole('alert')).toContainText('语音服务尚未配置')
  await expect(page.getByRole('button', { name: '完成必需检测后继续' })).toBeDisabled()
  expect((await (await page.request.get('/api/v1/interviews')).json()).length).toBe(0)
})
