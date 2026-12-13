// Close only the two loopback servers launched by playwright.config.js.
export default async function teardown() {
  for (const url of [
    'http://127.0.0.1:5091/__test__/shutdown',
    'http://127.0.0.1:4177/__test__/shutdown-vite',
  ]) {
    try {
      await fetch(url, { method: 'POST', signal: AbortSignal.timeout(2000) })
    } catch {
      /* Server may have exited after a failed startup. */
    }
  }
}
