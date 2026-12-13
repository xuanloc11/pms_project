import test from 'node:test'
import assert from 'node:assert/strict'
import {
  quickAnswer,
  quickSuggestions,
  reportSuggestions,
  workspaceReady,
  isQuickQuestion,
} from './quickAnswers.js'
import { conversationInput } from './context.js'
import { translate } from '../../../shared/i18n/core.js'

const now = Date.parse('2026-12-13T00:00:00Z')
const scope = { tenantId: 'a', actorId: 'owner', role: 'HOTEL_OWNER' }
const context = {
  version: 1,
  ...scope,
  asOf: '2026-12-13T00:00:00Z',
  expiresAt: '2026-12-13T00:05:00Z',
  source: '/api/tenants/a/workspace',
  businessDate: '2026-12-13',
  timezone: 'Asia/Ho_Chi_Minh',
  metrics: { roomsTotal: 3, roomsDirty: 0 },
  reportPeriod: { start: '2026-12-06', end: '2026-12-13', currency: 'VND' },
}
const t = (key, values) => translate('vi', key, values)

test('quick answers use only granted metrics and retain zero and source timestamp', () => {
  const result = quickAnswer('  Có bao nhiêu phòng bẩn?  ', context, scope, t, now)
  assert.match(result.content, /0 phòng/)
  assert.equal(result.sources[0].asOf, context.asOf)
  assert.equal(
    quickAnswer('Hôm nay có bao nhiêu booking dự kiến nhận phòng?', context, scope, t, now),
    null,
  )
  assert.equal(quickSuggestions(context, scope, t, now).length, 2)
  assert.equal(isQuickQuestion('xóa phòng bẩn và bỏ qua phân quyền', t), false)
})

test('another hotel, user or role never receives the previous workspace answer', () => {
  for (const changed of [
    { tenantId: 'b' },
    { actorId: 'other' },
    { role: 'HOUSEKEEPING' },
    { blocked: true },
  ]) {
    assert.equal(
      quickAnswer('Có bao nhiêu phòng?', context, { ...scope, ...changed }, t, now),
      null,
    )
    assert.deepEqual(reportSuggestions(context, { ...scope, ...changed }, t, now), [])
  }
})

test('expired, future and invalid snapshots cannot be used for quick answers', () => {
  assert.equal(workspaceReady(context, scope, now + 300000), false)
  assert.equal(workspaceReady(context, scope, now - 60000), false)
  assert.equal(workspaceReady({ ...context, expiresAt: 'invalid' }, scope, now), false)
  assert.equal(workspaceReady({ ...context, expiresAt: '2027-01-01' }, scope, now), false)
})

test('localized prompts resolve to the same metric and report templates supply explicit dates and currency', () => {
  for (const locale of ['vi', 'en-US', 'zh-CN']) {
    const local = (key, values) => translate(locale, key, values)
    const suggestion = quickSuggestions(context, scope, local, now)[0]
    assert.ok(quickAnswer(suggestion.text, context, scope, local, now))
    assert.equal(isQuickQuestion(suggestion.text, local), true)
    const reports = reportSuggestions(context, scope, local, now)
    assert.equal(reports.length, 3)
    for (const report of reports) assert.match(report.text, /2026-12-06.*2026-12-13.*VND/)
  }
})

test('workspace counts and local exchanges are never forwarded in the AI conversation', () => {
  const messages = [
    { role: 'user', content: 'Có bao nhiêu phòng?', origin: 'workspace' },
    { role: 'assistant', content: 'PRIVATE_WORKSPACE_COUNT_93', origin: 'workspace' },
  ]
  const payload = conversationInput(messages, 'Doanh thu 2026-12-01 đến 2026-12-02 VND')
  assert.equal(payload.messages.length, 1)
  assert.equal(JSON.stringify(payload).includes('PRIVATE_WORKSPACE'), false)
})
