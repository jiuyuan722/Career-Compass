import { test, expect } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  await page.route('**/api/v1/auth/me', route => route.fulfill({ status: 401, json: { detail: '请先登录' } }))
  await page.goto('/?view=login')
  await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible()
  await expect(page.getByLabel('账号', { exact: true })).not.toHaveAttribute('placeholder', /.+/)
})

test('login values never enter registration and only the original login username returns', async ({ page }) => {
  const username = page.getByLabel('账号', { exact: true })
  const password = page.getByLabel('密码', { exact: true })
  await username.fill('original-student')
  await password.fill('original-password-123')
  await page.getByRole('button', { name: '没有账号，去注册', exact: true }).click()
  await expect(username).toHaveValue('')
  await expect(password).toHaveValue('')
  await expect(page.getByLabel('姓名', { exact: true })).toHaveValue('')
  await expect(password).toHaveAttribute('autocomplete', 'new-password')
  await page.getByLabel('姓名', { exact: true }).fill('注册草稿')
  await username.fill('registration-draft')
  await password.fill('registration-password-123')
  await page.getByRole('button', { name: '已有账号，去登录', exact: true }).click()
  await expect(username).toHaveValue('original-student')
  await expect(password).toHaveValue('')
  await expect(password).toHaveAttribute('autocomplete', 'current-password')
  await page.getByRole('button', { name: '没有账号，去注册', exact: true }).click()
  await expect(username).toHaveValue('')
  await expect(password).toHaveValue('')
  await expect(page.getByLabel('姓名', { exact: true })).toHaveValue('')
  await page.getByRole('button', { name: '用户登录', exact: true }).click()
  await expect(username).toHaveValue('original-student')
  await expect(password).toHaveValue('')
  await expect(page.getByRole('button', { name: '登录', exact: true })).toBeVisible()
})

for (const mode of ['login', 'register'] as const) {
  test(`switching identity clears both identities and registration drafts from ${mode}`, async ({ page }) => {
    const username = page.getByLabel('账号', { exact: true })
    const password = page.getByLabel('密码', { exact: true })
    await username.fill('student-account')
    await password.fill('student-password-123')
    if (mode === 'register') {
      await page.getByRole('button', { name: '没有账号，去注册', exact: true }).click()
      await page.getByLabel('姓名', { exact: true }).fill('注册草稿')
      await username.fill('new-student')
      await password.fill('registration-password-123')
    }
    await page.getByRole('button', { name: '管理员登录', exact: true }).click()
    await expect(username).toHaveValue('')
    await expect(password).toHaveValue('')
    await expect(page.getByLabel('姓名', { exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: '没有账号，去注册', exact: true })).toHaveCount(0)
    await username.fill('admin-account')
    await password.fill('admin-password-123')
    await page.getByRole('button', { name: '用户登录', exact: true }).click()
    await expect(username).toHaveValue('')
    await expect(password).toHaveValue('')
    await page.getByRole('button', { name: '没有账号，去注册', exact: true }).click()
    await expect(username).toHaveValue('')
    await expect(password).toHaveValue('')
    await expect(page.getByLabel('姓名', { exact: true })).toHaveValue('')
  })

  for (const failure of ['rejected', 'network'] as const) {
    test(`${mode} ${failure} keeps inputs for retry and switching clears the error`, async ({ page }) => {
      if (mode === 'register') {
        await page.getByRole('button', { name: '没有账号，去注册', exact: true }).click()
        await page.getByLabel('姓名', { exact: true }).fill('注册同学')
      }
      let attempts = 0
      await page.route(`**/api/v1/auth/${mode}`, async route => {
        attempts++
        if (failure === 'network') await route.abort('failed')
        else await route.fulfill({ status: mode === 'login' ? 401 : 409, json: { detail: mode === 'login' ? '账号或密码错误' : '账号已存在' } })
      })
      const username = page.getByLabel('账号', { exact: true })
      const password = page.getByLabel('密码', { exact: true })
      const submit = page.getByRole('button', { name: mode === 'login' ? '登录' : '注册并进入', exact: true })
      await username.fill('retry-account')
      await password.fill('retry-password-123')
      await submit.click()
      await expect(page.getByRole('alert')).toBeVisible()
      await expect(username).toHaveValue('retry-account')
      await expect(password).toHaveValue('retry-password-123')
      if (mode === 'register') await expect(page.getByLabel('姓名', { exact: true })).toHaveValue('注册同学')
      await submit.click()
      await expect.poll(() => attempts).toBe(2)
      await expect(submit).toBeEnabled()
      await expect(page.getByRole('alert')).toBeVisible()
      await page.getByRole('button', { name: mode === 'login' ? '没有账号，去注册' : '已有账号，去登录', exact: true }).click()
      await expect(page.getByRole('alert')).toHaveCount(0)
      await expect(username).toHaveValue('')
      await expect(password).toHaveValue('')
    })
  }

  test(`${mode} locks identity and mode switches while a request is pending`, async ({ page }) => {
    if (mode === 'register') {
      await page.getByRole('button', { name: '没有账号，去注册', exact: true }).click()
      await page.getByLabel('姓名', { exact: true }).fill('等待中的同学')
    }
    let release!: () => void
    let entered!: () => void
    const pending = new Promise<void>(resolve => { release = resolve })
    const requested = new Promise<void>(resolve => { entered = resolve })
    let payload: Record<string, unknown> | undefined
    await page.route(`**/api/v1/auth/${mode}`, async route => {
      payload = route.request().postDataJSON()
      entered()
      await pending
      await route.fulfill({ status: 503, json: { detail: '稍后重试' } })
    })
    await page.getByLabel('账号', { exact: true }).fill('pending-account')
    await page.getByLabel('密码', { exact: true }).fill('pending-password-123')
    const submit = page.getByRole('button', { name: mode === 'login' ? '登录' : '注册并进入', exact: true })
    await submit.click()
    await requested
    try {
      await expect(submit).toBeDisabled()
      await expect(page.getByRole('button', { name: '用户登录', exact: true })).toBeDisabled()
      await expect(page.getByRole('button', { name: '管理员登录', exact: true })).toBeDisabled()
      await expect(page.getByRole('button', { name: mode === 'login' ? '没有账号，去注册' : '已有账号，去登录', exact: true })).toBeDisabled()
      expect(payload).toMatchObject({ username: 'pending-account', password: 'pending-password-123', role: 'student' })
    } finally {
      release()
    }
    await expect(submit).toBeEnabled()
    await expect(page.getByRole('alert')).toContainText('稍后重试')
    await page.getByRole('button', { name: '管理员登录', exact: true }).click()
    await expect(page.getByRole('alert')).toHaveCount(0)
    await expect(page.getByLabel('账号', { exact: true })).toHaveValue('')
    await expect(page.getByLabel('密码', { exact: true })).toHaveValue('')
  })
}
