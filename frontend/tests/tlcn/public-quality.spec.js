import { test, expect } from '@playwright/test'

test.beforeEach(async ({ page }) => {
  // This suite never submits credentials or changes staging data.
  await page.goto('/id/login')
  await expect(page.locator('#loha-login-email')).toBeVisible()
})

test('login exposes labelled required email and password inputs', async ({ page }) => {
  const email = page.locator('#loha-login-email')
  const password = page.locator('#loha-login-password')
  await expect(email).toHaveAttribute('type', 'email')
  await expect(email).toHaveAttribute('autocomplete', 'username')
  await expect(password).toHaveAttribute('type', 'password')
  await expect(password).toHaveAttribute('autocomplete', 'current-password')
  expect(await email.evaluate((element) => element.labels.length)).toBeGreaterThan(0)
  expect(await password.evaluate((element) => element.labels.length)).toBeGreaterThan(0)
  expect(await email.evaluate((element) => element.required)).toBe(true)
  expect(await password.evaluate((element) => element.required)).toBe(true)
})

test('empty form is blocked in the browser before an authentication request', async ({ page }) => {
  const requests = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/auth/login')) {
      requests.push(request.url())
    }
  })
  await page.locator('form button[type="submit"]').click()
  expect(
    await page.locator('#loha-login-email').evaluate((element) => element.validity.valueMissing),
  ).toBe(true)
  await expect(page.locator('#loha-login-email')).toBeFocused()
  expect(requests).toEqual([])
})

test('invalid email is rejected without sending a password to the server', async ({ page }) => {
  const requests = []
  page.on('request', (request) => {
    if (request.method() === 'POST' && request.url().endsWith('/api/auth/login')) {
      requests.push(request.url())
    }
  })
  await page.locator('#loha-login-email').fill('invalid-email')
  await page.locator('#loha-login-password').fill('SyntheticQAOnly')
  await page.locator('form button[type="submit"]').click()
  expect(
    await page.locator('#loha-login-email').evaluate((element) => element.validity.typeMismatch),
  ).toBe(true)
  expect(requests).toEqual([])
})

for (const width of [375, 768, 1366]) {
  test(`login remains usable without horizontal overflow at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await expect(page.locator('form button[type="submit"]')).toBeVisible()
    const dimensions = await page.evaluate(() => ({
      viewport: window.innerWidth,
      content: document.documentElement.scrollWidth,
    }))
    expect(dimensions.content).toBeLessThanOrEqual(dimensions.viewport)
    await page.screenshot({ path: test.info().outputPath(`login-${width}.png`), fullPage: true })
  })
}
