import { defineConfig } from '@playwright/test'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const root = path.dirname(fileURLToPath(import.meta.url))
const python = path.resolve(
  root,
  process.platform === 'win32'
    ? '../backend/.venv/Scripts/python.exe'
    : '../backend/.venv/bin/python',
)
const host = path.resolve(root, '../backend/tests/browser_host.py')

export default defineConfig({
  testDir: './tests/browser',
  testMatch: '**/*.spec.js',
  globalTeardown: './tests/browser/teardown.js',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 45000,
  expect: { timeout: 10000 },
  outputDir: 'test-results',
  reporter: [
    ['list'],
    ['html', { outputFolder: 'playwright-report', open: 'never' }],
    ['json', { outputFile: 'test-results/results.json' }],
  ],
  use: {
    baseURL: 'http://127.0.0.1:4177',
    browserName: 'chromium',
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  webServer: [
    {
      command: `"${python}" "${host}"`,
      url: 'http://127.0.0.1:5091/__test__/health',
      reuseExistingServer: false,
      timeout: 60000,
    },
    {
      command: 'npx vite --config vite.browser.config.js --host 127.0.0.1 --port 4177 --strictPort',
      url: 'http://127.0.0.1:4177/tests/browser/index.html',
      reuseExistingServer: false,
      timeout: 60000,
    },
  ],
})
