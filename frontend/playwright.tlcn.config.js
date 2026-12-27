import { defineConfig } from '@playwright/test'
import path from 'node:path'

const output = path.resolve('../docs/TLCN/HoSo_MinhChung/quality-pipeline-20261227')

export default defineConfig({
  testDir: './tests/tlcn',
  workers: 1,
  fullyParallel: false,
  retries: 0,
  timeout: 30000,
  outputDir: path.join(output, 'playwright-artifacts'),
  reporter: [
    ['list'],
    ['json', { outputFile: path.join(output, 'playwright-results.json') }],
    ['junit', { outputFile: path.join(output, 'playwright-junit.xml') }],
    ['html', { outputFolder: path.join(output, 'playwright-report'), open: 'never' }],
  ],
  use: {
    baseURL: 'https://tlcn.xloc.id.vn',
    browserName: 'chromium',
    ignoreHTTPSErrors: false,
    trace: 'off',
    screenshot: 'only-on-failure',
  },
})
