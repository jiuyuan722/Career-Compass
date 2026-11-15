import type { Page } from '@playwright/test'

export const resumeList = (page: Page) => page.getByRole('region', { name: '简历工作台', exact: true })

export async function selectStyled(page: Page, label: string, value: string) {
  await page.getByRole('combobox', { name: label, exact: true }).click()
  await page.getByRole('option', { name: value, exact: true }).click()
}

export async function openResume(page: Page, name: string) {
  await page.getByRole('combobox', { name: '切换简历', exact: true }).click()
  const escapedName = name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  await page.getByRole('option', { name: new RegExp(`^${escapedName}(?: · (?:待确认|未保存))?$`) }).click()
  await resumeList(page).getByRole('button', { name: `完整编辑 ${name}`, exact: true }).click()
}

export async function chooseFilter(page: Page, field: string, value: string) {
  await page.getByRole('combobox', { name: field, exact: true }).click()
  const search = page.getByRole('searchbox', { name: `搜索${field}`, exact: true })
  if (await search.count()) await search.fill(value)
  await page.getByRole('listbox', { name: `${field}选项`, exact: true }).getByRole('option', { name: value, exact: true }).click()
  await page.keyboard.press('Escape')
}
