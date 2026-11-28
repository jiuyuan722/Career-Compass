import { test, expect } from '@playwright/test'
import { resumeList } from './helpers'

test('My Resume switches the preview, keeps editing and stacks diagnosis on mobile', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `resume-showcase-${Date.now()}`, password: 'workflow-test-123' } })
  const versions = []
  for (const [name, text] of [['开发简历', '校园服务平台：开发 Java 接口'], ['分析简历', '数据看板：使用 SQL 分析数据']]) {
    const resume = await (await page.request.post('/api/v1/resumes/text', { data: { name, text } })).json()
    versions.push(await (await page.request.patch(`/api/v1/resume-versions/${resume.versions[0].id}`, { data: { name, text } })).json())
  }
  await page.goto('/?section=resume')
  const list = resumeList(page)
  const preview = list.getByRole('article', { name: '简历正文' })
  const diagnosis = list.getByRole('complementary', { name: '简历工具' })
  await expect(list.getByRole('heading', { name: '我的简历', exact: true })).toBeVisible()
  const switcher = page.getByRole('combobox', { name: '切换简历' })
  await switcher.click()
  await expect(page.getByRole('option')).toHaveCount(2)
  await page.keyboard.press('Escape')
  for (const version of versions) {
    await switcher.click()
    await page.getByRole('option', { name: version.name, exact: true }).click()
    await expect(preview.getByRole('heading', { name: version.name, exact: true })).toBeVisible()
    await expect(preview).toContainText(version.text)
    await expect(list.getByRole('button', { name: `编辑 ${version.name}`, exact: true })).toBeEnabled()
    await expect(list.getByRole('button', { name: '开始诊断', exact: true })).toBeEnabled()
  }
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.evaluate(() => window.scrollTo(0, 0))
  const desktopPreview = (await preview.boundingBox())!
  const desktopDiagnosis = (await diagnosis.boundingBox())!
  expect(desktopPreview.x + desktopPreview.width).toBeLessThan(desktopDiagnosis.x)
  const toolbar = (await page.getByRole('region', { name: '简历操作', exact: true }).boundingBox())!
  expect(toolbar.y).toBeGreaterThanOrEqual(desktopPreview.y)
  expect(toolbar.y + toolbar.height).toBeLessThan(desktopPreview.y + desktopPreview.height)
  await page.screenshot({ path: 'test-results/resume-showcase-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  const mobilePreview = (await preview.boundingBox())!
  const mobileDiagnosis = (await diagnosis.boundingBox())!
  expect(mobilePreview.y + mobilePreview.height).toBeLessThan(mobileDiagnosis.y)
  await page.screenshot({ path: 'test-results/resume-showcase-mobile.png', fullPage: true })
  await list.getByRole('button', { name: `编辑 ${versions[1].name}`, exact: true }).click()
  await expect(page.getByRole('button', { name: '保存修改', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await expect(switcher).toHaveAttribute('aria-valuetext', versions[1].resume_id)
  await list.getByRole('button', { name: `删除 ${versions[1].name}`, exact: true }).click()
  await list.getByRole('group', { name: `删除 ${versions[1].name}确认`, exact: true }).getByRole('button', { name: '确认删除', exact: true }).click()
  await switcher.click()
  await expect(page.getByRole('option')).toHaveCount(1)
  await page.keyboard.press('Escape')
  await expect(list).toContainText(versions[0].name)
  await list.getByRole('button', { name: '上传简历', exact: true }).click()
  await expect(page.getByRole('region', { name: '选择简历创建方式' })).toBeVisible()
})

test('resume preview displays education, projects and internships', async ({ page }) => {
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
  const preview = page.getByRole('article', { name: '简历正文' })
  await expect(preview.getByRole('heading', { level: 3 })).toHaveText(['教育经历', '项目经历', '工作 / 实习经历'])
  for (const text of ['郑州大学', '计算机科学', '校园平台', '设计接口并优化查询。', '测试科技', '开发实习生', '负责服务测试和缺陷修复。']) await expect(preview).toContainText(text)
})
