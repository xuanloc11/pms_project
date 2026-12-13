import test from 'node:test'
import assert from 'node:assert/strict'
import { matrixPriceTargets, matrixWeekday } from './matrixPricing.js'

const types = [
  { id: 'a', active: true },
  { id: 'b', active: true },
  { id: 'inactive', active: false },
]
const days = ['2026-12-13', '2026-12-14', '2026-12-15']

test('daily pricing keeps exact decimals, separates room types and never fills unselected gaps', () => {
  assert.deepEqual(
    matrixPriceTargets({
      types,
      days,
      mode: 'daily',
      selected: new Set(['a:2026-12-13', 'a:2026-12-15', 'b:2026-12-13']),
      values: {
        'a:2026-12-13': '123.4500',
        'a:2026-12-14': '999',
        'a:2026-12-15': '123.4500',
        'b:2026-12-13': '200',
      },
    }),
    [
      { roomTypeId: 'a', start: '2026-12-13', end: '2026-12-14', price: '123.4500' },
      { roomTypeId: 'a', start: '2026-12-15', end: '2026-12-16', price: '123.4500' },
      { roomTypeId: 'b', start: '2026-12-13', end: '2026-12-14', price: '200' },
    ],
  )
})

test('weekly pricing treats Sunday as ISO 7 and keeps blank/unselected days and inactive rooms unchanged', () => {
  assert.equal(matrixWeekday('2026-12-13'), 7)
  assert.equal(matrixWeekday('2026-12-14'), 1)
  assert.deepEqual(
    matrixPriceTargets({
      types,
      days,
      mode: 'weekly',
      selected: new Set(['a:2026-12-13', 'a:2026-12-14', 'inactive:2026-12-13']),
      values: { 'a:7': '77.0001', 'a:2': '222', 'inactive:7': '8' },
    }),
    [{ roomTypeId: 'a', start: '2026-12-13', end: '2026-12-14', price: '77.0001' }],
  )
})

test('pricing rejects zero, negative, malformed, oversized and excess precision values before any save', () => {
  for (const value of ['0', '-1', 'NaN', '1e3', '1,000', '0.00001', '1000000000000000']) {
    assert.throws(() =>
      matrixPriceTargets({
        types,
        days,
        mode: 'daily',
        selected: new Set(['a:2026-12-13']),
        values: { 'a:2026-12-13': value },
      }),
    )
  }
  assert.throws(
    () =>
      matrixPriceTargets({
        types,
        days,
        mode: 'weekly',
        selected: new Set(['a:2026-12-14']),
        values: { 'a:7': '5' },
      }),
    /ít nhất một giá/,
  )
})
