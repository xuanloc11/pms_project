import { test, expect } from '@playwright/test'

test('amenities cards persist from a three-column grid to two columns without horizontal overflow', async ({
  page,
  request,
}, testInfo) => {
  expect((await request.post('/__test__/reset')).ok()).toBeTruthy()
  const open = async () => {
    await page.goto('/tests/browser/index.html')
    await page.getByRole('link', { name: 'Chỉnh sửa', exact: true }).first().click()
  }
  await open()
  const button = (name) => page.getByRole('button', { name, exact: true })
  const section = page.locator('.hotel-section').filter({ has: button('Chia cột · Tiện ích') })
  await section.hover()
  await button('Chia cột · Tiện ích').click()
  const choice = (name) => section.getByRole('button', { name, exact: true })
  await expect(choice('Lưới')).toHaveAttribute('aria-pressed', 'true')
  await expect(choice('3')).toHaveAttribute('aria-pressed', 'true')
  const titles = ['Hồ bơi', 'Phòng tập', 'Nhà hàng']
  const field = (label, i) =>
    page.getByLabel(label + ' ' + (i + 1) + ' · Tiện ích', { exact: true })
  for (const [i, title] of titles.entries()) {
    await field('Tiêu đề thẻ', i).fill(title)
    await field('Mô tả ngắn thẻ', i).fill('Mở cửa 6h–22h')
  }
  await choice('Cột').click()
  await choice('2').click()
  await choice('Xong').click()
  await expect(page.locator('.mk-header')).toContainText('Đã lưu')
  await open()
  const cards = section.locator('.hotel-cards')
  await expect(cards).toHaveAttribute('data-style', 'columns')
  await expect(cards).toHaveCSS('--columns', '2')
  for (const [i, title] of titles.entries()) {
    await expect(field('Tiêu đề thẻ', i)).toHaveValue(title)
    await expect(field('Mô tả ngắn thẻ', i)).toHaveValue('Mở cửa 6h–22h')
  }
  for (const width of [360, 768, 1280]) {
    await page.setViewportSize({ width, height: 900 })
    await cards.scrollIntoViewIfNeeded()
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
    ).toBeTruthy()
    expect(await cards.evaluate((el) => el.scrollWidth <= el.clientWidth + 1)).toBeTruthy()
    const canvasWidth = await page.locator('.mk-canvas').evaluate((el) => el.clientWidth)
    expect(
      await cards.evaluate((el) => getComputedStyle(el).gridTemplateColumns.split(' ').length),
    ).toBe(canvasWidth <= 760 ? 1 : 2)
    await page.screenshot({ path: testInfo.outputPath('cards-' + width + '.png') })
  }
})
