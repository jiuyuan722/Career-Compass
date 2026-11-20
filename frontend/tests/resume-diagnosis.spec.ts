import { test, expect } from '@playwright/test'
import { selectStyled } from './helpers'

test('diagnosis links original evidence and suggestions on desktop and mobile', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `annotation-${Date.now()}`, password: 'workflow-test-123' } })
  const created = await (await page.request.post('/api/v1/resumes/structured', { data: { request_id: crypto.randomUUID(), resume: {
    name: '开发简历', content: {
      personal: { name: '林予安', email: 'lin@example.com' }, advantages: '学习能力强，善于团队协作。',
      education: [{ organization: '郑州大学', major: '计算机科学', degree: '本科' }],
      projects: [{ title: '校园交易平台', role: '后端开发', description: '参与后端开发，负责用户模块。通过 Redis 优化系统性能，大幅提高了接口响应速度。' }],
      work: [{ organization: '软件科技', role: '开发实习生', description: '协助团队修复缺陷。' }],
    },
  } } })).json()
  const saved = created.version
  const issues = [
    { priority: '优先处理', category: '个人贡献', location: '项目经历', quote: '参与后端开发，负责用户模块。', reason: '个人工作范围不够具体。', suggestion: '补充一个真实难点和你的处理方式。', fact_to_confirm: '核实独立完成的功能。' },
    { priority: '建议优化', category: '结果依据', location: '项目经历', quote: '大幅提高了接口响应速度。', reason: '缺少验证依据。', suggestion: '补充真实测量条件，不要虚构数据。', fact_to_confirm: '' },
    { priority: '可选改进', category: '完整性', location: '其他信息', quote: '无法匹配的引用', reason: '信息待核对。', suggestion: '核对后再修改。', fact_to_confirm: '' },
  ]
  const report = { id: 'annotation-report', created_at: new Date().toISOString(), resume_version_id: saved.id, resume_snapshot: saved, mode: 'model', model: 'test', issues: [issues[1], issues[2], issues[0]], note: '' }
  let hasReport = false
  let finishDiagnosis!: () => void
  const pendingDiagnosis = new Promise<void>(resolve => { finishDiagnosis = resolve })
  await page.route('**/api/v1/resume-diagnoses', async route => {
    if (route.request().method() !== 'POST') return route.fulfill({ json: hasReport ? [report] : [] })
    await pendingDiagnosis
    hasReport = true
    await route.fulfill({ json: report })
  })
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/?section=diagnosis')
  await expect(page).toHaveURL(/section=resume/)
  const nav = page.getByRole('navigation', { name: '主导航' })
  await expect(nav.getByRole('button', { name: '简历诊断', exact: true })).toHaveCount(0)
  await expect(nav.getByRole('button', { name: '我的简历', exact: true })).toHaveAttribute('aria-current', 'page')
  const resume = page.getByRole('article', { name: '简历正文' })
  await expect(resume).toContainText('校园交易平台')
  await expect(resume.locator('.diagnosis-mark')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '基础检查', exact: true })).toHaveCount(0)
  const start = page.getByRole('button', { name: '开始诊断', exact: true })
  await start.click()
  const waiting = page.getByRole('region', { name: '正在诊断简历' })
  try {
    await expect(waiting.locator('.wait-spinner')).toBeVisible()
    await expect(start).toBeDisabled()
  } finally { finishDiagnosis() }
  await expect(page.locator('.summary-heading').getByRole('button', { name: '收起诊断标记' })).toBeVisible()
  await expect(page.getByRole('button', { name: '收起诊断标记' })).toHaveCount(1)
  await expect(page.getByRole('button', { name: '返回诊断记录' })).toHaveCount(0)
  await expect(page.getByText('项待处理', { exact: true })).toHaveCount(0)
  await expect(waiting).toHaveCount(0)
  await expect(resume.locator('.diagnosis-mark')).toHaveCount(2)
  const tabs = page.locator('.issue-tab')
  await expect(tabs.first()).toContainText('个人贡献')
  await expect(tabs.nth(1)).toContainText('结果依据')
  await expect(tabs.nth(2)).toContainText('完整性')
  await tabs.nth(1).click()
  await expect(resume.locator('.diagnosis-mark').nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('region', { name: '当前修改建议' })).toContainText('缺少验证依据')
  await resume.locator('.diagnosis-mark').first().click()
  await expect(tabs.first()).toHaveAttribute('aria-pressed', 'true')
  const sidebar = page.getByRole('complementary', { name: '诊断建议' })
  for (const index of [1, 0, 1]) {
    await resume.locator('.diagnosis-mark').nth(index).click()
    await expect.poll(async () => {
      const title = await tabs.nth(index).boundingBox()
      const pane = await sidebar.boundingBox()
      return Math.abs(title!.y - pane!.y)
    }).toBeLessThan(2)
  }
  await resume.locator('.diagnosis-mark').first().click()
  await expect(page.getByRole('region', { name: '当前修改建议' })).toBeInViewport()
  await expect(page.getByRole('region', { name: '当前修改建议' })).toContainText('核实独立完成的功能')
  await page.screenshot({ path: 'test-results/diagnosis-workspace-desktop.png', fullPage: true })
  await tabs.nth(2).click()
  await expect(page.getByRole('region', { name: '当前修改建议' })).toContainText('未能准确定位原文')
  await expect(resume).not.toContainText('无法匹配的引用')
  await page.setViewportSize({ width: 390, height: 844 })
  await resume.locator('.diagnosis-mark').nth(1).click()
  await expect(tabs.nth(1)).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByRole('region', { name: '当前修改建议' })).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/diagnosis-workspace-mobile.png', fullPage: true })
  await page.reload()
  await page.getByRole('button', { name: '诊断记录', exact: true }).click()
  await page.locator('.diagnosis-history-open').first().click()
  await expect(resume).toContainText('校园交易平台')
  await expect(resume.locator('.diagnosis-mark')).toHaveCount(2)
  let repeatedCalls = 0
  page.on('request', request => {
    if (request.method() === 'POST' && request.url().endsWith('/resume-diagnoses')) repeatedCalls++
  })
  await page.getByRole('button', { name: '收起诊断标记' }).click()
  await page.getByRole('button', { name: '开始诊断', exact: true }).click()
  await expect(resume.locator('.diagnosis-mark')).toHaveCount(2)
  expect(repeatedCalls).toBe(0)
  await page.getByText('查看诊断时的简历快照').click()
  await expect(page.locator('.diagnosis-snapshot pre')).toContainText('负责用户模块')
})

test('resume diagnosis history survives reload and follows resume deletion', async ({ page }) => {
  const username = `diagnosis-${Date.now()}`
  expect((await page.request.post('/api/v1/auth/register', { data: { username, password: 'workflow-test-123' } })).ok()).toBe(true)
  const created = await (await page.request.post('/api/v1/resumes/text', { data: {
    name: '诊断专用简历', text: '项目经历\n项目名称：数据平台\n经历描述：DS_UI_DIAGNOSIS SQL 完成数据清洗',
  } })).json()
  const saved = await (await page.request.patch(`/api/v1/resume-versions/${created.versions[0].id}`, { data: {
    name: '诊断专用简历', text: '项目经历\n项目名称：数据平台\n经历描述：DS_UI_DIAGNOSIS SQL 完成数据清洗',
  } })).json()
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '我的简历', exact: true }).click()
  const diagnosis = page.waitForRequest(request => request.url().endsWith('/resume-diagnoses') && request.method() === 'POST')
  await page.getByRole('button', { name: '开始诊断' }).click()
  expect((await diagnosis).postDataJSON()).toMatchObject({ resume_version_id: saved.id, mode: 'model' })
  await expect(page.locator('.summary-heading').getByRole('button', { name: '收起诊断标记' })).toBeVisible()
  await page.getByText('查看诊断时的简历快照').click()
  await expect(page.locator('.diagnosis-snapshot pre')).toContainText('完成数据清洗')
  await page.reload()
  await nav.getByRole('button', { name: '我的简历', exact: true }).click()
  await expect(page.getByRole('heading', { name: '最近诊断', exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: '诊断记录', exact: true }).click()
  await expect(page.getByRole('region', { name: '诊断记录' })).toContainText('诊断专用简历')
  page.on('dialog', dialog => dialog.accept())
  await page.getByRole('button', { name: '删除 诊断专用简历 的诊断记录' }).click()
  await expect(page.getByRole('region', { name: '诊断记录' })).toContainText('暂无诊断记录')
  await page.getByRole('button', { name: '返回简历', exact: true }).click()
  await page.getByRole('button', { name: '开始诊断' }).click()
  await page.getByRole('button', { name: '诊断记录', exact: true }).click()
  await nav.getByRole('button', { name: '首页' }).click()
  await page.getByRole('button', { name: '历史记录' }).click()
  await page.getByRole('button', { name: '删除简历' }).click()
  await expect(page.getByRole('heading', { name: '诊断专用简历' })).toHaveCount(0)
  expect(await (await page.request.get('/api/v1/resume-diagnoses')).json()).toEqual([])
})

test('diagnosis and deletion follow the selected resume', async ({ page }) => {
  expect((await page.request.post('/api/v1/auth/register', { data: { username: `list-diagnosis-${Date.now()}`, password: 'workflow-test-123' } })).ok()).toBe(true)
  const versions: string[] = []
  for (const name of ['简历甲', '简历乙']) {
    const created = await (await page.request.post('/api/v1/resumes/text', { data: { name, text: `${name}的项目经历 DS_UI_DIAGNOSIS SQL` } })).json()
    const confirmed = await (await page.request.patch(`/api/v1/resume-versions/${created.versions[0].id}`, { data: { name, text: `${name}的项目经历 DS_UI_DIAGNOSIS SQL` } })).json()
    versions.push(confirmed.id)
  }
  await page.goto('/')
  await selectStyled(page, '切换简历', '简历甲')
  await expect(page.getByRole('article', { name: '简历正文' })).toContainText('简历甲的项目经历')
  const diagnosis = page.waitForRequest(request => request.url().endsWith('/resume-diagnoses') && request.method() === 'POST')
  await page.getByRole('button', { name: '开始诊断', exact: true }).click()
  expect((await diagnosis).postDataJSON()).toMatchObject({ resume_version_id: versions[0] })
  await expect(page.getByRole('heading', { name: '诊断建议', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '删除 简历甲', exact: true }).click()
  const confirmation = page.getByRole('group', { name: '删除 简历甲确认', exact: true })
  await expect(confirmation).toContainText('诊断')
  await confirmation.getByRole('button', { name: '确认删除', exact: true }).click()
  await expect(page.getByRole('button', { name: '编辑 简历甲', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '编辑 简历乙', exact: true })).toBeVisible()
  await expect(page.getByRole('article', { name: '简历正文' })).toContainText('简历乙的项目经历')
  await page.getByRole('button', { name: '诊断记录', exact: true }).click()
  await expect(page.getByRole('region', { name: '诊断记录' })).toContainText('暂无诊断记录')
})

test('stale backend diagnosis endpoint shows a recovery action instead of Not Found', async ({ page }) => {
  const username = `stale-diagnosis-${Date.now()}`
  expect((await page.request.post('/api/v1/auth/register', { data: { username, password: 'workflow-test-123' } })).ok()).toBe(true)
  expect((await page.request.post('/api/v1/resumes/structured', { data: {
    request_id: crypto.randomUUID(), resume: { name: '测试简历', content: { advantages: '使用 SQL 分析数据' } },
  } })).ok()).toBe(true)
  let attempts = 0
  await page.route('**/api/v1/resume-diagnoses', async route => {
    if (route.request().method() !== 'GET') return route.continue()
    attempts++
    await route.fulfill(attempts === 1
      ? { status: 404, json: { detail: 'Not Found' } }
      : { status: 200, json: [] })
  })
  await page.goto('/?section=resume')
  await expect(page.getByRole('alert')).toContainText('后端版本未更新')
  await expect(page.getByRole('alert')).not.toContainText('Not Found')
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(attempts).toBe(2)
})


test('layout A edits inline, preserves cancelled content and saves a new version', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `inline-${Date.now()}`, password: 'workflow-test-123' } })
  const created = await (await page.request.post('/api/v1/resumes/structured', { data: {
    request_id: crypto.randomUUID(), resume: { name: '原简历', content: { personal: { name: '林同学' }, projects: [{ title: '校园项目', description: '实现用户接口' }] } },
  } })).json()
  await page.goto('/?section=resume')
  await page.getByRole('button', { name: '编辑 原简历', exact: true }).click()
  const editor = page.getByRole('form', { name: '编辑简历正文' })
  await expect(editor.locator('textarea, input')).toHaveCount(0)
  await expect(editor.getByRole('heading', { name: '项目经历', exact: true })).toBeVisible()
  await expect(editor.getByLabel('经历描述', { exact: true })).toHaveAttribute('contenteditable', 'true')
  const field = editor.getByLabel('简历名称', { exact: true })
  await expect(field).toHaveCSS('outline-style', 'solid')
  await field.fill('取消的修改')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '岗位推荐', exact: true }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByRole('button', { name: '继续编辑', exact: true }).click()
  await expect(field).toHaveText('取消的修改')
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await expect(page.getByRole('combobox', { name: '切换简历' })).toContainText('原简历')
  await page.getByRole('button', { name: '编辑 原简历', exact: true }).click()
  await editor.getByLabel('简历名称', { exact: true }).fill('修改后的简历')
  await editor.getByLabel('经历描述', { exact: true }).fill('实现用户注册及登录接口')
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(page.getByRole('article', { name: '简历正文' })).toContainText('实现用户注册及登录接口')
  const resumes = await (await page.request.get('/api/v1/resumes')).json()
  const saved = resumes.find((r: { id: string }) => r.id === created.version.resume_id)
  expect(saved.versions.length).toBe(2)
  await page.reload()
  await expect(page.getByRole('combobox', { name: '切换简历' })).toContainText('修改后的简历')
  await page.getByRole('button', { name: '上传简历', exact: true }).click()
  await expect(page.getByRole('heading', { name: '已有简历？直接导入' })).toBeVisible()
  await expect(page.locator('dialog[open]')).toHaveCount(0)
  await page.getByRole('button', { name: '返回列表', exact: true }).click()
  await expect(page.getByRole('article', { name: '简历正文' })).toBeVisible()
})


test('inline editing pastes plain text and retains failed saves for retry', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `edit-retry-${Date.now()}`, password: 'workflow-test-123' } })
  await page.request.post('/api/v1/resumes/structured', { data: { request_id: crypto.randomUUID(), resume: { name: '编辑测试', content: { personal: { name: '林同学' }, projects: [{ title: '项目', description: '原描述' }] } } } })
  await page.goto('/?section=resume')
  await page.getByRole('button', { name: '编辑 编辑测试', exact: true }).click()
  const editor = page.getByRole('form', { name: '编辑简历正文' })
  const name = editor.getByLabel('姓名', { exact: true })
  await name.fill('测试姓名')
  await name.press('End')
  await name.press('Enter')
  await expect(name).toHaveText('测试姓名')
  await name.evaluate(el => {
    const selection = window.getSelection()!
    const range = document.createRange(); range.selectNodeContents(el); selection.removeAllRanges(); selection.addRange(range)
    const data = new DataTransfer(); data.setData('text/plain', '纯文本姓名'); data.setData('text/html', '<b>错误格式</b>')
    el.dispatchEvent(new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }))
  })
  await expect(name).toHaveText('纯文本姓名')
  await expect(name.locator('b')).toHaveCount(0)
  let failed = false
  await page.route('**/api/v1/resume-versions/*', async route => {
    if (route.request().method() === 'PATCH' && !failed) { failed = true; await route.fulfill({ status: 503, json: { detail: '保存暂时失败' } }) }
    else await route.continue()
  })
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(editor.getByRole('alert').last()).toContainText('保存暂时失败')
  await expect(name).toHaveText('纯文本姓名')
  await page.getByRole('button', { name: '保存修改', exact: true }).click()
  await expect(page.getByRole('article', { name: '简历正文' })).toContainText('纯文本姓名')
})
