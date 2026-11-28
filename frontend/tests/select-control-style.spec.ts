import { test, expect } from '@playwright/test'

test('dropdowns use custom panels matching expectation controls across pages', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `select-style-${Date.now()}`, password: 'workflow-test-123' } })
  const resume = { id: 'select-style-resume', resume_id: 'resume', name: '保存简历', number: 1, status: 'confirmed', text: 'Java', parse_error: null }
  await page.route('**/api/v1/resumes', route => route.fulfill({ json: [{ id: 'resume', name: '保存简历', versions: [resume] }] }))
  await page.route('**/api/v1/shared-jobs', route => route.fulfill({ json: [] }))
  await page.route('**/api/v1/shared-jobs?*', route => route.fulfill({ json: [] }))
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '岗位推荐', exact: true }).click()
  await page.getByRole('button', { name: '添加期望', exact: true }).click()
  const reference = page.getByRole('combobox', { name: '本人学历', exact: true })
  await reference.click()
  const referenceStyle = await reference.evaluate(element => {
    const style = getComputedStyle(element)
    return { height: element.getBoundingClientRect().height, radius: style.borderRadius, border: style.borderTopWidth, panelRadius: getComputedStyle(document.querySelector('.select-panel')!).borderRadius }
  })
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '返回', exact: true }).click()
  const selects = [
    ['岗位推荐', page.getByRole('combobox', { name: '选择已保存简历', exact: true })],
    ['我的简历', page.getByRole('combobox', { name: '切换简历', exact: true })],
    ['模拟面试', page.getByRole('combobox', { name: '简历版本', exact: true })],
    ['模拟面试', page.getByRole('combobox', { name: '目标岗位', exact: true })],
    ['就业材料', page.getByRole('combobox', { name: '上传材料类型', exact: true })],
  ] as const
  for (const [section, select] of selects) {
    await nav.getByRole('button', { name: section, exact: true }).click()
    if(section === '就业材料') await page.getByRole('button',{name:'＋ 上传材料',exact:true}).click()
    const style = await select.evaluate(element => {
      const computed = getComputedStyle(element)
      return { height: element.getBoundingClientRect().height, radius: computed.borderRadius, border: computed.borderTopWidth, borderColor: computed.borderTopColor }
    })
    expect(style.height).toBeGreaterThanOrEqual(section === '岗位推荐' ? 20 : 40)
    expect(Number.parseFloat(style.radius)).toBeGreaterThanOrEqual(0)
    if(section !== '岗位推荐') expect(style.border).toBe(referenceStyle.border)
    await select.click()
    await expect(select).toHaveAttribute('aria-expanded','true')
    await expect(select).toHaveCSS('outline-style', 'none')
    if(section !== '岗位推荐') {
      await expect(select).not.toHaveCSS('border-top-color', style.borderColor)
      await expect(select).toHaveCSS('box-shadow', /236, 255, 224/)
    }
    const panelRadius = await page.locator('.styled-select-panel').evaluate(element => getComputedStyle(element).borderRadius)
    expect(panelRadius).toBe(referenceStyle.panelRadius)
    await page.keyboard.press('Escape')
  }
  await nav.getByRole('button', { name: '我的简历', exact: true }).click()
  const switcher = page.getByRole('combobox', { name: '切换简历', exact: true })
  await switcher.click()
  await expect(page.getByRole('listbox', { name: '切换简历选项', exact: true })).toBeVisible()
  await expect(page.getByRole('option', { name: '保存简历', exact: true })).toBeInViewport()
  await page.screenshot({ path:'test-results/custom-resume-select-desktop.png', fullPage:true })
  await page.getByRole('option', { name: '保存简历', exact: true }).click()
  await expect(switcher).toHaveAttribute('aria-expanded','false')
  await nav.getByRole('button', { name: '就业材料', exact: true }).click()
  await page.getByRole('button',{name:'＋ 上传材料',exact:true}).click()
  const material = page.getByRole('combobox', { name:'上传材料类型', exact:true })
  await expect(material).toBeEnabled()
  await material.focus()
  await material.press('ArrowDown')
  await material.press('ArrowDown')
  await material.press('Enter')
  await expect(material).toContainText('实习证明')
  await material.click()
  await page.getByRole('heading', { name:'就业材料',exact:true }).click()
  await expect(material).toHaveAttribute('aria-expanded','false')
  await page.setViewportSize({width:390,height:844})
  await material.click()
  await expect(page.getByRole('option',{name:'实习证明',exact:true})).toBeInViewport()
  await page.screenshot({ path:'test-results/custom-select-mobile.png', fullPage:true })
  await page.keyboard.press('Escape')
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
  await expect(page.locator('select')).toHaveCount(0)
})
