import { expect, test } from '@playwright/test'
import { selectStyled } from './helpers'

test('the sidebar opens a separate profile for the selected resume version', async ({ page }, testInfo) => {
  const registration = await page.request.post('/api/v1/auth/register', { data: { username: `profile-${Date.now()}`, password: 'workflow-test-123' } })
  expect(registration.ok()).toBe(true)

  async function createResume(name: string, skill: string, education: string, project: string, description = '') {
    const response = await page.request.post('/api/v1/resumes/structured', { data: {
      request_id: crypto.randomUUID(), resume: { name, content: {
        education: [{ major: education, degree: '本科' }],
        skills: [{ title: skill }],
        projects: [{ title: project, description }],
      } },
    } })
    expect(response.ok()).toBe(true)
    return (await response.json()).version
  }

  const first = await createResume('数据简历', 'SQL', '统计学', '数据平台', '使用 SQL 清洗数据 DS_UI_PROFILE_RETRY')
  await createResume('前端简历', 'Vue', '软件工程', '校园门户')
  const requests: string[] = []
  page.on('request', request => {
    if (request.url().endsWith('/career-profile') && request.method() === 'POST') requests.push(request.url())
  })

  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/?section=resume')
  await selectStyled(page, '切换简历', '数据简历')
  const resume = page.getByRole('article', { name: '简历正文' })
  const tools = page.getByRole('complementary', { name: '简历工具' })
  const openProfile = tools.getByRole('button', { name: '查看能力画像', exact: true })
  const back = page.getByRole('button', { name: '返回简历', exact: true })
  const profile = page.getByRole('region', { name: '能力画像', exact: true })
  await expect(resume).toBeVisible()
  await expect(tools.getByRole('button', { name: '开始诊断', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: '简历概要' })).toHaveCount(0)
  await page.screenshot({ path: testInfo.outputPath('career-profile-entry.png'), fullPage: true })
  await openProfile.click()
  await expect(page.getByRole('heading', { name: '能力画像', level: 1 })).toBeFocused()
  await expect(page.getByText('数据简历 · v1', { exact: true })).toBeVisible()
  await expect(resume).toHaveCount(0)
  await expect(openProfile).toHaveCount(0)
  await expect(profile).toContainText('统计学 · 本科')
  await expect(profile).toContainText('SQL')
  await expect(profile).toContainText('数据平台')
  const generate = profile.getByRole('button', { name: '生成 AI 画像', exact: true })
  await expect(generate).toBeVisible()
  expect(requests).toEqual([])
  await generate.click()
  await expect(profile.getByRole('alert')).toContainText('模型服务暂时不可用')
  await expect(profile).toContainText('数据平台')
  await profile.getByRole('button', { name: '重试生成 AI 画像' }).click()
  await expect(profile.getByRole('heading', { name: 'AI 优势分析' })).toBeVisible()
  await expect(profile.getByText('数据清洗能力')).toBeVisible()
  await expect(profile.getByText('数据分析', { exact: true })).toBeVisible()
  await expect(profile.locator('blockquote')).toHaveCount(2)
  await expect(profile.locator('blockquote').first()).toContainText('使用 SQL 清洗数据')
  expect(requests).toHaveLength(2)
  expect(requests.every(url => url.endsWith(`/resume-versions/${first.id}/career-profile`))).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('career-profile-desktop.png'), fullPage: true })

  await back.click()
  await expect(openProfile).toBeFocused()
  await expect(resume).toContainText('数据平台')
  await selectStyled(page, '切换简历', '前端简历')
  await openProfile.click()
  await expect(profile).toContainText('软件工程 · 本科')
  await expect(profile).toContainText('Vue')
  await expect(profile).not.toContainText('数据清洗能力')
  await page.reload()
  await selectStyled(page, '切换简历', '数据简历')
  await openProfile.click()
  await expect(profile).toContainText('数据清洗能力')
  expect(requests).toHaveLength(2)

  await page.setViewportSize({ width: 390, height: 844 })
  await back.click()
  await expect(openProfile).toBeVisible()
  await openProfile.click()
  await expect(back).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('career-profile-mobile.png'), fullPage: true })

  const updated = await page.request.patch(`/api/v1/resume-versions/${first.id}`, { data: {
    name: '数据简历', text: '专业技能\n技能名称：Python',
  } })
  expect(updated.ok()).toBe(true)
  await page.reload()
  await openProfile.click()
  await expect(profile.getByText('Python', { exact: true })).toBeVisible()
  await expect(generate).toBeVisible()
  await expect(profile).not.toContainText('数据清洗能力')
})
