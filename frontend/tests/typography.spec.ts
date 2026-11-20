import { test, expect } from '@playwright/test'

test('typography A uses readable Chinese body and secondary text without mobile overflow', async ({ page }) => {
  await page.goto('/')
  await expect(page.locator('body')).toHaveCSS('font-size', '15px')
  expect(await page.locator('body').evaluate(el => getComputedStyle(el).fontFamily)).toContain('Microsoft YaHei')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '就业材料', exact: true }).click()
  const description = page.locator('.feature-action p').first()
  await expect(description).toBeVisible()
  expect(Number.parseFloat(await description.evaluate(el => getComputedStyle(el).fontSize))).toBeGreaterThanOrEqual(15)
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 844 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
    await page.screenshot({ path: `test-results/typography-a-${width}.png`, fullPage: true })
  }
})
