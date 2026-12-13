import test from 'node:test'
import assert from 'node:assert/strict'
import { MemoryRouter, useLocation } from 'react-router-dom'
import { withDraftDom } from '../../../../shared/drafts/testDom.js'

function fixture() {
  return {
    tenantId: 'hotel',
    tenant: { name: 'Hotel demo' },
    user: { id: 'owner', globalRole: 'USER' },
    settings: { timezone: 'Asia/Ho_Chi_Minh', currency: 'VND' },
    access: () => ({ allowed: true }),
    requestTenant: async (path, options) => {
      assert.equal(options?.method, undefined, 'navigation must not write to the API')
      assert.equal(path, '/channels')
      return {
        connection: null,
        roomTypes: [],
        mappings: [],
        jobs: [],
        credentialStorageAvailable: true,
      }
    },
  }
}

test('hotel setup uses separate steps, preserves settings URL and gates writes for read-only users', async () => {
  await withDraftDom(async ({ React, load, mount, click }) => {
    const { default: Workspace } = await load(
      '/src/apps/pms/channel-manager/pages/IntegrationWorkspace.jsx',
    )
    function Location() {
      return React.createElement('output', { id: 'location' }, useLocation().search)
    }
    const pms = fixture()
    pms.access = () => ({ allowed: false, reason: 'role', message: 'Chỉ xem thiết lập.' })
    const view = await mount(
      React.createElement(
        MemoryRouter,
        { initialEntries: ['/id/settings?section=channels&keep=1'] },
        React.createElement(Workspace, { pms, embedded: true }),
        React.createElement(Location),
      ),
    )
    const nav = view.container.querySelector('.ota-hub-navigation')
    assert.equal(nav.querySelectorAll('button').length, 6)
    assert.match(view.container.textContent, /Chỉ xem thiết lập/)
    assert.match(view.container.textContent, /Channex chấp nhận dữ liệu chưa xác nhận OTA đã nhận/)
    assert.equal(
      view.container.querySelector('.ota-hub-footer button'),
      null,
      'advanced tools remain Manager-only',
    )
    await click(
      [...nav.querySelectorAll('button')].find((el) => el.textContent.includes('Kết nối')),
    )
    assert.ok(view.container.querySelector('#ota-connection-title'))
    assert.equal(view.container.querySelector('#ota-mapping-title'), null)
    assert.equal(view.container.querySelector('#ota-sync-title'), null)
    assert.equal(view.container.querySelector('[aria-controls="ota-connection-form"]'), null)
    assert.match(
      view.container.querySelector('#location').textContent,
      /section=channels&keep=1&tab=connection/,
    )
    await click(
      [...nav.querySelectorAll('button')].find((el) => el.textContent.includes('Phòng & giá')),
    )
    assert.ok(view.container.querySelector('#ota-mapping-title'))
    assert.equal(view.container.querySelector('#ota-connection-title'), null)
    assert.equal(view.container.querySelector('#ota-sync-title'), null)
    await click(
      [...nav.querySelectorAll('button')].find((el) => el.textContent.includes('Đối soát')),
    )
    assert.ok(view.container.querySelector('#ota-sync-title'))
    assert.equal(view.container.querySelector('#ota-mapping-title'), null)
  })
})

test('connection save keeps confirmation visible after the shared snapshot refresh', async () => {
  await withDraftDom(async ({ React, load, mount, click, input }) => {
    const { default: Workspace } = await load(
      '/src/apps/pms/channel-manager/pages/IntegrationWorkspace.jsx',
    )
    const pms = fixture()
    const read = pms.requestTenant
    let writes = 0,
      snapshots = 0
    pms.requestTenant = async (path, options) => {
      if (path === '/channels/config') {
        writes++
        assert.equal(options.method, 'PUT')
        return {}
      }
      snapshots++
      return read(path, options)
    }
    const view = await mount(
      React.createElement(
        MemoryRouter,
        { initialEntries: ['/id/settings?section=channels&tab=connection'] },
        React.createElement(Workspace, { pms, embedded: true }),
      ),
    )
    await click(view.container.querySelector('[aria-controls="ota-connection-form"]'))
    await input(
      view.container.querySelector(
        '#ota-connection-form input[placeholder="xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"]',
      ),
      'property-demo',
    )
    await input(view.container.querySelector('#ota-api-key'), 'mock-api-key')
    await click(view.container.querySelector('#ota-connection-form button[type="submit"]'))
    assert.equal(writes, 1)
    assert.equal(snapshots, 2)
    assert.match(view.container.textContent, /Đã lưu cấu hình Channex/)
    assert.equal(view.container.querySelector('#ota-connection-form'), null)
  })
})

test('Airbnb return parameters open the OTA channel page even when another setup step was selected', async () => {
  await withDraftDom(async ({ React, load, mount }) => {
    const { default: Workspace } = await load(
      '/src/apps/pms/channel-manager/pages/IntegrationWorkspace.jsx',
    )
    const view = await mount(
      React.createElement(
        MemoryRouter,
        { initialEntries: ['/id/settings?section=channels&tab=mapping&success=false'] },
        React.createElement(Workspace, { pms: fixture(), embedded: true }),
      ),
    )
    assert.match(
      view.container.querySelector('.ota-hub-navigation [aria-current="page"]').textContent,
      /Kênh OTA/,
    )
    assert.ok(view.container.querySelector('.client-channels'))
    assert.equal(view.container.querySelector('#ota-mapping-title'), null)
  })
})
