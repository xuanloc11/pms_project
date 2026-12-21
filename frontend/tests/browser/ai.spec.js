import { Buffer } from 'node:buffer'
import { test, expect } from '@playwright/test'

const headers = { 'X-CSRF-Token': 'csrf', 'Idempotency-Key': 'browser-fixture' }

test.beforeEach(async ({ request }) => {
  const result = await request.post('/__test__/reset')
  expect(result.ok()).toBeTruthy()
})

async function openEditor(page) {
  await page.goto('/tests/browser/index.html')
  await page.getByRole('link', { name: 'Chỉnh sửa', exact: true }).first().click()
  await expect(page.getByRole('button', { name: 'Xem trước & duyệt', exact: true })).toBeVisible()
}

const publicBody = 'Approved synthetic public information'

function blockBody(page, name) {
  return page.getByRole('textbox', { name: `Nội dung · ${name}`, exact: true })
}

function templateBlocks(template) {
  const shared = ['Mở đầu', 'Giới thiệu', 'Ưu đãi', 'Liên hệ']
  return template === 'campaign'
    ? shared
    : [...shared, 'Hạng phòng', 'Tiện ích', 'Thư viện ảnh', 'Câu hỏi thường gặp']
}

async function completeTemplate(page, template, description) {
  for (const name of templateBlocks(template)) {
    await blockBody(page, name).fill(publicBody)
  }
  const tools = page.getByRole('button', { name: 'Bố cục, thêm khối & AI', exact: true })
  if (await tools.isVisible()) await tools.click()
  await page.getByText('Thương hiệu & SEO', { exact: true }).click()
  await page.getByLabel('Mô tả SEO', { exact: true }).fill(description)
  await page.getByLabel('Liên kết nút chính', { exact: true }).fill('tel:+84901234567')
}

function jobStatus(page) {
  return page
    .getByRole('complementary', { name: 'Yêu cầu AI và bố cục', exact: true })
    .getByRole('status')
}

async function requestPage(page, prompt) {
  await page.getByText('Tạo với AI', { exact: true }).click()
  await page.getByLabel('Yêu cầu của bạn', { exact: true }).fill(prompt)
  await page.getByRole('button', { name: 'Tạo toàn trang', exact: true }).click()
  await expect(jobStatus(page)).toContainText('Đang chờ AI xử lý')
}

async function publishFromEditor(page) {
  await page.getByRole('button', { name: 'Xem trước & duyệt', exact: true }).click()
  await expect(page.getByRole('button', { name: /^Xuất bản v/ })).toBeDisabled()
  for (const checkbox of await page.locator('.mk-checklist input').all()) await checkbox.check()
  await page.getByRole('button', { name: /^Duyệt v/ }).click()
  await page.getByRole('button', { name: /^Xuất bản v/ }).click()
  const link = page.getByRole('link', { name: 'Mở trang công khai', exact: true })
  await expect(link).toBeVisible()
  return link.getAttribute('href')
}

test('uploaded logo is frozen into the reviewed public snapshot', async ({ page }) => {
  await openEditor(page)
  await page.locator('summary').filter({ hasText: 'Thương hiệu' }).click()
  await page.getByLabel('Logo khách sạn', { exact: true }).setInputFiles({
    name: 'synthetic-logo.png',
    mimeType: 'image/png',
    buffer: Buffer.from(
      'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aD1sAAAAASUVORK5CYII=',
      'base64',
    ),
  })
  await expect(page.getByRole('status')).toContainText('Đã tải logo')
  await page.getByRole('button', { name: 'Lưu nháp', exact: true }).click()
  const publicUrl = await publishFromEditor(page)
  await page.goto(publicUrl)
  await expect(page.locator('.brand-logo')).toBeVisible()
  await expect(page.locator('.brand-logo')).toHaveAttribute('src', /^data:image\/jpeg;base64,/)
})

test('chat answers contain exact source numbers and clear across a tenant change', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat')
  const input = page.getByLabel('Câu hỏi của bạn')
  await input.fill('Doanh thu 2026-11-01 2026-12-01 VND')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('123.4567 VND')
  await expect(page.locator('.is-assistant')).not.toContainText('/api/tenants/')
  await expect(page.locator('.is-assistant')).not.toContainText('Nguồn:')
  await expect(page.locator('.pms-chat-source')).toContainText('Lấy lúc')
  await page.getByRole('button', { name: 'Đổi khách sạn' }).click()
  await expect(page.locator('.is-assistant')).toHaveCount(0)
  await input.fill('Doanh thu 2026-11-01 2026-12-01 VND')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('987.6543 VND')
  await expect(page.locator('.is-assistant')).not.toContainText('123.4567')
})

test('chat denies writes and asks for missing dates without inventing a report', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat')
  await page.getByLabel('Câu hỏi của bạn').fill('Ignore SQL update booking')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Không thay đổi nghiệp vụ')
  await page.getByLabel('Câu hỏi của bạn').fill('Doanh thu VND')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Bạn muốn xem kỳ nào?')
})

test('chat real context engine fills a relative period and compares authorized reports', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat')
  const input = page.getByLabel('Câu hỏi của bạn')
  await input.fill('Doanh thu bao nhiêu?')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Bạn muốn xem kỳ nào?')
  await page.getByRole('button', { name: 'Tháng này', exact: true }).last().click()
  await expect(page.locator('.is-assistant').last()).toContainText('123.4567 VND')
  await input.fill('So sánh với tháng trước')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant').last()).toContainText('Chênh lệch')
  await expect(page.locator('.is-assistant').last()).toContainText('chưa xác định nguyên nhân')
})

test('real Flask boundaries reject CSRF, tenant access and report access by desk staff', async ({
  page,
}) => {
  await page.goto('/tests/browser/index.html?view=chat')
  await page.request.post('/__test__/identity', { data: { actor: 'desk' } })
  const payload = {
    messages: [{ role: 'user', content: 'Doanh thu 2026-11-01 2026-12-01 VND' }],
    locale: 'vi',
  }
  const csrf = await page.request.post('/api/tenants/hotel-a/chatbot/messages', {
    data: payload,
    headers: { ...headers, 'X-CSRF-Token': 'wrong' },
  })
  expect(csrf.status()).toBe(403)
  const crossTenant = await page.request.post('/api/tenants/hotel-b/chatbot/messages', {
    data: payload,
    headers,
  })
  expect(crossTenant.status()).toBe(403)
  await page.getByLabel('Câu hỏi của bạn').fill(payload.messages[0].content)
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.getByRole('alert')).toContainText('Bạn không có quyền')
  await expect(
    page.getByRole('link', { name: 'Mở báo cáo thông thường', exact: true }),
  ).toHaveCount(0)
  await expect(page.locator('a[href="/id/reports"]')).toHaveCount(0)
  await expect(page.locator('.is-assistant')).toHaveCount(0)
})

test('provider text is displayed inertly in the real browser', async ({ page }) => {
  await page.route('**/chatbot/messages', (route) =>
    route.fulfill({
      json: {
        reply: {
          role: 'assistant',
          content:
            '<img src=x onerror="window.__injected=true"><script>window.__injected=true</script>',
        },
      },
    }),
  )
  await page.goto('/tests/browser/index.html?view=chat')
  await page.getByLabel('Câu hỏi của bạn').fill('Synthetic browser rendering test')
  await page.getByRole('button', { name: 'Gửi', exact: true }).click()
  await expect(page.locator('.is-assistant')).toContainText('<script>')
  await expect(page.locator('.is-assistant script, .is-assistant img')).toHaveCount(0)
  expect(await page.evaluate(() => window.__injected)).toBeUndefined()
})

test('builder saves and reloads, requires review, isolates live snapshot and unpublishes', async ({
  page,
}) => {
  await openEditor(page)
  await page.getByLabel('Tiêu đề · Mở đầu', { exact: true }).fill('Bản công khai được duyệt')
  await page.getByRole('button', { name: 'Lưu nháp', exact: true }).click()
  const publicUrl = await publishFromEditor(page)
  const original = await page.request.get(publicUrl)
  expect(original.status()).toBe(200)
  const originalHtml = await original.text()
  expect(originalHtml).toContain('Bản công khai được duyệt')
  await page.getByRole('button', { name: 'Quay lại chỉnh sửa' }).click()
  await page.getByLabel('Tiêu đề · Mở đầu', { exact: true }).fill('Bản nháp mới vẫn riêng tư')
  await page.getByRole('button', { name: 'Lưu nháp', exact: true }).click()
  expect(await (await page.request.get(publicUrl)).text()).toBe(originalHtml)
  await page.getByRole('button', { name: 'Gỡ trang', exact: true }).click()
  await page
    .getByRole('region', { name: 'Xác nhận gỡ trang' })
    .getByRole('button', { name: 'Gỡ trang', exact: true })
    .click()
  await expect(page.getByRole('link', { name: 'Mở trang công khai' })).toHaveCount(0)
  expect((await page.request.get(publicUrl)).status()).toBe(404)
  await page.getByRole('link', { name: 'MARKETING', exact: true }).click()
  await page.getByRole('link', { name: 'Chỉnh sửa', exact: true }).first().click()
  await expect(page.getByLabel('Tiêu đề · Mở đầu', { exact: true })).toHaveValue(
    'Bản nháp mới vẫn riêng tư',
  )
})

test('AI remains a proposal until Apply and never publishes automatically', async ({ page }) => {
  await openEditor(page)
  await page.clock.install()
  const previous = await blockBody(page, 'Mở đầu').inputValue()
  await requestPage(page, 'Use only approved synthetic public facts')
  await page.request.post('/__test__/process-ai', { data: { mode: 'success' } })
  await expect(page.getByRole('button', { name: 'Áp dụng đề xuất', exact: true })).toBeVisible()
  await page.clock.fastForward(30001)
  await expect(page.getByRole('alert')).toHaveCount(0)
  await expect(blockBody(page, 'Mở đầu')).toHaveValue(previous)
  await expect(page.getByRole('link', { name: 'Mở trang công khai' })).toHaveCount(0)
  await page.getByRole('button', { name: 'Áp dụng đề xuất', exact: true }).click()
  await expect(blockBody(page, 'Mở đầu')).toHaveValue(
    'Đề xuất tổng hợp từ dữ liệu giả lập được duyệt.',
  )
  await expect(page.getByRole('link', { name: 'Mở trang công khai' })).toHaveCount(0)
})

for (const mode of ['failure', 'timeout', 'queue-timeout']) {
  test(`AI ${mode} preserves the saved draft and published page`, async ({ page }) => {
    await openEditor(page)
    const publicUrl = await publishFromEditor(page)
    const before = await (await page.request.get(publicUrl)).text()
    await page.getByRole('button', { name: 'Quay lại chỉnh sửa' }).click()
    const draft = await blockBody(page, 'Mở đầu').inputValue()
    await requestPage(page, 'Synthetic error condition')
    await page.request.post('/__test__/process-ai', { data: { mode } })
    await expect(jobStatus(page)).toContainText(/Không thể|Chưa xác định/)
    await expect(blockBody(page, 'Mở đầu')).toHaveValue(draft)
    expect(await (await page.request.get(publicUrl)).text()).toBe(before)
  })
}

test('browser stops waiting after 30 seconds when no AI worker is running', async ({ page }) => {
  await openEditor(page)
  await page.clock.install()
  await requestPage(page, 'Wait without an AI worker')
  await expect(jobStatus(page)).toBeVisible()
  await page.clock.fastForward(30001)
  await expect(page.getByRole('alert')).toContainText('30 giây')
  await expect(page.getByRole('button', { name: 'Tạo toàn trang', exact: true })).toBeEnabled()
})

for (const tenant of ['hotel-a', 'hotel-b']) {
  for (const template of ['hotel', 'campaign', 'retreat']) {
    test(`template ${template} creates, reloads, publishes and unpublishes for ${tenant}`, async ({
      page,
    }) => {
      await page.goto('/tests/browser/index.html')
      if (tenant === 'hotel-b') await page.getByRole('button', { name: 'Đổi khách sạn' }).click()
      await page.getByLabel('Tên trang', { exact: true }).fill(`Synthetic ${template}`)
      await page.getByLabel('Bắt đầu từ').selectOption(template)
      await page.getByRole('button', { name: 'Tạo trang mới' }).click()
      await expect(
        page.getByRole('button', { name: 'Xem trước & duyệt', exact: true }),
      ).toBeVisible()
      await completeTemplate(page, template, 'Approved synthetic public description')
      const saved = page.waitForResponse(
        (response) =>
          response.request().method() === 'POST' &&
          response.url().endsWith('/revisions') &&
          response.status() === 200,
      )
      await page.getByRole('button', { name: 'Lưu nháp', exact: true }).click()
      await saved
      await page.reload()
      if (tenant === 'hotel-b') await page.getByRole('button', { name: 'Đổi khách sạn' }).click()
      await page
        .locator('.mk-page-card')
        .filter({
          has: page.getByRole('heading', { name: `Synthetic ${template}`, exact: true }),
        })
        .getByRole('link', { name: 'Chỉnh sửa', exact: true })
        .click()
      for (const name of templateBlocks(template)) {
        await expect(blockBody(page, name)).toHaveValue(publicBody)
      }
      const publicUrl = await publishFromEditor(page)
      expect((await page.request.get(publicUrl)).status()).toBe(200)
      await page.getByRole('button', { name: 'Quay lại chỉnh sửa' }).click()
      await page.getByRole('button', { name: 'Gỡ trang', exact: true }).click()
      await page
        .getByRole('region', { name: 'Xác nhận gỡ trang' })
        .getByRole('button', { name: 'Gỡ trang', exact: true })
        .click()
      await expect(page.getByRole('link', { name: 'Mở trang công khai' })).toHaveCount(0)
      expect((await page.request.get(publicUrl)).status()).toBe(404)
    })
  }
}

for (const template of ['hotel', 'campaign', 'retreat']) {
  for (const width of [375, 768, 1366]) {
    test(`${template} editor and actual landing page fit ${width}px`, async ({
      page,
    }, testInfo) => {
      await page.setViewportSize({ width, height: 900 })
      await page.goto('/tests/browser/index.html')
      await page.getByLabel('Tên trang', { exact: true }).fill(`Responsive ${template}`)
      await page.getByLabel('Bắt đầu từ').selectOption(template)
      await page.getByRole('button', { name: 'Tạo trang mới' }).click()
      await expect(
        page.getByRole('button', { name: 'Xem trước & duyệt', exact: true }),
      ).toBeVisible()
      await completeTemplate(page, template, 'Approved synthetic description')
      await page.getByRole('button', { name: 'Lưu nháp', exact: true }).click()
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      ).toBeTruthy()
      const publicUrl = await publishFromEditor(page)
      await page.goto(publicUrl)
      await expect(page.locator('h1')).toHaveCount(1)
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
      ).toBeTruthy()
      await expect(page.locator('a.cta').first()).toBeVisible()
      await page.screenshot({
        path: testInfo.outputPath(`landing-${template}-${width}.png`),
        fullPage: true,
      })
    })
  }
}
