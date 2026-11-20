import { test, expect } from '@playwright/test'
import { selectStyled, chooseFilter } from './helpers'

test('search, expectations and explicit resume matching compose without automatic matching', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `explorer-${Date.now()}`, password: 'workflow-test-123' } })
  await page.request.post('/api/v1/jobs', { data: { title: '已保存目标岗位', company: '目标企业', location: '北京', description: '目标岗位工作内容。', confirmed: true } })
  const filters = { locations: ['郑州'], positions: ['Java'], categories: [], industries: [], majors: [], job_functions: [], education: '', min_salary: 0, published_days: 0 }
  await page.request.post('/api/v1/job-expectations', { data: { filters } })
  const version = { id: 'explorer-resume', resume_id: 'explorer', name: 'Java 开发简历', number: 1, status: 'confirmed', text: 'Java、MySQL；校园服务平台开发', parse_error: null }
  await page.route('**/api/v1/resumes', route => route.fulfill({ json: [{ id: 'explorer', name: version.name, versions: [version] }] }))
  const job = { id: 'explorer-job', title: 'Java 开发工程师', company: '测试企业', location: '郑州', salary: '8–12k', education: '本科', category: 'full_time', description: '岗位职责：1、参与 Java 业务系统开发；2、编写 SQL 并维护 MySQL 数据库。任职要求：1、具备 Java 基础；2、熟悉 MySQL。', published_at: '2026-11-10', description_quality: 'plain', card_summary: { status: 'ready', duties: [{ text: '参与 Java 业务系统开发', source: '参与 Java 业务系统开发' }], qualifications: [{ text: '具备 Java 基础，熟悉 MySQL', source: '具备 Java 基础' }] }, source_url: 'https://example.com/jobs/explorer' }
  const searches: URLSearchParams[] = []
  const matching: Record<string, unknown>[] = []
  let finishMatch!: () => void
  const pendingMatch = new Promise<void>(resolve => { finishMatch = resolve })
  await page.route('**/api/v1/shared-jobs', route => route.fulfill({ json: Array.from({ length: 4 }, (_, index) => ({ ...job, id: `${job.id}-${index}`, title: index ? `岗位 ${index + 1}` : job.title })) }))
  await page.route('**/api/v1/shared-jobs?*', route => {
    const params = new URL(route.request().url()).searchParams
    searches.push(params)
    return route.fulfill({ json: params.get('keyword') === '空结果' ? [] : [job] })
  })
  await page.route('**/api/v1/job-matching/recommendations', async route => {
    const criteria = route.request().postDataJSON()
    matching.push(criteria)
    await pendingMatch
    return route.fulfill({ json: { id: 'match-demo', criteria, engine: 'rules', note: '', jobs: [{ job, priority_score: 80, priority: '优先关注', coverage: 0.8, items: [{ requirement: 'Java', status: 'supported', resume_evidence: '校园服务平台使用 Java 和 MySQL', explanation: '', job_evidence: 'Java' }] }] } })
  })
  await page.goto('/?section=recommend')
  const workspace = page.locator('.job-workspace')
  const cards = workspace.locator('.job-catalog-card')
  await expect(cards).toHaveCount(4)
  const matchPanel = workspace.locator('.atelier-match')
  await expect(matchPanel).toHaveCSS('background-color', 'rgb(24, 60, 48)')
  await expect(matchPanel.getByRole('combobox', { name: '选择已保存简历' })).toBeVisible()
  await expect(matchPanel.getByRole('button', { name: '开始匹配', exact: true })).toBeVisible()
  await expect(matchPanel.locator('.resume-summary')).toHaveCount(0)

  await page.screenshot({ path: 'test-results/job-explorer-card-grid.png', fullPage: true })
  for (const width of [1280, 1920]) {
    await page.setViewportSize({ width, height: 900 })
    const boxes = await cards.evaluateAll(elements => elements.map(element => {
      const box = element.getBoundingClientRect()
      return { x: box.x, y: box.y, width: box.width }
    }))
    expect(new Set(boxes.map(box => box.y)).size).toBe(2)
    expect(new Set(boxes.map(box => box.x)).size).toBe(3)
    expect(boxes[0]!.width).toBeGreaterThan(200)
  }
  await page.screenshot({ path: 'test-results/job-explorer-three-columns.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  const mobileRows = await cards.evaluateAll(elements => elements.map(element => element.getBoundingClientRect().y))
  expect(new Set(mobileRows).size).toBe(4)
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.setViewportSize({ width: 1280, height: 900 })
  await expect(workspace.locator('.expectation-chip')).toHaveCount(1)
  await expect(workspace.locator('.expectation-chip[aria-current=true]')).toHaveCount(0)
  await expect(workspace.locator('.match-evidence')).toHaveCount(0)
  expect(matching).toHaveLength(0)
  const layout = await workspace.evaluate(element => ({
    tools: element.querySelector('.explorer-tools')!.getBoundingClientRect().bottom,
    search: element.querySelector('.explorer-search')!.getBoundingClientRect().toJSON(),
    browse: element.querySelector('.job-browser')!.getBoundingClientRect().top,
  }))
  expect(layout.search.top).toBeGreaterThan(layout.tools)
  expect(layout.browse).toBeGreaterThan(layout.search.bottom)
  await page.getByRole('searchbox', { name: '搜索岗位', exact: true }).fill('Java')
  await page.getByRole('button', { name: '查找岗位', exact: true }).click()
  await expect.poll(() => searches.at(-1)?.get('keyword')).toBe('Java')
  expect(searches.at(-1)?.has('expectation_id')).toBe(false)
  await page.getByRole('button', { name: '应用求职期望：Java' }).click()
  await expect.poll(() => searches.at(-1)?.get('expectation_id')).toBeTruthy()
  const expectationId = searches.at(-1)!.get('expectation_id')
  expect(searches.at(-1)?.get('keyword')).toBe('Java')
  await selectStyled(page, '选择已保存简历', version.name)
  expect(matching).toHaveLength(0)
  await page.getByRole('button', { name: '开始匹配', exact: true }).click()
  const waiting = workspace.getByRole('status').filter({ hasText: '正在匹配简历' })
  try {
    await expect(waiting.locator('.wait-spinner')).toBeVisible()
    await expect(workspace.getByRole('button', { name: '匹配中…', exact: true })).toBeDisabled()
  } finally { finishMatch() }
  await expect(cards.locator('.match-evidence')).toContainText('校园服务平台使用 Java 和 MySQL')
  await expect(cards.locator('.match-evidence')).toContainText('匹配理由')
  await expect(cards.locator('.job-summary-sections')).toBeVisible()
  await expect(waiting).toHaveCount(0)
  await expect(cards.locator('.match-priority')).toContainText('80% 匹配度')
  await expect(cards.getByRole('button', { name: '查看匹配详情', exact: true })).toHaveCSS('background-color', 'rgb(34, 99, 66)')
  await expect(cards.getByRole('button', { name: '添加为目标', exact: true })).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await page.route('**/api/v1/job-matching/match-demo/jobs/explorer-job', route => route.fulfill({json:{job,priority_score:80,base_score:80,coverage:80,resume_name:version.name,resume_version_id:version.id,scorable:true,conflict:false,bonus:0,achievements:[],dimensions:{skill:80},items:[{requirement:'Java',category:'skill',importance:'core',score:85,status:'matched',explanation:'项目支撑',job_evidence:'Java',resume_evidence:'校园服务平台使用 Java 和 MySQL'}]}}))
  await page.getByRole('button',{name:'查看匹配详情',exact:true}).click()
  await expect(page.getByRole('region',{name:'岗位匹配详情'})).toBeVisible()
  await expect(page.getByRole('heading',{name:'对照岗位，查看简历依据'})).toBeVisible()
  await page.setViewportSize({width:390,height:844})
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBe(true)
  await page.getByRole('region',{name:'岗位匹配详情'}).getByRole('button',{name:'返回',exact:true}).click()
  await page.setViewportSize({width:1280,height:900})

  expect(matching.at(-1)).toMatchObject({ keyword: 'Java', expectation_id: expectationId, resume_version_id: version.id })
  await page.getByRole('button', { name: '取消匹配', exact: true }).click()
  await expect(cards.locator('.match-evidence')).toHaveCount(0)
  await page.getByRole('button', { name: '清除期望筛选', exact: true }).click()
  await expect.poll(() => searches.at(-1)?.has('expectation_id')).toBe(false)
  expect(searches.at(-1)?.get('keyword')).toBe('Java')
  await page.getByRole('button', { name: '清空关键词', exact: true }).click()
  await expect(page.getByRole('searchbox', { name: '搜索岗位', exact: true })).toHaveValue('')
  await expect(cards.locator('.company-symbol,.company-logo')).toHaveCount(0)
  await expect(workspace).not.toContainText('不代表录用概率')
  await expect(workspace).not.toContainText('来源样式演示')
  await expect(cards.locator('.job-salary')).toContainText('8–12k')
  await expect(cards.locator('.job-heading,.job-excerpt')).toHaveCount(0)
  await expect(cards.first().getByLabel('工作内容', { exact: true })).toContainText('参与 Java 业务系统开发')
  await expect(cards.first().getByLabel('工作内容', { exact: true })).not.toContainText('具备 Java 基础')
  await expect(cards.locator('.target-actions').getByRole('button', { name: '查看详细信息', exact: true })).toBeVisible()
  await expect(cards.locator('.target-actions').getByRole('button', { name: '添加为目标', exact: true })).toBeVisible()
  const sourceOpenings: string[] = []
  await page.exposeFunction('captureSource', (url: string) => sourceOpenings.push(url))
  await page.evaluate(() => { window.open = ((url: string | URL | undefined) => { void (window as unknown as { captureSource: (url: string) => Promise<void> }).captureSource(String(url)); return null }) as typeof window.open })
  await cards.getByRole('button', { name: '查看详细信息', exact: true }).click()
  await expect.poll(() => sourceOpenings.length).toBe(1)
  expect(sourceOpenings[0]).toBe(job.source_url)
  await cards.locator('h3').click()
  await expect.poll(() => sourceOpenings.length).toBe(2)
  await expect(page.getByRole('article', { name: '岗位详情' })).toHaveCount(0)
  await expect(cards).toHaveCount(1)
  await workspace.getByRole('button', { name: '目标岗位', exact: true }).click()
  await expect(page.getByRole('heading', { name: '目标岗位（1）', exact: true })).toBeVisible()
  await expect(cards).toContainText('已保存目标岗位')
  await expect(page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '目标岗位', exact: true })).toHaveCount(0)
  await expect(cards.getByRole('button', { name: '岗位匹配', exact: true })).toBeEnabled()
  await expect(cards.getByRole('button', { name: '查看目标', exact: true })).toHaveCount(0)
  await cards.getByRole('button', { name: '岗位匹配', exact: true }).click()
  await expect(page.getByRole('dialog',{name:'选择匹配简历'})).toBeVisible()
  await page.getByRole('dialog',{name:'选择匹配简历'}).getByRole('button',{name:'返回',exact:true}).click()
  page.once('dialog', dialog => dialog.dismiss())
  await cards.getByRole('button', { name: '删除', exact: true }).click()
  await expect(cards).toHaveCount(1)
  page.once('dialog', dialog => dialog.accept())
  await cards.getByRole('button', { name: '删除', exact: true }).click()
  await expect(cards).toHaveCount(0)
  expect(await (await page.request.get('/api/v1/jobs')).json()).toHaveLength(0)
  await workspace.getByRole('button', { name: '浏览岗位', exact: true }).click()
  await expect(page.getByRole('heading', { name: '浏览岗位（1）', exact: true })).toBeVisible()
  await page.screenshot({ path: 'test-results/job-explorer-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: 'test-results/job-explorer-mobile.png', fullPage: true })
  await page.getByRole('searchbox', { name: '搜索岗位', exact: true }).fill('空结果')
  await page.getByRole('searchbox', { name: '搜索岗位', exact: true }).press('Enter')
  await expect(page.getByRole('heading', { name: '没有符合条件的岗位', exact: true })).toBeVisible()
})


test('expectation panel keeps two rows and scrolls remaining expectations with consistent apply controls', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `scroll-expectation-${Date.now()}`, password: 'workflow-test-123' } })
  const filters = { locations: [], positions: ['Java'], categories: [], industries: [], majors: [], job_functions: [], education: '', min_salary: 0, published_days: 0 }
  for (let index = 0; index < 2; index++) {
    await page.request.post('/api/v1/job-expectations', { data: { filters: { ...filters, positions: [`Java ${index}`] } } })
  }
  await page.goto('/?section=recommend')
  const panel = page.locator('.expectations')
  const list = panel.locator('.expectation-list')
  await expect(list.locator('.expectation-chip')).toHaveCount(2)
  await page.getByRole('button', { name: '添加期望', exact: true }).click()
  await chooseFilter(page, '意向城市', '郑州')
  await page.getByRole('button', { name: '保存并应用', exact: true }).click()
  await expect(list.locator('.expectation-chip')).toHaveCount(3)
  await expect(list.locator('.expectation-chip').first()).toContainText('城市：郑州')
  await page.reload()
  await expect(list.locator('.expectation-chip').first()).toContainText('城市：郑州')
  await expect(list.locator('.expectation-chip').first()).not.toHaveCSS('overflow-y', 'auto')
  await page.evaluate(() => {
    const summary=document.querySelector('.expectation-chip .expectation-summary')!
    summary.append(Object.assign(document.createElement('span'), {textContent:'行业：信息传输、软件和信息技术服务业；专业：计算机科学与技术；意向岗位：后端开发 / Java 开发 / Python 开发'}))
  })
  for (const width of [1280, 390]) {
    await page.setViewportSize({width,height:900})
    const fits=await list.locator('.expectation-chip').first().evaluate(el=>{
      const card=el.getBoundingClientRect(), summary=el.querySelector('.expectation-summary')!.getBoundingClientRect()
      return summary.bottom<=card.bottom-10 && el.scrollHeight<=el.clientHeight+1
    })
    expect(fits).toBe(true)
  }
  await page.setViewportSize({width:1280,height:900})
  const initialHeight = await panel.evaluate(element => element.getBoundingClientRect().height)
  for (let index = 3; index < 5; index++) {
    await page.request.post('/api/v1/job-expectations', { data: { filters: { ...filters, positions: [`Java ${index}`] } } })
  }
  await page.reload()
  await expect(list.locator('.expectation-chip')).toHaveCount(5)
  expect(await panel.evaluate(element => element.getBoundingClientRect().height)).toBe(initialHeight)
  const overflow = await list.evaluate(element => ({ visible: element.clientHeight, total: element.scrollHeight }))
  expect(overflow.total).toBeGreaterThan(overflow.visible)
  const apply = panel.getByRole('button', { name: '应用求职期望：Java 0', exact: true })
  await apply.scrollIntoViewIfNeeded()
  expect(await list.evaluate(element => element.scrollTop)).toBeGreaterThan(0)
  await expect(apply).toHaveClass(/primary/)
  const applyWidth = await apply.evaluate(element => element.getBoundingClientRect().width)
  await apply.click()
  await expect(apply).toHaveText('取消应用')
  expect(await apply.evaluate(element => element.getBoundingClientRect().width)).toBe(applyWidth)
  await expect(apply).toHaveClass(/primary/)
  await apply.click()
  await expect(apply).toHaveText('应用')
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
})

test('failed matching preserves catalogue without stale or empty result messages', async ({page}) => {
  await page.request.post('/api/v1/auth/register',{data:{username:`match-failure-${Date.now()}`,password:'workflow-test-123'}})
  const version={id:'failure-version',resume_id:'failure-resume',number:1,status:'confirmed',name:'已保存简历',text:'熟悉Java',parse_error:null}
  await page.route('**/api/v1/resumes',r=>r.fulfill({json:[{id:'failure-resume',name:'已保存简历',versions:[version]}]}))
  await page.route('**/api/v1/shared-jobs',r=>r.fulfill({json:[{id:'failure-job',title:'Java开发工程师',company:'测试公司',description:'Java开发',category:'full_time'}]}))
  await page.route('**/api/v1/job-matching/recommendations',r=>r.fulfill({status:502,json:{detail:{message:'模型返回格式不符合约束，请重试。'}}}))
  await page.goto('/?section=recommend')
  await expect(page.getByRole('heading',{name:'Java开发工程师',exact:true})).toBeVisible()
  await selectStyled(page,'选择已保存简历','已保存简历')
  await page.getByRole('button',{name:'开始匹配',exact:true}).click()
  await expect(page.getByRole('alert')).toContainText('模型返回格式')
  await expect(page.getByText('条件已变更，请重新查找或匹配。',{exact:true})).toHaveCount(0)
  await expect(page.getByText('没有符合条件的岗位',{exact:true})).toHaveCount(0)
  await expect(page.getByRole('heading',{name:'Java开发工程师',exact:true})).toBeVisible()
})


test('verified matching cards appear before completion and reorder as scores arrive', async ({page}) => {
  await page.request.post('/api/v1/auth/register',{data:{username:`progress-${Date.now()}`,password:'workflow-test-123'}})
  const version={id:'progress-version',resume_id:'progress-resume',number:1,status:'confirmed',name:'已保存简历',text:'Java',parse_error:null}
  await page.route('**/api/v1/resumes',r=>r.fulfill({json:[{id:'progress-resume',name:'已保存简历',versions:[version]}]}))
  await page.addInitScript(() => {
    const original = window.fetch.bind(window)
    window.fetch = async (input, init) => {
      if (String(input).endsWith('/job-matching/recommendations')) {
        const entry = (id: string, score: number) => ({job:{id,title:`测试岗位${id}`,company:'测试公司',description:'Java',category:'full_time'},priority_score:score,coverage:100,items:[]})
        const payload = (id: string, jobs: unknown[]) => ({id,jobs,criteria:{resume_version_id:'progress-version'},engine:'test',note:''})
        const stream = new ReadableStream({start(controller) {
          const emit = (type: string, result: unknown) => controller.enqueue(new TextEncoder().encode(JSON.stringify({type,result})+'\n'))
          emit('progress',payload('',[entry('A',85)]))
          setTimeout(() => { emit('complete',payload('saved',[entry('B',95),entry('A',85)])); controller.close() },1800)
        }})
        return new Response(stream,{headers:{'Content-Type':'application/x-ndjson'}})
      }
      return original(input,init)
    }
  })
  await page.goto('/?section=recommend')
  await selectStyled(page,'选择已保存简历','已保存简历')
  await page.getByRole('button',{name:'开始匹配',exact:true}).click()
  await expect(page.getByRole('heading',{name:'测试岗位A',exact:true})).toBeVisible()
  await expect(page.getByText('已找到 1 个岗位，继续匹配中…',{exact:true})).toBeVisible()
  await expect(page.getByRole('heading',{name:'测试岗位B',exact:true})).toBeVisible()
  await expect(page.locator('.job-catalog-grid h3').first()).toHaveText('测试岗位B')
})
