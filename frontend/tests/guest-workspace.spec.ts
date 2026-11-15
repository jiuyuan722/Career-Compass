import { test, expect } from '@playwright/test'

test('visitors can explore every tool and public jobs without personal API calls', async ({ page }) => {
  const privateCalls: string[] = []
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('request', request => {
    if (/\/api\/v1\/(resumes|jobs|reports|interviews|job-expectations|resume-diagnoses|materials|config)(\?|\/|$)/.test(request.url())) privateCalls.push(request.url())
  })
  let finishSearch!: () => void
  const pendingSearch = new Promise<void>(resolve => { finishSearch = resolve })
  await page.route('**/api/v1/public/jobs?*', async route => {
    const search = new URL(route.request().url()).searchParams.get('keyword')
    if (search === '缺失') await pendingSearch
    return route.fulfill({ json: { total: search === '缺失' ? 0 : 1, items: search === '缺失' ? [] : [{ id: 'public-job', title: 'Java 工程师', company: '公开企业', location: '郑州', salary: '8–12K', education: '本科', category: 'full_time', description: '参与 Java 服务开发。', description_quality: 'plain', source_url: 'https://example.com/jobs/1' }] } })
  })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: /让求职的每一步/ })).toBeVisible()
  await expect(page.locator('.dashboard-resume')).toContainText('待添加')
  await expect(page.getByRole('heading', { name: '每一步，都有方向。' })).toBeVisible()
  await expect(page.getByText('请介绍一个你在项目中解决的关键问题。')).toBeVisible()
  await expect(page.getByRole('button', { name: '登录', exact: true })).toHaveCount(0)
  await page.screenshot({ path: 'test-results/guest-home-desktop.png', fullPage: true })
  const nav = page.getByRole('navigation', { name: '主导航' })
  await expect(nav.getByRole('button')).toHaveText(['总览', '我的简历', '岗位推荐', '模拟面试', '就业材料'])
  await page.getByRole('button', { name: /了解诊断/ }).click()
  await expect(page).toHaveURL(/section=resume/)
  await expect(page.getByRole('heading', { name: '我的简历', exact: true })).toBeVisible()
  for (const name of ['我的简历', '就业材料', '模拟面试']) {
    await nav.getByRole('button', { name, exact: true }).click()
    await expect(page.getByRole('heading', { name, exact: true })).toBeVisible()
    await expect(page.getByLabel('密码', { exact: true })).toHaveCount(0)
  }
  await nav.getByRole('button', { name: '岗位推荐', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'Java 工程师' })).toBeVisible()
  await page.getByRole('button', { name: '查看详细信息' }).click()
  await expect(page.getByRole('article', { name: '岗位详情' })).toContainText('参与 Java 服务开发。')
  await page.getByRole('article', { name: '岗位详情' }).getByRole('button', { name: '返回', exact: true }).click()
  await page.getByRole('searchbox', { name: '搜索岗位' }).fill('缺失')
  await page.getByRole('button', { name: '查找岗位', exact: true }).click()
  const waiting = page.getByRole('status').filter({ hasText: '正在查找岗位' })
  try { await expect(waiting.locator('.wait-spinner')).toBeVisible() }
  finally { finishSearch() }
  await expect(page.getByText('暂无符合条件的岗位。')).toBeVisible()
  await expect(waiting).toHaveCount(0)
  await nav.getByRole('button', { name: '模拟面试', exact: true }).click()
  await page.getByRole('button', { name: '开始面试', exact: true }).click()
  await expect(page.getByLabel('密码', { exact: true })).toBeVisible()
  await expect(page.getByRole('status')).toContainText('登录后可开始模拟面试')
  await page.getByRole('button', { name: '← 返回浏览' }).click()
  await expect(page.getByRole('heading', { name: '准备好，开始对话。' })).toBeVisible()
  expect(privateCalls).toEqual([])
  expect(errors).toEqual([])
  await page.setViewportSize({ width: 390, height: 844 })
  for (const name of ['总览', '我的简历', '岗位推荐', '模拟面试', '就业材料']) {
    await nav.getByRole('button', { name, exact: true }).click()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  }
  await nav.getByRole('button', { name: '总览', exact: true }).click()
  await page.screenshot({ path: 'test-results/guest-home-mobile.png', fullPage: true })
})

test('login from the legacy diagnosis link opens My Resume and logout clears private views', async ({ page }) => {
  await page.goto('/?section=diagnosis')
  await expect(page).toHaveURL(/section=resume/)
  await expect(page.getByRole('heading', { name: '我的简历', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '上传简历', exact: true }).click()
  await expect(page).toHaveURL(/view=login/)
  await page.reload()
  await page.getByRole('button', { name: '没有账号，去注册', exact: true }).click()
  await page.getByLabel('姓名', { exact: true }).fill('访客测试')
  await page.getByLabel('账号', { exact: true }).fill(`guest-${Date.now()}`)
  await page.getByLabel('密码', { exact: true }).fill('workflow-test-123')
  await page.getByRole('button', { name: '注册并进入', exact: true }).click()
  await expect(page.getByRole('region', { name: '选择简历创建方式' })).toBeVisible({ timeout: 20000 })
  await expect(page).not.toHaveURL(/view=login/)
  await page.getByRole('navigation').getByRole('button', { name: '总览', exact: true }).click()
  await expect(page.getByRole('heading', { name: /让求职的每一步/ })).toBeVisible()
  await expect(page.locator('.account-name')).toContainText('访客测试')
  await page.getByRole('button', { name: '账号菜单', exact: true }).click()
  await page.getByRole('menuitem', { name: '退出登录', exact: true }).click()
  await expect(page.getByRole('heading', { name: /让求职的每一步/ })).toBeVisible()
  await expect(page.locator('.account-name')).toHaveCount(0)
})
