import test from 'node:test'
import assert from 'node:assert/strict'
import { MemoryRouter } from 'react-router-dom'
import { withDraftDom } from '../../../../shared/drafts/testDom.js'
import { addDays, today } from '../../../pms/data/model.js'

const account = { id: 'hotel:hotel-a', environment: 'staging' }
const property = { id: 'property', name: 'Hotel A', timezone: 'Asia/Ho_Chi_Minh', currency: 'USD' }
const plan = {
  id: 'plan',
  name: 'Standard',
  editable: true,
  supported: true,
  pricingEditable: true,
}

function pricingApi(writes, fail = false) {
  return async (path, options) => {
    if (options?.method === 'PUT') {
      writes.push(options.body)
      if (fail) throw new Error('Giá đã thay đổi.')
      return {
        savedDays: options.body.prices.length,
        syncStatus: 'pending',
        otaDeliveryVerified: false,
      }
    }
    const params = new URL(path, 'http://localhost').searchParams
    const prices = []
    for (let date = params.get('start'); date < params.get('end'); date = addDays(date, 1))
      prices.push({ date, price: '100.0000', stopSell: prices.length === 0, source: 'base' })
    return {
      prices,
      revision: 'revision-a',
      roomTypeName: 'Deluxe',
      currency: 'USD',
      timezone: property.timezone,
    }
  }
}

function button(container, text) {
  return [...container.querySelectorAll('button')].find((entry) => entry.textContent.includes(text))
}

test('PMS mappings keep linked plan identity without restoring the retired pricing shortcut', async () => {
  await withDraftDom(async ({ React, load, mount, click }) => {
    const { default: Workspace } = await load(
      '/src/apps/pms/channel-manager/pages/IntegrationWorkspace.jsx',
    )
    const reads = []
    const pms = {
      tenantId: 'hotel-a',
      user: { id: 'owner', globalRole: 'USER' },
      tenant: { name: property.name },
      settings: property,
      access: () => ({ allowed: true }),
      requestTenant: async (path, options) => {
        if (path === '/channels')
          return {
            connection: {
              propertyId: property.id,
              environment: 'staging',
              active: true,
              credentialsConfigured: true,
              verifiedAt: '2026-12-11T00:00:00Z',
            },
            roomTypes: [{ id: 'local', name: 'Deluxe' }],
            mappings: [
              {
                id: 'mapping',
                roomTypeId: 'local',
                channexRoomTypeId: 'room',
                channexRatePlanId: 'plan',
                active: true,
              },
            ],
            jobs: [],
          }
        if (path === '/channels/catalog')
          return {
            roomTypes: [{ id: 'room', name: 'Deluxe' }],
            ratePlans: [{ ...plan, roomTypeId: 'room' }],
          }
        reads.push(path)
        return pricingApi([])(path, options)
      },
    }
    const view = await mount(
      React.createElement(
        MemoryRouter,
        { initialEntries: ['/id/settings?section=channels'] },
        React.createElement(Workspace, { pms, embedded: true }),
      ),
    )
    await click(
      [...view.container.querySelectorAll('.ota-hub-navigation button')].find((node) =>
        node.textContent.includes('Phòng & giá'),
      ),
    )
    assert.equal(view.container.querySelector('[aria-label="Thiết lập giá gói Standard"]'), null)
    assert.match(view.container.textContent, /Standard/)
    assert.deepEqual(reads, [])
  })
})

test('daily edits preview first then send exact strings while preserving stop-sell', async () => {
  await withDraftDom(async ({ React, load, mount, click, input }) => {
    const { default: Editor } = await load(
      '/src/apps/manager/channex/components/RatePlanPricing.jsx',
    )
    const writes = [],
      saved = []
    const view = await mount(
      React.createElement(Editor, {
        account,
        property,
        plan,
        requestPricing: pricingApi(writes),
        onClose() {},
        onSaved: (text) => saved.push(text),
      }),
    )
    const first = today(property.timezone)
    await input(view.container.querySelector(`[aria-label="Giá ngày ${first}"]`), '123.4567')
    await click(button(view.container, 'Xem trước thay đổi'))
    assert.equal(writes.length, 0)
    assert.match(view.container.textContent, /Dừng bán/)
    await click(button(view.container, 'Lưu giá & xếp đồng bộ'))
    assert.deepEqual(writes[0].prices, [{ date: first, price: '123.4567' }])
    assert.equal(writes[0].mode, 'daily')
    assert.equal(writes[0].confirm, true)
    assert.equal(writes[0].propertyId, 'property')
    assert.ok(!Object.hasOwn(writes[0], 'stopSell'))
    assert.match(saved[0], /PMS/)
    assert.match(saved[0], /chưa xác minh giao nhận tại OTA/)
  })
})

test('weekly mode expands selected weekdays only and changing mode invalidates preview', async () => {
  await withDraftDom(async ({ React, load, mount, click, input }) => {
    const { default: Editor } = await load(
      '/src/apps/manager/channex/components/RatePlanPricing.jsx',
    )
    const writes = []
    const view = await mount(
      React.createElement(Editor, {
        account,
        property,
        plan,
        requestPricing: pricingApi(writes),
        onClose() {},
        onSaved() {},
      }),
    )
    await click(button(view.container, 'Theo tuần'))
    await input(view.container.querySelector('[aria-label="Giá Thứ Hai"]'), '150.25')
    await input(view.container.querySelector('[aria-label="Giá Chủ nhật"]'), '225')
    await click(button(view.container, 'Xem trước thay đổi'))
    assert.match(view.container.textContent, /không phải giá trọn gói 7 đêm/)
    assert.match(
      view.container.querySelector('[aria-label="Xem trước thay đổi giá"]').textContent,
      /2 ngày/,
    )
    await click(button(view.container, 'Theo ngày'))
    assert.equal(button(view.container, 'Lưu giá & xếp đồng bộ'), undefined)
    assert.equal(writes.length, 0)
    await click(button(view.container, 'Theo tuần'))
    await click(button(view.container, 'Xem trước thay đổi'))
    await click(button(view.container, 'Lưu giá & xếp đồng bộ'))
    assert.deepEqual(writes[0].prices, [
      { weekday: 1, price: '150.25' },
      { weekday: 7, price: '225' },
    ])
    assert.equal(writes[0].mode, 'weekly')
  })
})

test('zero prices never submit and a failed save requires reloading before another attempt', async () => {
  await withDraftDom(async ({ React, load, mount, click, input }) => {
    const { default: Editor } = await load(
      '/src/apps/manager/channex/components/RatePlanPricing.jsx',
    )
    const writes = []
    const view = await mount(
      React.createElement(Editor, {
        account,
        property,
        plan,
        requestPricing: pricingApi(writes, true),
        onClose() {},
        onSaved() {},
      }),
    )
    const field = view.container.querySelector(
      `[aria-label="Giá ngày ${today(property.timezone)}"]`,
    )
    await input(field, '0')
    await click(button(view.container, 'Xem trước thay đổi'))
    assert.ok(view.container.querySelector('[role=alert]'))
    assert.equal(writes.length, 0)
    await input(field, '150')
    await click(button(view.container, 'Xem trước thay đổi'))
    await click(button(view.container, 'Lưu giá & xếp đồng bộ'))
    assert.equal(writes.length, 1)
    assert.equal(button(view.container, 'Xem trước thay đổi').disabled, true)
    await click(button(view.container, 'Tải lại giá'))
    assert.equal(button(view.container, 'Xem trước thay đổi').disabled, false)
    assert.equal(writes.length, 1)
  })
})

test('Manager catalog keeps catalog controls without the client daily/weekly pricing popup', async () => {
  await withDraftDom(async ({ React, load, mount }) => {
    const { PmsContext } = await load('/src/apps/pms/data/usePms.js')
    const { CatalogView } = await load('/src/apps/manager/channex/components/PropertyViews.jsx')
    const reads = []
    const context = {
      getChannexCatalog: async () => ({
        property: { ...property, linkedHotel: { tenantId: 'selected-hotel' } },
        roomTypes: [],
        ratePlans: [plan, { ...plan, id: 'unmapped', name: 'Unmapped', pricingEditable: false }],
      }),
      requestManagedTenant: async (tenantId, path, options) => {
        reads.push(tenantId)
        return pricingApi([])(path, options)
      },
    }
    const view = await mount(
      React.createElement(
        PmsContext.Provider,
        { value: context },
        React.createElement(CatalogView, { account, property, canWrite: true }),
      ),
    )
    assert.equal(view.container.querySelector('[aria-label="Thiết lập giá gói Unmapped"]'), null)
    assert.equal(view.container.querySelector('[aria-label="Thiết lập giá gói Standard"]'), null)
    assert.deepEqual(reads, [])
  })
})

test('hotel mappings and readonly views do not reintroduce the retired price-plan shortcut', async () => {
  await withDraftDom(async ({ React, load, mount, click }) => {
    const { ChannelWorkspace } = await load('/src/apps/pms/channel-manager/pages/OTA.jsx')
    const reads = []
    const catalog = {
      roomTypes: [{ id: 'remote-room', name: 'Deluxe' }],
      ratePlans: [{ ...plan, roomTypeId: 'remote-room', currency: 'USD' }],
    }
    const query = {
      loading: false,
      refresh() {},
      data: {
        connection: {
          active: true,
          credentialsConfigured: true,
          environment: 'staging',
          propertyId: 'property',
          inventoryReconciledAt: '2026-12-11T00:00:00Z',
        },
        roomTypes: [{ id: 'local', name: 'Deluxe' }],
        mappings: [
          {
            id: 'mapping',
            roomTypeId: 'local',
            channexRoomTypeId: 'remote-room',
            channexRatePlanId: 'plan',
            active: true,
          },
        ],
        jobs: [],
      },
    }
    const pms = {
      tenantId: 'hotel-a',
      user: { id: 'owner', globalRole: 'USER' },
      tenant: { name: property.name },
      settings: property,
      access: () => ({ allowed: true }),
      requestTenant: async (path, options) => {
        if (path === '/channels/catalog') return catalog
        reads.push(path)
        return pricingApi([])(path, options)
      },
    }
    const view = await mount(
      React.createElement(
        MemoryRouter,
        null,
        React.createElement(ChannelWorkspace, { pms, query, section: 'mapping' }),
      ),
    )
    assert.equal(view.container.querySelector('[aria-label="Thiết lập giá gói Standard"]'), null)
    assert.match(view.container.textContent, /Standard/)
    assert.deepEqual(reads, [])
    await view.unmount()
    const managerView = await mount(
      React.createElement(
        MemoryRouter,
        null,
        React.createElement(ChannelWorkspace, { pms, query }),
      ),
    )
    assert.equal(
      managerView.container.querySelector('[aria-label="Thiết lập giá gói Standard"]'),
      null,
    )
    await managerView.unmount()
    const readonly = await mount(
      React.createElement(
        MemoryRouter,
        null,
        React.createElement(ChannelWorkspace, {
          pms: { ...pms, access: () => ({ allowed: false }) },
          query,
          section: 'mapping',
        }),
      ),
    )
    assert.equal(
      readonly.container.querySelector('[aria-label="Thiết lập giá gói Standard"]'),
      null,
    )
  })
})
