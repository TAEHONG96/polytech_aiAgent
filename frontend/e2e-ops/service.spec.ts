import { expect, test } from '@playwright/test'

const uuid = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i

test('서비스, 교육 계정, 티켓 및 승인 SOP 읽기', async ({ page, context, browser, baseURL }, info) => {
  const { DCO_SMOKE_USERNAME: username, DCO_SMOKE_PASSWORD: password, DCO_SMOKE_RUN_ID: id } = process.env
  if (!username || !password || !id || !uuid.test(id)) throw new Error('Missing synthetic smoke account or run UUID.')
  const run = '/simulation-runs/' + id
  const api = '/api/v1' + run
  const statuses: string[] = []
  let step = 'health'
  let pageErrors = 0
  let blockedWrites = 0
  page.on('pageerror', () => { pageErrors++ })
  await context.route('**/*', route => {
    const request = route.request()
    const url = new URL(request.url())
    const reading = ['GET', 'HEAD'].includes(request.method())
    if (url.origin === baseURL && (reading || request.method() === 'POST' && url.pathname === '/api/v1/auth/login')) {
      return route.continue()
    }
    if (!reading) blockedWrites++
    return route.abort()
  })
  function status(name: string, code?: number) {
    statuses.push(name + ' HTTP ' + (code ?? 'no response'))
    expect(code).toBe(200)
  }
  try {
    status(step, (await page.goto('/health'))?.status())
    await expect(page.locator('body')).toContainText('"status":"ok"')
    step = '로그인'
    status(step, (await page.goto('/login'))?.status())
    await page.locator('input[name=username]').fill(username)
    await page.locator('input[name=password]').fill(password)
    const [login] = await Promise.all([
      page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1/auth/login', { timeout: 8_000 }),
      page.getByRole('button', { name: '로그인', exact: true }).click(),
    ])
    status(step, login.status())
    await expect(page).toHaveURL(/\/simulation$/)
    const session = await page.request.get('/api/v1/auth/session', { maxRedirects: 0, timeout: 5_000 })
    status('session', session.status())
    expect((await session.json()).roles).toEqual(['trainee'])

    step = '티켓 목록'
    const [list] = await Promise.all([
      page.waitForResponse(response => new URL(response.url()).pathname === api + '/tickets', { timeout: 8_000 }),
      page.goto(run + '#tickets'),
    ])
    status(step, list.status())
    const ticket = page.locator('#tickets').getByRole('link').first()
    const href = await ticket.getAttribute('href')
    expect(href?.startsWith(run + '/tickets/') && uuid.test(href.split('/').at(-1)!)).toBe(true)
    step = '티켓 상세'
    const [detail] = await Promise.all([
      page.waitForResponse(response => new URL(response.url()).pathname === '/api/v1' + href, { timeout: 8_000 }),
      ticket.click(),
    ])
    status(step, detail.status())
    await expect(page.getByRole('heading', { name: (await detail.json()).title, exact: true })).toBeVisible()

    step = '승인 SOP'
    const sops = await page.request.get(api + '/sops', { maxRedirects: 0, timeout: 5_000 })
    status('SOP 목록', sops.status())
    const sop = (await sops.json()).items[0]
    expect(uuid.test(sop?.id ?? '')).toBe(true)
    const source = await page.request.get(api + '/sops/' + sop.id + '/original', { maxRedirects: 0, timeout: 5_000 })
    status('SOP 원문', source.status())
    expect((await source.body()).length).toBeGreaterThan(0)
    step = '브라우저 오류와 쓰기 차단'
    expect(pageErrors).toBe(0)
    expect(blockedWrites).toBe(0)
  } catch (error) {
    const networkError = error instanceof Error ? error.message.match(/\bERR_[A-Z_]+\b/)?.[0] : undefined
    const message = step + ' 실패 · JS 오류 ' + pageErrors + ' · 차단된 쓰기 ' + blockedWrites
      + (networkError ? ' · ' + networkError : '')
    // Only diagnostic text enters the trace. The authenticated browser is never recorded.
    const clean = await browser.newContext()
    try {
      await clean.tracing.start({ screenshots: true, snapshots: true })
      const report = await clean.newPage()
      await report.setContent('<h1>DCO Smoke</h1><pre></pre>')
      await report.locator('pre').evaluate((node, value) => { node.textContent = value },
        [message, ...statuses].join('\n'))
      await report.screenshot({ path: info.outputPath('failure.png') })
      await clean.tracing.stop({ path: info.outputPath('trace.zip') })
    } finally {
      await clean.close()
    }
    throw new Error(message)
  } finally {
    await info.attach('HTTP 상태', { body: statuses.join('\n'), contentType: 'text/plain' })
  }
})
