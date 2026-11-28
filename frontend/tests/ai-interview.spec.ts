import { test, expect } from '@playwright/test'

test.use({ launchOptions: { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] } })

test('history is a separate page with partial reviews, continuation and deletion', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', { data: { username: `interview-history-${Date.now()}`, password: 'workflow-test-123' } })
  const resume = await (await page.request.post('/api/v1/resumes/text', { data: { name: '历史简历', text: 'SQL 数据分析项目' } })).json()
  await page.request.patch(`/api/v1/resume-versions/${resume.versions[0].id}`, { data: { name: '历史简历', text: 'SQL 数据分析项目' } })
  const job = await (await page.request.post('/api/v1/jobs', { data: { title: '数据工程师', company: '测试企业', description: 'SQL 数据分析', confirmed: true } })).json()
  const base = { job_id: job.id, job_snapshot: job, resume_snapshot: resume.versions[0], engine: 'model', question_index: 0, questions: ['请做自我介绍。'], turns: [], interaction: 'voice', interview_version: 'adaptive-v1', target_minutes: 20, elapsed_seconds: 0 }
  let records = [
    { ...base, id: 'saved-session', status: 'active', summary: null },
    { ...base, id: 'completed-session', status: 'completed', turns: [{ question: '你如何验证项目成果？', answer: '我用数据对比验证。', module: '简历经历深挖', feedback: { score: 80, clarity: 3, method: 3, result: 3, evidence: '我用数据对比验证。', suggestion: '补充结果证据' } }], summary: { average: 80, suggestions: ['补充结果证据'] } },
  ]
  await page.route('**/api/v1/interviews', route => route.fulfill({ json: records }))
  await page.route('**/api/v1/interviews/*/review', route => {
    const id = route.request().url().split('/').at(-2)
    const saved = records.find(item => item.id === id)!
    return route.fulfill({ json: { ...saved, summary: saved.summary || { average: null, suggestions: [] } } })
  })
  let failDelete = true
  await page.route('**/api/v1/interviews/*', route => {
    if (route.request().method() !== 'DELETE') return route.continue()
    if (failDelete) { failDelete = false; return route.fulfill({ status: 503, json: { detail: '删除失败，请重试' } }) }
    records = records.filter(item => !route.request().url().endsWith(item.id))
    return route.fulfill({ status: 204 })
  })
  let exitRequests = 0
  await page.route('**/api/v1/interviews/*/exit', route => { exitRequests++; return route.fulfill({ json: records[0] }) })
  let downloads = 0
  page.on('download', () => downloads++)
  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await expect(nav.getByRole('button', { name: '历史记录', exact: true })).toHaveCount(0)
  await nav.getByRole('button', { name: '模拟面试', exact: true }).click()
  await expect(page.locator('.setup-layout')).toHaveCSS('display', 'grid')
  await expect(page.locator('.setup-layout .interview-owl')).toBeVisible()
  expect(await page.locator('.setup-layout .interview-owl').evaluate(async (el:HTMLImageElement) => (await (await fetch(el.src)).text()).includes('#78a47b'))).toBe(true)
  await expect(page.getByRole('list',{name:'面试流程'}).getByRole('listitem')).toHaveCount(3)
  await expect(page.locator('.setup-field-title')).toHaveText(['01面试简历','02目标岗位'])
  const storyBox = await page.locator('.interview-introduction').boundingBox()
  const formBox = await page.locator('.setup.card').boundingBox()
  expect(storyBox!.x).toBeLessThan(formBox!.x)
  expect(Math.abs(storyBox!.height - formBox!.height)).toBeLessThan(2)
  await expect(page.getByRole('heading', { name: /让每一次练习/ })).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: 'test-results/interview-redesign-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: 'test-results/interview-redesign-mobile.png', fullPage: true })
  await page.setViewportSize({ width: 1280, height: 720 })
  const history = page.getByRole('region', { name: '面试历史记录' })
  await expect(history).toHaveCount(0)
  await page.getByRole('button', { name: '历史记录', exact: true }).click()
  await expect(page.getByRole('heading', { name: '准备好，开始对话。' })).toHaveCount(0)
  await expect(history.locator('.saved-session')).toHaveCount(2)
  const pending = history.locator('.saved-session').filter({ hasText: '未完成' })
  await pending.getByRole('button', { name: '查看复盘' }).click()
  await expect(page.getByRole('heading', { name: '面试复盘', exact: true })).toBeVisible()
  await expect(page.getByText('未完成 · 阶段复盘')).toBeVisible()
  await expect(page.getByText('尚未提交回答。')).toBeVisible()
  expect(records[0].status).toBe('active')
  await page.getByRole('button', { name: '返回历史记录' }).click()
  await pending.getByRole('button', { name: '继续面试' }).click()
  await expect(page.getByRole('heading', { name: '设备与网络检测' })).toBeVisible()
  await expect(page.locator('.studio-heading')).toHaveCount(0)
  await page.getByRole('button', { name: '返回修改', exact: true }).click()
  await expect(page.getByRole('heading', { name: '准备好，开始对话。' })).toBeVisible()
  expect(exitRequests).toBe(0)
  await page.getByRole('button', { name: '历史记录', exact: true }).click()
  await history.locator('.saved-session').filter({ hasText: '已完成' }).getByRole('button', { name: '查看复盘' }).click()
  await expect(page.locator('.review-score')).toContainText('80')
  await expect(page.locator('.review-hero')).toBeVisible()
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: 'test-results/interview-review-a.png', fullPage: true })
  await expect(page.locator('.review-module')).toContainText('简历经历深挖')
  await expect(page.getByRole('heading', { name: '1. 你如何验证项目成果？' })).toBeVisible()
  await page.getByRole('button', { name: '返回历史记录' }).click()
  expect(downloads).toBe(0)
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await pending.getByRole('button', { name: '删除', exact: true }).click()
  const dialog = page.getByRole('dialog', { name: '删除面试记录' })
  await dialog.getByRole('button', { name: '取消', exact: true }).click()
  await expect(history.locator('.saved-session')).toHaveCount(2)
  await pending.getByRole('button', { name: '删除', exact: true }).click()
  await dialog.getByRole('button', { name: '确认删除' }).click()
  await expect(page.getByRole('alert')).toContainText('删除失败')
  await expect(history.locator('.saved-session')).toHaveCount(2)
  await dialog.getByRole('button', { name: '确认删除' }).click()
  await expect(history.locator('.saved-session')).toHaveCount(1)
  await history.getByRole('button', { name: '删除', exact: true }).click()
  await dialog.getByRole('button', { name: '确认删除' }).click()
  await expect(history).toContainText('暂无面试记录')
  await page.reload()
  await nav.getByRole('button', { name: '模拟面试', exact: true }).click()
  await page.getByRole('button', { name: '历史记录', exact: true }).click()
  await expect(history).toContainText('暂无面试记录')
})

test('interview only lists saved confirmed resume versions', async ({ page }) => {
  await page.request.post('/api/v1/auth/register', {
    data: { username: `interview-pending-${Date.now()}`, password: 'workflow-test-123' },
  })
  const resume = await (await page.request.post('/api/v1/resumes/text', {
    data: { name: '开发简历', text: '我使用 Java 和 SQL 完成课程项目。' },
  })).json()
  const target = await (await page.request.post('/api/v1/jobs', {
    data: { title: 'Java 工程师', company: '测试企业', description: '负责 Java 开发；使用 SQL 分析数据。' },
  })).json()
  const confirmed = await (await page.request.patch(`/api/v1/resume-versions/${resume.versions[0].id}`, {
    data: { name: '已保存简历', text: '我使用 Java 和 SQL 完成课程项目。' },
  })).json()

  await page.goto('/')
  const nav = page.getByRole('navigation', { name: '主导航' })
  await nav.getByRole('button', { name: '模拟面试' }).click()
  const versions = page.getByRole('combobox', { name: '简历版本' })
  await versions.click()
  await expect(page.getByRole('option')).toHaveCount(2)
  await expect(page.getByRole('option')).toContainText([/请选择/, /v2 · 已保存简历/])
  await expect(page.getByRole('option').filter({ hasText: '待确认' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await versions.click()
  await page.getByRole('option', { name: '请选择', exact: true }).click()
  await expect(page.getByRole('button', { name: '开始面试' })).toBeDisabled()
  await versions.click()
  await page.getByRole('option', { name: `v${confirmed.number} · ${confirmed.name}`, exact: true }).click()
  await expect(page.getByRole('button', { name: '开始面试' })).toBeEnabled()
  await expect(page.getByText('去确认简历')).toHaveCount(0)
  await expect(page.getByText('去确认岗位')).toHaveCount(0)
  await page.getByRole('button', { name: '开始面试' }).click()
  await expect(page.getByRole('button', { name: '返回修改', exact: true })).toBeVisible()
  expect((await (await page.request.get('/api/v1/jobs')).json()).find((job: { id: string }) => job.id === target.id).status).toBe('needs_confirmation')
  expect((await (await page.request.get('/api/v1/resumes')).json()).flatMap((item: { versions: { id: string; status: string }[] }) => item.versions).find((version: { id: string }) => version.id === resume.versions[0].id).status).toBe('needs_confirmation')
  await page.getByRole('button', { name: '返回修改', exact: true }).click()
  await expect(page.getByRole('heading', { name: '准备好，开始对话。' })).toBeVisible()
})

test('voice interview checks devices before creating a session and begins with self introduction', async ({ page, context }) => {
  await context.grantPermissions(['microphone', 'camera'])
  await page.addInitScript(() => {
    const media = navigator.mediaDevices
    const getUserMedia = media.getUserMedia.bind(media)
    const enumerateDevices = media.enumerateDevices.bind(media)
    Object.defineProperty(media, 'enumerateDevices', { value: async () => [
      ...(await enumerateDevices()).filter(device => device.kind !== 'audioinput'),
      ...['mic-first', 'mic-second'].map((deviceId, index) => ({ deviceId, kind: 'audioinput', label: `测试麦克风 ${index + 1}`, groupId: deviceId })),
    ] })
    Object.defineProperty(media, 'getUserMedia', { value: async (constraints: MediaStreamConstraints) => {
      if (!constraints.audio && constraints.video) {
        const canvas=document.createElement('canvas');canvas.width=640;canvas.height=480
        canvas.getContext('2d')!.fillRect(0,0,640,480)
        return canvas.captureStream(10)
      }
      if (!constraints.audio) return getUserMedia(constraints)
      const selected = typeof constraints.audio === 'object' ? constraints.audio.deviceId : undefined
      const deviceId = typeof selected === 'object' && 'exact' in selected ? String(selected.exact) : 'mic-first'
      const stream = await getUserMedia({ ...constraints, audio: true })
      for (const track of stream.getAudioTracks()) {
        const getSettings = track.getSettings.bind(track)
        track.getSettings = () => ({ ...getSettings(), deviceId })
      }
      return stream
    } })
  })
  const marker = Date.now()
  expect((await page.request.post('/api/v1/auth/register', {
    data: { username: `ai-interview-${marker}`, password: 'workflow-test-123' },
  })).ok()).toBe(true)
  const resume = await (await page.request.post('/api/v1/resumes/text', {
    data: { name: '项目简历', text: 'SQL 项目：分析真实数据并验证结果。' },
  })).json()
  expect((await page.request.patch(`/api/v1/resume-versions/${resume.versions[0].id}`, {
    data: { name: '已确认简历', text: 'SQL 项目：分析真实数据并验证结果。' },
  })).ok()).toBe(true)
  expect((await page.request.post('/api/v1/jobs', {
    data: { title: '数据分析师', company: '测试企业', description: 'SQL 数据分析与项目复盘', confirmed: true },
  })).ok()).toBe(true)

  await page.route('**/api/v1/config', async route => {
    const response = await route.fetch()
    await route.fulfill({ json: { ...await response.json(), speech: { configured: true } } })
  })
  await page.route('**/api/v1/speech/preflight/tts', route => route.fulfill({ json: { sample_rate: 16000, audio_base64: Buffer.alloc(3200).toString('base64') } }))
  await page.route('**/api/v1/speech/preflight/asr', route => route.fulfill({ json: { transcript: '我已准备好参加模拟面试。' } }))
  const jobs = await (await page.request.get('/api/v1/jobs')).json()
  const job = jobs.find((item: { title: string }) => item.title === '数据分析师')
  let created = false
  let createdInterview: Record<string, any> | undefined
  const played: string[] = []
  const submitted: string[] = []
  let failQuestion: (() => void) | undefined
  let finishTranscription!: () => void
  let finishQuestion!: () => void
  let finishCreation!: () => void
  const pendingCreation = new Promise<void>(resolve => { finishCreation = resolve })
  await page.route('**/api/v1/interviews', async route => {
    if (route.request().method() !== 'POST') { await route.continue(); return }
    created = true
    const resumes = await (await page.request.get('/api/v1/resumes')).json()
    const resumeVersion = resumes.flatMap((item: { versions: any[] }) => item.versions).find((item: { status: string }) => item.status === 'confirmed')
    createdInterview = {
      id: 'preflight-session', job_id: job.id, job_snapshot: job, resume_snapshot: resumeVersion,
      engine: 'model', status: 'active', question_index: 0, questions: ['请做一个简短的自我介绍。'],
      topics: ['自我介绍'], modules: ['自我介绍与求职动机'], turns: [], target_minutes: 20, elapsed_seconds: 0, interaction: 'voice',
      interview_version: 'adaptive-v1', summary: null, pending_question: false,
    }
    await pendingCreation
    await route.fulfill({ status: 201, json: createdInterview })
  })
  await page.route('**/api/v1/interviews/preflight-session/voice-state', route => route.fulfill({ json: {
    transcript: '', elapsed_seconds: 0, played_index: -1, interview: createdInterview,
  } }))
  await page.route('**/api/v1/interviews/preflight-session/voice-session', route => route.fulfill({ json: {
    url: '/api/v1/interviews/preflight-session/voice', protocols: ['career-voice', 'test-ticket'],
  } }))
  await page.route('**/api/v1/interviews/preflight-session/exit', route => route.fulfill({ json: {
    ...createdInterview, status: 'active', resumable: true,
  } }))
  await page.routeWebSocket('**/api/v1/interviews/preflight-session/voice', ws => {
    failQuestion = () => ws.send(JSON.stringify({ type: 'interview', interview: { ...createdInterview,
      pending_question: true, voice_error: 'question_failed', voice_error_code: 'validation',
      voice_error_message: '模型连续返回不符合提问或评分规则的内容，请重试。',
    } }))
    setTimeout(() => ws.send(JSON.stringify({ type: 'ready', transcript: '', interview: createdInterview })), 0)
    ws.onMessage(message => {
      if (typeof message !== 'string') return
      const event = JSON.parse(message)
      if (event.type === 'play') {
        const purpose = played.length ? 'question' : 'opening'
        played.push(purpose)
        ws.send(JSON.stringify({ type: 'audio_start', purpose, text: purpose === 'opening' ? '欢迎参加模拟面试。' : '' }))
        ws.send(Buffer.alloc(3200))
        ws.send(JSON.stringify({ type: 'audio_end', purpose }))
      } else if (event.type === 'pause') {
        ws.send(JSON.stringify({ type: 'paused' }))
      } else if (event.type === 'resume') {
        ws.send(JSON.stringify({ type: 'listening', transcript: '' }))
      } else if (event.type === 'retry') {
        ws.send(JSON.stringify({ type: 'interview', interview: { ...createdInterview, pending_question: true } }))
        finishQuestion = () => ws.send(JSON.stringify({ type: 'interview', interview: { ...createdInterview,
          question_index: 2, pending_question: false, questions: ['请做一个简短的自我介绍。','请介绍项目中最困难的问题。','请说明你的项目验证方法。'],
        } }))
      } else if (event.type === 'text_answer') {
        submitted.push(event.text)
        finishTranscription = () => {
          createdInterview = {...createdInterview, question_index: 1, pending_question: true, turns:[{question:'请做一个简短的自我介绍。',answer:event.text}]}
          ws.send(JSON.stringify({type:'answer_saved',interview:createdInterview}))
          // A paused acknowledgment can arrive before the completed question update.
          ws.send(JSON.stringify({type:'paused'}))
          setTimeout(()=>{
            createdInterview={...createdInterview,pending_question:false,questions:['请做一个简短的自我介绍。','请介绍项目中最困难的问题。']}
            ws.send(JSON.stringify({type:'interview',interview:createdInterview}))
          },30)
        }
      } else if (event.type === 'playback_finished' && played.length === 1) {
        ws.send(JSON.stringify({ type: 'audio_start', purpose: 'question' }))
        played.push('question')
        ws.send(Buffer.alloc(3200))
        ws.send(JSON.stringify({ type: 'audio_end', purpose: 'question' }))
      } else if (event.type === 'playback_finished') {
        ws.send(JSON.stringify({ type: 'listening', transcript: '' }))
      }
    })
  })

  await page.goto('/')
  await page.getByRole('navigation', { name: '主导航' }).getByRole('button', { name: '模拟面试' }).click()
  await page.getByRole('button', { name: '开始面试' }).click()
  await expect(page.getByRole('heading', { name: '设备与网络检测' })).toBeVisible()
  await expect(page.locator('.studio-heading')).toHaveCount(0)
  expect((await (await page.request.get('/api/v1/interviews')).json()).length).toBe(0)
  expect(created).toBe(false)
  await page.getByLabel('我同意百炼处理本次语音测试与面试音频；系统只保存文字，不保存原始录音。').check()
  await page.getByRole('button', { name: '检查麦克风与网络' }).click()
  await expect(page.getByText('网络与语音服务').locator('..')).toContainText('可用')
  const microphone = page.getByRole('combobox', { name: '麦克风', exact: true })
  await microphone.click()
  await page.getByRole('option', { name: '测试麦克风 2', exact: true }).click()
  await expect(microphone).toContainText('测试麦克风 2')
  await expect(microphone).toHaveAttribute('aria-valuetext', 'mic-second')

  const speakerHeading = page.locator('.speaker-heading')
  await expect(speakerHeading.getByRole('button', { name: '播放测试语音', exact: true })).toBeVisible()
  const speakerTitle = await speakerHeading.locator('span').boundingBox()
  const playButton = await speakerHeading.getByRole('button').boundingBox()
  expect(playButton!.x).toBeGreaterThan(speakerTitle!.x + speakerTitle!.width)
  await page.getByRole('button', { name: '播放测试语音' }).click()
  await expect(speakerHeading.getByRole('button', { name: '重播测试语音', exact: true })).toBeVisible()
  await page.getByRole('button', { name: '听到了' }).click()
  await page.getByRole('button', { name: '录制测试语音' }).click()
  await page.waitForTimeout(500)
  await page.getByRole('button', { name: '完成识别' }).click()
  await expect(page.getByLabel('识别结果')).toHaveValue('我已准备好参加模拟面试。')
  await page.getByRole('button', { name: '识别基本正确' }).click()
  await expect(page.getByRole('button', { name: '进入面试', exact: true })).toBeEnabled()
  await microphone.click()
  await page.getByRole('option', { name: '测试麦克风 1', exact: true }).click()
  await expect(microphone).toHaveAttribute('aria-valuetext', 'mic-first')
  await expect(page.getByRole('button', { name: '完成必需检测后继续', exact: true })).toBeDisabled()
  await expect(page.getByLabel('识别结果')).toHaveCount(0)
  await page.getByRole('button', { name: '录制测试语音' }).click()
  await expect(microphone).toBeDisabled()
  await page.waitForTimeout(500)
  await page.getByRole('button', { name: '完成识别' }).click()
  await page.getByRole('button', { name: '识别基本正确' }).click()

  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: 'test-results/interview-preflight-a.png', fullPage: true })
  const enter = page.getByRole('button', { name: '进入面试' })
  await enter.click()
  const preparing = page.getByRole('region', { name: '正在准备面试' })
  try {
    await expect(preparing.locator('.wait-spinner')).toBeVisible()
    await expect(enter).toBeDisabled()
  } finally { finishCreation() }
  await expect(page.getByRole('heading', { name: '请做一个简短的自我介绍。' })).toBeVisible()
  await expect(preparing).toHaveCount(0)
  await expect(page.locator('.module-progress')).toContainText('自我介绍与求职动机')
  await expect(page.getByLabel('面试用时')).toBeVisible()
  await expect(page.getByLabel('面试用时')).not.toContainText('分钟')
  await expect.poll(() => played).toEqual(['opening', 'question'])
  await expect(page.getByRole('button', { name: '回答结束' })).toBeVisible()
  expect(created).toBe(true)
  const controls = page.locator('#interview-room-controls')
  const clock = page.getByLabel('面试用时')
  await expect.poll(async () => clock.textContent()).not.toBe('0:00')
  await controls.getByRole('button', { name: '暂停面试', exact: true }).click()
  await expect(controls.getByRole('button', { name: '继续回答', exact: true })).toBeVisible()
  const pausedClock = await clock.textContent()
  await page.waitForTimeout(2100)
  await expect(clock).toHaveText(pausedClock!)
  await controls.getByRole('button', { name: '继续回答', exact: true }).click()
  await expect.poll(async () => clock.textContent()).not.toBe(pausedClock)
  await expect(controls.getByRole('button', { name: '回答结束', exact: true })).toBeVisible()
  await expect(controls.getByRole('button', { name: '暂停面试', exact: true })).toBeVisible()
  await expect(page.getByRole('heading', { name: '实时语音回答' })).toBeVisible()
  const interviewerBox = await page.locator('.interviewer-stage').boundingBox()
  const responseBox = await page.locator('.response-stage').boundingBox()
  expect(interviewerBox!.y + interviewerBox!.height).toBeLessThan(responseBox!.y)
  expect(Math.abs(interviewerBox!.width - responseBox!.width)).toBeLessThan(2)
  expect((await controls.boundingBox())!.y).toBeGreaterThan(responseBox!.y)
  for (const size of [{width:1440,height:900},{width:1366,height:768},{width:1280,height:720}]) {
    await page.setViewportSize(size)
    await page.evaluate(()=>window.scrollTo(0,0))
    expect(await page.evaluate(()=>document.documentElement.scrollHeight<=innerHeight)).toBe(true)
    await expect(controls.getByRole('button',{name:'回答结束',exact:true})).toBeInViewport()
    expect((await page.getByLabel('实时转写').boundingBox())!.height).toBeGreaterThan(55)
  }
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: 'test-results/interview-room-a-desktop.png', fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.screenshot({ path: 'test-results/interview-room-a-mobile.png', fullPage: true })
  await page.setViewportSize({ width: 1280, height: 720 })
  expect(await page.locator('.camera-preview video').count()).toBe(1)
  const initialCameraBox = await page.locator('.camera-preview').boundingBox()
  await page.locator('#interview-device-controls').getByRole('button',{name:'关闭摄像头',exact:true}).click()
  const avatar = page.getByLabel('我的头像，摄像头已关闭')
  await expect(avatar).toBeVisible()
  const avatarBox = await avatar.boundingBox()
  expect(avatarBox!.width).toBe(initialCameraBox!.width)
  expect(avatarBox!.height).toBe(initialCameraBox!.height)
  await page.getByLabel('实时转写').fill('长文本无空格'.repeat(300))
  const draft=page.getByLabel('实时转写')
  await expect(draft).toHaveCSS('overflow-x','hidden')
  expect(await draft.evaluate(el=>el.scrollWidth<=el.clientWidth)).toBe(true)
  await page.locator('#interview-device-controls').getByRole('button',{name:'开启摄像头',exact:true}).click()
  const camera = page.locator('.camera-preview')
  const beforeDrag = await camera.boundingBox()
  expect(beforeDrag!.width).toBeGreaterThanOrEqual(130)
  expect(beforeDrag!.width / beforeDrag!.height).toBeCloseTo(4/3, 1)
  expect(beforeDrag).not.toBeNull()
  const candidateBox = await page.locator('.candidate-picture').boundingBox()
  expect(beforeDrag!.x).toBeGreaterThanOrEqual(candidateBox!.x)
  const dragHandle = page.getByRole('button', { name: '拖动摄像头预览' })
  const handle = await dragHandle.boundingBox()
  expect(handle).not.toBeNull()
  await page.mouse.move(handle!.x + handle!.width / 2, handle!.y + handle!.height / 2)
  await page.mouse.down()
  await page.mouse.move(handle!.x + handle!.width / 2 - 50, handle!.y + handle!.height / 2 + 20, { steps: 5 })
  await page.mouse.up()
  const afterDrag = await camera.boundingBox()
  expect(afterDrag!.x).toBeLessThan(beforeDrag!.x)
  await expect(page.getByLabel('实时转写')).toBeEditable()
  await expect(page.getByLabel('实时转写')).toBeEditable()
  await page.getByLabel('实时转写').fill('这是暂停后编辑的回答。')
  await expect(controls.getByRole('button', { name: '暂停面试', exact: true })).toBeVisible()
  await expect(page.locator('#interview-device-controls').getByRole('button', { name: '关闭麦克风', exact: true })).toBeVisible()
  await controls.getByRole('button', { name: '回答结束', exact: true }).click()
  await expect.poll(() => submitted).toEqual(['这是暂停后编辑的回答。'])
  const transcribing = controls.getByRole('status').filter({ hasText: '正在确认转写' })
  await expect(transcribing.locator('.wait-spinner')).toBeInViewport()
  finishTranscription()
  await expect(page.getByRole('heading',{name:'请介绍项目中最困难的问题。'})).toBeVisible()
  await expect(page.getByLabel('实时转写')).toBeEditable()
  await expect(controls.getByRole('button',{name:'回答结束',exact:true})).toBeEnabled()
  await expect(controls.getByRole('button',{name:'暂停面试',exact:true})).toBeVisible()
  await expect(transcribing).toHaveCount(0)
  await expect(page.locator('.transcript-footer')).toContainText('0 字')
  await page.getByLabel('实时转写').fill('第二题可以正常编辑和提交。')
  await controls.getByRole('button',{name:'回答结束',exact:true}).click()
  await expect.poll(()=>submitted.length).toBe(2)
  const stage = page.locator('.interviewer-stage')
  await expect(stage).not.toContainText('简历：')
  await expect(stage).not.toContainText('数据分析师')
  failQuestion!()
  await expect(page.getByRole('alert')).toContainText('不符合提问或评分规则')
  await expect(page.getByRole('alert')).toContainText('已提交回答已保存')
  await page.locator('.response-stage').getByRole('button', { name: '重试 AI 处理', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  const generating = controls.getByRole('status').filter({ hasText: '准备下一题' })
  await expect(generating.locator('.wait-spinner')).toBeVisible()
  finishQuestion()
  await expect(stage).toContainText('请说明你的项目验证方法。')
  await expect(generating).toHaveCount(0)
  await expect(page.getByLabel('实时转写')).toBeEditable()
  await page.getByLabel('实时转写').fill('第三题仍然能够继续回答。')
  await expect(controls.getByRole('button',{name:'回答结束',exact:true})).toBeEnabled()
  await page.getByRole('button', { name: '结束面试' }).first().click()
  const exitDialog = page.getByRole('dialog', { name: '结束面试' })
  await expect(exitDialog.getByRole('button', { name: '完成并查看复盘' })).toBeVisible()
  await expect(exitDialog.getByRole('button', { name: '保存未完成记录并退出' })).toBeVisible()
  await expect(exitDialog.getByRole('button', { name: '放弃并删除记录' })).toBeVisible()
  await exitDialog.getByRole('button', { name: '保存未完成记录并退出' }).click()
  await expect(page.getByRole('heading', { name: '准备好，开始对话。' })).toBeVisible()
  await expect(page.getByRole('dialog', { name: '结束面试' })).not.toBeVisible()
  await page.getByRole('button', { name: '历史记录', exact: true }).click()
  await expect(page.getByRole('region', { name: '面试历史记录' }).getByRole('button', { name: '继续面试' })).toBeVisible()
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
})
