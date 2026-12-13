// Each test file gets a fresh process, keeping Vite/JSDOM caches bounded.
import { readdirSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import path from 'node:path'

function collect(directory) {
  return readdirSync(directory, { withFileTypes: true }).flatMap((entry) => {
    const filename = path.join(directory, entry.name)
    return entry.isDirectory()
      ? collect(filename)
      : entry.name.endsWith('.test.js')
        ? [filename]
        : []
  })
}
const files = collect('src').sort()
const result = spawnSync(process.execPath, ['--test', '--test-concurrency=1', ...files], {
  stdio: 'inherit',
})
process.exitCode = result.status ?? 1
