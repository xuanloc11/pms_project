import { test, expect } from '@playwright/test'

test.beforeEach(async ({ request }) => {
  expect((await request.post('/__test__/reset')).ok()).toBeTruthy()
})

test('quick prompts reuse loaded workspace without chat requests, show source and reset across hotels', async ({
  page,
}) => {
  let providerRequests = 0,
    workspaceRequests = 0
  page.on('request', (r) => {
    if (r.url().includes('/chatbot/messages')) providerRequests++
    if (r.url().endsWith('/workspace')) workspaceRequests++
  })
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await page.getByRole('button', { name: 'Có bao nhiêu phòng?', exact: true }).click()
  await expect(page.getByLabel('Câu hỏi của bạn')).toHaveValue('')
  await expect(page.locator('.is-assistant')).toContainText('Có 2 phòng đang hoạt động.')
  await expect(page.locator('.pms-chat-source')).toContainText('Lấy lúc')
  await expect(page.locator('.is-assistant')).not.toContainText('Nguồn:')
  await expect(page.locator('.pms-chat-source')).not.toContainText('ngày nghiệp vụ')
  await expect(page.locator('.pms-chat-source')).not.toContainText('Asia/Ho_Chi_Minh')
  expect(providerRequests).toBe(0)
  expect(workspaceRequests).toBe(1)
  await page.getByRole('button', { name: 'Đổi khách sạn' }).click()
  await expect(page.locator('.is-assistant')).toHaveCount(0)
  await page.getByRole('button', { name: 'Có bao nhiêu phòng?', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('Có 4 phòng đang hoạt động.')
  expect(providerRequests).toBe(0)
})

test('quick lookup works without provider setup and report prompts are disabled', async ({
  page,
}) => {
  await page.route('**/chatbot/config', (route) =>
    route.fulfill({ json: { available: false, state: 'unconfigured' } }),
  )
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await page.getByRole('button', { name: 'Có bao nhiêu phòng bẩn?', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('Có 1 phòng đang ở trạng thái bẩn.')
  await page.locator('summary').click()
  await expect(page.getByRole('button', { name: /^Doanh thu phòng từ/ })).toBeDisabled()
})

test('expired snapshot offers refresh and never substitutes an AI call for a quick answer', async ({
  page,
}) => {
  await page.route('**/chatbot/config', (route) =>
    route.fulfill({ json: { available: false, calendarAvailable: true, state: 'unconfigured' } }),
  )
  let calls = 0
  page.on('request', (r) => {
    if (r.url().includes('/chatbot/messages')) calls++
  })
  await page.route('**/workspace', async (route) => {
    const response = await route.fetch()
    const json = await response.json()
    json.chatbotWorkspace.asOf = '2020-01-01T00:00:00Z'
    json.chatbotWorkspace.expiresAt = '2020-01-01T00:05:00Z'
    await route.fulfill({ json })
  })
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await expect(page.getByText('Dữ liệu đã cũ hoặc đang cập nhật.', { exact: false })).toBeVisible()
  await page.getByLabel('Câu hỏi của bạn').fill('Có bao nhiêu phòng?')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toHaveCount(0)
  expect(calls).toBe(0)
  await page.unroute('**/workspace')
  await page.getByRole('button', { name: 'Làm mới dữ liệu' }).click()
  await page.getByRole('button', { name: 'Có bao nhiêu phòng?', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('Có 2 phòng đang hoạt động.')
  expect(calls).toBe(0)
})

test('AI report request does not contain the locally answered workspace exchange', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await page.getByRole('button', { name: 'Có bao nhiêu phòng?', exact: true }).click()
  await expect(page.locator('.is-assistant')).toHaveCount(1)
  await page.locator('summary').click()
  const sent = page.waitForRequest((r) => r.url().includes('/chatbot/messages'))
  await page.getByRole('button', { name: /^Doanh thu phòng từ/ }).click()
  const data = (await sent).postDataJSON()
  expect(data.messages).toHaveLength(1)
  expect(data.messages[0].content).toMatch(/^Doanh thu phòng từ/)
  expect(JSON.stringify(data)).not.toContain('phòng đang hoạt động')
})

test('report clarification and relative-date followups reach the server conversation engine', async ({
  page,
}) => {
  const sent = []
  await page.route('**/chatbot/messages', async (route) => {
    sent.push(route.request().postDataJSON())
    await route.fulfill({
      json: {
        reply:
          sent.length === 1
            ? {
                role: 'assistant',
                intent: 'clarify',
                action: 'CLARIFY',
                content: 'Bạn muốn xem kỳ nào?',
                suggestedQuestions: ['Tháng trước'],
              }
            : {
                role: 'assistant',
                intent: 'lookup',
                action: 'EXECUTE',
                content: 'Kỳ báo cáo đã được kiểm chứng.',
              },
      },
    })
  })
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await page.getByLabel('Câu hỏi của bạn').fill('Doanh thu bao nhiêu?')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Tháng trước', exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Tháng trước', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('đã được kiểm chứng')
  expect(sent).toHaveLength(2)
  expect(sent[1].messages.map((message) => message.content)).toEqual([
    'Doanh thu bao nhiêu?',
    'Bạn muốn xem kỳ nào?',
    'Tháng trước',
  ])
})

test('numbered month asks to confirm the year without AI or report calls', async ({ page }) => {
  let paidRequests = 0
  page.on('request', (request) => {
    if (request.url().includes('/chatbot/messages')) paidRequests++
  })
  await page.route('**/chatbot/config', (route) =>
    route.fulfill({ json: { available: false, calendarAvailable: true, state: 'unconfigured' } }),
  )
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  const input = page.getByLabel('Câu hỏi của bạn')
  await input.fill('tháng 12')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  const year = new Intl.DateTimeFormat('en', {
    year: 'numeric',
    timeZone: 'Asia/Ho_Chi_Minh',
  }).format(new Date())
  await expect(page.locator('.is-assistant').last()).toContainText(
    `Bạn đang muốn hỏi là tháng 12 năm ${year}?`,
  )
  await input.fill('Không')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Bạn muốn hỏi tháng 12 năm nào?')
  await input.fill('2025')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Bạn muốn xem doanh thu')
  expect(paidRequests).toBe(0)
})

test('room availability and tomorrow followup use the same server conversation', async ({
  page,
}) => {
  const sent = []
  await page.route('**/chatbot/messages', async (route) => {
    sent.push(route.request().postDataJSON())
    await route.fulfill({
      json: {
        reply: {
          role: 'assistant',
          intent: 'lookup',
          action: 'EXECUTE',
          content: 'Tồn phòng theo ngày từ dịch vụ PMS.',
        },
      },
    })
  })
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await page.getByLabel('Câu hỏi của bạn').fill('Hôm nay còn bao nhiêu phòng trống?')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toHaveCount(1)
  await page.getByLabel('Câu hỏi của bạn').fill('Còn ngày mai?')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toHaveCount(2)
  expect(sent).toHaveLength(2)
  expect(sent[1].messages[0].content).toBe('Hôm nay còn bao nhiêu phòng trống?')
  expect(sent[1].messages.at(-1).content).toBe('Còn ngày mai?')
})

test('workspace details accept free wording and missing data offers a corrected question', async ({
  page,
}) => {
  await page.route('**/chatbot/config', (route) =>
    route.fulfill({ json: { available: false, calendarAvailable: true, state: 'unconfigured' } }),
  )
  let providerRequests = 0
  page.on('request', (request) => {
    if (request.url().includes('/chatbot/messages')) providerRequests++
  })
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await page.getByLabel('Câu hỏi của bạn').fill('Cho tôi xem thông tin phòng 1')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Phòng: 1')
  await expect(page.locator('.is-assistant').last()).toContainText('Sạch')
  await page.getByLabel('Câu hỏi của bạn').fill('Thông tin phòng 999')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Chưa tìm thấy')
  await page
    .locator('.pms-chat-rephrases')
    .last()
    .getByRole('button', { name: 'Danh sách phòng và tình trạng?', exact: true })
    .click()
  await expect(page.getByLabel('Câu hỏi của bạn')).toHaveValue('')
  await expect(page.locator('.is-assistant').last()).toContainText('2 mục')
  expect(providerRequests).toBe(0)
})
