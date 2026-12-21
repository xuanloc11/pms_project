import { LayoutChoices, ItemChoices } from './DesignPresets'
import { useRef, useState } from 'react'
import {
  ArrowLeft,
  ArrowRight,
  LayoutGrid,
  ArrowDown,
  ArrowUp,
  Eye,
  EyeOff,
  PanelsTopLeft,
  ImagePlus,
  Plus,
  Link2,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { SECTION_NAMES } from '../api'
import './HotelCanvas.css'

// A mirror grows with wrapped lines while the native textarea preserves IME,
// plain-text paste, keyboard selection and undo.
function Text({ label, value, limit, update, styleName, busy, placeholder }) {
  return (
    <span className={'hotel-text ' + styleName}>
      <span aria-hidden="true">{(value || placeholder || label) + ' '}</span>
      <textarea
        aria-label={label}
        rows={1}
        cols={1}
        value={value}
        disabled={busy}
        maxLength={limit}
        placeholder={placeholder || label}
        onChange={(event) => update(event.target.value)}
      />
    </span>
  )
}

function Tool({ label, children, ...props }) {
  return (
    <button type="button" className="hotel-tool" aria-label={label} title={label} {...props}>
      {children}
    </button>
  )
}

function foreground(hex) {
  const linear = [1, 3, 5].map((index) => {
    const c = parseInt(hex.slice(index, index + 2), 16) / 255
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2] > Math.sqrt(0.0525) - 0.05
    ? '#000'
    : '#fff'
}

function appendCards(items, count = 1) {
  const next = [...items]
  for (let i = 0; i < count; i++) {
    let id
    do {
      id = 'item-' + crypto.getRandomValues(new Uint32Array(1))[0].toString(36)
    } while (next.some((card) => card.id === id))
    next.push({ id, heading: '', body: '', imageUrl: '', imageAlt: '' })
  }
  return next
}

function Cards({ item, editor, patch, name }) {
  const { items, itemLayout } = item
  const { busy, images } = editor
  function move(from, to) {
    const next = [...items]
    next.splice(to, 0, ...next.splice(from, 1))
    patch({ items: next })
  }
  return (
    <div
      className="hotel-wrap hotel-cards"
      data-style={itemLayout.style}
      style={{ '--columns': itemLayout.columns }}
    >
      {items.map((card, index) => {
        const update = (values) =>
          patch({
            items: items.map((current) =>
              current.id === card.id ? { ...current, ...values } : current,
            ),
          })
        const suffix = index + 1 + ' · ' + name
        const photo = images.get(card.imageUrl)
        return (
          <article key={card.id} className="hotel-card">
            <label className="hotel-card-photo">
              <input
                type="file"
                aria-label={'Ảnh thẻ ' + suffix}
                disabled={busy || editor.saving}
                accept="image/jpeg,image/png,image/webp"
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (file) editor.uploadImage(file, item.id, card.id)
                  event.target.value = ''
                }}
              />
              {photo ? (
                <img src={photo} alt={card.imageAlt} draggable={false} />
              ) : (
                <>
                  <ImagePlus size={18} />
                  {card.imageUrl ? 'Thay ảnh' : 'Thêm ảnh'}
                </>
              )}
            </label>
            <div className="hotel-card-copy">
              {card.imageUrl && (
                <div className="hotel-card-alt">
                  <label>
                    Mô tả ảnh
                    <input
                      aria-label={'Mô tả ảnh thẻ ' + suffix}
                      value={card.imageAlt}
                      maxLength={240}
                      disabled={busy}
                      onChange={(event) => update({ imageAlt: event.target.value })}
                    />
                  </label>
                  <Tool
                    label={'Gỡ ảnh thẻ ' + suffix}
                    disabled={busy}
                    onClick={() => update({ imageUrl: '', imageAlt: '' })}
                  >
                    <Trash2 />
                  </Tool>
                </div>
              )}
              <Text
                label={'Tiêu đề thẻ ' + suffix}
                placeholder="Tiêu đề thẻ"
                styleName="hotel-card-heading"
                busy={busy}
                value={card.heading}
                limit={120}
                update={(heading) => update({ heading })}
              />
              <Text
                label={'Mô tả ngắn thẻ ' + suffix}
                placeholder="Mô tả ngắn"
                styleName="hotel-card-body"
                busy={busy}
                value={card.body}
                limit={1000}
                update={(body) => update({ body })}
              />
              <div className="hotel-card-actions">
                <Tool
                  label={'Đưa thẻ ' + (index + 1) + ' sang trái · ' + name}
                  disabled={busy || !index}
                  onClick={() => move(index, index - 1)}
                >
                  <ArrowLeft />
                </Tool>
                <Tool
                  label={'Đưa thẻ ' + (index + 1) + ' sang phải · ' + name}
                  disabled={busy || index === items.length - 1}
                  onClick={() => move(index, index + 1)}
                >
                  <ArrowRight />
                </Tool>
                <Tool
                  label={'Xóa thẻ ' + suffix}
                  disabled={busy}
                  onClick={() =>
                    patch({ items: items.filter((current) => current.id !== card.id) })
                  }
                >
                  <Trash2 />
                </Tool>
              </div>
            </div>
          </article>
        )
      })}
    </div>
  )
}

function Block({
  item,
  index,
  active,
  editor,
  select,
  handle,
  target,
  move,
  insert,
  change,
  canRewrite,
  rewrite,
}) {
  const { document: draft, busy, images } = editor
  const { cta, brand, sections } = draft
  const [panel, setPanel] = useState('')
  const file = useRef(null)
  const hero = item.type === 'hero'
  const name = SECTION_NAMES[item.type]
  const patch = (values) =>
    change({
      sections: sections.map((block) => (block.id === item.id ? { ...block, ...values } : block)),
    })
  function removeCards() {
    const next = { ...item }
    delete next.items
    delete next.itemLayout
    change({ sections: sections.map((block) => (block.id === item.id ? next : block)) })
    setPanel('')
  }
  const toggle = (key) => setPanel(panel === key ? '' : key)
  const photo = images.get(item.imageUrl)
  const choose = () => file.current.click()
  const hasButton = hero || item.type === 'contact'
  return (
    <section
      className={
        'hotel-section' +
        (hero ? ' hotel-hero' : '') +
        (active ? ' is-active' : '') +
        (!item.visible ? ' is-hidden' : '')
      }
      data-layout={item.layout || 'right'}
      {...target(index)}
      onFocus={() => select(item.id)}
      onClick={() => select(item.id)}
    >
      {item.visible && item.layout === 'background' && photo && (
        <img className="hotel-backdrop" draggable={false} src={photo} alt={item.imageAlt} />
      )}
      <div className="hotel-tools">
        {handle(item, index)}
        <span>{name}</span>
        {!hero && (
          <>
            <Tool
              label={'Đưa ' + name + ' lên'}
              disabled={busy || index <= 1}
              onClick={() => move(index, index - 1)}
            >
              <ArrowUp />
            </Tool>
            <Tool
              label={'Đưa ' + name + ' xuống'}
              disabled={busy || index === sections.length - 1}
              onClick={() => move(index, index + 1)}
            >
              <ArrowDown />
            </Tool>
          </>
        )}
        <Tool
          label={'Bố cục · ' + name}
          disabled={busy}
          aria-expanded={panel === 'layout'}
          onClick={() => toggle('layout')}
        >
          <PanelsTopLeft /> Bố cục
        </Tool>
        {!hero && (
          <Tool
            label={'Chia cột · ' + name}
            disabled={busy}
            aria-expanded={panel === 'items' && !!item.items}
            onClick={() => {
              if (!item.items) {
                patch({ itemLayout: { style: 'grid', columns: 3 }, items: appendCards([], 3) })
                setPanel('items')
              } else toggle('items')
            }}
          >
            <LayoutGrid /> Chia cột
          </Tool>
        )}
        <Tool
          label={'Ảnh · ' + name}
          disabled={busy}
          aria-expanded={panel === 'photo'}
          onClick={() => toggle('photo')}
        >
          <ImagePlus />
        </Tool>
        {canRewrite && (
          <Tool
            label={'Viết lại bằng AI · ' + name}
            disabled={busy}
            onClick={() => rewrite(item.id)}
          >
            <Sparkles />
          </Tool>
        )}
        {!hero && (
          <>
            <Tool
              label={(item.visible ? 'Ẩn ' : 'Hiện ') + name}
              disabled={busy}
              onClick={() => patch({ visible: !item.visible })}
            >
              {item.visible ? <EyeOff /> : <Eye />}
            </Tool>
            <Tool label={'Xóa ' + name} disabled={busy} onClick={() => toggle('delete')}>
              <Trash2 />
            </Tool>
          </>
        )}
      </div>
      <input
        ref={file}
        hidden
        type="file"
        accept="image/jpeg,image/png,image/webp"
        disabled={busy}
        onChange={(event) => {
          const selected = event.target.files?.[0]
          if (selected) {
            setPanel('photo')
            editor.uploadImage(selected, item.id)
          }
          event.target.value = ''
        }}
      />
      {panel === 'items' && item.items && (
        <ItemChoices
          item={item}
          patch={patch}
          busy={busy}
          add={() => patch({ items: appendCards(item.items) })}
          remove={removeCards}
          close={() => setPanel('')}
        />
      )}
      {panel === 'layout' && (
        <LayoutChoices
          item={item}
          patch={patch}
          busy={busy || editor.saving}
          choose={choose}
          close={() => setPanel('')}
        />
      )}
      {panel === 'delete' && (
        <div className="hotel-settings">
          Xóa khối “{item.heading}”?
          <button type="button" className="mk-button" onClick={() => setPanel('')}>
            Hủy
          </button>
          <button
            type="button"
            className="mk-button mk-danger"
            disabled={busy}
            onClick={(event) => {
              event.stopPropagation()
              change({ sections: sections.filter((block) => block.id !== item.id) })
              select(sections[index - 1].id)
            }}
          >
            Xóa khối
          </button>
        </div>
      )}
      {panel === 'photo' && (
        <div className="hotel-settings">
          <button
            className="mk-button"
            type="button"
            disabled={busy || editor.saving}
            onClick={choose}
          >
            {item.imageUrl ? 'Thay ảnh' : 'Chọn ảnh'}
          </button>
          <small>JPEG, PNG hoặc WebP · tối đa 700 KB</small>
          {item.imageUrl && (
            <>
              <button
                className="mk-button mk-danger"
                type="button"
                disabled={busy}
                onClick={() => patch({ imageUrl: '', imageAlt: '' })}
              >
                Gỡ ảnh
              </button>
              <label>
                Mô tả ảnh
                <input
                  maxLength={240}
                  value={item.imageAlt}
                  disabled={busy}
                  onChange={(e) => patch({ imageAlt: e.target.value })}
                />
              </label>
            </>
          )}
          <button type="button" className="mk-button" onClick={() => setPanel('')}>
            Xong
          </button>
        </div>
      )}
      {!item.visible && (
        <div className="hotel-hidden">
          Đang ẩn · {item.heading}{' '}
          <button
            type="button"
            className="mk-button"
            disabled={busy}
            onClick={() => patch({ visible: true })}
          >
            Hiện lại
          </button>
        </div>
      )}
      {item.visible && (
        <div className={'hotel-wrap hotel-content' + (item.imageUrl ? ' has-photo' : '')}>
          <div>
            {hero && <div className="hotel-eyebrow">{brand.name}</div>}
            <Text
              styleName="hotel-heading"
              label={'Tiêu đề · ' + name}
              busy={busy}
              value={item.heading}
              limit={160}
              update={(heading) => patch({ heading })}
            />
            <Text
              styleName="hotel-body"
              label={'Nội dung · ' + name}
              placeholder="Nhấn để viết nội dung…"
              busy={busy}
              value={item.body}
              limit={4000}
              update={(body) => patch({ body })}
            />
            {hasButton && (
              <div className="hotel-action">
                {cta.url && (
                  <Text
                    styleName="hotel-cta"
                    label={'Nhãn nút đặt phòng · ' + name}
                    value={cta.label}
                    busy={busy}
                    limit={60}
                    update={(label) => change({ cta: { ...cta, label } })}
                  />
                )}
                <Tool
                  label="Sửa liên kết nút chính"
                  disabled={busy}
                  aria-expanded={panel === 'link'}
                  onClick={() => toggle('link')}
                >
                  <Link2 />
                  {!cta.url && 'Thêm nút đặt phòng'}
                </Tool>
              </div>
            )}
            {panel === 'link' && (
              <div className="hotel-settings">
                <label>
                  Liên kết dùng chung cho các nút chính
                  <input
                    placeholder="https://… hoặc tel:+84…"
                    value={cta.url}
                    disabled={busy}
                    maxLength={2048}
                    onChange={(e) => change({ cta: { ...cta, url: e.target.value } })}
                  />
                </label>
                <button className="mk-button" type="button" onClick={() => setPanel('')}>
                  Xong
                </button>
              </div>
            )}
          </div>
          {item.imageUrl && (item.layout !== 'background' || !photo) && (
            <button
              className="hotel-photo"
              type="button"
              disabled={busy}
              aria-label={'Thay ảnh · ' + name}
              onClick={choose}
            >
              {photo ? (
                <img src={photo} alt={item.imageAlt} draggable={false} />
              ) : (
                <span>Ảnh chưa hiển thị · Chọn ảnh khác</span>
              )}
            </button>
          )}
        </div>
      )}
      {item.visible && !!item.items?.length && (
        <Cards item={item} editor={editor} patch={patch} name={name} />
      )}
      {sections.length < 20 && (
        <div className="hotel-insert">
          <Plus size={18} aria-hidden="true" />
          <select
            aria-label={'Chèn khối sau ' + item.heading}
            title="Chèn khối tại đây"
            disabled={busy}
            value=""
            onChange={(event) => insert(event.target.value, index + 1)}
          >
            <option value="" disabled>
              Chèn khối tại đây
            </option>
            {Object.entries(SECTION_NAMES)
              .filter(([key]) => key !== 'hero')
              .map(([key, title]) => (
                <option key={key} value={key}>
                  {title}
                </option>
              ))}
          </select>
        </div>
      )}
    </section>
  )
}

export default function HotelCanvas({ ref, editor, selected, navigate, change, ...controls }) {
  const { document: draft, busy, images } = editor
  const { brand, sections } = draft
  const color = brand.accentColor
  const logo = images.get(brand.logoUrl)
  return (
    <>
      {editor.previewError && (
        <p className="mk-error" role="alert">
          {editor.previewError}
        </p>
      )}
      <div
        className="mk-canvas"
        ref={ref}
        data-theme={brand.theme}
        data-font={brand.font}
        lang={draft.locale}
        style={color ? { '--hotel-accent': color, '--hotel-on': foreground(color) } : undefined}
      >
        <div className="hotel-wrap hotel-header">
          {logo && <img src={logo} alt="" width="48" height="48" />}
          <Text
            styleName="hotel-brand"
            label="Tên khách sạn"
            limit={160}
            busy={busy}
            value={brand.name}
            update={(name) => change({ brand: { ...brand, name } })}
          />
          <nav aria-label="Điều hướng trang khách sạn">
            {sections
              .filter((item) => item.visible && item.type !== 'hero')
              .map((item) => (
                <button key={item.id} type="button" onClick={() => navigate(item.id)}>
                  {item.heading || SECTION_NAMES[item.type]}
                </button>
              ))}
          </nav>
        </div>
        {sections.map((item, index) => (
          <Block
            key={item.id}
            {...controls}
            editor={editor}
            change={change}
            item={item}
            index={index}
            active={item.id === selected}
          />
        ))}
        <div className="hotel-wrap hotel-footer">{brand.name}</div>
      </div>
    </>
  )
}
