import test from 'node:test'
import assert from 'node:assert/strict'
import { MemoryRouter } from 'react-router-dom'
import { withDraftDom } from '../../../shared/drafts/testDom.js'
import { addDays } from '../data/model.js'

async function fixture(check, independent = false) {
  await withDraftDom(async (tools) => {
    const { React, load, mount } = tools
    const { PmsContext } = await load('/src/apps/pms/data/usePms.js')
    const { default: Matrix } = await load('/src/apps/pms/rates-inventory/pages/MatrixRate.jsx')
    const previews = [],
      saves = [],
      control = {},
      state = { save: async () => ({ savedCells: 1 }) }
    const pms = {
      tenantId: 'hotel-a',
      user: { id: 'owner', globalRole: 'USER' },
      authGeneration: 1,
      settings: { currency: 'VND', timezone: 'Asia/Ho_Chi_Minh' },
      roomTypes: [
        { id: 'a', name: 'Alpha', price: '100', active: true },
        { id: 'b', name: 'Beta', price: '200', active: true },
      ],
      access: () => ({ allowed: true }),
      requestTenant: async (path, options) => {
        if (path === '/channels') return { connection: null, mappings: [] }
        if (path === '/rates/bulk/preview') {
          assert.equal(options.method, 'POST')
          assert.equal(options.readOnly, true)
          previews.push(options.body)
          const input = options.body
          const cells =
            input.cells ||
            input.targetIds.flatMap((roomTypeId) => {
              const dates = new Set()
              for (const range of input.ranges)
                for (let date = range.start; date < range.end; date = addDays(date, 1))
                  dates.add(date)
              return [...dates].map((date) => ({ roomTypeId, date }))
            })
          return {
            revision: 'mock-revision',
            currency: 'VND',
            changes: cells.map((cell) => ({
              ...cell,
              roomTypeName: cell.roomTypeId,
              price: '100.0000',
              nextPrice: input.adjustment.value,
              stopSell: true,
            })),
          }
        }
        assert.ok(path.startsWith('/rates?') || path.startsWith('/availability?'), path)
        return {
          rates: [],
          availability: [],
          ratePlans: independent
            ? [
                {
                  id: 'booking-a',
                  roomTypeId: 'a',
                  name: 'Rate Booking',
                  channel: 'Booking.com',
                  price: '150',
                  active: true,
                },
                {
                  id: 'agoda-a',
                  roomTypeId: 'a',
                  name: 'Rate Agoda',
                  channel: 'Agoda',
                  price: '200',
                  active: true,
                },
                {
                  id: 'booking-b',
                  roomTypeId: 'b',
                  name: 'Rate Booking',
                  channel: 'Booking.com',
                  price: '350',
                  active: true,
                },
              ]
            : [],
        }
      },
      saveRateBulk: async (body) => {
        saves.push(body)
        return state.save(body)
      },
      saveRate: async () => {
        throw new Error('Price popup must use atomic bulk save')
      },
    }
    function Host() {
      const [value, setValue] = React.useState(pms)
      React.useEffect(() => {
        control.change = (patch) => setValue((previous) => ({ ...previous, ...patch }))
      }, [])
      return React.createElement(
        PmsContext.Provider,
        { value },
        React.createElement(
          MemoryRouter,
          { initialEntries: ['/id/matrix-rate?rateStart=2026-12-13&rateEnd=2026-12-16'] },
          React.createElement(Matrix),
        ),
      )
    }
    const view = await mount(React.createElement(Host))
    const button = (text) =>
      [...view.container.querySelectorAll('button')].find(
        (node) => node.textContent.trim() === text,
      )
    const submit = () =>
      tools.act(async () =>
        view.container
          .querySelector('[role=dialog] form')
          .dispatchEvent(new tools.window.Event('submit', { bubbles: true, cancelable: true })),
      )
    await check({ ...tools, ...view, button, submit, previews, saves, control, state })
  })
}

test('matrix groups channel plans under one inventory row and quick entry targets only the chosen plan', async () => {
  await fixture(async ({ container, click, input, button, submit, previews }) => {
    assert.equal(container.querySelectorAll('.rates-room-row').length, 2)
    assert.equal(container.querySelectorAll('.rates-price-row').length, 5)
    const agoda = [...container.querySelectorAll('.rates-row-select')].find((row) =>
      row.textContent.includes('Rate Agoda'),
    )
    await click(agoda)
    await click(button('Thiết lập rate plan'))
    assert.equal(container.querySelector('[aria-label="Loại phòng nhập nhanh"]').value, 'a')
    assert.equal(container.querySelector('[aria-label="Gói giá nhập nhanh"]').value, 'agoda-a')
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '250')
    await submit()
    assert.deepEqual(previews[0].targetIds, ['agoda-a'])
    assert.ok(previews[0].cells.every((cell) => cell.roomTypeId === 'agoda-a'))
  }, true)
})

test('client rate-plan button opens quick entry without selecting cells and confirms exact prices atomically', async () => {
  await fixture(async ({ container, click, input, button, submit, previews, saves }) => {
    await click(button('Thiết lập rate plan'))
    assert.ok(container.querySelector('[aria-label="Nhập nhanh giá và rate plan"]'))
    assert.ok(container.querySelector('[aria-label="Gói giá nhập nhanh"]'))
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '123.4500')
    await submit()
    assert.equal(saves.length, 0)
    assert.equal(previews[0].cells, null)
    assert.deepEqual(previews[0].targetIds, ['a', 'b'])
    assert.deepEqual(previews[0].adjustment, {
      operation: 'set',
      unit: 'amount',
      value: '123.4500',
    })
    assert.equal(previews[0].ranges[0].end, '2026-12-16')
    assert.match(
      container.querySelector('[aria-label="Xem trước giá ma trận"]').textContent,
      /Đang dừng bán/,
    )
    await click(button('Xác nhận lưu giá'))
    assert.equal(saves.length, 1)
    assert.deepEqual(saves[0], { input: previews[0], revision: 'mock-revision', confirm: true })
    assert.equal(container.querySelector('[role=dialog]'), null)
  })
})

test('quick entry preserves disjoint selected cells and Sunday filtering never expands the selection', async () => {
  await fixture(async ({ container, click, input, button, submit, previews }) => {
    const cells = container.querySelectorAll('.rates-cell')
    await click(cells[0])
    await click(cells[2])
    await click(button('Thiết lập rate plan'))
    for (const checkbox of container.querySelectorAll('.matrix-quick-weekdays input'))
      if (!checkbox.getAttribute('aria-label').startsWith('Chủ nhật')) await click(checkbox)
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '150')
    await submit()
    assert.deepEqual(previews[0].cells, [{ roomTypeId: 'a', date: '2026-12-13' }])
    assert.deepEqual(previews[0].ranges[0].weekdays, [7])
  })
})

test('advanced entry supports percent adjustment, multiple date ranges and room/plan checkboxes', async () => {
  await fixture(async ({ container, click, input, button, submit, previews }) => {
    await click(button('Thiết lập rate plan'))
    await click(button('Nâng cao'))
    assert.ok(container.querySelector('.matrix-quick-dialog.is-advanced'))
    await input(container.querySelector('[aria-label="Cách điều chỉnh"]'), 'increase')
    await input(container.querySelector('[aria-label="Đơn vị điều chỉnh"]'), 'percent')
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '12.5000')
    await click(button('Thêm ngày'))
    await input(container.querySelector('[aria-label="Từ ngày 2"]'), '20/12/2026')
    await input(container.querySelector('[aria-label="Đến ngày 2 (bao gồm)"]'), '20/12/2026')
    await click(container.querySelectorAll('.matrix-quick-plan-child input')[1])
    await submit()
    assert.deepEqual(previews[0].targetIds, ['a'])
    assert.equal(previews[0].ranges.length, 2)
    assert.equal(previews[0].ranges[1].start, '2026-12-20')
    assert.equal(
      previews[0].ranges[1].end,
      '2026-12-21',
      'inclusive date field becomes exclusive API end',
    )
    assert.deepEqual(previews[0].adjustment, {
      operation: 'increase',
      unit: 'percent',
      value: '12.5000',
    })
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '15')
    assert.equal(container.querySelector('[aria-label="Xem trước giá ma trận"]'), null)
  })
})

test('invalid dates, zero values and no weekdays never request preview or save', async () => {
  await fixture(async ({ container, click, input, button, submit, previews, saves }) => {
    await click(button('Thiết lập rate plan'))
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '0')
    await submit()
    assert.ok(container.querySelector('[role=alert]'))
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '150')
    await input(container.querySelector('[aria-label="Từ ngày 1"]'), '31/02/2026')
    await submit()
    assert.equal(previews.length, 0)
    await input(container.querySelector('[aria-label="Từ ngày 1"]'), '13/12/2026')
    for (const checkbox of container.querySelectorAll('.matrix-quick-weekdays input'))
      await click(checkbox)
    await submit()
    assert.equal(previews.length, 0)
    assert.equal(saves.length, 0)
  })
})

test('a failed save invalidates the revision and requires a new explicit preview', async () => {
  await fixture(async ({ container, click, input, button, submit, previews, saves, state }) => {
    await click(button('Thiết lập rate plan'))
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '150')
    await submit()
    state.save = async () => {
      throw new Error('Giá đã thay đổi')
    }
    await click(button('Xác nhận lưu giá'))
    assert.equal(saves.length, 1)
    assert.match(container.querySelector('[role=alert]').textContent, /xem trước lại/)
    assert.equal(button('Xác nhận lưu giá'), undefined)
    await submit()
    assert.equal(previews.length, 2)
    assert.equal(saves.length, 1)
  })
})

test('currency and role changes close the client pricing popup without an extra write', async () => {
  await fixture(async ({ container, click, input, button, submit, control, act, saves }) => {
    await click(button('Thiết lập rate plan'))
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '150')
    await submit()
    await act(async () => control.change({ settings: { currency: 'USD', timezone: 'UTC' } }))
    assert.equal(container.querySelector('[role=dialog]'), null)
    await act(async () => control.change({ access: () => ({ allowed: false }) }))
    assert.equal(button('Thiết lập rate plan'), undefined)
    assert.equal(saves.length, 0)
  })
})

test('plan pricing survives a workspace refresh during save and closes once the atomic save completes', async () => {
  await fixture(async ({ container, click, input, button, submit, control, act, state, saves }) => {
    await click(button('Thiết lập rate plan'))
    await input(container.querySelector('[aria-label="Giá trị điều chỉnh"]'), '250')
    await submit()
    state.save = async () => {
      await act(async () => control.change({ workspaceRevision: 2 }))
      return { savedCells: 15 }
    }
    await click(button('Xác nhận lưu giá'))
    assert.equal(saves.length, 1)
    assert.equal(container.querySelector('[role=dialog]'), null)
    assert.match(container.textContent, /Đã lưu 15 ô giá/)
  }, true)
})
