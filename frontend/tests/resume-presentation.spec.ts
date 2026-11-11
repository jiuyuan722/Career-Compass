import { test, expect } from '@playwright/test'

test('resume showcase switches complete cards and keeps edit and diagnosis actions', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `resume-showcase-${Date.now()}`, password: 'workflow-test-123' } })
  const versions = []
  for (const [name, text] of [['开发简历', '校园服务平台：开发 Java 接口'], ['分析简历', '数据看板：使用 SQL 分析数据']]) {
    const resume = await (await page.request.post('/api/v1/resumes/text', { data: { name, text } })).json()
    versions.push(await (await page.request.patch(`/api/v1/resume-versions/${resume.versions[0].id}`, { data: { name, text } })).json())
  }
  await page.goto('/?section=resume')
  const list = page.getByRole('region', { name: '简历列表', exact: true })
  await expect(page.getByRole('heading', { name: '让经历有迹可循。' })).toBeVisible()
  const switcher = page.getByRole('combobox', { name: '切换简历' })
  await switcher.click()
  await expect(page.getByRole('option')).toHaveCount(2)
  await page.keyboard.press('Escape')
  for (const version of versions) {
    await switcher.click()
    await page.getByRole('option', { name: version.name, exact: true }).click()
    await expect(list.getByRole('listitem')).toHaveCount(1)
    await expect(list).toContainText(version.name)
    await expect(list.locator('.resume-card-section h2')).toHaveText(['教育经历', '项目经历', '工作 / 实习经历'])
    await expect(list.locator('.resume-card-lines')).toHaveCount(0)
    await expect(list).not.toContainText('当前版本')
    await expect(list.getByRole('button', { name: '预览简历', exact: true })).toHaveCount(0)
  }
  await page.setViewportSize({ width: 1440, height: 1000 })
  const selectBox = await switcher.boundingBox()
  const uploadBox = await list.getByRole('button', { name: '上传简历', exact: true }).boundingBox()
  expect(selectBox!.x + selectBox!.width).toBeLessThan(uploadBox!.x)
  expect(Math.abs(selectBox!.y - uploadBox!.y)).toBeLessThan(1)
  expect(Math.abs(selectBox!.height - uploadBox!.height)).toBeLessThan(1)
  await page.screenshot({ path: 'test-results/resume-showcase-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/resume-showcase-mobile.png', fullPage: true })
  await list.getByRole('button', { name: `简历详情 ${versions[1].name}`, exact: true }).click()
  await expect(page.getByRole('button', { name: '保存简历', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '返回列表', exact: true }).click()
  await list.getByRole('button', { name: `简历诊断 ${versions[1].name}`, exact: true }).click()
  await expect(page.getByRole('combobox', { name: '简历版本', exact: true })).toHaveAttribute('aria-valuetext', versions[1].id)
  await page.getByRole('navigation').getByRole('button', { name: '我的简历', exact: true }).click()
  page.on('dialog', dialog => dialog.accept())
  await list.getByRole('button', { name: `删除 ${versions[1].name}`, exact: true }).click()
  await list.getByRole('group', { name: `删除 ${versions[1].name}确认`, exact: true }).getByRole('button', { name: '确认删除', exact: true }).click()
  await switcher.click()
  await expect(page.getByRole('option')).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(list).toContainText(versions[0].name)
  await list.getByRole('button', { name: '上传简历', exact: true }).click()
  await expect(page.getByRole('region', { name: '选择简历创建方式' })).toBeVisible()
})

test('resume card displays education, projects and internships without decorative stripes', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `resume-sections-${Date.now()}`, password: 'workflow-test-123' } })
  const result = await page.request.post('/api/v1/resumes/structured', { data: { request_id: crypto.randomUUID(), resume: {
    name: '完整经历简历', content: {
      education: [{ organization: '郑州大学', major: '计算机科学', degree: '本科' }],
      projects: [{ title: '校园平台', role: '后端开发', description: '设计接口并优化查询。' }],
      work: [{ organization: '测试科技', role: '开发实习生', description: '负责服务测试和缺陷修复。' }],
    },
  } } })
  expect(result.ok()).toBe(true)
  await page.goto('/?section=resume')
  const card = page.locator('.resume-list-item')
  for (const text of ['郑州大学', '计算机科学', '校园平台', '设计接口并优化查询。', '测试科技', '开发实习生', '负责服务测试和缺陷修复。']) await expect(card).toContainText(text)
  await expect(card.locator('.resume-card-lines, .paper-lines')).toHaveCount(0)
})
