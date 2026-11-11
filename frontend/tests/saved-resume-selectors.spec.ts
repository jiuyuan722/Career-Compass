import { test, expect } from '@playwright/test'

test('all resume selectors show only current saved resumes from my resumes', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `saved-selectors-${Date.now()}`, password: 'workflow-test-123' } })
  const version = { id: 'saved-current', resume_id: 'saved', name: '已保存开发简历', number: 2, status: 'confirmed', text: 'Java 项目经历', parse_error: null }
  await page.route('**/api/v1/resumes', route => route.fulfill({ json: [
    { id: 'saved', name: '旧名称', versions: [version, { ...version, id: 'saved-old', number: 1, name: '旧版本' }] },
    { id: 'pending', name: '待确认', versions: [{ ...version, id: 'pending', resume_id: 'pending', status: 'needs_confirmation', name: '待确认' }] },
    { id: 'failed', name: '失败', versions: [{ ...version, id: 'failed', resume_id: 'failed', status: 'parse_failed', name: '失败' }] },
  ] }))
  await page.goto('/?section=diagnosis')
  const nav = page.getByRole('navigation', { name: '主导航' })
  for (const [section, label] of [['简历诊断', '简历版本'], ['模拟面试', '简历版本'], ['岗位推荐', '选择已保存简历']]) {
    await nav.getByRole('button', { name: section, exact: true }).click()
    const select = page.getByRole('combobox', { name: label, exact: true })
    const optionLabel = section === '简历诊断' ? '已保存开发简历 · v2 · 已确认' : section === '模拟面试' ? 'v2 · 已保存开发简历' : '已保存开发简历'
    await select.click()
    await expect(page.getByRole('option', { name: optionLabel, exact: true })).toBeVisible()
    for (const name of ['旧版本', '待确认', '失败']) await expect(page.getByRole('option').filter({ hasText: name })).toHaveCount(0)
    await page.getByRole('option', { name: optionLabel, exact: true }).click()
    await expect(select).toHaveAttribute('aria-valuetext', 'saved-current')
  }
})
