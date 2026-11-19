import { expect, test } from '@playwright/test'
import { selectStyled } from './helpers'

test('the sidebar opens a separate profile for the selected resume version', async ({ page }, testInfo) => {
  const runtimeErrors: string[] = []
  page.on('pageerror', error => runtimeErrors.push(error.message))
  const registration = await page.request.post('/api/v1/auth/register', { data: { username: `profile-${Date.now()}`, password: 'workflow-test-123' } })
  expect(registration.ok()).toBe(true)

  async function createResume(name: string, skill: string, education: string, project: string, description = '') {
    const response = await page.request.post('/api/v1/resumes/structured', { data: {
      request_id: crypto.randomUUID(), resume: { name, content: {
        education: [{ major: education, degree: '本科' }],
        skills: [{ title: skill }],
        projects: [{ title: project, description }],
      } },
    } })
    expect(response.ok()).toBe(true)
    return (await response.json()).version
  }

  const first = await createResume('数据简历', 'SQL', '统计学', '数据平台', '使用 SQL 清洗数据 DS_UI_PROFILE_RETRY')
  await createResume('前端简历', 'Vue', '软件工程', '校园门户')
  const requests: string[] = []
  page.on('request', request => {
    if (request.url().endsWith('/career-profile') && request.method() === 'POST') requests.push(request.url())
  })

  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto('/?section=resume')
  await selectStyled(page, '切换简历', '数据简历')
  const resume = page.getByRole('article', { name: '简历正文' })
  const tools = page.getByRole('complementary', { name: '简历工具' })
  const openProfile = tools.getByRole('button', { name: '查看能力画像', exact: true })
  const back = page.getByRole('button', { name: '返回简历', exact: true })
  const profile = page.getByRole('region', { name: '能力画像', exact: true })
  await expect(resume).toBeVisible()
  await expect(tools.getByRole('button', { name: '开始诊断', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: '简历概要' })).toHaveCount(0)
  await page.screenshot({ path: testInfo.outputPath('career-profile-entry.png'), fullPage: true })
  await openProfile.click()
  await expect(page.getByRole('heading', { name: '能力画像', level: 1 })).toBeFocused()
  await expect(page.getByText('数据简历 · v1', { exact: true })).toBeVisible()
  await expect(resume).toHaveCount(0)
  await expect(openProfile).toHaveCount(0)
  await expect(profile).toContainText('统计学 · 本科')
  await expect(profile).toContainText('SQL')
  await expect(profile).toContainText('数据平台')
  const generate = profile.getByRole('button', { name: '生成 AI 画像', exact: true })
  await expect(generate).toBeVisible()
  expect(requests).toEqual([])
  await generate.click()
  await expect(profile.getByRole('alert')).toContainText('模型服务暂时不可用')
  await expect(profile).toContainText('数据平台')
  await profile.getByRole('button', { name: '重试生成 AI 画像' }).click()
  await expect(profile.getByRole('heading', { name: '你的能力优势' })).toBeVisible()
  await expect(profile.locator('.profile-strengths').getByText('数据清洗能力')).toBeVisible()
  await expect(profile.getByText('数据分析', { exact: true })).toBeVisible()
  await expect(profile.locator('blockquote')).toHaveCount(0)
  await expect(profile.getByText('查看简历依据')).toHaveCount(0)
  const detail = profile.getByRole('button', { name: '查看数据分析方向详情', exact: true })
  await expect(detail).toHaveText('查看详情')
  await page.route('**/api/v1/job-matching/recommendations', route => {
    expect(route.request().postDataJSON().positions).toEqual(['role:v1:data-analysis'])
    return route.fulfill({json:{id:'direction-match',jobs:[{job:{id:'profile-reference',title:'数据分析实习生',company:'示例公司',location:'郑州',salary:'面议',category:'internship',education:'本科',source_url:'https://example.com/jobs/data',source:'企业官网',published_at:'2026-11-19',status:'published',active:true},priority_score:85,coverage:80,items:[{requirement:'SQL',status:'matched',explanation:'具备 SQL 项目经验',resume_evidence:'使用 SQL 清洗数据'}]}]}})
  })
  await detail.click()
  await expect(profile.getByRole('article', { name: '数据分析实习生' })).toBeVisible()
  await expect(profile.getByRole('button', { name: '使用当前简历匹配' })).toBeVisible()
  await expect(profile.getByText('% 匹配度', { exact: true })).toBeVisible()
  await expect(profile.getByRole('button', {name:'查看匹配详情',exact:true})).toBeVisible()
  await expect(profile.getByText('具备 SQL 项目经验')).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('career-direction-jobs-desktop.png'), fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await expect(profile.getByRole('article', { name: '数据分析实习生' })).toBeVisible()
  await page.screenshot({ path: testInfo.outputPath('career-direction-jobs-mobile.png'), fullPage: true })
  await page.setViewportSize({ width: 1440, height: 1000 })
  await expect(profile.locator('[aria-label="职业方向详情"]')).toBeVisible()
  await expect(profile.locator('blockquote')).toHaveCount(0)
  await expect(profile.getByText('简历中的相关经历', {exact:true})).toHaveCount(0)
  await expect(profile.getByRole('heading', {name:'这份工作，解决什么问题'})).toBeVisible()
  await expect(profile.getByRole('heading', {name:'你的经历，如何用在这里'})).toBeVisible()
  await expect(profile.locator('.profile-direction-introduction')).toContainText('使用 SQL 清洗数据')
  await expect(profile.locator('.profile-direction-explanation')).toHaveCSS('border-left-width', '1px')
  const introTitleBox = await profile.locator('.profile-direction-title').boundingBox()
  const introBodyBox = await profile.locator('.profile-direction-explanation').boundingBox()
  expect(introTitleBox!.x + introTitleBox!.width).toBeLessThan(introBodyBox!.x)
  await profile.getByRole('button', { name: '返回能力画像', exact: true }).click()
  await expect(profile.getByRole('heading', { name: '值得探索的职业方向' })).toBeVisible()
  expect(requests).toHaveLength(2)
  expect(requests.every(url => url.endsWith(`/resume-versions/${first.id}/career-profile`))).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('career-profile-desktop.png'), fullPage: true })

  await back.click()
  await expect(openProfile).toBeFocused()
  await expect(resume).toContainText('数据平台')
  await selectStyled(page, '切换简历', '前端简历')
  await openProfile.click()
  await expect(profile).toContainText('软件工程 · 本科')
  await expect(profile).toContainText('Vue')
  await expect(profile).not.toContainText('数据清洗能力')
  await page.reload()
  await selectStyled(page, '切换简历', '数据简历')
  await openProfile.click()
  await expect(profile).toContainText('数据清洗能力')
  expect(requests).toHaveLength(2)

  await page.setViewportSize({ width: 390, height: 844 })
  await back.click()
  await expect(openProfile).toBeVisible()
  await openProfile.click()
  await expect(back).toBeInViewport()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.screenshot({ path: testInfo.outputPath('career-profile-mobile.png'), fullPage: true })

  const updated = await page.request.patch(`/api/v1/resume-versions/${first.id}`, { data: {
    name: '数据简历', text: '专业技能\n技能名称：Python',
  } })
  expect(updated.ok()).toBe(true)
  await page.reload()
  await openProfile.click()
  await expect(profile.getByText('Python', { exact: true })).toBeVisible()
  await expect(generate).toBeVisible()
  await expect(profile).not.toContainText('数据清洗能力')
  expect(runtimeErrors).toEqual([])
})


test('resume matching entry carries the selected resume to job recommendations', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `match-entry-${Date.now()}`, password: 'workflow-test-123' } })
  for (const name of ['第一份简历', '第二份简历']) {
    const response = await page.request.post('/api/v1/resumes/structured', { data: {
      request_id: crypto.randomUUID(), resume: { name, content: { skills: [{ title: 'Java' }] } },
    } })
    expect(response.ok()).toBe(true)
  }
  await page.goto('/?section=resume')
  await selectStyled(page, '切换简历', '第一份简历')
  const tools = page.getByRole('complementary', { name: '简历工具' })
  await expect(tools.getByText('简历编辑完成？试试匹配。', { exact: true })).toBeVisible()
  await tools.getByRole('button', { name: '去匹配岗位' }).click()
  await expect(page.getByRole('button', { name: '开始匹配', exact: true })).toBeVisible()
  await expect(page.getByRole('combobox', { name: '选择已保存简历' })).toContainText('第一份简历')
})



test('layout A shows all three tools and scrolls only diagnosis results on desktop', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 800 })
  await page.request.post('/api/v1/auth/register', { data: { username: `scroll-${Date.now()}`, password: 'workflow-test-123' } })
  const response = await page.request.post('/api/v1/resumes/structured', { data: {
    request_id: crypto.randomUUID(), resume: { name: '滚动测试简历', content: {
      projects: Array.from({ length: 18 }, (_, i) => ({ title: `项目${i}`, description: '负责项目设计与开发。'.repeat(12) })),
    } },
  } })
  expect(response.ok()).toBe(true)
  const saved = await response.json()
  await page.route('**/api/v1/resume-diagnoses', route => route.fulfill({ json: [{
    id: 'scroll-report', created_at: new Date().toISOString(), mode: 'model', resume_snapshot: { ...saved.version, resume_id: saved.id || saved.version.resume_id },
    issues: Array.from({ length: 20 }, (_, i) => ({ priority: '建议优化', category: '行动与结果', location: `项目经历${i}`, quote: '负责项目设计与开发。', reason: '补充行动细节', suggestion: '说明个人贡献', fact_to_confirm: '承担的职责' })),
  }] }))
  await page.goto('/?section=resume')
  const left = page.locator('.resume-column')
  const right = page.locator('.diagnosis-sidebar')
  async function checkSidebar() {
    await page.evaluate(() => window.scrollTo(0, 0))
    await right.evaluate(e => { e.scrollTop = 0 })
    await expect(right).toHaveCSS('scrollbar-width', 'none')
    await expect(left).toHaveCSS('overflow-y', 'visible')
    const box = await right.boundingBox()
    expect(box).not.toBeNull()
    await page.mouse.move(box!.x + box!.width / 2, box!.y + Math.min(box!.height / 2, 150))
    await page.mouse.wheel(0, 350)
    await expect.poll(() => right.evaluate(e => e.scrollTop)).toBeGreaterThan(0)
    expect(await left.evaluate(e => e.scrollTop)).toBe(0)
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
    await right.evaluate(e => { e.scrollTop = e.scrollHeight })
    await page.mouse.wheel(0, 500)
    await page.waitForTimeout(200)
    expect(await page.evaluate(() => window.scrollY)).toBe(0)
    await page.mouse.move(300, 350)
    await page.mouse.wheel(0, 350)
    await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(0)
    expect(await left.evaluate(e => e.scrollTop)).toBe(0)
    const headerBottom = await page.locator('.topbar').evaluate(e => e.getBoundingClientRect().bottom)
    const sidebarBox = await right.boundingBox()
    expect(sidebarBox!.y).toBeGreaterThanOrEqual(headerBottom + 23)
    expect(sidebarBox!.y + sidebarBox!.height).toBeLessThanOrEqual(801)
  }
  await expect(right).toHaveCSS('overflow-y', 'visible')
  const guides = right.locator('.diagnosis-guide')
  await expect(guides).toHaveCount(3)
  await expect(right.locator('.resume-tool-panel')).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  await expect(guides.first().getByRole('button')).toHaveCSS('background-color', 'rgb(36, 74, 53)')
  await expect(guides.nth(1).getByRole('button')).toHaveCSS('background-color', 'rgb(255, 255, 255)')
  for (const guide of await guides.all()) {
    await expect(guide).toHaveCSS('background-color', 'rgba(0, 0, 0, 0)')
    await expect(guide.getByRole('button')).toBeInViewport()
    const box = await guide.boundingBox()
    expect(box!.y + box!.height).toBeLessThanOrEqual(800)
  }
  await expect(page.getByRole('region', { name: '简历操作' })).toContainText('编辑简历')
  const selectorBox = await page.getByRole('combobox', { name: '切换简历' }).boundingBox()
  const historyBox = await page.getByRole('button', { name: '诊断记录', exact: true }).boundingBox()
  expect(selectorBox!.x + selectorBox!.width).toBeLessThanOrEqual(historyBox!.x)
  const editBox = await page.getByRole('region', { name: '简历操作' }).boundingBox()
  const paperBox = await page.getByRole('article', { name: '简历正文' }).boundingBox()
  expect(editBox!.y).toBeGreaterThan(paperBox!.y)
  expect(editBox!.x + editBox!.width).toBeLessThan(paperBox!.x + paperBox!.width)

  await page.getByRole('button', { name: '诊断记录', exact: true }).click()
  await page.locator('.diagnosis-history-open').first().click()
  await expect(page.getByRole('complementary', { name: '诊断建议' })).toBeVisible()
  await checkSidebar()
  await page.setViewportSize({ width: 390, height: 844 })
  await expect(left).toHaveCSS('overflow-y', 'visible')
  await expect(right).toHaveCSS('overflow-y', 'visible')
})

test('backend direction uses role constraints and renders scored cards with matching details', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', {data:{username:`direction-${Date.now()}`,password:'workflow-test-123'}})
  await page.request.post('/api/v1/resumes/structured',{data:{request_id:crypto.randomUUID(),resume:{name:'后端简历',content:{skills:[{title:'Java'}]}}}})
  const resumes=await (await page.request.get('/api/v1/resumes')).json()
  resumes[0].versions[0].career_profile={strengths:[],directions:[{title:'后端开发',reason:'开发经历',source:'项目',quote:'Java开发'}]}
  await page.route('**/api/v1/resumes',r=>r.fulfill({json:resumes}))
  const job={id:'backend-job',title:'Java后端工程师',company:'科技公司',active:true,status:'published',category:'full_time'}
  const item={job,priority_score:85,coverage:70,scorable:true,dimensions:{skill:85},items:[{requirement:'Java',category:'skill',score:85,status:'matched',importance:'core',resume_evidence:'Java开发',explanation:'具备Java开发经验'}]}
  await page.route('**/api/v1/job-matching/recommendations',r=>{
    const body=r.request().postDataJSON()
    expect(body.positions).toContain('role:v1:backend');expect(body.keyword).toBe('')
    expect(body.resume_version_id).toBe(resumes[0].versions[0].id)
    return r.fulfill({json:{id:'backend-result',jobs:[item]}})
  })
  await page.route('**/api/v1/job-matching/backend-result/jobs/backend-job',r=>r.fulfill({json:{...item,dimensions:{skill:85,project:60},items:[...item.items,...Array.from({length:12},(_,i)=>({...item.items[0],requirement:`技能核对${i}`,category:'skill'})),{...item.items[0],requirement:'全职经验',category:'experience'}, {requirement:'完整服务项目',category:'project',importance:'core',score:60,status:'partial',job_evidence:'具备服务开发项目经验',resume_evidence:'数据库项目',explanation:'缺少服务部署实践'}],achievements:[],bonus:0,resume_name:'后端简历'}}))
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message))
  await page.goto('/?section=resume')
  await page.getByRole('button',{name:'查看能力画像',exact:true}).click()
  await page.getByRole('button',{name:'查看后端开发方向详情'}).click()
  await expect(page.getByRole('article',{name:'Java后端工程师'})).toContainText('85')
  await expect(page.getByText('具备Java开发经验')).toBeVisible()
  await page.getByRole('button',{name:'查看匹配详情',exact:true}).click()
  await expect(page.getByRole('region',{name:'岗位匹配详情'})).toBeVisible()
  await expect.poll(()=>page.evaluate(()=>window.scrollY)).toBe(0)
  await expect(page.getByRole('tab')).toHaveCount(2)
  await expect(page.getByRole('tab',{name:/工作经历/})).toHaveCount(0)
  const requirementScroll = page.getByLabel('岗位要求列表', {exact:true})
  await expect(page.locator('.requirement-menu-heading')).toContainText('共 13 项')
  await expect(requirementScroll.locator('.requirement-number')).toHaveText(Array.from({length:13},(_,i)=>`${i+1}.`))
  await expect(requirementScroll).toHaveCSS('scrollbar-width','none')
  await requirementScroll.scrollIntoViewIfNeeded()
  const beforeScroll = await page.evaluate(()=>window.scrollY)
  await requirementScroll.hover()
  await page.mouse.wheel(0,350)
  await expect.poll(()=>requirementScroll.evaluate(el=>el.scrollTop)).toBeGreaterThan(0)
  expect(await page.evaluate(()=>window.scrollY)).toBe(beforeScroll)
  await expect(page.getByText('学历与专业条件',{exact:true})).toHaveCount(0)
  await expect(page.getByRole('heading',{name:'针对这个岗位，下一步怎么准备'})).toBeVisible()
  await expect(page.getByRole('heading',{name:'对照岗位，查看简历依据'})).toBeVisible()
  expect(await page.locator('.evidence-workspace').evaluate(el => !!(el.compareDocumentPosition(document.querySelector('.match-preparation')!) & Node.DOCUMENT_POSITION_FOLLOWING))).toBe(true)
  await page.getByRole('tab',{name:/项目匹配/}).click()
  await expect(page.getByRole('tabpanel')).toContainText('数据库项目')
  await expect(page.locator('.requirement-menu-heading')).toContainText('共 1 项')
  await expect(page.locator('.requirement-number')).toHaveText('1.')
  await expect(page.getByRole('tabpanel')).toContainText('缺少服务部署实践')
  await expect(page.getByRole('tab',{name:/项目匹配/})).toContainText('60')
  await expect(page.getByRole('tab',{name:/教育背景/})).toHaveCount(0)
  await page.setViewportSize({width:390,height:844})
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true)
  await page.getByRole('tab',{name:/专业技能/}).click()
  await expect(page.getByRole('tabpanel')).toContainText('Java开发')
  await page.getByRole('button',{name:'返回',exact:true}).click()
  await expect(page.getByRole('article',{name:'Java后端工程师'})).toBeVisible()
  expect(errors).toEqual([])
})

test('experience-only matches display existing evidence without empty skill and project tabs', async ({ page }) => {
  await page.goto('/')
  const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message))
  await page.evaluate(async () => {
    const {createApp}=await import('/node_modules/.vite/deps/vue.js' as string)
    const {default:Component}=await import('/src/JobMatchDetailPage.vue' as string)
    const root=document.createElement('div');document.body.replaceChildren(root)
    createApp(Component,{detail:{job:{title:'开发岗位',company:'科技公司'},resume_name:'测试简历',scorable:true,priority_score:85,coverage:100,dimensions:{experience:85},items:[{category:'experience',hard:false,requirement:'研发实践',score:85,status:'matched',importance:'core',job_evidence:'具有研发实践经验',resume_evidence:'参与研发项目',explanation:'研发经历与职责相关'},{category:'experience',hard:true,requirement:'三年经验',score:100,status:'matched'}],achievements:[]}}).mount(root)
  })
  await expect(page.getByRole('tab')).toHaveCount(0)
  await expect(page.getByText('参与研发项目',{exact:false})).toBeVisible()
  await expect(page.getByText('三年经验',{exact:false})).toHaveCount(0)
  await expect(page.getByText('0 项岗位要求',{exact:true})).toHaveCount(0)
  expect(errors).toEqual([])
})


test('identity-only result hides coverage and produces no learning advice', async ({page})=>{
 await page.goto('/')
 await page.evaluate(async()=>{
  const {createApp}=await import('/node_modules/.vite/deps/vue.js' as string)
  const {default:Component}=await import('/src/JobMatchDetailPage.vue' as string)
  const root=document.createElement('div');document.body.replaceChildren(root)
  createApp(Component,{detail:{job:{title:'岗位',company:'公司'},resume_name:'简历',scorable:false,priority_score:0,coverage:null,dimensions:{},items:[{category:'experience',kind:'identity',objective:true,requirement:'应届毕业生',score:100,status:'matched',importance:'normal',job_evidence:'应届毕业生',resume_evidence:'应届毕业生'}],achievements:[]}}).mount(root)
 })
 await expect(page.getByText('证据覆盖',{exact:false})).toHaveCount(0)
 await expect(page.getByText('应届毕业生',{exact:false})).toHaveCount(0)
 await expect(page.getByRole('tab')).toHaveCount(0)
})
