import { test, expect } from '@playwright/test'

test('V2 partial review and history retry preserve evidence and hide total', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `v2-${Date.now()}`, password: 'workflow-test-123' } })
  const summary = { average: null, grade: '尚未完整评估', coverage: .1, suggestions: [], missing: ['工具实操'],
    module_scores: [{ module: '自我介绍与求职动机', points: 6, weight: 10, complete: true }],
    indicators: [{ id: 'introduction', label: '自我介绍整体评价', weight: 10, raw_score: 3, points: 6, reason: '说明了经历', evidence: [{ turn_id: 'turn-1', quote: '我用SQL分析数据' }] }] }
  let saved: any = { id: 'v2-review', job_id: 'job', job_snapshot: { title: '数据分析师', company: '测试企业' }, resume_snapshot: { name: '已保存简历' }, engine: 'model',
    status: 'reviewing', voice_error: 'summary_failed', scoring_version: 'evidence-v2', interview_version: 'adaptive-v1', interaction: 'voice',
    target_minutes: 40, question_index: 1, questions: ['请做自我介绍'], turns: [{ id: 'turn-1', question: '请做自我介绍', module: '自我介绍与求职动机', answer: '我用SQL分析数据', assessment_status: 'done' }], summary: null }
  await page.route('**/api/v1/interviews', route => route.fulfill({ json: [saved] }))
  await page.route('**/api/v1/interviews/v2-review', route => route.fulfill({ json: saved }))
  await page.route('**/api/v1/interviews/v2-review/review', route => route.fulfill({ json: { ...saved, summary } }))
  let retried = 0
  await page.route('**/api/v1/interviews/v2-review/retry', route => {
    retried++
    saved = { ...saved, summary, voice_error: undefined }
    return route.fulfill({ json: saved })
  })
  await page.goto('/')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '模拟面试', exact: true }).click()
  await expect(page.getByRole('combobox', { name: '预计练习时长' })).toHaveCount(0)
  await expect(page.getByText('评分规则', { exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: '历史记录', exact: true }).click()
  await page.getByRole('button', { name: '查看复盘', exact: true }).click()
  const review = page.getByRole('region', { name: '面试复盘' })
  const reviewing = review.getByRole('status').filter({ hasText: '正在生成复盘' })
  await expect(reviewing).toHaveCount(0)
  await expect(review).toContainText('已评估权重 10%')
  await expect(page.locator('.review-score')).toHaveCount(0)
  await expect(review).toContainText('待补充：工具实操')
  await expect(page.getByText('表达线索')).toHaveCount(0)
  await page.getByRole('link', { name: '回答依据' }).click()
  await expect(page.locator('#answer-turn-1')).toContainText('我用SQL分析数据')
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.getByRole('button', { name: '重试 AI 处理', exact: true }).click()
  await expect(reviewing.locator('.wait-spinner')).toBeVisible()
  expect(retried).toBe(1)
  saved = { ...saved, status: 'completed' }
  await expect(reviewing).toHaveCount(0)
  await expect(page.getByRole('button', { name: '重试 AI 处理', exact: true })).toHaveCount(0)
  await page.getByRole('button', { name: '返回历史记录', exact: true }).click()
  await expect(page.locator('.saved-session')).toContainText('已完成')
})
