import test from 'node:test'
import assert from 'node:assert/strict'
import { withDraftDom } from '../../../../shared/drafts/testDom.js'

test('Booking.com workflow blocks writes until confirmation and shows missing selling pairs', async () => {
  await withDraftDom(async ({ React, load, mount, click }) => {
    const { default: BookingWorkflow } = await load(
      '/src/apps/manager/channex/components/BookingWorkflow.jsx',
    )
    const actions = []
    const workflow = {
      state: 'PROPERTY_READY',
      environment: 'staging',
      propertyId: 'property-a',
      hotelId: '123',
      canSeed: false,
      channelActive: false,
      deliveryStatus: 'not_verified',
      seed: { accepted: 0, total: 24, failed: 0 },
      coverage: {
        complete: false,
        total: 1,
        missing: [{ roomId: '456', rateId: '789' }],
        invalid: [],
      },
    }
    const view = await mount(
      React.createElement(BookingWorkflow, {
        workflow,
        onAction: (action) => actions.push(action),
        onRefresh() {},
      }),
    )
    const buttons = [...view.container.querySelectorAll('button')]
    const confirm = buttons.find((button) => button.textContent.includes('Xác nhận Hotel ID'))
    const seed = buttons.find((button) => button.textContent.includes('Gửi ARI ban đầu'))
    assert.equal(confirm.disabled, true)
    assert.equal(seed.disabled, true)
    assert.match(view.container.textContent, /456/)
    assert.match(view.container.textContent, /789/)
    assert.match(view.container.textContent, /Chưa xác minh giao nhận tại OTA/)
    await click(view.container.querySelector('input[type=checkbox]'))
    assert.equal(confirm.disabled, false)
    await click(confirm)
    assert.deepEqual(actions, ['confirm_property'])
    assert.equal(seed.disabled, true)
    assert.equal(view.container.querySelector('a').href, 'https://staging.channex.io/channels')
  })
})

test('ARI seeding requires its own explicit confirmation and active channels only expose reconciliation', async () => {
  await withDraftDom(async ({ React, load, mount, click }) => {
    const { default: BookingWorkflow } = await load(
      '/src/apps/manager/channex/components/BookingWorkflow.jsx',
    )
    const actions = []
    const workflow = {
      state: 'INVENTORY_READY',
      environment: 'production',
      propertyId: 'p',
      hotelId: '123',
      canSeed: true,
      seed: { accepted: 0, total: 24 },
    }
    const view = await mount(
      React.createElement(BookingWorkflow, {
        workflow,
        onAction: (action) => actions.push(action),
        onRefresh() {},
      }),
    )
    const button = [...view.container.querySelectorAll('button')].find((entry) =>
      entry.textContent.includes('Gửi ARI ban đầu'),
    )
    assert.equal(button.disabled, true)
    await click(view.container.querySelectorAll('input[type=checkbox]')[1])
    assert.equal(button.disabled, false)
    await click(button)
    assert.deepEqual(actions, ['seed_ari'])
    assert.equal(button.disabled, true)
    await view.unmount()
    const active = await mount(
      React.createElement(BookingWorkflow, {
        workflow: {
          ...workflow,
          propertyConfirmed: true,
          channelActive: true,
          state: 'RECONCILING',
          importJobId: 'job',
          importStatus: 'succeeded',
        },
        onAction() {},
        onRefresh() {},
      }),
    )
    assert.equal(active.container.querySelector('input'), null)
    assert.match(active.container.textContent, /Đã được chấp nhận · cần đối soát/)
    assert.match(active.container.textContent, /Chưa xác minh giao nhận tại OTA/)
    assert.equal(active.container.querySelector('a').href, 'https://app.channex.io/channels')
  })
})

test('lifecycle fails closed when Booking.com readiness has no local workflow', async () => {
  await withDraftDom(async ({ React, load, mount }) => {
    const { PmsContext } = await load('/src/apps/pms/data/usePms.js')
    const { default: ChannelLifecycle } = await load(
      '/src/apps/manager/channex/components/ChannelLifecycle.jsx',
    )
    const channel = { id: 'channel', code: 'BookingCom', editable: true, revision: 'revision' }
    const operations = {
      getChannexChannel: async () => ({ channel }),
      actionChannexChannel: async () => ({ ready: true, issues: [] }),
    }
    const view = await mount(
      React.createElement(
        PmsContext.Provider,
        { value: operations },
        React.createElement(ChannelLifecycle, {
          account: { id: 'hotel' },
          property: { id: 'property' },
          item: channel,
          action: 'activate',
          onClose() {},
          onSaved() {},
          onReload() {},
        }),
      ),
    )
    assert.equal(view.container.querySelector('button[type=submit]').disabled, true)
    assert.match(view.container.textContent, /ghi đè/)
    assert.match(view.container.textContent, /Chưa tải được workflow/)
  })
})
