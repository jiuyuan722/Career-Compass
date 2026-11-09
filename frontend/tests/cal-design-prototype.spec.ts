import { test, expect } from '@playwright/test'

test('minimal demo supports job search, targets, details and interview controls', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto('/prototype-cal-design.html?variant=A')
  await expect(page.getByRole('heading', { name: /让求职的每一步，.*更清晰一点。/ })).toBeVisible()
  await page.screenshot({ path: 'test-results/cal-design-desktop.png', fullPage: true })
  await page.getByRole('button', { name: '发现适合的岗位 →', exact: true }).click()
  await page.getByRole('textbox', { name: '搜索岗位' }).fill('Java')
  await page.getByRole('button', { name: '搜索岗位', exact: true }).click()
  await expect(page.locator('.job-row')).toHaveCount(1)
  await page.getByRole('button', { name: '添加为目标', exact: true }).click()
  await page.getByRole('navigation').getByRole('button', { name: '目标岗位', exact: true }).click()
  await expect(page.locator('.job-row')).toHaveCount(1)
  await page.getByRole('button', { name: '查看详情 →', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('Spring Boot')
  await page.keyboard.press('Escape')
  await page.getByRole('navigation').getByRole('button', { name: '模拟面试', exact: true }).click()
  await page.getByRole('button', { name: '体验面试界面', exact: true }).click()
  await page.getByRole('button', { name: '暂停并编辑', exact: true }).click()
  await expect(page.getByRole('button', { name: '继续回答', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '继续回答', exact: true }).click()
  await expect(page.getByRole('button', { name: '暂停并编辑', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '结束演示 →', exact: true }).click()
  await expect(page.locator('.interview-room')).toHaveCount(0)
  expect(errors).toEqual([])
})

test('minimal layouts persist in URL and all pages fit mobile', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/prototype-cal-design.html?variant=A')
  for (const variant of ['A', 'B', 'C']) {
    await expect(page).toHaveURL(new RegExp(`variant=${variant}`))
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: `test-results/cal-design-mobile-${variant}.png`, fullPage: true })
    if (variant !== 'C') await page.getByRole('button', { name: '下一个方案' }).click()
  }
  await page.reload()
  await expect(page.locator('#variant-label')).toHaveText('C · 求职路线')
  for (const name of ['我的简历', '岗位推荐', '目标岗位', '模拟面试']) {
    await page.getByRole('button', { name: '打开导航', exact: true }).click()
    await page.getByRole('navigation').getByRole('button', { name, exact: true }).click()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  }
})
