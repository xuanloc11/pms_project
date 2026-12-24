import { test, expect } from '@playwright/test'

test.beforeEach(async ({ request }) => {
  expect((await request.post('/__test__/reset')).ok()).toBeTruthy()
})

test('search wave lasts twelve seconds, blocks duplicates and reveals the actual reply', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat&thinking')
  await expect(page.getByLabel('Câu hỏi của bạn')).toBeEnabled()
  await page.clock.install()
  let calls = 0
  await page.route('**/chatbot/messages', async (route) => {
    calls++
    await route.fulfill({
      json: {
        requestId: 'progress-test',
        reply: { role: 'assistant', content: 'Actual response from the service' },
      },
    })
  })
  await page.getByLabel('Câu hỏi của bạn').fill('Kiểm tra dữ liệu')
  const response = page.waitForResponse((reply) => reply.url().endsWith('/chatbot/messages'))
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await response
  await expect(page.locator('.pms-chat-thinking')).toBeVisible()
  await expect(page.locator('.pms-chat-thinking ol')).toHaveCount(0)
  await expect(page.locator('.pms-chat-thinking')).toHaveText('search...')
  await expect(page.locator('.pms-chat-search-wave > span')).toHaveCount(9)
  await expect(page.locator('.pms-chat-search-wave > span').first()).toHaveCSS(
    'animation-name',
    'pms-search-wave',
  )
  await expect(page.getByRole('button', { name: 'Gửi', exact: true })).toBeDisabled()
  await expect(page.locator('.is-assistant')).toHaveCount(0)
  for (let phase = 0; phase < 3; phase++) {
    await page.clock.fastForward(3000)
    await expect(page.locator('.pms-chat-thinking')).toHaveText('search...')
    await expect(page.locator('.is-assistant')).toHaveCount(0)
  }
  await page.clock.fastForward(3000)
  await expect(page.locator('.is-assistant')).toContainText('Actual response from the service')
  await expect(page.locator('.is-assistant')).toContainText('Kết quả')
  await expect(page.locator('.pms-chat-thinking')).toHaveCount(0)
  expect(calls).toBe(1)
})

test('language trigger changes chat request language and reply formatting while retaining VND', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat')
  await page.locator('.loha-language-trigger').click()
  await page.getByRole('menuitemradio', { name: 'EN English (US)' }).click()
  await page.getByLabel('Your question').fill('Doanh thu 2026-11-01 2026-12-01 VND')
  const sent = page.waitForRequest((request) => request.url().endsWith('/chatbot/messages'))
  await page.getByRole('button', { name: 'Send', exact: true }).click()
  expect((await sent).postDataJSON().locale).toBe('en-US')
  await expect(page.locator('.is-assistant')).toContainText('Room revenue')
  await expect(page.locator('.is-assistant')).toContainText('123.4567 VND')
  await expect(page.locator('.is-assistant')).not.toContainText('Doanh thu')
  await page.locator('.loha-language-trigger').click()
  await page.getByRole('menuitemradio', { name: '中文 中文（简体）' }).click()
  await page.getByLabel('您的问题').fill('Doanh thu 2026-11-01 2026-12-01 VND')
  await page.getByRole('button', { name: '发送', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('客房收入')
  await expect(page.locator('.is-assistant').last()).toContainText('123.4567 VND')
})
