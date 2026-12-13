import test from 'node:test'
import assert from 'node:assert/strict'
import { withDraftDom } from '../../../shared/drafts/testDom.js'

test('CRUD starts with a button and opens a native popup that retains invalid input and blocks closing while saving', async () => {
  await withDraftDom(async ({ React, load, mount, click, input, act }) => {
    const { default: CrudPopup } = await load('/src/apps/pms/components/CrudPopup.jsx')
    let state
    function Host() {
      const [busy, setBusy] = React.useState(false)
      const [error, setError] = React.useState('')
      const [value, setValue] = React.useState('')
      state = { setBusy, setError }
      return React.createElement(
        CrudPopup,
        { title: 'Sửa danh mục', busy, error },
        React.createElement(
          'form',
          null,
          React.createElement('input', {
            value,
            onChange: (event) => setValue(event.target.value),
          }),
        ),
      )
    }
    const view = await mount(React.createElement(Host))
    const dialog = view.container.querySelector('dialog')
    assert.equal(dialog.hidden, true)
    assert.equal(dialog.open, false)
    await click(view.container.querySelector('[aria-haspopup=dialog]'))
    assert.equal(dialog.hidden, false)
    assert.equal(dialog.open, true)
    await input(dialog.querySelector('input'), 'Giữ bản nháp')
    await act(async () => {
      state.setError('Dữ liệu cần sửa')
      state.setBusy(true)
    })
    await click(dialog.querySelector('header button'))
    assert.equal(dialog.open, true)
    assert.equal(dialog.querySelector('input').value, 'Giữ bản nháp')
    assert.match(dialog.textContent, /Dữ liệu cần sửa/)
    await act(async () => state.setBusy(false))
    await click(dialog.querySelector('header button'))
    assert.equal(dialog.open, false)
  })
})
