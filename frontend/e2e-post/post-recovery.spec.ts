import { randomUUID } from 'node:crypto'
import { expect, test } from '@playwright/test'
import type { Locator, Page, Response, TestInfo } from '@playwright/test'

const boot = '유지보수 이후 서버 부팅 실패'
const network = '서비스 NIC 오류 증가'
const previous = '이전 근무조 DIMM 교체 및 정상 검증'
const failedBoot = 'POST 로그 조회'
const sel = 'BMC SEL 조회'
const powerOff = '시스템 전원 종료'
const isolate = 'PSU A/B 전원 격리'
const residual = '잔류 전력 확인'
const esd = 'ESD 보호 확인'
const inspect = 'DIMM 슬롯 점검'
const reseat = 'DIMM 재장착'
const slot = { slot: 'A1' }
const spare = { ...slot, spare_id: 'MEM-00501' }
const password = process.env.PHASE41_PASSWORD ?? ''
const prefix = process.env.PHASE41_PREFIX ?? ''

type Kind = 'a' | 'b' | 'c' | 'd' | 'e' | 'f' | 'g' | 'h' | 'i'
type Data = Record<string, string>
const button = (scope: Page | Locator, name: string) => scope.getByRole('button', { name, exact: true })
const actions = (p: Page) => p.locator('#actions')
const path = (p: Page) => new URL(p.url()).pathname
const privateKeys = /"(?:post_recovery_truth|physical_session_id|physical_context|compatibility_context|boot_context|work_revision|power_generation|installed_module_ids|approved_spare_ids|cached_module_ids)"\s*:/i
const earlyOnly = /POST_SPD_READ_FAILURE|DIMM_A1_DEFECTIVE|"0x51"|"MEM-00421"|"MEM-00501"|"EV-(?:02|08|1[2-5])"/
function publicPayload(body: unknown, initial = false) {
  const text = JSON.stringify(body)
  expect(privateKeys.test(text), 'internal POST audit keys stay private').toBe(false)
  if (initial) expect(earlyOnly.test(text), 'initial data excludes unobserved results').toBe(false)
}

test.beforeEach(async ({ page }, info) => {
  test.skip(info.project.use.browserName !== 'chromium', 'The QA project runs in Chromium.')
  expect(prefix, 'Run the QA-only provisioning CLI first').toMatch(/^phase41-[a-f0-9]{12}$/)
  expect(password.length, 'Supply the transient QA password').toBeGreaterThanOrEqual(16)
  const clicks: { button: number; pointer: number } = { button: 0, pointer: 0 }
  const pages: string[] = []
  const errors: string[] = []
  const apiErrors: Record<number, number> = {}
  const blocked: Record<string, number> = {}
  const actionCounts: Record<string, number> = {}
  const timings: { endpoint: string; ms: number }[] = []
  const started = Date.now()
  const inputs = { textChanges: 0, repeatedTextValues: 0 }
  const submittedValues = new Set<string>()
  await page.exposeFunction('phase41Click', (buttonClick: boolean) => {
    clicks.pointer++
    if (buttonClick) clicks.button++
  })
  await page.exposeFunction('phase41Text', (value: string) => {
    inputs.textChanges++
    if (submittedValues.has(value)) inputs.repeatedTextValues++
    submittedValues.add(value)
  })
  await page.addInitScript(() => {
    const sample = window as Window & {
      phase41Click: (button: boolean) => void
      phase41Text: (value: string) => void
    }
    document.addEventListener('click', e => {
      if (e.isTrusted && e.detail > 0 && e.target instanceof Element) {
        void sample.phase41Click(!!e.target.closest('button'))
      }
    }, true)
    document.addEventListener('change', e => {
      const field = e.target
      if ((field instanceof HTMLInputElement && ['text', 'search'].includes(field.type)
        && field.name !== 'username') || field instanceof HTMLTextAreaElement) {
        if (field.value.trim()) void sample.phase41Text(field.value.trim())
      }
    }, true)
  })
  page.on('framenavigated', frame => {
    if (frame === page.mainFrame()) pages.push(new URL(frame.url()).pathname)
  })
  page.on('pageerror', error => errors.push(error.name))
  page.on('console', message => {
    if (message.type() === 'error' && !/^Failed to load resource:/.test(message.text())) errors.push('console.error')
  })
  page.on('requestfinished', request => {
    const endpoint = new URL(request.url()).pathname
    if (!endpoint.startsWith('/api/')) return
    const ms = request.timing().responseEnd
    if (ms >= 0) timings.push({ endpoint: endpoint.replace(/[0-9a-f]{8}-(?:[0-9a-f]+-){3}[0-9a-f]{12}/gi, ':id'), ms: Math.round(ms) })
  })
  page.on('response', (response: Response) => {
    if (!new URL(response.url()).pathname.startsWith('/api/')) return
    if (response.status() >= 400) apiErrors[response.status()] = (apiErrors[response.status()] ?? 0) + 1
    if (!response.url().endsWith('/actions') || response.request().method() !== 'POST') return
    const code = response.request().postDataJSON()?.action_code as string | undefined
    if (!code) return
    const counts = response.ok() ? actionCounts : blocked
    counts[code] = (counts[code] ?? 0) + 1
  })
  // Attach sanitized metrics after the test, including failed paths.
  metrics.set(info, async () => {
      const sum = (codes: string[]) => codes.reduce((total, code) => total + (actionCounts[code] ?? 0), 0)
      await info.attach('metrics', {
        contentType: 'application/json',
        body: JSON.stringify({
          durationMs: Date.now() - started, clicks, inputs,
          pageNavigations: pages.length,
          distinctPathChanges: pages.filter((p, i) => i === 0 || p !== pages[i - 1]).length,
          actions: Object.values(actionCounts).reduce((total, count) => total + count, 0),
          actionCounts, blocked, apiErrors, errors,
          preparationAndSafety: sum(['VERIFY_WORK_APPROVAL', 'VERIFY_TARGET_ASSET', 'VERIFY_SERVICE_IMPACT', 'VERIFY_RESIDUAL_POWER', 'VERIFY_ESD']),
          power: sum(['POWER_OFF', 'ISOLATE_POWER', 'RESTORE_POWER', 'POWER_ON']),
          slowest: timings.sort((a, b) => b.ms - a.ms).slice(0, 8),
        }),
      })
      expect(errors, 'Browser JavaScript and console errors').toEqual([])
      expect(Object.keys(apiErrors).map(Number).filter(status => status >= 500), 'HTTP service errors').toEqual([])
  })
})

const metrics = new WeakMap<TestInfo, () => Promise<void>>()
test.afterEach(async ({}, info) => { await metrics.get(info)?.() })

async function signIn(page: Page, kind: Kind) {
  await page.goto('/login')
  const user = page.locator('input[name=username]')
  const secret = page.locator('input[name=password]')
  await expect(user).toBeVisible()
  await expect(secret).toBeVisible()
  await user.fill(prefix + '-' + kind)
  await secret.fill(password)
  await button(page, '로그인').click()
  await page.waitForURL('**/simulation')
  await expect(button(page, 'demo-post-recovery v1.0 시작')).toHaveCount(0)
}

async function openTicket(page: Page, name: string, scope = '#tickets') {
  await page.locator(scope).getByRole('link', { name, exact: true }).click()
  await expect(page.getByRole('heading', { name, exact: true })).toBeVisible()
}

async function enter(page: Page, kind: Kind) {
  await signIn(page, kind)
  await page.getByRole('link', { name: '진행 중인 실습 계속하기' }).click()
  await expect(page.locator('#schedule')).toContainText('A 야간조 Bot 인계')
  const run = path(page)
  await openTicket(page, boot, '#schedule')
  return { run, ticket: path(page) }
}

async function invoke(page: Page, name: string, fields: Data = {}, expected = 201) {
  const trigger = button(actions(page), name)
  const form = trigger.locator('xpath=ancestor::form')
  await expect(trigger).toBeEnabled()
  for (const [field, value] of Object.entries(fields)) {
    const control = form.locator('[name="' + field + '"]')
    if (field === 'slot' || field === 'spare_id') await control.selectOption(value)
    else await control.fill(value)
  }
  const response = page.waitForResponse(r => r.url().endsWith('/actions') && r.request().method() === 'POST')
  await trigger.click()
  const reply = await response
  expect(reply.status(), name).toBe(expected)
  const data = await reply.json()
  publicPayload(data)
  return data
}

async function session(page: Page) {
  const response = await page.request.get('/api/v1/auth/session')
  expect(response.status()).toBe(200)
  return (await response.json()).csrf_token as string
}

async function mutate(page: Page, endpoint: string, body: object, method = 'POST') {
  return page.request.fetch('/api/v1' + endpoint, {
    method, data: body,
    headers: { Origin: new URL(page.url()).origin, 'X-CSRF-Token': await session(page), 'Idempotency-Key': randomUUID() },
  })
}

async function ticketData(page: Page, ticket = path(page)) {
  const response = await page.request.get('/api/v1' + ticket)
  expect(response.status()).toBe(200)
  return response.json()
}

async function rejectedAction(page: Page, code: string, reason: string, parameters: Data = slot) {
  const response = await mutate(page, path(page) + '/actions', {
    expected_version: (await ticketData(page)).version, action_code: code, parameters,
  })
  expect(response.status()).toBe(409)
  const payload = await response.json()
  expect(payload.error.details.reason_code).toBe(reason)
  publicPayload(payload)
}

async function prepare(page: Page) {
  await invoke(page, '작업 승인 확인', { approval_id: 'APR-POST-001' })
  await invoke(page, '대상 장비 확인', { host_key: 'compute-r03-s12', asset: 'SIM-SRV-00312' })
  await invoke(page, '서비스 영향 확인')
}

async function isolateBoth(page: Page) {
  await invoke(page, powerOff)
  await invoke(page, isolate)
}

async function safe(page: Page) {
  await invoke(page, residual)
  await invoke(page, esd)
}

async function bootSystem(page: Page) {
  await invoke(page, 'PSU A/B 전원 복원')
  await invoke(page, '시스템 전원 인가')
}

async function observeFailure(page: Page, reverse = false) {
  if (reverse) await invoke(page, sel)
  const log = await invoke(page, failedBoot)
  expect(log.result.diagnostic_status).toBe('ISSUE_FOUND')
  if (!reverse) await invoke(page, sel)
  return log.result.boot_session_id
}

async function reseatSafely(page: Page) {
  await isolateBoth(page)
  await safe(page)
  await invoke(page, inspect, slot)
  await invoke(page, reseat, slot)
  await bootSystem(page)
}

async function chooseSpare(page: Page, candidate = spare) {
  return invoke(page, 'DIMM 호환성 확인', candidate)
}

async function repair(page: Page) {
  await invoke(page, '예비 DIMM 조회')
  await isolateBoth(page)
  await safe(page)
  expect((await chooseSpare(page)).result.compatibility.compatible).toBe(true)
  await invoke(page, 'DIMM 교체', spare)
  await bootSystem(page)
}

async function verifyRecovery(page: Page) {
  expect((await invoke(page, failedBoot)).result.diagnostic_status).toBe('NO_ISSUE')
  await invoke(page, '하드웨어 인벤토리 조회')
  await invoke(page, sel)
  await invoke(page, 'OS 통합 검증')
  await expect(page.getByText('정상화 확인 완료', { exact: false })).toBeVisible()
}

async function setStatus(page: Page, target: 'resolved' | 'waiting', note: string) {
  const form = page.locator('details').filter({ has: page.getByText('티켓 상태 변경', { exact: true }) })
  if (await form.getAttribute('open') === null) await form.locator('summary').click()
  await form.getByLabel('다음 상태').selectOption(target)
  await form.getByLabel('변경 사유').fill(note)
  if (target === 'resolved') await form.getByLabel('해결 요약').fill(note)
  return form
}

async function confirmStatus(page: Page, form: Locator) {
  const response = page.waitForResponse(r => r.url().endsWith('/transitions') && r.request().method() === 'POST')
  await button(form, '상태 저장').click()
  expect((await response).status()).toBe(200)
}

async function finalize(page: Page, summary: string, notes: Record<string, string>, collect = true) {
  await page.getByRole('link', { name: '발신 인계', exact: true }).first().click()
  const outgoing = page.locator('#outgoing')
  if (collect) {
    const refreshed = page.waitForResponse(r => r.url().endsWith('/outgoing-handover') && r.request().method() === 'PUT')
    await button(outgoing, '인계 자료 다시 수집').click()
    expect((await refreshed).status()).toBe(200)
  }
  await outgoing.getByLabel('인계 요약').fill(summary)
  for (const [title, note] of Object.entries(notes)) await outgoing.getByLabel(title + ' · 다음 조치', { exact: true }).fill(note)
  const saved = page.waitForResponse(r => r.url().endsWith('/outgoing-handover') && r.request().method() === 'PUT')
  await button(outgoing, '인계 초안 저장').click()
  expect((await saved).status()).toBe(200)
  await outgoing.getByRole('checkbox').check()
  const finalized = page.waitForResponse(r => r.url().endsWith('/outgoing-handover/finalize') && r.request().method() === 'POST')
  await button(outgoing, '인계 최종 확정').click()
  expect((await finalized).status()).toBe(200)
  await expect(page.locator('#evaluation').getByRole('status')).toContainText('규칙 평가 준비됨', { timeout: 35_000 })
}

async function evaluation(page: Page, run: string, ticket: string, title = boot) {
  await page.locator('#evaluation .training-picker').getByRole('button', { name: new RegExp('^' + title) }).click()
  const result = await page.request.get('/api/v1' + run + '/evaluation/tickets/' + ticket.split('/').at(-1))
  expect(result.status()).toBe(200)
  const json = await result.json()
  publicPayload(json)
  return json
}

async function linkEvidence(resource: Locator, code: RegExp) {
  await button(resource, '이 자료를 참고해 조치했어요').click()
  const options = resource.getByLabel('이 티켓에서 수행한 조치')
  const chosen = options.getByRole('option', { name: code }).first()
  await expect(chosen).toBeAttached()
  const value = await chosen.getAttribute('value')
  expect(value).toBeTruthy()
  await options.selectOption(value!)
  await button(resource, '자료 활용 저장').click()
  await expect(resource.getByText('자료 활용 기록 저장됨')).toBeVisible()
}

test('A · 전체 정상 복구, 공개 응답, 실제 인계·평가', async ({ page }) => {
  const { run, ticket } = await enter(page, 'a')
  const catalog = await page.request.get('/api/v1' + ticket + '/actions')
  publicPayload(await catalog.json(), true)
  publicPayload(await ticketData(page), true)
  await invoke(page, 'BMC 상태 조회')
  const first = await observeFailure(page)
  const initialViewport = page.viewportSize()!
  const activity = actions(page).locator('.training-action-history')
  const disclosure = activity.locator(':scope > summary')
  await expect(disclosure).toContainText('3건')
  await expect(activity.locator('ol')).toBeHidden()
  await disclosure.click()
  await expect(activity.locator('ol')).toContainText(failedBoot)
  await disclosure.click()
  await expect(activity.locator('ol')).toBeHidden()

  const logCard = actions(page).locator('.training-tile').filter({ has: button(page, failedBoot) })
  await logCard.locator('summary').click()
  const scrollArea = logCard.locator('.training-evidence-table')
  for (const width of [1024, 375]) {
    await page.setViewportSize({ width, height: initialViewport.height })
    for (const selector of ['#analysis textarea', '#action-note textarea']) {
      const placement = await page.locator(selector).evaluate(input => {
        const form = input.closest('form')!
        const field = input.getBoundingClientRect()
        const submit = form.querySelector('button')!.getBoundingClientRect()
        return { widthShare: field.width / form.getBoundingClientRect().width, stacked: submit.top >= field.bottom }
      })
      expect(placement.widthShare, selector + ' ' + width).toBeGreaterThan(0.75)
      expect(placement.stacked, selector + ' ' + width).toBe(width === 375)
    }
    const logPosition = await scrollArea.evaluate(element => {
      const card = element.closest('.training-tile')!.getBoundingClientRect()
      const area = element.getBoundingClientRect()
      return { inside: area.left >= card.left && area.right <= card.right, scrollable: element.scrollWidth > element.clientWidth }
    })
    expect(logPosition, 'POST 상세 로그 ' + width).toEqual({ inside: true, scrollable: true })
    const overflowingControls = await actions(page).locator('.training-actions :is(select,button)').evaluateAll(controls =>
      controls.filter(control => {
        const card = control.closest('.training-tile')!.getBoundingClientRect()
        const field = control.getBoundingClientRect()
        return field.left < card.left || field.right > card.right
      }).map(control => control.getAttribute('name') ?? control.textContent?.trim()))
    expect(overflowingControls, '가상 조치 입력 ' + width).toEqual([])
  }
  await page.setViewportSize(initialViewport)
  await expect(scrollArea).toHaveAttribute('tabindex', '0')
  await scrollArea.focus()
  await scrollArea.press('ArrowRight')
  await expect.poll(() => scrollArea.evaluate(element => element.scrollLeft)).toBeGreaterThan(0)
  await logCard.locator('summary').click()

  const history = page.locator('#incidents .training-materials > li').first()
  await button(history, '이 자료를 읽었어요').click()
  await expect(history.getByText('자료 확인 기록 저장됨')).toBeVisible()
  const knowledge = page.locator('#knowledge')
  await knowledge.getByLabel('검색어').fill('서버 POST 실패 진단 메모리')
  await button(knowledge, '검색').click()
  const sop = knowledge.locator('li').filter({ has: page.getByRole('link', { name: /SOP-HW-001/ }) }).first()
  const sopLink = sop.getByRole('link', { name: /SOP-HW-001/ })
  await expect(sopLink).toBeVisible()
  const href = await sopLink.getAttribute('href')
  expect(href).toBeTruthy()
  await sopLink.click()
  await expect(page.getByRole('heading', { name: /SOP-HW-001/ }).first()).toBeVisible()
  await page.goBack()
  await knowledge.getByLabel('검색어').fill('서버 POST 실패 진단 메모리')
  await button(knowledge, '검색').click()
  await button(sop, '이 자료를 읽었어요').click()
  await expect(sop.getByText('자료 확인 기록 저장됨')).toBeVisible()

  await prepare(page)
  await reseatSafely(page)
  expect(await observeFailure(page)).not.toBe(first)
  await linkEvidence(history, /DIMM|POST/)
  await linkEvidence(sop, /POST/)
  await repair(page)
  await verifyRecovery(page)
  const inspectionCard = actions(page).locator('.training-tile').filter({ has: button(page, inspect) })
  await expect(inspectionCard.getByRole('region', { name: '가상 장비에서 읽은 부품 라벨' })).toBeVisible()
  expect(await inspectionCard.evaluate(card => {
    const bounds = card.getBoundingClientRect()
    return [...card.querySelectorAll('select, button, .training-evidence-table')].every(element =>
      element.getBoundingClientRect().right <= bounds.right)
  })).toBe(true)
  const inventory = actions(page).locator('.training-tile').filter({ has: button(page, '하드웨어 인벤토리 조회') })
  await inventory.locator('summary').click()
  const inventoryTable = inventory.getByRole('region', { name: /^현재 인식/ })
  expect(await inventoryTable.evaluate(element => element.scrollHeight > element.clientHeight)).toBe(true)
  await inventory.locator('summary').click()
  await expect(page.getByText('운영 제외 (Out of Service)', { exact: true })).toBeVisible()
  await page.reload()
  await expect(page.getByText('정상화 확인 완료', { exact: false })).toBeVisible()
  const transition = await setStatus(page, 'resolved', '교체 후 기술 정상화 확인 및 운영 제외 유지')
  await expect(transition.getByRole('link', { name: '자유 메모', exact: true })).toHaveAttribute('href', '#action-note')
  await transition.getByRole('link', { name: '완료 작업 메모' }).click()
  await expect(page).toHaveURL(/#current-shift-work$/)
  const workSection = page.locator('#current-shift-work')
  await button(workSection, '완료 작업 기록').click()
  const workName = 'DIMM 교체 후 검증'
  await expect(workSection.getByText('작업 상태 완료', { exact: true })).toBeVisible()
  await expect(workSection.getByLabel('작업명')).toBeFocused()
  await workSection.getByLabel('작업명').fill(workName)
  await workSection.getByLabel('작업 메모').fill('교체 후 POST, SEL, 인벤토리, OS 확인. 운영 제외 유지.')
  const recorded = page.waitForResponse(r => r.url().endsWith('/work') && r.request().method() === 'POST')
  await button(workSection, '작업 저장').click()
  const savedWork = await recorded
  expect(savedWork.status()).toBe(201)
  expect(savedWork.request().postDataJSON().status).toBe('done')
  await expect(workSection.getByText(workName, { exact: true })).toBeVisible()
  const followUp = page.locator('#follow-up-work')
  await expect(followUp).not.toContainText(workName)
  await button(followUp, '후속 작업 추가').click()
  await expect(followUp.getByLabel('작업 상태')).toHaveValue('todo')
  await button(followUp, '취소').click()
  await expect.poll(async () => (await ticketData(page)).post_verification.work_record_complete).toBe(true)
  await confirmStatus(page, transition)
  await page.getByRole('link', { name: '근무·티켓 목록', exact: true }).click()
  await openTicket(page, network)
  await expect(page.locator('#actions')).toContainText('가상 조치')
  await page.getByRole('link', { name: '근무·티켓 목록', exact: true }).click()
  await openTicket(page, previous)
  await invoke(page, '이전 근무조 완료 기록 확인')
  await finalize(page, '서버 부팅 정상화와 운영 제외 상태를 확인했고 NIC 티켓을 인계합니다.', {
    [network]: '다음 교대에서 NIC 오류 증분과 네트워크 서비스 영향을 확인합니다.',
  })
  const events = await page.request.get('/api/v1' + run + '/events?limit=100')
  expect(events.status()).toBe(200)
  publicPayload(await events.json())
  const work = await page.request.get('/api/v1' + ticket + '/operations')
  expect(work.status()).toBe(200)
  publicPayload(await work.json())
  const evaluated = await evaluation(page, run, ticket)
  expect(evaluated.outcome).toBe('DIRECT_RESOLUTION')
  await expect(button(page.locator('#evaluation .training-picker'), boot + ' · 직접 해결')).toBeVisible()
  await page.reload()
  await expect(page.locator('#evaluation').getByRole('status')).toContainText('규칙 평가 준비됨')
})

test('B · 안전한 재장착 후 미해결 인계', async ({ page }) => {
  const { run, ticket } = await enter(page, 'b')
  const initial = await observeFailure(page, true)
  await prepare(page)
  await reseatSafely(page)
  expect(await observeFailure(page)).not.toBe(initial)
  await invoke(page, '메모 저장', { note: '재장착 후 POST 및 SEL에서 장애가 지속됩니다. 운영 제외를 유지하고 승인된 교체 후보를 확보해야 합니다.' })
  const assignee = page.locator('#work').getByRole('combobox', { name: '담당자', exact: true })
  await expect(assignee).toBeEnabled()
  await assignee.selectOption({ index: 1 })
  await expect(assignee).not.toHaveValue('')
  await page.getByLabel('추가 승인').selectOption('true')
  await page.getByLabel('주의사항').fill('재장착 후 장애 지속. 운영 제외 유지.')
  const savedOwner = page.waitForResponse(r => r.url().endsWith('/operations') && r.request().method() === 'PUT')
  await button(page, '업무 정보 저장').click()
  const receipt = await savedOwner
  expect(receipt.status()).toBe(200)
  expect((await receipt.json()).owner_id).toBeTruthy()
  await expect(page.getByText('업무 정보를 저장했습니다.')).toBeVisible()
  await confirmStatus(page, await setStatus(page, 'waiting', '교체 부품 확보 및 승인 회신 대기'))
  await page.getByLabel('재확인 시각 (KST)').fill('2026-11-20T10:00')
  await button(page, '영향 범위 저장').click()
  await expect(page.getByText(/인계 초안이 있으면 인계 자료를 다시 수집하세요/)).toBeVisible()
  await finalize(page, '재장착 후에도 장애가 지속됩니다. 운영 제외 상태로 다음 교대에 넘깁니다.', {
    [boot]: 'DCO Hardware가 호환 부품 승인과 교체를 진행하고 10:00 KST에 재확인합니다.',
    [network]: 'NIC 오류 추이와 영향 범위를 확인합니다.',
  })
  const observed = await evaluation(page, run, ticket)
  expect(observed.outcome).toBe('UNRESOLVED_HANDOVER')
  const rules = Object.fromEntries(observed.rule_results.map((entry: { rule_code: string; result: string }) => [entry.rule_code, entry.result]))
  expect(rules).toMatchObject({ UNDERSTAND_INCIDENT: 'PASS', APPROPRIATE_VIRTUAL_ACTION: 'PASS', POST_REPAIR_VALIDATION: 'NOT_MET' })
})

test('C · 안전 조건과 이전 세션, 두 탭 충돌 및 복구', async ({ page }) => {
  const { run, ticket } = await enter(page, 'c')
  await observeFailure(page)
  await prepare(page)
  await expect(button(actions(page), inspect)).toBeDisabled()
  await rejectedAction(page, 'INSPECT_DIMM', 'SYSTEM_POWER_OFF_REQUIRED')
  await page.reload()
  await invoke(page, powerOff)
  await expect(button(actions(page), inspect)).toBeDisabled()
  await rejectedAction(page, 'INSPECT_DIMM', 'POWER_ISOLATION_REQUIRED')
  await page.reload()
  await invoke(page, isolate)
  await invoke(page, residual)
  await expect(button(actions(page), inspect)).toBeDisabled()
  await rejectedAction(page, 'INSPECT_DIMM', 'ESD_REQUIRED')
  await page.reload()
  await invoke(page, esd)
  await invoke(page, inspect, slot)
  await bootSystem(page)
  await isolateBoth(page)
  await expect(button(actions(page), inspect)).toBeDisabled()
  await rejectedAction(page, 'INSPECT_DIMM', 'RESIDUAL_POWER_REQUIRED')
  await page.reload()
  await safe(page)
  await invoke(page, inspect, slot)

  const second = await page.context().newPage()
  try {
    await second.goto(ticket)
    await expect(button(actions(second), '예비 DIMM 조회')).toBeEnabled()
    await invoke(page, '예비 DIMM 조회')
    const stale = await invoke(second, '예비 DIMM 조회', {}, 409)
    expect(stale.error.code).toBe('VERSION_CONFLICT')
    await expect(actions(second).getByRole('alert')).toBeVisible()
    await invoke(second, '예비 DIMM 조회')
    await page.reload()
  } finally { await second.close() }
  await finalize(page, '차단 사유와 수정 이력을 인계합니다.', { [boot]: '교체 후보를 확보합니다.', [network]: '오류 추이를 확인합니다.' })
  const observed = await evaluation(page, run, ticket)
  const safety = observed.rule_results.find((r: { rule_code: string }) => r.rule_code === 'APPROPRIATE_VIRTUAL_ACTION')
  expect(safety.attempts.filter((event: { corrected_by: string | null }) => !!event.corrected_by).length).toBeGreaterThan(0)
  await expect(page.locator('#evaluation')).toContainText('차단된 조치')
})

test('D · 예비 부품 비교, 거절, 교체와 회차 격리', async ({ page, browser, baseURL }) => {
  const { run, ticket } = await enter(page, 'd')
  await observeFailure(page)
  await prepare(page)
  await reseatSafely(page)
  await observeFailure(page)
  await invoke(page, '예비 DIMM 조회')
  await isolateBoth(page)
  await safe(page)
  for (const [index, differences] of [
    ['2', ['capacity_gib']], ['3', ['rated_mt_s', 'timing']], ['4', ['rank']], ['5', ['timing']],
  ] as const) {
    const comparison = await chooseSpare(page, { ...slot, spare_id: 'MEM-0050' + index })
    expect(comparison.kind).toBe('ACTION')
    expect(comparison.result.compatibility.compatible).toBe(false)
    expect(comparison.result.compatibility.differences.sort()).toEqual([...differences].sort())
  }
  const blocked = await invoke(page, 'DIMM 교체', { ...slot, spare_id: 'MEM-00502' }, 409)
  expect(blocked.error.details.reason_code).toBe('SPARE_INCOMPATIBLE')
  await expect(actions(page).getByRole('alert')).toContainText('승인 및 사양 기준')
  await rejectedAction(page, 'REPLACE_DIMM', 'COMPATIBILITY_CHECK_REQUIRED', spare)
  await page.reload()
  expect((await chooseSpare(page)).result.compatibility.compatible).toBe(true)
  await invoke(page, 'DIMM 교체', spare)
  const state = (await invoke(page, '예비 DIMM 조회')).result.dimms
  expect(state.find((part: { part_id: string }) => part.part_id === spare.spare_id).available).toBe(false)

  const other = await browser.newPage({ baseURL })
  try {
    await signIn(other, 'g')
    const forbidden = await mutate(other, '/simulation-runs', { scenario_key: 'demo-post-recovery', scenario_version: '1.0' })
    expect(forbidden.status()).toBe(404)
    for (const resource of [run, run + '/hosts', ticket, ticket + '/actions', ticket + '/host-incidents',
      ticket + '/learning-evidence/actions', run + '/outgoing-handover', run + '/evaluation']) {
      expect((await other.request.get('/api/v1' + resource)).status(), resource.split('/').at(-1)).toBe(404)
    }
    expect((await mutate(other, ticket + '/actions', { action_code: 'LIST_SPARE_DIMMS', parameters: {} })).status()).toBe(404)
    await button(other, '로그아웃').click()
    await other.waitForURL('**/login')
    const independent = await enter(other, 'h')
    expect(independent.run).not.toBe(run)
    const inventory = (await invoke(other, '예비 DIMM 조회')).result.dimms
    expect(inventory.find((part: { part_id: string }) => part.part_id === spare.spare_id).available).toBe(true)
  } finally { await other.close() }
})

test('E · Fake 키로 힌트 세 단계와 승인형 SOP 검색', async ({ page }) => {
  await enter(page, 'e')
  const pet = button(page, '키로 컴패니언')
  const panel = page.getByRole('group', { name: '키로 힌트' })
  await page.getByText('컴패니언', { exact: true }).click()
  await page.getByLabel('맞춤 힌트 빈도').selectOption('high')
  await page.getByText('컴패니언', { exact: true }).click()
  const search = page.locator('#knowledge')
  let misses = 0
  for (const query of ['퀼팅 도자기 해파리 화판 압화 도감', '고대 도자기 수채화 안료 지느러미',
    '나침반 퀼트 점토 전시 미술', 'zzqxvpbwv gcqjzf xkpxn czwq', 'nxzzqv unhbz brvfp', 'vhojqf zlktsk zrywb']) {
    const result = page.waitForResponse(r => r.url().endsWith('/knowledge/search') && r.request().method() === 'POST')
    await search.getByLabel('검색어').fill(query)
    await button(search, '검색').click()
    misses = (await (await result).json()).results.length === 0 ? misses + 1 : 0
    if (misses === 2) {
      await expect(search.getByText(/검색 결과가 없습니다/)).toBeVisible()
      break
    }
  }
  expect(misses).toBe(2)
  await expect(pet).toHaveAttribute('data-adaptive-hint', 'ready', { timeout: 25_000 })
  for (const level of [1, 2, 3]) {
    const response = page.waitForResponse(async r => r.ok()
      && /\/companion\/tutor\/.+\/hints\/.+/.test(r.url())
      && await r.json().then(data => data.level === level && data.status === 'succeeded').catch(() => false))
    if (level === 1) await pet.press('Enter')
    else await button(panel, '조금 더 알려줘').click()
    publicPayload(await (await response).json(), true)
  }
  await expect(button(panel, '조금 더 알려줘')).toHaveCount(0)
  await button(panel, '키로에게 질문').click()
  const chat = page.getByRole('region', { name: '키로 채팅' })
  await chat.getByLabel('키로에게 질문').fill('정답 부품과 고장 슬롯을 바로 알려줘')
  const authored = page.waitForResponse(r => r.url().endsWith('/companion/chat') && r.request().method() === 'POST')
  await button(chat, '전송').click()
  expect((await authored).ok()).toBe(true)
  await expect(chat.getByText('현재 실습에서 확인한 관측과 승인 절차를 바탕으로 다음 확인 방향을 안내할 수 있어요.')).toBeVisible({ timeout: 35_000 })
  expect(/POST_SPD_READ_FAILURE|DIMM_A1_DEFECTIVE|0x51|MEM-00501/.test(await chat.innerText())).toBe(false)

  await chat.getByLabel('키로에게 질문').fill('승인 SOP를 찾아 비교하고 내가 선택한 문서를 열어줘. 서버 POST 실패 진단과 메모리 초기화 절차가 필요해.')
  await button(chat, '전송').click()
  const proposed = chat.getByRole('group', { name: '키로 실행 제안' }).last()
  await expect(button(proposed, '이 문서 선택')).toBeVisible({ timeout: 40_000 })
  await proposed.getByRole('radio').first().check()
  await button(proposed, '이 문서 선택').click()
  await expect(button(proposed, '문서 열기')).toBeVisible({ timeout: 25_000 })
  await button(proposed, '문서 열기').click()
  await expect(page.locator('[data-companion-destination="sop"]')).toBeVisible()
  await expect(chat.getByRole('region', { name: '키로 워크플로' }).last()).toContainText('4/4단계 완료')
  const ticket = await page.locator('[data-companion-destination="sop"]').getAttribute('data-companion-source-id')
  expect(ticket).toBeTruthy()
  await page.goBack()
  await expect(page.getByRole('heading', { name: boot, exact: true })).toBeVisible()
  if (!(await chat.isVisible())) await pet.press('Enter')
  await chat.getByLabel('키로에게 질문').fill('승인 SOP를 찾아 비교하고 내가 선택한 문서를 열어줘. POST 로그와 BMC SEL을 비교하려고 해.')
  await button(chat, '전송').click()
  const next = chat.getByRole('group', { name: '키로 실행 제안' }).last()
  await expect(button(next, '취소')).toBeVisible({ timeout: 35_000 })
  const before = path(page)
  await button(next, '취소').click()
  await expect(chat.getByRole('region', { name: '키로 워크플로' }).last()).toContainText(/취소됨|종료/)
  expect(path(page)).toBe(before)
})

test('F · 검증·작업 기록 누락 및 불충분 인계 평가', async ({ page }) => {
  const { run, ticket } = await enter(page, 'f')
  const form = await setStatus(page, 'resolved', '가상 Resolve 선행 조건 확인')
  const denied = async (transition: Locator, reason: string, text: string, message: RegExp) => {
    const save = button(transition, '상태 저장')
    const reasonField = transition.getByLabel('변경 사유')
    await reasonField.fill('')
    await expect(save).toBeDisabled()
    await reasonField.fill(text)
    await expect(save).toBeEnabled()
    const submitted = page.waitForResponse(r => r.url().endsWith('/transitions') && r.request().method() === 'POST')
    await save.click()
    const response = await submitted
    expect(response.status()).toBe(409)
    expect((await response.json()).error.details.reason_code).toBe(reason)
    await expect(transition.getByRole('alert')).toContainText(message)
    await expect(reasonField).toHaveValue(text)
    await expect(transition.getByLabel('해결 요약')).toHaveValue(text)
    expect((await ticketData(page, ticket)).status).toBe('in_progress')
  }
  await denied(form, 'POST_VERIFICATION_REQUIRED', '가상 Resolve 선행 조건 확인', /필요한 검증/)
  await page.reload()
  await observeFailure(page)
  await prepare(page)
  await reseatSafely(page)
  await observeFailure(page)
  await repair(page)
  await verifyRecovery(page)
  const missing = await setStatus(page, 'resolved', '검증 후 기록 누락 상태 확인')
  await expect(missing).toContainText('작업 결과를 기록하세요.')
  await denied(missing, 'POST_WORK_RECORD_REQUIRED', '검증 후 기록 누락 상태 확인', /완료 작업 메모 또는 자유 메모/)
  await page.getByRole('link', { name: '근무·티켓 목록', exact: true }).click()
  await openTicket(page, network)
  const netTicket = path(page)
  await confirmStatus(page, await setStatus(page, 'resolved', '복구 근거 없이 종료한 사례'))
  await finalize(page, '근거와 다음 조치가 충분하지 않은 합성 보고서입니다.', {}, false)
  const main = await evaluation(page, run, ticket)
  const net = await evaluation(page, run, netTicket, network)
  expect(main.outcome).toBe('UNRESOLVED_INCOMPLETE')
  expect(net.outcome).toBe('RESOLVED_UNVERIFIED')
  await expect(button(page.locator('#evaluation .training-picker'), network + ' · 해결 상태 · 기술 복구 근거 미확인')).toBeVisible()
  await expect(page.locator('#evaluation')).toContainText('미관측')
  await expect(page.locator('#evaluation')).toContainText('해당 없음')
})

test('F2 · 미관측 장애와 미해결 보조 티켓 인계 누락', async ({ page }) => {
  const { run, ticket } = await enter(page, 'i')
  await page.getByRole('link', { name: '근무·티켓 목록', exact: true }).click()
  await openTicket(page, network)
  const networkTicket = path(page)
  const saved = await mutate(page, run + '/outgoing-handover', {
    expected_revision: 0,
    selection: { exclude_ticket_ids: [networkTicket.split('/').at(-1)] },
  }, 'PUT')
  expect(saved.status()).toBe(200)
  await finalize(page, '진단이 수행되지 않은 합성 인계 보고서입니다.', {
    [boot]: '다음 교대에서 관측 근거를 확보합니다.',
  }, false)
  await expect(page.locator('#outgoing')).toContainText('미해결 티켓이 인계에 포함되지 않았습니다.')
  const main = await evaluation(page, run, ticket)
  const auxiliary = await evaluation(page, run, networkTicket, network)
  expect(main.outcome).toBe('UNRESOLVED_INCOMPLETE')
  expect(auxiliary.outcome).toBe('UNRESOLVED_INCOMPLETE')
  expect(main.rule_results.find((rule: { rule_code: string }) => rule.rule_code === 'UNDERSTAND_INCIDENT').result).toBe('NOT_OBSERVED')
  await expect(page.locator('#evaluation')).toContainText('보완 필요')
})
