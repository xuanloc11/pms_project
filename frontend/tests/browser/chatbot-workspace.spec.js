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
  await expect(page.getByLabel('Câu hỏi của bạn')).toHaveValue('Có bao nhiêu phòng?')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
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
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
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
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('Có 1 phòng đang ở trạng thái bẩn.')
  await page.locator('summary').click()
  await expect(page.getByRole('button', { name: /^Doanh thu phòng từ/ })).toBeDisabled()
})

test('expired snapshot offers refresh and never substitutes an AI call for a quick answer', async ({
  page,
}) => {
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
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('Có 2 phòng đang hoạt động.')
  expect(calls).toBe(0)
})

test('AI report request does not contain the locally answered workspace exchange', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat-workspace')
  await page.getByRole('button', { name: 'Có bao nhiêu phòng?', exact: true }).click()
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toHaveCount(1)
  await page.locator('summary').click()
  await page.getByRole('button', { name: /^Doanh thu phòng từ/ }).click()
  const sent = page.waitForRequest((r) => r.url().includes('/chatbot/messages'))
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  const data = (await sent).postDataJSON()
  expect(data.messages).toHaveLength(1)
  expect(data.messages[0].content).toMatch(/^Doanh thu phòng từ/)
  expect(JSON.stringify(data)).not.toContain('phòng đang hoạt động')
})

test('workspace details accept free wording and missing data offers a corrected question', async ({
  page,
}) => {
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
  await expect(page.getByLabel('Câu hỏi của bạn')).toHaveValue('Danh sách phòng và tình trạng?')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('2 mục')
  expect(providerRequests).toBe(0)
})
