import test from 'node:test'
import assert from 'node:assert/strict'
import { translate } from '../../../shared/i18n/core.js'
import { conversationInput } from './context.js'
import { quickAnswer } from './quickAnswers.js'
import { workspaceAnswer, workspaceClarification, workspaceSuggestions } from './workspaceSearch.js'

const now = Date.parse('2026-12-17T14:32:56Z')
const scope = { tenantId: 'hotel-a', actorId: 'owner-a', role: 'HOTEL_OWNER' }
const context = {
  version: 1,
  ...scope,
  asOf: new Date(now).toISOString(),
  expiresAt: new Date(now + 300000).toISOString(),
  timezone: 'Asia/Ho_Chi_Minh',
  businessDate: '2026-12-17',
  source: '/api/tenants/hotel-a/workspace',
  metrics: { roomsTotal: 3, roomsDirty: 2 },
  sections: {
    hotel: [{ name: 'Test hotel', address: '1 Example Street' }],
    rooms: [
      { room: '101', floor: '1', roomType: 'Deluxe', condition: 'dirty', bookableTonight: false },
      { room: '102', floor: '2', roomType: 'Standard', condition: 'dirty', bookableTonight: true },
      { room: '201', floor: '2', roomType: 'Standard', condition: 'clean', bookableTonight: true },
    ],
    services: [
      { name: 'Giặt ủi', price: '20.0000', currency: 'VND' },
      { name: 'Breakfast', price: '5.0000', currency: 'USD' },
    ],
    stock: [{ item: 'Coffee', warehouse: 'Main', quantity: '0.0000', unit: 'cup', lowStock: true }],
    roomTypes: [{ name: 'Deluxe', basePrice: '100.0000', currency: 'VND', capacity: 2 }],
    subscription: [{ planName: 'Pro', roomCount: 50 }],
    users: [{ name: 'Operator', role: 'FRONT_DESK' }],
    staff: [{ name: 'Housekeeper', active: true }],
    quota: [{ resource: 'rooms', used: 3, limit: 50 }],
    roomBlocks: [{ room: '101', start: '2026-12-18', end: '2026-12-19' }],
    invoices: [{ status: 'POSTED', total: '20.0000', currency: 'VND' }],
  },
}
const t = (key, values) => translate('vi', key, values)

test('natural count questions work but filtered counts never use the overall metric', () => {
  assert.match(
    quickAnswer('Khách sạn hiện tại có bao nhiêu phòng đang bẩn?', context, scope, t, now).content,
    /2 phòng/,
  )
  assert.equal(quickAnswer('Có bao nhiêu phòng bẩn tầng 2?', context, scope, t, now), null)
  const answer = workspaceAnswer('Có bao nhiêu phòng bẩn tầng 2?', context, scope, t, now)
  assert.match(answer.content, /1 mục/)
  assert.match(answer.content, /102/)
  assert.doesNotMatch(answer.content, /101|201/)
  assert.equal(quickAnswer('Có bao nhiêu phòng Deluxe?', context, scope, t, now), null)
})

test('local search finds rooms, named services and zero stock with exact source values', () => {
  const room = workspaceAnswer('Cho tôi xem thông tin phòng 101', context, scope, t, now)
  assert.match(room.content, /101.*Deluxe/)
  assert.doesNotMatch(room.content, /102|201/)
  const service = workspaceAnswer('Giá dịch vụ giặt ủi', context, scope, t, now)
  assert.match(service.content, /20\.0000.*VND/)
  assert.doesNotMatch(service.content, /Breakfast|USD/)
  const stock = workspaceAnswer('Tồn kho Coffee', context, scope, t, now)
  assert.match(stock.content, /0\.0000/)
  const types = workspaceAnswer('Có những hạng phòng nào?', context, scope, t, now)
  assert.match(types.content, /Giá cơ bản: 100\.0000/)
})

test('no content yields supported reformulations and no invented record or cross-hotel answer', () => {
  const answer = workspaceAnswer('Thông tin phòng 999', context, scope, t, now)
  assert.match(answer.content, /Chưa tìm thấy/)
  assert.ok(answer.suggestedQuestions.includes(t('chatbot.prompt.rooms')))
  assert.doesNotMatch(answer.content, /999/)
  assert.equal(
    workspaceAnswer('Thông tin phòng 101', context, { ...scope, tenantId: 'hotel-b' }, t, now),
    null,
  )
  assert.equal(workspaceAnswer('Thông tin phòng 101', context, scope, t, now + 300000), null)
  assert.equal(workspaceAnswer('Xóa phòng 101', context, scope, t, now), null)
  assert.equal(workspaceAnswer('Doanh thu 2026-12-10 2026-12-17 VND', context, scope, t, now), null)
})

test('every localized workspace suggestion resolves and local answers never enter AI history', () => {
  for (const locale of ['vi', 'en-US', 'zh-CN']) {
    const local = (key, values) => translate(locale, key, values)
    for (const question of workspaceSuggestions(context, scope, local, now)) {
      const answer = workspaceAnswer(question.text, context, scope, local, now)
      assert.ok(answer && !answer.suggestedQuestions.length, `${locale}: ${question.text}`)
    }
  }
  const answer = workspaceClarification('Unknown detail', context, scope, t, now)
  const messages = [{ role: 'user', content: 'Private local query', origin: 'workspace' }, answer]
  assert.deepEqual(conversationInput(messages, 'Doanh thu VND').messages, [
    { role: 'user', content: 'Doanh thu VND' },
  ])
})
