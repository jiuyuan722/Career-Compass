import { test, expect } from '@playwright/test'
import { selectStyled } from './helpers'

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
  await nav.getByRole('button', { name: '简历诊断', exact: true }).click()
  await expect(page.getByRole('combobox', { name: '简历版本' })).toHaveAttribute('aria-valuetext', saved.id)
  await page.getByRole('button', { name: '基础检查' }).click()
  await expect(page.getByText('项待处理')).toBeVisible()
  await page.getByText('查看诊断时的简历快照').click()
  await expect(page.locator('.diagnosis-snapshot pre')).toContainText('完成数据清洗')
  await page.reload()
  await nav.getByRole('button', { name: '简历诊断', exact: true }).click()
  await expect(page.getByRole('region', { name: '诊断记录' })).toContainText('诊断专用简历')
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

test('resume list diagnosis opens its own latest version and delete preserves the warning', async ({ page }) => {
  expect((await page.request.post('/api/v1/auth/register', { data: { username: `list-diagnosis-${Date.now()}`, password: 'workflow-test-123' } })).ok()).toBe(true)
  const versions: string[] = []
  for (const name of ['简历甲', '简历乙']) {
    const created = await (await page.request.post('/api/v1/resumes/text', { data: { name, text: `${name}的项目经历` } })).json()
    const confirmed = await (await page.request.patch(`/api/v1/resume-versions/${created.versions[0].id}`, { data: { name, text: `${name}的项目经历` } })).json()
    versions.push(confirmed.id)
  }
  await page.goto('/')
  await selectStyled(page, '切换简历', '简历甲')
  await page.getByRole('button', { name: '简历诊断 简历甲', exact: true }).click()
  await expect(page.getByRole('combobox', { name: '简历版本' })).toHaveAttribute('aria-valuetext', versions[0]!)
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '我的简历', exact: true }).click()
  await page.getByRole('button', { name: '删除 简历甲', exact: true }).click()
  const confirmation = page.getByRole('group', { name: '删除 简历甲确认', exact: true })
  await expect(confirmation).toContainText('诊断')
  await confirmation.getByRole('button', { name: '确认删除', exact: true }).click()
  await expect(page.getByRole('button', { name: '打开 简历甲', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '打开 简历乙', exact: true })).toBeVisible()
})

test('stale backend diagnosis endpoint shows a recovery action instead of Not Found', async ({ page }) => {
  const username = `stale-diagnosis-${Date.now()}`
  expect((await page.request.post('/api/v1/auth/register', { data: { username, password: 'workflow-test-123' } })).ok()).toBe(true)
  let attempts = 0
  await page.route('**/api/v1/resume-diagnoses', async route => {
    if (route.request().method() !== 'GET') return route.continue()
    attempts++
    await route.fulfill(attempts === 1
      ? { status: 404, json: { detail: 'Not Found' } }
      : { status: 200, json: [] })
  })
  await page.goto('/')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '简历诊断' }).click()
  await expect(page.getByRole('alert')).toContainText('后端版本未更新')
  await expect(page.getByRole('alert')).not.toContainText('Not Found')
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(attempts).toBe(2)
})
