import { test, expect } from '@playwright/test'

test.beforeEach(async ({ request }) => {
  expect((await request.post('/__test__/reset')).ok()).toBeTruthy()
})

test('Super Admin saves API settings, reloads and disables AI while calendar clarification stays available', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=ai-settings')
  await page.getByLabel('OpenAI API key', { exact: true }).fill('synthetic-browser-secret')
  await page.getByLabel('Model OpenAI', { exact: true }).fill('synthetic-model')
  await page.getByLabel('Giới hạn mỗi người / 24 giờ', { exact: true }).fill('42')
  const saved = page.waitForResponse(
    (r) => r.url().endsWith('/api/admin/ai/chatbot') && r.request().method() === 'PUT',
  )
  await page.getByRole('button', { name: 'Lưu cấu hình chatbot' }).click()
  const response = await saved
  expect(response.ok()).toBeTruthy()
  expect(await response.text()).not.toContain('synthetic-browser-secret')
  await expect(page.getByLabel('OpenAI API key', { exact: true })).toHaveValue('')
  await page.reload()
  await expect(page.getByLabel('Model OpenAI', { exact: true })).toHaveValue('synthetic-model')
  await expect(page.getByLabel('Giới hạn mỗi người / 24 giờ', { exact: true })).toHaveValue('42')
  await expect(page.getByLabel('OpenAI API key', { exact: true })).toHaveValue('')
  await page.getByLabel('Bật chatbot AI cho khách hàng', { exact: true }).uncheck()
  await page.getByRole('button', { name: 'Lưu cấu hình chatbot' }).click()
  await expect(page.getByText('Đã lưu cài đặt chatbot.', { exact: true })).toBeVisible()
  await page.goto('/tests/browser/index.html?view=chat')
  await expect(page.getByRole('textbox', { name: 'Câu hỏi của bạn' })).toBeEnabled()
  const configuration = await page.request.get('/api/tenants/hotel-a/chatbot/config')
  expect(await configuration.json()).toMatchObject({ available: false, calendarAvailable: true })
  await page.getByRole('textbox', { name: 'Câu hỏi của bạn' }).fill('Tháng 12')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('Bạn đang muốn hỏi là tháng 12 năm')
  await expect(page.getByRole('link', { name: 'Trợ lý AI', exact: true })).toHaveCount(0)
  await expect(page.locator('input[type=password]')).toHaveCount(0)
})

test('customer cannot read or update provider settings', async ({ page }) => {
  await page.goto('/tests/browser/index.html?view=chat')
  expect((await page.request.get('/api/admin/ai/chatbot')).status()).toBe(403)
  expect(
    (
      await page.request.put('/api/admin/ai/chatbot', {
        headers: { 'X-CSRF-Token': 'csrf' },
        data: { enabled: true },
      })
    ).status(),
  ).toBe(403)
  await expect(page.locator('input[type=password]')).toHaveCount(0)
})
