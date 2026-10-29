import type { Page } from '@playwright/test'

export async function chooseFilter(page: Page, field: string, value: string) {
  await page.getByRole('combobox', { name: field, exact: true }).click()
  const search = page.getByRole('searchbox', { name: `搜索${field}`, exact: true })
  if (await search.count()) await search.fill(value)
  await page.getByRole('listbox', { name: `${field}选项`, exact: true }).getByRole('option', { name: value, exact: true }).click()
  await page.keyboard.press('Escape')
}
