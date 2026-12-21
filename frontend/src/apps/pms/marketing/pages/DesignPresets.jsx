import { useState } from 'react'
import { Palette } from 'lucide-react'

const palettes = [
  ['calm-blue', 'Biển xanh', '#0967ac', '#edf5fc'],
  ['forest', 'Vườn xanh', '#256449', '#edf4ee'],
  ['sand', 'Cát ấm', '#80552b', '#faf3e7'],
]

export default function DesignPresets({ brand, busy, change }) {
  const patch = (values) => change({ brand: { ...brand, ...values } })
  return (
    <details className="mk-presets">
      <summary>
        <Palette size={16} /> Màu &amp; phông chữ
      </summary>
      <div className="mk-choices">
        {palettes.map(([theme, name, accent, soft]) => (
          <button
            key={theme}
            className="mk-button"
            type="button"
            disabled={busy}
            aria-pressed={theme === brand.theme && !brand.accentColor}
            onClick={() => patch({ theme, accentColor: '' })}
          >
            <span
              className="mk-palette"
              style={{ background: soft, borderLeft: '24px solid ' + accent }}
            />
            {name}
          </button>
        ))}
      </div>
      <label>
        Màu nút tùy chọn
        <input
          type="color"
          disabled={busy}
          value={brand.accentColor || palettes.find(([theme]) => theme === brand.theme)?.[2]}
          onChange={(e) => patch({ accentColor: e.target.value })}
        />
      </label>
      <div className="mk-choices">
        {Object.entries({ system: 'Tự nhiên', classic: 'Cổ điển', modern: 'Hiện đại' }).map(
          ([font, name]) => (
            <button
              key={font}
              type="button"
              className="mk-button"
              disabled={busy}
              aria-pressed={(brand.font || 'system') === font}
              onClick={() => patch({ font })}
            >
              <span data-font={font}>Aa</span>
              {name}
            </button>
          ),
        )}
      </div>
    </details>
  )
}

export function LayoutChoices({ item, patch, busy, choose, close }) {
  return (
    <div className="hotel-settings">
      <div className="mk-choices">
        {Object.entries({
          left: 'Ảnh trái',
          right: 'Ảnh phải',
          background: 'Ảnh nền',
          wide: 'Toàn chiều rộng',
        }).map(([layout, label]) => (
          <button
            key={layout}
            type="button"
            className="mk-button"
            disabled={busy}
            aria-pressed={(item.layout || 'right') === layout}
            onClick={() => patch({ layout })}
          >
            <svg width="56" height="34" viewBox="0 0 56 34" aria-hidden="true">
              <rect width="56" height="34" rx="4" fill="currentColor" opacity=".09" />
              <rect
                x={layout === 'right' ? 30 : 3}
                y="3"
                width={['wide', 'background'].includes(layout) ? 50 : 23}
                height={layout === 'wide' ? 16 : 28}
                rx="2"
                fill="currentColor"
                opacity=".38"
              />
              <path
                transform={
                  'translate(' +
                  (layout === 'left' ? 30 : 5) +
                  ' ' +
                  (layout === 'wide' ? 22 : 10) +
                  ')'
                }
                d="M0 0H19M0 5H15"
                stroke="currentColor"
                strokeWidth="2"
              />
            </svg>
            {label}
          </button>
        ))}
      </div>
      {!item.imageUrl && (
        <button type="button" className="mk-button" disabled={busy} onClick={choose}>
          Thêm ảnh để thấy bố cục
        </button>
      )}
      <button type="button" className="mk-button" onClick={close}>
        Xong
      </button>
    </div>
  )
}

export function ItemChoices({ item, patch, add, remove, busy, close }) {
  const [confirm, setConfirm] = useState(false)
  const layout = item.itemLayout
  const hasContent = item.items.some(
    ({ heading, body, imageUrl, imageAlt }) => heading || body || imageUrl || imageAlt,
  )
  if (confirm)
    return (
      <div className="hotel-settings">
        Bỏ chia cột và xóa tất cả thẻ trong khối “{item.heading}”?
        <button type="button" className="mk-button" onClick={() => setConfirm(false)}>
          Hủy
        </button>
        <button type="button" className="mk-button mk-danger" disabled={busy} onClick={remove}>
          Xóa tất cả thẻ
        </button>
      </div>
    )
  return (
    <div className="hotel-settings">
      Kiểu
      <div className="mk-choices">
        {Object.entries({ columns: 'Cột', grid: 'Lưới' }).map(([style, label]) => (
          <button
            key={style}
            type="button"
            className="mk-button"
            disabled={busy}
            aria-pressed={layout.style === style}
            onClick={() => patch({ itemLayout: { ...layout, style } })}
          >
            <svg width="56" height="34" viewBox="0 0 56 34" aria-hidden="true">
              {[1, 20, 39].map((x) => (
                <g key={x} transform={'translate(' + x + ' 1)'} fill="currentColor">
                  {style === 'grid' ? (
                    <>
                      <rect width="16" height="14" rx="2" opacity=".4" />
                      <rect y="17" width="16" height="14" rx="2" opacity=".4" />
                    </>
                  ) : (
                    <>
                      <rect width="16" height="31" rx="2" opacity=".12" />
                      <path d="M3 7H13 M3 12H13 M3 17H10" stroke="currentColor" />
                    </>
                  )}
                </g>
              ))}
            </svg>
            {label}
          </button>
        ))}
      </div>
      Số cột
      <div className="mk-choices">
        {[2, 3, 4].map((columns) => (
          <button
            key={columns}
            type="button"
            className="mk-button"
            disabled={busy}
            aria-pressed={layout.columns === columns}
            onClick={() => patch({ itemLayout: { ...layout, columns } })}
          >
            {columns}
          </button>
        ))}
      </div>
      <button
        type="button"
        className="mk-button"
        disabled={busy || item.items.length >= 12}
        onClick={add}
      >
        Thêm thẻ
      </button>
      <button
        type="button"
        className="mk-button mk-danger"
        disabled={busy}
        onClick={() => (hasContent ? setConfirm(true) : remove())}
      >
        Bỏ chia cột
      </button>
      <button type="button" className="mk-button" onClick={close}>
        Xong
      </button>
    </div>
  )
}
