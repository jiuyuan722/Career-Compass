import { test, expect } from '@playwright/test'
import { selectStyled } from './helpers'

test('diagnosis links original evidence and suggestions on desktop and mobile', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `annotation-${Date.now()}`, password: 'workflow-test-123' } })
  const created = await (await page.request.post('/api/v1/resumes/structured', { data: { request_id: crypto.randomUUID(), resume: {
    name: '开发简历', content: {
      personal: { name: '林予安', email: 'lin@example.com' }, advantages: '学习能力强，善于团队协作。',
      education: [{ organization: '郑州大学', major: '计算机科学', degree: '本科' }],
      projects: [{ title: '校园交易平台', role: '后端开发', description: '参与后端开发，负责用户模块。通过 Redis 优化系统性能，大幅提高了接口响应速度。' }],
      work: [{ organization: '软件科技', role: '开发实习生', description: '协助团队修复缺陷。' }],
    },
  } } })).json()
  const saved = created.version
  const issues = [
    { priority: '优先处理', category: '个人贡献', location: '项目经历', quote: '参与后端开发，负责用户模块。', reason: '个人工作范围不够具体。', suggestion: '补充一个真实难点和你的处理方式。', fact_to_confirm: '核实独立完成的功能。' },
    { priority: '建议优化', category: '结果依据', location: '项目经历', quote: '大幅提高了接口响应速度。', reason: '缺少验证依据。', suggestion: '补充真实测量条件，不要虚构数据。', fact_to_confirm: '' },
    { priority: '可选改进', category: '完整性', location: '其他信息', quote: '无法匹配的引用', reason: '信息待核对。', suggestion: '核对后再修改。', fact_to_confirm: '' },
  ]
  const report = { id: 'annotation-report', created_at: new Date().toISOString(), resume_version_id: saved.id, resume_snapshot: saved, mode: 'model', model: 'test', issues, note: '' }
  let hasReport = false
  let finishDiagnosis!: () => void
  const pendingDiagnosis = new Promise<void>(resolve => { finishDiagnosis = resolve })
  await page.route('**/api/v1/resume-diagnoses', async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: hasReport ? [report] : [] })
    await pendingDiagnosis
    hasReport = true
    await route.fulfill({ json: report })
  })
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/?section=diagnosis')
  await expect(page).toHaveURL(/section=resume/)
  const nav = page.getByRole('navigation', { name: '主导航' })
  await expect(nav.getByRole('button', { name: '简历诊断', exact: true })).toHaveCount(0)
  await expect(nav.getByRole('button', { name: '我的简历', exact: true })).toHaveAttribute('aria-current', 'page')
  const resume = page.getByRole('article', { name: '简历正文' })
  await expect(resume).toContainText('校园交易平台')
  await expect(resume.locator('.diagnosis-mark')).toHaveCount(0)
  const start = page.getByRole('button', { name: '开始诊断', exact: true })
  await start.click()
  const waiting = page.getByRole('region', { name: '正在诊断简历' })
  try {
    await expect(waiting.locator('.wait-spinner')).toBeVisible()
    await expect(start).toBeDisabled()
  } finally { finishDiagnosis() }
  await expect(page.getByText('项待处理', { exact: true })).toBeVisible()
  await expect(waiting).toHaveCount(0)
  await expect(resume.locator('.diagnosis-mark')).toHaveCount(2)
  const tabs = page.locator('.issue-tab')
  await tabs.nth(1).click()
  await expect(resume.locator('.diagnosis-mark').nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('region', { name: '当前修改建议' })).toContainText('缺少验证依据')
  await resume.locator('.diagnosis-mark').first().click()
  await expect(tabs.first()).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('region', { name: '当前修改建议' })).toContainText('核实独立完成的功能')
  await page.screenshot({ path: 'test-results/diagnosis-workspace-desktop.png', fullPage: true })
  await tabs.nth(2).click()
  await expect(page.getByRole('region', { name: '当前修改建议' })).toContainText('未能准确定位原文')
  await expect(resume).not.toContainText('无法匹配的引用')
  await page.setViewportSize({ width: 390, height: 844 })
  await resume.locator('.diagnosis-mark').nth(1).click()
  await expect(tabs.nth(1)).toHaveAttribute('aria-pressed', 'true')
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/diagnosis-workspace-mobile.png', fullPage: true })
  await page.reload()
  await page.getByRole('button', { name: '诊断记录', exact: true }).click()
  await page.locator('.diagnosis-history-open').first().click()
  await expect(resume).toContainText('校园交易平台')
  await expect(resume.locator('.diagnosis-mark')).toHaveCount(2)
  await page.getByText('查看诊断时的简历快照').click()
  await expect(page.locator('.diagnosis-snapshot pre')).toContainText('负责用户模块')
})

test('resume diagnosis history survives reload and follows resume deletion', async ({ page }) => {
  const username = `diagnosis-${Date.now()}`
  expect((await page.request.post('/api/v1/auth/register', { data: { username, password: 'workflow-test-123' } })).ok()).toBe(true)
  const created = await (await page.request.post('/api/v1/resumes/text', { data: {
    name: '诊断专用简历', text: '项目经历\n项目名称：数据平台\n经历描述：完成数据清洗',
  } })).json()
  const saved = await (await page.request.patch(`/api/v1/resume-versions/${created.versions[0].id}`, { data: {
    name: '诊断专用简历', text: '项目经历\n项目名称：数据平台\n经历描述：完成数据清洗',
  } })).json()
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '我的简历', exact: true }).click()
  const diagnosis = page.waitForRequest(request => request.url().endsWith('/resume-diagnoses') && request.method() === 'POST')
  await page.getByRole('button', { name: '基础检查' }).click()
  expect((await diagnosis).postDataJSON()).toMatchObject({ resume_version_id: saved.id, mode: 'rules' })
  await expect(page.getByText('项待处理')).toBeVisible()
  await page.getByText('查看诊断时的简历快照').click()
  await expect(page.locator('.diagnosis-snapshot pre')).toContainText('完成数据清洗')
  await page.reload()
  await nav.getByRole('button', { name: '我的简历', exact: true }).click()
  await expect(page.getByRole('region', { name: '诊断记录' })).toContainText('诊断专用简历')
  await page.getByRole('button', { name: '诊断记录', exact: true }).click()
  page.on('dialog', dialog => dialog.accept())
  await page.getByRole('button', { name: '删除 诊断专用简历 的诊断记录' }).click()
  await expect(page.getByRole('region', { name: '诊断记录' })).toContainText('暂无诊断记录')
  await page.getByRole('button', { name: '基础检查' }).click()
  await page.getByRole('button', { name: '返回诊断记录' }).click()
  await nav.getByRole('button', { name: '总览' }).click()
  await page.getByRole('button', { name: '历史记录' }).click()
  await page.getByRole('button', { name: '删除简历' }).click()
  await expect(page.getByRole('heading', { name: '诊断专用简历' })).toHaveCount(0)
  expect(await (await page.request.get('/api/v1/resume-diagnoses')).json()).toEqual([])
})

test('diagnosis and deletion follow the selected resume', async ({ page }) => {
  expect((await page.request.post('/api/v1/auth/register', { data: { username: `list-diagnosis-${Date.now()}`, password: 'workflow-test-123' } })).ok()).toBe(true)
  const versions: string[] = []
  for (const name of ['简历甲', '简历乙']) {
    const created = await (await page.request.post('/api/v1/resumes/text', { data: { name, text: `${name}的项目经历` } })).json()
    const confirmed = await (await page.request.patch(`/api/v1/resume-versions/${created.versions[0].id}`, { data: { name, text: `${name}的项目经历` } })).json()
    versions.push(confirmed.id)
  }
  await page.goto('/')
  await selectStyled(page, '切换简历', '简历甲')
  await expect(page.getByRole('article', { name: '简历正文' })).toContainText('简历甲的项目经历')
  const diagnosis = page.waitForRequest(request => request.url().endsWith('/resume-diagnoses') && request.method() === 'POST')
  await page.getByRole('button', { name: '基础检查', exact: true }).click()
  expect((await diagnosis).postDataJSON()).toMatchObject({ resume_version_id: versions[0] })
  await expect(page.getByRole('heading', { name: '诊断完成', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '删除 简历甲', exact: true }).click()
  const confirmation = page.getByRole('group', { name: '删除 简历甲确认', exact: true })
  await expect(confirmation).toContainText('诊断')
  await confirmation.getByRole('button', { name: '确认删除', exact: true }).click()
  await expect(page.getByRole('button', { name: '编辑 简历甲', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '编辑 简历乙', exact: true })).toBeVisible()
  await expect(page.getByRole('article', { name: '简历正文' })).toContainText('简历乙的项目经历')
  await expect(page.getByRole('region', { name: '诊断记录' })).toContainText('暂无诊断记录')
})

test('stale backend diagnosis endpoint shows a recovery action instead of Not Found', async ({ page }) => {
  const username = `stale-diagnosis-${Date.now()}`
  expect((await page.request.post('/api/v1/auth/register', { data: { username, password: 'workflow-test-123' } })).ok()).toBe(true)
  expect((await page.request.post('/api/v1/resumes/structured', { data: {
    request_id: crypto.randomUUID(), resume: { name: '测试简历', content: { advantages: '使用 SQL 分析数据' } },
  } })).ok()).toBe(true)
  let attempts = 0
  await page.route('**/api/v1/resume-diagnoses', async route => {
    if (route.request().method() !== 'GET') return route.continue()
    attempts++
    await route.fulfill(attempts === 1
      ? { status: 404, json: { detail: 'Not Found' } }
      : { status: 200, json: [] })
  })
  await page.goto('/?section=resume')
  await expect(page.getByRole('alert')).toContainText('后端版本未更新')
  await expect(page.getByRole('alert')).not.toContainText('Not Found')
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(attempts).toBe(2)
})
