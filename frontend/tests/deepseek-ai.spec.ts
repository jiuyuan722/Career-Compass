import { test, expect } from '@playwright/test'
import { chooseFilter } from './helpers'

async function upload(page: import('@playwright/test').Page, marker: string) {
  expect((await page.request.post('/api/v1/auth/register', { data: { username: `deepseek-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`, password: 'workflow-test-123' } })).ok()).toBe(true)
  await page.goto('/')
  const source = `📄 ${marker}-${Date.now()}\n张华\nzhang@example.com\n13800000000\n项目经历\n项目名称：真实项目\n描述：使用 SQL 清洗数据${marker.includes('INTENT') ? '\n求职意向：Java工程师，意向城市：郑州，期望月薪：8000元' : ''}`
  await page.getByLabel('上传已有简历').setInputFiles({ name: 'deepseek.txt', mimeType: 'text/plain', buffer: Buffer.from(source) })
  await expect(page.getByRole('region', { name: '核对并补充简历', exact: true })).toBeVisible()
}

test('configured DeepSeek automatically fills sections after text extraction', async ({ page }) => {
  await upload(page, 'DS_UI_AUTO')
  await expect(page.getByRole('region', { name: '个人信息', exact: true }).getByLabel('姓名', { exact: true })).toHaveValue('张华')
  await expect(page.getByRole('region', { name: '智能填充', exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: '立即查看' }).click()
  await expect(page.getByRole('heading', { name: '求职期望', exact: true })).toBeVisible()
  const saved = (await (await page.request.get('/api/v1/resumes')).json())[0].versions[0]
  expect(saved.content.personal.email).toBe('zhang@example.com')
})

test('model failure has no refill entry and manual clearing and deleted records survive navigation', async ({ page }) => {
  const refillRequests: string[] = []
  page.on('request', request => { if (request.url().endsWith('/autofill')) refillRequests.push(request.url()) })
  await upload(page, 'DS_UI_RETRY')
  await expect(page.getByRole('region', { name: '核对并补充简历' }).getByRole('alert')).toContainText('手动补充')
  const personal = page.getByRole('region', { name: '个人信息', exact: true })
  await personal.getByLabel('姓名', { exact: true }).fill('人工核对姓名')
  await personal.getByLabel('电话', { exact: true }).fill('13911111111')
  await personal.getByLabel('电话', { exact: true }).fill('')
  const projects = page.getByRole('region', { name: '项目经历', exact: true })
  await projects.getByRole('button', { name: '编辑项目经历' }).click()
  await projects.getByRole('button', { name: '删除此条' }).click()
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '总览', exact: true }).click()
  await page.getByRole('button', { name: '历史记录', exact: true }).click()
  await nav.getByRole('button', { name: '我的简历', exact: true }).click()
  await expect(personal.getByLabel('电话', { exact: true })).toHaveValue('')
  await expect(page.getByRole('button', { name: '重试智能填充' })).toHaveCount(0)
  await page.getByRole('button', { name: '立即查看', exact: true }).click()
  await expect(page.getByRole('heading', { name: '求职期望', exact: true })).toBeVisible()
  const saved = (await (await page.request.get('/api/v1/resumes')).json())[0].versions[0]
  expect(saved.text).not.toContain('使用 SQL 清洗数据')
  expect(saved.text).not.toContain('13800000000')
  expect(saved.protected_paths).toEqual(expect.arrayContaining(['personal.name', 'personal.phone', 'projects']))
  expect(refillRequests).toEqual([])
})

test('manually confirmed expectations survive navigation without appending the original AI intent', async ({ page }) => {
  await upload(page, 'DS_UI_RETRY_INTENT')
  const section = page.getByRole('region', { name: '期望职位', exact: true })
  await section.getByRole('button', { name: '编辑期望职位' }).click()
  await section.getByRole('button', { name: '移除意向城市：郑州' }).click()
  await chooseFilter(page, '意向城市', '北京')
  await chooseFilter(page, '最低月薪', '10,000 元/月')
  await section.getByRole('button', { name: '完成', exact: true }).click()
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '总览', exact: true }).click()
  await page.getByRole('button', { name: '历史记录', exact: true }).click()
  await nav.getByRole('button', { name: '我的简历', exact: true }).click()
  await expect(section).toContainText('北京')
  await expect(section).not.toContainText('待核对的期望')
  const saved = await (await page.request.get('/api/v1/job-expectations')).json()
  expect(saved).toHaveLength(1)
  expect(saved[0].filters.locations).toEqual(['北京'])
  expect(saved[0].filters.min_salary).toBe(10000)
})

test('matching and diagnosis use the configured DeepSeek service and interview opens device check', async ({ page }) => {
  await upload(page, 'DS_UI_AUTO')
  expect((await page.request.post('/api/v1/jobs', { data: { title: '分析岗位', company: '测试单位', description: 'SQL', confirmed: true } })).ok()).toBe(true)
  await page.getByRole('button', { name: '立即查看' }).click()
  await expect(page.getByRole('heading', { name: '求职期望', exact: true })).toBeVisible()
  await page.reload()
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '总览', exact: true }).click()
  await page.getByRole('button', { name: '选择版本和岗位，生成证据报告' }).click()
  await page.getByRole('combobox', { name: '分析方式', exact: true }).selectOption('model')
  await page.getByRole('button', { name: '生成匹配报告', exact: true }).click()
  await expect(page.getByText('模型辅助分析', { exact: true })).toBeVisible()
  const reports = await (await page.request.get('/api/v1/reports')).json()
  expect(reports[0].provider).toBe('deepseek')
  expect(reports[0].diagnosis.rewrite_draft).toBe('SQL')
  await nav.getByRole('button', { name: '模拟面试', exact: true }).click()
  await page.getByRole('button', { name: '开始面试', exact: true }).click()
  await expect(page.getByRole('heading', { name: '设备与网络检测' })).toBeVisible()
  expect((await (await page.request.get('/api/v1/interviews')).json()).length).toBe(0)
})
