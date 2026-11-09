import { test, expect } from '@playwright/test'

test('overview guides the student to resume, job search and interview entry points', async ({ page }) => {
  expect((await page.request.post('/api/v1/auth/register', {
    data: { username: `overview-${Date.now()}`, password: 'workflow-test-123' },
  })).ok()).toBe(true)
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '总览', exact: true }).click()

  const workflow = page.getByRole('region', { name: '求职准备' })
  await expect(workflow.getByRole('heading', { name: /从这里继续/ })).toBeVisible()
  await expect(workflow).toContainText('0 / 3')
  await expect(workflow.getByText('下一步')).toBeVisible()
  const preview = workflow.locator('.dashboard-resume')
  await expect(preview.locator('.dashboard-resume-section b')).toHaveText(['教育经历', '项目经历', '工作 / 实习经历', '专业技能'])
  await expect(preview).not.toContainText('目标岗位')
  await expect(preview).not.toContainText('已保存版本')
  await page.setViewportSize({ width: 1920, height: 1080 })
  expect((await workflow.boundingBox())!.width).toBeGreaterThan(1200)
  expect((await workflow.boundingBox())!.width).toBeLessThanOrEqual(1280)
  const hero = workflow.locator('.overview-heading')
  await expect(hero).toHaveCSS('display', 'grid')
  const columns = await hero.locator(':scope > div').evaluateAll(elements => elements.map(element => element.getBoundingClientRect().width))
  expect(Math.abs(columns[0]! - columns[1]!)).toBeLessThan(2)
  await expect(hero.locator('h1')).toHaveCSS('font-size', '48px')
  await expect(workflow.locator('.overview-step').first()).toHaveCSS('display', 'flex')
  await page.screenshot({ path: 'test-results/overview-desktop.png', fullPage: true })
  await workflow.getByRole('button', { name: '添加简历' }).click()
  await expect(page.getByRole('region', { name: '选择简历创建方式' })).toBeVisible()

  await nav.getByRole('button', { name: '总览', exact: true }).click()
  await workflow.getByRole('button', { name: '浏览岗位推荐' }).click()
  await expect(page.getByRole('heading', { name: '求职期望' })).toBeVisible()

  await nav.getByRole('button', { name: '总览', exact: true }).click()
  await workflow.getByRole('button', { name: '进入模拟面试', exact: true }).click()
  await expect(page.getByRole('heading', { name: '面试准备' })).toBeVisible()
  await nav.getByRole('button', { name: '总览', exact: true }).click()
  await page.setViewportSize({ width: 390, height: 844 })
  const mobileColumns = await hero.locator(':scope > div').evaluateAll(elements => elements.map(element => ({ x: element.getBoundingClientRect().x, y: element.getBoundingClientRect().y })))
  expect(mobileColumns[0]!.x).toBe(mobileColumns[1]!.x)
  expect(mobileColumns[1]!.y).toBeGreaterThan(mobileColumns[0]!.y)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/overview-mobile.png', fullPage: true })
})

test('overview shows actual resume section content instead of aggregate counts', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `overview-content-${Date.now()}`, password: 'workflow-test-123' } })
  const content = { version: 1, personal: {}, advantages: '', other: '', education: [{ organization: '郑州大学', major: '计算机科学与技术' }], projects: [{ title: '校园服务平台', description: '优化分页查询' }], work: [], skills: [{ title: 'Java / SQL' }], certificates: [], organizations: [], volunteering: [] }
  await page.route('**/api/v1/resumes', route => route.fulfill({ json: [{ id: 'overview-resume', name: '技术简历', versions: [{ id: 'overview-version', resume_id: 'overview-resume', number: 1, status: 'confirmed', name: '技术简历', text: '校园服务平台', content }] }] }))
  await page.goto('/?section=overview')
  const preview = page.locator('.dashboard-resume')
  await expect(preview).toContainText('郑州大学 · 计算机科学与技术')
  await expect(preview).toContainText('校园服务平台 · 优化分页查询')
  await expect(preview).toContainText('Java / SQL')
  await expect(preview).toContainText('尚未填写')
  await expect(preview).not.toContainText('目标岗位')
})
