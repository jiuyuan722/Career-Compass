import { test, expect } from '@playwright/test'

test('target cards open the original page and isolate matching actions', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `source-target-${Date.now()}`, password: 'workflow-test-123' } })
  const source = 'https://example.com/jobs/target'
  await page.route('**/api/v1/jobs', route => route.fulfill({ json: [{ id: 'target-source', title: 'Java 开发', company: '测试企业', description: 'Java开发', requirements: [], status: 'needs_confirmation', revision: 1, source_url: source, source_snapshot: { source_url: source } }] }))
  await page.goto('/?section=jobs')
  await page.evaluate(() => { (window as unknown as { opened: string[] }).opened = []; window.open = ((url: string | URL | undefined) => { (window as unknown as { opened: string[] }).opened.push(String(url)); return null }) as typeof window.open })
  const card = page.locator('.target-job-card')
  await card.getByRole('button', { name: '查看详细信息', exact: true }).click()
  await card.getByRole('heading').click()
  expect(await page.evaluate(() => (window as unknown as { opened: string[] }).opened)).toEqual([source, source])
  await card.getByRole('button', { name: '查看匹配', exact: true }).click()
  await expect(page.getByRole('dialog', { name: '选择匹配简历' })).toBeVisible()
  expect(await page.evaluate(() => (window as unknown as { opened: string[] }).opened)).toHaveLength(2)
  await expect(page.getByRole('article', { name: '岗位详情' })).toHaveCount(0)
})


test('matched card opens matching details by click and keyboard while buttons keep their actions', async ({page})=>{
 await page.goto('/')
 await page.evaluate(async()=>{
  const {createApp}=await import('/node_modules/.vite/deps/vue.js' as string)
  const {default:Card}=await import('/src/JobCatalogCard.vue' as string)
  const state={details:0,added:0,opened:[] as string[]}
  ;(window as any).cardState=state
  window.open=((url:any)=>{state.opened.push(String(url));return null}) as typeof window.open
  const root=document.createElement('div');document.body.replaceChildren(root)
  createApp(Card,{job:{title:'Java开发',company:'测试公司',source_url:'https://example.com/job'},match:{priority_score:85,items:[]},onMatchDetails:()=>state.details++,onAdd:()=>state.added++}).mount(root)
 })
 const card=page.getByRole('article',{name:'Java开发'})
 await card.getByRole('heading').click()
 await card.focus();await page.keyboard.press('Enter');await page.keyboard.press('Space')
 expect(await page.evaluate(()=>(window as any).cardState.details)).toBe(3)
 expect(await page.evaluate(()=>(window as any).cardState.opened)).toEqual([])
 await card.getByRole('button',{name:'添加为目标',exact:true}).click()
 await card.getByRole('button',{name:'查看匹配详情',exact:true}).click()
 await card.getByRole('button',{name:'查看详细信息',exact:true}).click()
 expect(await page.evaluate(()=>(window as any).cardState)).toEqual({details:4,added:1,opened:['https://example.com/job']})
})


test('brand uses owl logo and interview prototype keeps one matching mascot',async({page})=>{
 await page.goto('/')
 await expect(page.locator('.brand .brand-owl')).toBeVisible()
 await expect(page.locator('.brand-mark')).toHaveCount(0)
 await page.goto('/prototype-interview-home.html?variant=A')
 await expect(page.getByRole('img',{name:'猫头鹰面试官'})).toBeVisible()
 await expect(page.locator('[data-avatar]')).toHaveCount(0)
 expect(await page.locator('.interviewer-portrait img').evaluate((el:HTMLImageElement)=>el.complete&&el.naturalWidth>0)).toBe(true)
})
