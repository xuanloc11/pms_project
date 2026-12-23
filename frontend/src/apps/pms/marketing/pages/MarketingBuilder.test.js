import assert from 'node:assert/strict'
import test from 'node:test'
import { JSDOM } from 'jsdom'
import { createServer } from 'vite'
import react from '@vitejs/plugin-react'

function documentFixture(name = 'Hotel A') {
  return {
    schemaVersion: 1,
    locale: 'vi',
    slug: 'gioi-thieu',
    seo: { title: name, description: 'Confirmed description' },
    brand: { name, theme: 'calm-blue' },
    cta: { label: 'Liên hệ', url: 'tel:+84901234567' },
    sections: [
      {
        id: 'hero-main',
        type: 'hero',
        heading: name,
        body: 'Welcome',
        imageUrl: '',
        imageAlt: '',
        visible: true,
      },
    ],
  }
}

async function withBuilder(callback) {
  const dom = new JSDOM('<!doctype html><html><body><div id="test-root"></div></body></html>', {
    url: 'http://localhost/id/marketing/pages/page-a/edit',
  })
  const globals = {
    window: dom.window,
    document: dom.window.document,
    HTMLElement: dom.window.HTMLElement,
    FileReader: dom.window.FileReader,
    navigator: dom.window.navigator,
    IS_REACT_ACT_ENVIRONMENT: true,
  }
  const previous = new Map(
    Object.keys(globals).map((key) => [key, Object.getOwnPropertyDescriptor(globalThis, key)]),
  )
  for (const [key, value] of Object.entries(globals))
    Object.defineProperty(globalThis, key, { configurable: true, writable: true, value })
  let server, root
  try {
    server = await createServer({
      configFile: false,
      plugins: [react()],
      server: { middlewareMode: true, watch: null },
      appType: 'custom',
    })
    const React = await import('react')
    const { createRoot } = await import('react-dom/client')
    const { MemoryRouter, Routes, Route } = await import('react-router-dom')
    const { PmsContext } = await server.ssrLoadModule('/src/apps/pms/data/usePms.js')
    const { default: Builder } = await server.ssrLoadModule(
      '/src/apps/pms/marketing/pages/MarketingBuilder.jsx',
    )
    const container = dom.window.document.getElementById('test-root')
    root = createRoot(container)
    const render = async (value) =>
      React.act(async () => {
        root.render(
          React.createElement(
            PmsContext.Provider,
            { value },
            React.createElement(
              MemoryRouter,
              { initialEntries: ['/id/marketing/pages/page-a/edit'] },
              React.createElement(
                Routes,
                null,
                React.createElement(Route, {
                  path: '/id/marketing/pages/:pageId/edit',
                  element: React.createElement(Builder),
                }),
              ),
            ),
          ),
        )
      })
    const settle = () =>
      React.act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 15))
      })
    const click = async (button) => {
      assert.ok(button)
      await React.act(async () => button.click())
      await settle()
    }
    await callback({ container, render, settle, click })
  } finally {
    if (root) {
      const { act } = await import('react')
      await act(async () => root.unmount())
    }
    if (server) await server.close()
    dom.window.close()
    for (const [key, descriptor] of previous) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor)
      else delete globalThis[key]
    }
  }
}

test('builder requires checklist approval before publication and sends the approved snapshot', async () => {
  await withBuilder(async ({ container, render, settle, click }) => {
    const calls = []
    let page = {
      id: 'page-a',
      name: 'Trang của Hotel A',
      version: 2,
      revisionNumber: 1,
      workingRevisionId: 'rev-a',
      publishedReleaseId: null,
      publishedUrl: null,
      review: null,
      document: documentFixture(),
    }
    const request = async (path, options = {}) => {
      calls.push({ path, ...options })
      if (path === '/pages/page-a') return structuredClone(page)
      if (path === '/templates')
        return {
          templates: [{ id: 'hotel', name: 'Giới thiệu', prompt: 'Write using confirmed facts' }],
          aiAvailable: false,
        }
      if (path.endsWith('/preview')) return { html: '<h1>Hotel A</h1>' }
      if (path.endsWith('/review-requests'))
        return {
          artifactId: 'artifact-a',
          manifestHash: 'hash-a',
          html: '<h1>Hotel A approved snapshot</h1>',
          publicPath: '/p/hotel-a/gioi-thieu',
        }
      if (path.endsWith('/reviews')) {
        page = {
          ...page,
          version: 3,
          review: {
            id: 'approval-a',
            decision: 'approved',
            artifactId: 'artifact-a',
            manifestHash: 'hash-a',
          },
        }
        return structuredClone(page)
      }
      if (path.endsWith('/publish')) {
        page = {
          ...page,
          version: 4,
          publishedReleaseId: 'release-a',
          publishedRevisionId: 'rev-a',
          publishedUrl: '/p/hotel-a/gioi-thieu',
        }
        return structuredClone(page)
      }
      throw new Error('Unexpected request: ' + path)
    }
    await render({
      marketingRequest: request,
      tenantId: 'hotel-a',
      tenant: { name: 'Hotel A' },
      authGeneration: 1,
    })
    await settle()
    const button = (text) =>
      [...container.querySelectorAll('button')].find((item) => item.textContent === text)
    assert.equal(button('Tạo toàn trang').disabled, true)
    await click(button('Xem trước & duyệt'))
    assert.equal(button('Xuất bản v1').disabled, true)
    assert.match(container.querySelector('iframe').getAttribute('srcdoc'), /approved snapshot/)
    for (const check of container.querySelectorAll('.mk-checklist input')) await click(check)
    await click(button('Duyệt v1'))
    assert.equal(button('Xuất bản v1').disabled, false)
    await click(button('Xuất bản v1'))
    const publication = calls.find((call) => call.path.endsWith('/publish'))
    assert.equal(publication.body.approvalId, 'approval-a')
    assert.equal(publication.body.manifestHash, 'hash-a')
    assert.ok(publication.intent)
    assert.match(container.textContent, /Đã xuất bản phiên bản v1/)
  })
})

test('switching tenant discards pending view results from the previous hotel', async () => {
  await withBuilder(async ({ container, render, settle }) => {
    let finishOld
    const oldRequest = (path) =>
      path === '/templates'
        ? Promise.resolve({ templates: [], aiAvailable: false })
        : new Promise((resolve) => {
            finishOld = resolve
          })
    const newPage = {
      id: 'page-a',
      name: 'Trang Hotel B',
      version: 2,
      revisionNumber: 1,
      workingRevisionId: 'rev-b',
      publishedReleaseId: null,
      document: documentFixture('Hotel B'),
    }
    const nextRequest = async (path) =>
      path === '/templates'
        ? { templates: [], aiAvailable: false }
        : path.endsWith('/preview')
          ? { html: '<h1>Hotel B</h1>' }
          : newPage
    await render({
      marketingRequest: oldRequest,
      tenantId: 'hotel-a',
      tenant: { name: 'Hotel A' },
      authGeneration: 1,
    })
    await settle()
    assert.equal(typeof finishOld, 'function')
    await render({
      marketingRequest: nextRequest,
      tenantId: 'hotel-b',
      tenant: { name: 'Hotel B' },
      authGeneration: 1,
    })
    await settle()
    finishOld({ ...newPage, name: 'Private Hotel A content', document: documentFixture('Hotel A') })
    await settle()
    assert.match(container.textContent, /Trang Hotel B/)
    assert.doesNotMatch(container.textContent, /Private Hotel A content/)
  })
})

test('editing the hotel page updates navigation and saves inline changes in display order', async () => {
  await withBuilder(async ({ container, render, settle, click }) => {
    const { act } = await import('react')
    const draft = documentFixture()
    draft.sections.push({
      ...draft.sections[0],
      type: 'contact',
      heading: 'Liên hệ',
      id: 'contact-main',
    })
    draft.sections[0].imageUrl =
      '/api/tenants/hotel-a/marketing/assets/12345678-1234-1234-1234-123456789012'
    draft.sections[0].imageAlt = 'Bể bơi'
    let saved
    const page = { name: 'Hotel', version: 1, workingRevisionId: 'draft', document: draft }
    const marketingRequest = async (path, options) => {
      if (path.endsWith('/templates')) return { templates: [], aiAvailable: false }
      if (path.endsWith('/preview'))
        return { html: '<section id="hero-main"><img src="data:image/jpeg;base64,AA=="></section>' }
      if (path.endsWith('/revisions')) {
        saved = options.body.document
        return { ...page, document: saved, revisionNumber: 2 }
      }
      return page
    }
    await render({ marketingRequest, tenantId: 'hotel-a', authGeneration: 1 })
    await settle()
    const find = (selector) => container.querySelector(selector)
    const edit = async (field, value) => {
      await act(async () => {
        Object.getOwnPropertyDescriptor(Object.getPrototypeOf(field), 'value').set.call(
          field,
          value,
        )
        field.dispatchEvent(
          new window.Event(field.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }),
        )
      })
    }
    await act(async () => {
      await new Promise((resolve) => setTimeout(resolve, 420))
    })
    assert.equal(find('.hotel-photo img')?.alt, 'Bể bơi')
    await edit(find('.hotel-insert select'), 'rooms')
    await edit(find('.hotel-section:nth-of-type(2) .hotel-heading textarea'), 'Phòng hướng biển')
    await edit(find('.hotel-section:nth-of-type(2) .hotel-body textarea'), 'Có ban công')
    await edit(find('.hotel-brand textarea'), 'Khách sạn A')
    await edit(find('.hotel-cta textarea'), 'Đặt ngay')
    assert.equal(find('.hotel-header nav button').textContent, 'Phòng hướng biển')
    assert.equal(find('.hotel-footer').textContent, 'Khách sạn A')
    assert.equal(find('.hotel-section:last-of-type .hotel-cta textarea').value, 'Đặt ngay')
    await click(find('[aria-label="Ẩn Hạng phòng"]'))
    assert.equal(find('.hotel-header nav button').textContent, 'Liên hệ')
    await click(find('[aria-label="Hiện Hạng phòng"]'))
    await click(
      [...container.querySelectorAll('button')].find((node) => node.textContent === 'Lưu nháp'),
    )
    assert.deepEqual(
      saved.sections.map((item) => item.type),
      ['hero', 'rooms', 'contact'],
    )
    assert.equal(saved.sections[1].body, 'Có ban công')
    assert.equal(saved.cta.label, 'Đặt ngay')
    assert.equal(saved.brand.name, 'Khách sạn A')
  })
})

test('autosave keeps typing during an in-flight revision and undo survives saving', async () => {
  await withBuilder(async ({ container, render, settle, click }) => {
    const { act } = await import('react')
    const writes = []
    let finish
    const page = {
      name: 'Hotel A',
      version: 1,
      revisionNumber: 1,
      workingRevisionId: 'r1',
      document: documentFixture(),
    }
    const marketingRequest = async (path, options) => {
      if (path.endsWith('/templates')) return { templates: [], aiAvailable: false }
      if (path.endsWith('/preview')) return { html: '<h1>Hotel</h1>' }
      if (path.endsWith('/revisions')) {
        writes.push(options.body)
        if (writes.length === 1)
          await new Promise((resolve) => {
            finish = resolve
          })
        return {
          ...page,
          document: options.body.document,
          version: writes.length + 1,
          revisionNumber: writes.length + 1,
          workingRevisionId: 'r' + (writes.length + 1),
        }
      }
      return page
    }
    await render({ marketingRequest, tenantId: 'hotel-a', authGeneration: 1 })
    await settle()
    const field = container.querySelector('.hotel-heading textarea')
    const type = (value) =>
      act(async () => {
        Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set.call(
          field,
          value,
        )
        field.dispatchEvent(new window.Event('input', { bubbles: true }))
      })
    const idle = () =>
      act(async () => {
        await new Promise((resolve) => setTimeout(resolve, 2150))
      })
    await type('An Nhiên')
    await idle()
    assert.equal(writes.length, 1)
    assert.equal(field.disabled, false)
    await type('An Nhiên Resort')
    await act(async () => finish())
    assert.equal(field.value, 'An Nhiên Resort')
    await idle()
    assert.equal(writes.length, 2)
    assert.equal(writes[1].baseRevisionId, 'r2')
    assert.equal(writes[1].expectedVersion, 2)
    assert.equal(writes[1].document.sections[0].heading, 'An Nhiên Resort')
    const button = (label) =>
      Array.from(container.querySelectorAll('.mk-device-buttons button')).find(
        (el) => el.textContent.trim() === label,
      )
    await click(button('Hoàn tác'))
    assert.equal(field.value, 'An Nhiên')
    await click(button('Làm lại'))
    assert.equal(field.value, 'An Nhiên Resort')
  })
})

test('card layouts, uploads, ordering, removal and undo persist as paired draft fields', async () => {
  await withBuilder(async ({ container, render, settle, click }) => {
    const { act } = await import('react')
    const draft = documentFixture()
    draft.sections.push({
      ...draft.sections[0],
      id: 'amenities-main',
      type: 'amenities',
      heading: 'Tiện ích',
    })
    let page = {
      name: 'Hotel A',
      version: 1,
      revisionNumber: 1,
      workingRevisionId: 'r1',
      document: draft,
    }
    const marketingRequest = async (path, options) => {
      if (path === '/templates') return { templates: [], aiAvailable: false }
      if (path.endsWith('/preview')) return { html: '' }
      if (path === '/assets') return { url: '/assets/card.jpg' }
      if (path.endsWith('/revisions')) {
        page = {
          ...page,
          document: options.body.document,
          version: page.version + 1,
          revisionNumber: page.revisionNumber + 1,
          workingRevisionId: 'r' + (page.version + 1),
        }
      }
      return page
    }
    await render({ marketingRequest, tenantId: 'hotel-a', authGeneration: 1 })
    await settle()
    const button = (label) =>
      Array.from(container.querySelectorAll('button')).find(
        (el) => el.getAttribute('aria-label') === label || el.textContent.trim() === label,
      )
    const save = async () => {
      await click(button('Lưu nháp'))
      return page.document.sections[1]
    }
    assert.equal(container.querySelector('.hotel-hero [aria-label^="Chia cột"]'), null)
    await click(button('Chia cột · Tiện ích'))
    const initial = await save()
    assert.deepEqual(initial.itemLayout, { style: 'grid', columns: 3 })
    assert.equal(initial.items.length, 3)
    for (const card of initial.items) {
      assert.match(card.id, /^item-[a-z0-9]+$/)
      assert.deepEqual(card, { id: card.id, heading: '', body: '', imageUrl: '', imageAlt: '' })
    }
    await click(button('Cột'))
    await click(button('2'))
    for (let i = 3; i < 12; i++) await click(button('Thêm thẻ'))
    assert.equal(button('Thêm thẻ').disabled, true)
    const full = await save()
    assert.deepEqual(full.itemLayout, { style: 'columns', columns: 2 })
    assert.equal(new Set(full.items.map((card) => card.id)).size, 12)
    await click(button('Đưa thẻ 1 sang phải · Tiện ích'))
    await click(button('Xóa thẻ 3 · Tiện ích'))
    const input = container.querySelector('[aria-label="Ảnh thẻ 2 · Tiện ích"]')
    Object.defineProperty(input, 'files', {
      value: [new window.File(['test'], 'card.png', { type: 'image/png' })],
    })
    await act(async () => {
      input.dispatchEvent(new window.Event('change', { bubbles: true }))
      await new Promise((resolve) => setTimeout(resolve, 40))
    })
    const edited = await save()
    assert.equal(edited.imageUrl, '')
    assert.deepEqual(edited.items, [
      full.items[1],
      { ...full.items[0], imageUrl: '/assets/card.jpg' },
      ...full.items.slice(3),
    ])
    await click(button('Bỏ chia cột'))
    await click(button('Xóa tất cả thẻ'))
    const cleared = await save()
    assert.equal('items' in cleared, false)
    assert.equal('itemLayout' in cleared, false)
    await click(button('Hoàn tác'))
    assert.deepEqual(await save(), edited)
  })
})
