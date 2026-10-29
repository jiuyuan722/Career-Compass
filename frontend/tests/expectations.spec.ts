import { test, expect } from '@playwright/test'
import { chooseFilter as choose } from './helpers'
import { execFileSync } from 'node:child_process'
import { resolve } from 'node:path'

const backendDir = resolve('../backend')
const dataDir = resolve(backendDir, 'data/e2e-job-expectations-v4')
const databaseUrl = `sqlite:///${resolve(dataDir, 'career.db').replaceAll('\\', '/')}`

test('expectations and browse form two sections, saved filters combine with search and targets', async ({ page }) => {
  const stamp = Date.now()
  const admin = `expectation-admin-${stamp}`
  expect((await page.request.post('/api/v1/auth/register', { data: { username: admin, password: 'workflow-test-123' } })).ok()).toBe(true)
  execFileSync('python', ['-m', 'app.admin', 'promote', admin], { cwd: backendDir, env: { ...process.env, DATABASE_URL: databaseUrl, DATA_DIR: dataDir } })
  const role = `Java工程师-${stamp}`
  const base = { title: role, company: '期望测试企业', category: 'full_time', description: 'Java 开发；SQL', source_url: 'https://careers.example.com/expectation', status: 'published' }
  for (const patch of [{ location: '郑州' }, { location: '北京', company: '北京企业' }, { location: '上海' }]) {
    expect((await page.request.post('/api/v1/admin/jobs', { data: { ...base, ...patch } })).ok()).toBe(true)
  }
  await page.request.post('/api/v1/auth/logout')
  const username = `expectation-student-${stamp}`
  expect((await page.request.post('/api/v1/auth/register', { data: { username, password: 'workflow-test-123' } })).ok()).toBe(true)
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '岗位推荐', exact: true }).click()
  await expect(page.getByRole('heading', { name: '求职期望', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: /^浏览岗位/ })).toBeVisible()
  await expect(page.getByLabel('本人学历')).toHaveCount(0)
  await page.getByRole('button', { name: '添加期望', exact: true }).click()
  await choose(page, '期望岗位', role)
  await choose(page, '意向城市', '郑州')
  await choose(page, '意向城市', '北京')
  await page.getByRole('button', { name: '保存并应用', exact: true }).click()
  const cards = page.locator('.job-catalog-card')
  await expect(cards).toHaveCount(2)
  const expectation = page.locator('.expectation-chip', { hasText: role })
  await expect(expectation).toHaveAttribute('aria-pressed', 'true')
  await page.getByRole('searchbox', { name: '搜索岗位', exact: true }).fill('北京企业')
  await page.getByRole('button', { name: '查找岗位', exact: true }).click()
  await expect(cards).toHaveCount(1)
  await cards.getByRole('button', { name: '添加为目标', exact: true }).click()
  await expect(cards.getByRole('button', { name: '已添加', exact: true })).toBeVisible()
  await cards.getByRole('button', { name: '查看目标', exact: true }).click()
  await expect(page.getByRole('heading', { name: '编辑岗位', exact: true })).toBeVisible()
  await expect(page.getByLabel('岗位描述 JD', { exact: true })).toHaveValue('Java 开发；SQL')
  await expect(page.getByRole('link', { name: '查看原始岗位', exact: true })).toHaveAttribute('href', base.source_url)
  await nav.getByRole('button', { name: '岗位推荐', exact: true }).click()
  await expect(page.getByRole('searchbox', { name: '搜索岗位', exact: true })).toHaveValue('北京企业')
  await expectation.click()
  await expect(page.getByRole('heading', { name: '编辑求职期望', exact: true })).toBeVisible()
  await choose(page, '意向城市', '上海')
  await page.getByRole('button', { name: '取消编辑', exact: true }).click()
  await page.getByRole('button', { name: '清空关键词', exact: true }).click()
  await expect(cards).toHaveCount(2)
  await page.getByRole('button', { name: '不限期望', exact: true }).click()
  await page.getByRole('searchbox', { name: '搜索岗位', exact: true }).fill(role)
  await page.getByRole('button', { name: '查找岗位', exact: true }).click()
  await expect(cards).toHaveCount(3)
  await expectation.click()
  await page.getByRole('button', { name: '保存并应用', exact: true }).click()
  await expect(cards).toHaveCount(2)
  await page.screenshot({ path: 'test-results/expectations-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await expectation.click()
  await page.screenshot({ path: 'test-results/expectations-editor-mobile.png', fullPage: true })
  await page.getByRole('button', { name: '删除整个期望', exact: true }).click()
  await page.getByRole('button', { name: '确认删除期望', exact: true }).click()
  await expect(cards).toHaveCount(3)
  await expect(page.getByRole('searchbox', { name: '搜索岗位', exact: true })).toHaveValue(role)
  for (let i = 0; i < 5; i++) expect((await page.request.post('/api/v1/job-expectations', { data: { filters: { positions: [`方向${i}`] } } })).ok()).toBe(true)
  await page.reload()
  await nav.getByRole('button', { name: '岗位推荐', exact: true }).click()
  await expect(page.getByRole('button', { name: '添加期望', exact: true })).toBeDisabled()
  await expect(page.locator('.expectation-chip')).toHaveCount(5)
})

test('newer searches win and typing during a request remains unapplied', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `request-order-${Date.now()}`, password: 'workflow-test-123' } })
  await page.goto('/')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '岗位推荐', exact: true }).click()
  await expect(page.getByRole('button', { name: '查找岗位', exact: true })).toBeEnabled()
  let releaseSlow!: () => void
  let markSlowSeen!: () => void
  let markSlowDone!: () => void
  const slow = new Promise<void>(resolve => { releaseSlow = resolve })
  const slowSeen = new Promise<void>(resolve => { markSlowSeen = resolve })
  const slowDone = new Promise<void>(resolve => { markSlowDone = resolve })
  let releaseTyping!: () => void
  let markTypingSeen!: () => void
  const typing = new Promise<void>(resolve => { releaseTyping = resolve })
  const typingSeen = new Promise<void>(resolve => { markTypingSeen = resolve })
  await page.route('**/api/v1/shared-jobs?*', async route => {
    const keyword = new URL(route.request().url()).searchParams.get('keyword')
    if (keyword === '慢请求') { markSlowSeen(); await slow }
    if (keyword === '原关键词') { markTypingSeen(); await typing }
    const job = { id: `result-${keyword}`, title: keyword, company: '请求顺序测试', category: 'full_time', description: 'SQL', source_url: 'https://careers.example.com/request' }
    try { await route.fulfill({ json: [job] }) } catch { /* an obsolete request may already be aborted */ }
    if (keyword === '慢请求') markSlowDone()
  })
  const input = page.getByRole('searchbox', { name: '搜索岗位', exact: true })
  const search = page.getByRole('button', { name: /^(查找岗位|查找中…)$/ })
  await input.fill('慢请求'); await search.click(); await slowSeen
  await input.fill('快请求'); await search.click()
  await expect(page.locator('.job-catalog-card')).toContainText('快请求')
  releaseSlow(); await slowDone
  await expect(page.locator('.job-catalog-card')).toContainText('快请求')
  await input.fill('原关键词'); await search.click(); await typingSeen
  await input.fill('尚未提交的新关键词'); releaseTyping()
  await expect(page.locator('.job-catalog-card')).toContainText('原关键词')
  await expect(page.getByText('关键词或排序依据已变更，请重新查找岗位。')).toBeVisible()
})

test('large filter catalog stays responsive and keyboard accessible on desktop and mobile', async ({ page }, testInfo) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `large-filters-${Date.now()}`, password: 'workflow-test-123' } })
  const functions = Array.from({ length: 6000 }, (_, index) => ({ value: `职能${String(index).padStart(5, '0')}`, count: 1 }))
  await page.route('**/api/v1/shared-jobs/options', route => route.fulfill({ json: { locations: [], positions: [], industries: [{ value: '信息技术', count: 1 }], job_functions: functions, majors: functions } }))
  await page.goto('/')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '岗位推荐', exact: true }).click()
  await page.getByRole('button', { name: '添加期望', exact: true }).click()
  const trigger = page.getByRole('combobox', { name: '职能类别', exact: true })
  const picker = page.getByRole('listbox', { name: '职能类别选项', exact: true })
  const timings: number[] = []
  for (let index = 0; index < 20; index++) {
    timings.push(await trigger.evaluate(async element => {
      const started = performance.now()
      ;(element as HTMLButtonElement).click()
      await new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve())))
      return performance.now() - started
    }))
    await expect(picker.getByRole('option')).toHaveCount(13)
    await page.keyboard.press('Escape')
  }
  const p95 = [...timings].sort((a, b) => a - b)[18]!
  console.info(`6000-option picker open p95: ${p95.toFixed(1)} ms; mounted options <= 17`)
  await testInfo.attach('filter-open-performance.json', { body: JSON.stringify({ options: 6000, openings: 20, p95_ms: p95, samples_ms: timings }), contentType: 'application/json' })
  expect(p95).toBeLessThan(150)
  await trigger.click()
  await page.getByRole('button', { name: '查看全部 6000 项', exact: true }).click()
  await expect(picker.getByRole('option')).toHaveCount(17)
  const input = page.getByRole('searchbox', { name: '搜索职能类别', exact: true })
  await input.fill('职能05999')
  await expect(page.getByRole('option', { name: '职能05999', exact: true })).toBeVisible()
  await input.press('Enter')
  await expect(page.getByRole('option', { name: '职能05999', exact: true })).toHaveAttribute('aria-selected', 'true')
  await input.press('Escape')
  await expect(trigger).toBeFocused()
  await expect(page.getByRole('button', { name: '移除职能类别：职能05999', exact: true })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  await trigger.click()
  await expect(input).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/filter-picker-mobile.png', fullPage: true })
  await picker.getByRole('option', { name: '不限', exact: true }).click()
  await page.getByRole('button', { name: '完成选择', exact: true }).click()
  await expect(trigger).toContainText('不限')
})

test('failed expectation option loading can be retried without losing the page', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `retry-options-${Date.now()}`, password: 'workflow-test-123' } })
  let attempts = 0
  await page.route('**/api/v1/shared-jobs/options', route => ++attempts === 1
    ? route.fulfill({ status: 503, json: { detail: '选项暂不可用，请重试' } })
    : route.fulfill({ json: { locations: [], positions: [], industries: [], job_functions: [], majors: [] } }))
  await page.goto('/')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '岗位推荐', exact: true }).click()
  await expect(page.getByRole('button', { name: '添加期望', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: '重试加载', exact: true }).click()
  await expect(page.getByRole('button', { name: '添加期望', exact: true })).toBeEnabled()
  await page.getByRole('button', { name: '添加期望', exact: true }).click()
  await page.getByRole('button', { name: '保存并应用', exact: true }).click()
  await expect(page.locator('.expectation-chip')).toHaveText('不限岗位')
})
