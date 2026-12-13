import test from 'node:test'
import assert from 'node:assert/strict'
import { rateScheduleChanges, rateScheduleRangeError } from './rateSchedule.js'

test('calendar range supports 730 local dates including leap day and rejects rollover dates', () => {
  assert.equal(rateScheduleRangeError({ start: '2027-03-01', end: '2029-02-28' }, '2027-03-01'), '')
  for (const range of [
    { start: '2027-03-01', end: '2029-03-01' },
    { start: '2027-02-30', end: '2027-03-03' },
    { start: '2027-02-28', end: '2027-03-03' },
    { start: '2027-03-01', end: '2027-03-01' },
  ])
    assert.ok(rateScheduleRangeError(range, '2027-03-01'))
})

test('weekly prices are nightly values, Sunday is ISO 7 and exact decimal text survives preview', () => {
  const rows = ['2028-02-27', '2028-02-28', '2028-02-29'].map((date) => ({ date, price: '100' }))
  const result = rateScheduleChanges('weekly', {}, { 7: '987654321012.34', 1: '' }, rows)
  assert.deepEqual(result.prices, [{ weekday: 7, price: '987654321012.34' }])
  assert.deepEqual(result.targets, [{ ...rows[0], nextPrice: '987654321012.34' }])
  for (const price of ['0', '-1', '1e3', '1,25', '0.00001'])
    assert.throws(() => rateScheduleChanges('daily', { '2028-02-27': price }, {}, rows))
  assert.throws(() => rateScheduleChanges('weekly', {}, { 3: '100' }, rows))
  assert.deepEqual(
    rateScheduleChanges('daily', { '2028-02-27': '', '2028-02-28': '125' }, {}, rows).prices,
    [{ date: '2028-02-28', price: '125' }],
  )
})
