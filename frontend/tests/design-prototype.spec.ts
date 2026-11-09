import { test, expect } from '@playwright/test'

test('design prototype navigates, searches and keeps mock targets in memory', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', error => errors.push(error.message))
  await page.goto('/prototype-design.html?variant=A')
  await expect(page.getByRole('heading', { name: /下一步，.*走向你的理想。/ })).toBeVisible()
  await page.screenshot({ path: 'test-results/design-prototype-desktop.png', fullPage: true })
  await page.getByRole('button', { name: '发现适合的岗位', exact: true }).click()
  await page.getByRole('searchbox', { name: '搜索岗位' }).fill('Java')
  await page.getByRole('button', { name: '查找岗位', exact: true }).click()
  await expect(page.locator('.job-card')).toHaveCount(1)
  await page.getByRole('button', { name: '添加为目标', exact: true }).click()
  await page.getByRole('navigation').getByRole('button', { name: '目标岗位', exact: true }).click()
  await expect(page.locator('.job-card')).toHaveCount(1)
  await page.getByRole('button', { name: '查看详情 ›', exact: true }).click()
  await expect(page.getByRole('dialog')).toContainText('岗位要求')
  await page.keyboard.press('Escape')
  await page.getByRole('navigation').getByRole('button', { name: '模拟面试', exact: true }).click()
  await page.getByRole('button', { name: '体验面试界面', exact: true }).click()
  await expect(page.getByRole('region', { name: '模拟面试对话' })).toBeVisible()
  await page.getByRole('button', { name: '暂停面试', exact: true }).click()
  await expect(page.getByRole('button', { name: '继续回答', exact: true })).toBeVisible()
  expect(errors).toEqual([])
})

test('three layouts survive reload and fit a phone screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/prototype-design.html?variant=A')
  for (const variant of ['A', 'B', 'C']) {
    await expect(page).toHaveURL(new RegExp(`variant=${variant}`))
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: `test-results/design-prototype-mobile-${variant}.png`, fullPage: true })
    if (variant !== 'C') await page.getByRole('button', { name: '下一个方案' }).click()
  }
  await page.reload()
  await expect(page.locator('#variant-label')).toHaveText('C · 深色叙事')
  for (const name of ['我的简历', '岗位推荐', '目标岗位', '模拟面试']) {
    await page.getByRole('navigation').getByRole('button', { name, exact: true }).click()
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  }
})
