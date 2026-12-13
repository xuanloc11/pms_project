import { test, expect } from '@playwright/test'

test.beforeEach(async ({ request }) => {
  expect((await request.post('/__test__/reset')).ok()).toBeTruthy()
})

test('metric dashboard renders real stored history as a line and status as a circle without inventing missing values', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=metrics')
  await expect(page.getByRole('heading', { name: 'Metric & đánh giá', exact: true })).toBeVisible()
  await expect(page.getByRole('img', { name: 'Biểu đồ đường của số đo' })).toBeVisible()
  await expect(page.getByRole('img', { name: 'Biểu đồ tròn trạng thái metric' })).toBeVisible()
  await expect(page.locator('.recharts-pie-sector path').first()).toBeVisible()
  // Equal consecutive values produce a horizontal SVG path (zero bounding-box
  // height), so check the rendered stroke and visible points instead.
  await expect(page.locator('.recharts-line-curve')).toHaveAttribute('d', /M.+L/)
  await expect(page.locator('.recharts-line-dot').first()).toBeVisible()
  await expect(page.getByRole('cell', { name: /synthetic-run-0/ })).toBeVisible()
  await page.getByRole('combobox', { name: 'Metric', exact: true }).selectOption('M07')
  await expect(page.getByText('Chưa có số đo định lượng cho metric này.')).toBeVisible()
  await expect(page.getByRole('img', { name: 'Biểu đồ đường của số đo' })).toHaveCount(0)
  await page.getByRole('combobox', { name: 'Metric', exact: true }).selectOption('M04')
  await expect(page.getByRole('img', { name: 'Biểu đồ đường của số đo' })).toBeVisible()
})

test('marketing AI switch can reuse the server chatbot key and does not change chatbot settings', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=ai-settings')
  await page.getByRole('tab', { name: 'Marketing AI', exact: true }).click()
  await expect(page.getByRole('heading', { name: 'AI tạo trang marketing' })).toBeVisible()
  await page.getByLabel('Dùng API key đã lưu của chatbot cho Marketing', { exact: true }).check()
  await page.getByLabel('Bật tạo trang marketing bằng AI', { exact: true }).check()
  await page.getByLabel('Model OpenAI', { exact: true }).fill('synthetic-marketing-model')
  const result = page.waitForResponse(
    (r) => r.url().endsWith('/api/admin/ai/marketing') && r.request().method() === 'PUT',
  )
  await page.getByRole('button', { name: 'Lưu cấu hình Marketing AI' }).click()
  expect((await result).ok()).toBeTruthy()
  await expect(page.getByLabel('OpenAI API key', { exact: true })).toHaveValue('')
  await page.getByLabel('Bật tạo trang marketing bằng AI', { exact: true }).uncheck()
  await page.getByRole('button', { name: 'Lưu cấu hình Marketing AI' }).click()
  await expect(page.getByText('Đã lưu cài đặt Marketing AI.', { exact: true })).toBeVisible()
  await page.getByRole('tab', { name: 'Chatbot AI', exact: true }).click()
  await expect(page.getByLabel('Bật chatbot AI cho khách hàng', { exact: true })).toBeChecked()
})

test('metric dashboard remains inside a narrow mobile viewport', async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 900 })
  await page.goto('/tests/browser/index.html?view=metrics')
  await expect(page.getByRole('img', { name: 'Biểu đồ tròn trạng thái metric' })).toBeVisible()
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
  ).toBeTruthy()
})
