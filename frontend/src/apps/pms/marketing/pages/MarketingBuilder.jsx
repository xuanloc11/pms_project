import DesignPresets from './DesignPresets'
import { useRef, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import {
  Undo2,
  Redo2,
  ArrowDown,
  ArrowUp,
  Eye,
  GripVertical,
  Lock,
  Pencil,
  Monitor,
  Plus,
  Save,
  Smartphone,
  Sparkles,
} from 'lucide-react'
import { usePms } from '../../data/usePms'
import useMarketingPage from '../useMarketingPage'
import { moveSection, newSection, REVIEW_CHECKS, reviewComplete, SECTION_NAMES } from '../api'
import '../styles.css'
import HotelCanvas from './HotelCanvas'

const JOB_MESSAGES = {
  queued: 'Đang chờ AI xử lý…',
  running: 'AI đang tạo nội dung…',
  failed: 'Không thể tạo nội dung. Bản nháp vẫn giữ nguyên.',
  unknown:
    'Chưa xác định được kết quả từ AI. Kiểm tra với quản trị viên trước khi gửi yêu cầu mới.',
  cancelled: 'Yêu cầu đã dừng vì tài khoản hoặc dịch vụ không còn khả dụng.',
}

function Builder({ request, pageId, tenant }) {
  const editor = useMarketingPage(request, pageId)
  const [sectionId, setSectionId] = useState(null)
  const [device, setDevice] = useState('design')
  const [prompt, setPrompt] = useState('')
  const [checklist, setChecklist] = useState({})
  const [note, setNote] = useState('')
  const [drag, setDrag] = useState(null)
  const [dropAt, setDropAt] = useState(null)
  const [toolsOpen, setToolsOpen] = useState(false)
  const aiPanel = useRef(null)
  const canvas = useRef(null)
  const [showUnpublish, setShowUnpublish] = useState(false)
  const { page, document, busy, stage, artifact, job } = editor
  const section = document?.sections.find((item) => item.id === sectionId) || document?.sections[0]
  const locked = busy || editor.saving
  const inReview = stage === 'review'
  const approved =
    page?.review?.decision === 'approved' && page.review.manifestHash === artifact?.manifestHash
  const activeJob = job && ['queued', 'running'].includes(job.status)
  const change = (patch) => editor.setDocument((previous) => ({ ...previous, ...patch }))
  function selectBlock(id) {
    setDevice('design')
    setToolsOpen(false)
    setSectionId(id)
    window.requestAnimationFrame?.(() =>
      canvas.current?.querySelector('.is-active')?.scrollIntoView?.({ block: 'nearest' }),
    )
  }
  function insert(type, index) {
    if (busy || document.sections.length >= 20) return
    const item = newSection(type)
    const sections = [...document.sections]
    sections.splice(index, 0, item)
    change({ sections })
    selectBlock(item.id)
  }
  function move(from, to) {
    change(moveSection(document, from, to - from))
    setSectionId(document.sections[from].id)
  }
  function resetDrag() {
    setDrag(null)
    setDropAt(null)
  }
  function dragProps(source) {
    return {
      draggable: !busy && (!source.type || document.sections.length < 20),
      onDragStart(event) {
        event.dataTransfer.effectAllowed = source.type ? 'copy' : 'move'
        event.dataTransfer.setData('application/x-marketing-block', source.type || source.id)
        setDrag(source)
      },
      onDragEnd: resetDrag,
    }
  }
  function handle(item, index) {
    return index === 0 ? (
      <Lock size={14} aria-label="Cố định" />
    ) : (
      <span className="mk-grip" title="Kéo để di chuyển" {...dragProps({ id: item.id })}>
        <GripVertical size={18} />
      </span>
    )
  }
  function target(index) {
    if (!drag || busy) return {}
    const position = (event) => {
      const rect = event.currentTarget.getBoundingClientRect()
      return Math.max(1, index + Number(event.clientY >= rect.top + rect.height / 2))
    }
    return {
      'data-drop':
        dropAt === index && index > 0
          ? 'before'
          : dropAt === index + 1 && dropAt === document.sections.length
            ? 'after'
            : undefined,
      onDragOver(event) {
        event.preventDefault()
        event.dataTransfer.dropEffect = drag.type ? 'copy' : 'move'
        setDropAt(position(event))
      },
      onDrop(event) {
        event.preventDefault()
        const at = position(event)
        resetDrag()
        if (drag.type) return insert(drag.type, at)
        const from = document.sections.findIndex((item) => item.id === drag.id)
        const to = from < at ? at - 1 : at
        if (from > 0 && from !== to) move(from, to)
      },
    }
  }
  async function review() {
    setChecklist({})
    setNote('')
    await editor.review()
  }
  if (!page || !document)
    return (
      <div className="marketing-module">
        <Link to="/id/marketing/pages">← Danh sách trang</Link>
        {editor.error ? (
          <div className="mk-error" role="alert">
            {editor.error}
            <button className="mk-button" onClick={editor.reload} type="button">
              Tải lại
            </button>
          </div>
        ) : (
          <p role="status">Đang tải trình biên tập…</p>
        )}
      </div>
    )
  return (
    <div
      className="marketing-module mk-builder"
      onKeyDown={(event) => {
        if (
          inReview ||
          busy ||
          !(event.ctrlKey || event.metaKey) ||
          event.altKey ||
          event.nativeEvent.isComposing
        )
          return
        const key = event.key.toLowerCase()
        if (!['z', 'y'].includes(key)) return
        if (
          event.target.matches('input,textarea') &&
          !event.target.closest('.mk-canvas,.mk-presets,.mk-page-settings:not(.mk-ai)')
        )
          return
        event.preventDefault()
        if (key === 'y' || event.shiftKey) editor.redo()
        else editor.undo()
      }}
    >
      <header className="mk-header">
        <div>
          <p className="mk-eyebrow">
            <Link to="/id/marketing/pages">MARKETING</Link> · {tenant?.name}
          </p>
          <h1>{page.name}</h1>
          <p>
            Bản nháp v{page.revisionNumber} ·{' '}
            {editor.saving
              ? 'Đang lưu…'
              : editor.saveError
                ? 'Chưa lưu được'
                : editor.dirty
                  ? 'Sẽ tự lưu sau 2 giây'
                  : approved
                    ? 'Đã duyệt'
                    : 'Đã lưu'}
            {page.publishedReleaseId ? ' · Có phiên bản đang công khai' : ' · Chưa xuất bản'}
          </p>
        </div>
        <div className="mk-actions">
          {inReview ? (
            <button
              className="mk-button"
              disabled={busy}
              onClick={() => editor.setStage('edit')}
              type="button"
            >
              Quay lại chỉnh sửa
            </button>
          ) : (
            <>
              <button
                className="mk-button"
                onClick={editor.save}
                disabled={locked || !editor.dirty}
                type="button"
              >
                <Save size={16} />
                Lưu nháp
              </button>
              <button
                className="mk-button mk-primary"
                onClick={review}
                disabled={locked}
                type="button"
              >
                <Eye size={16} />
                Xem trước &amp; duyệt
              </button>
            </>
          )}
          <button
            className="mk-button"
            onClick={editor.openHistory}
            disabled={locked}
            type="button"
          >
            Lịch sử
          </button>
        </div>
      </header>
      {editor.saveError && !editor.error && (
        <div className="mk-error" role="alert">
          Chưa tự lưu được. {editor.saveError}{' '}
          {editor.saveConflict ? (
            <>
              Sao chép phần muốn giữ trước khi tải lại.
              <button type="button" className="mk-button" disabled={locked} onClick={editor.reload}>
                Tải lại bản mới nhất
              </button>
            </>
          ) : (
            <button type="button" className="mk-button" disabled={locked} onClick={editor.save}>
              Thử lưu lại
            </button>
          )}
        </div>
      )}
      {editor.error && (
        <div className="mk-error" role="alert">
          {editor.error}
          <button className="mk-button" onClick={editor.reload} disabled={locked} type="button">
            Tải lại bản mới nhất
          </button>
        </div>
      )}
      {!inReview && page.review?.decision === 'changes_requested' && (
        <div className="mk-notice">
          <strong>Yêu cầu chỉnh sửa v{page.revisionNumber}</strong>
          <p>{page.review.note}</p>
        </div>
      )}
      {editor.notice && (
        <p className="mk-notice" role="status">
          {editor.notice}
        </p>
      )}
      <div className={`mk-workspace${inReview ? ' is-review' : ''}`}>
        {!inReview && (
          <>
            <button
              className="mk-button mk-toggle-tools"
              type="button"
              aria-expanded={toolsOpen}
              onClick={() => setToolsOpen(!toolsOpen)}
            >
              {toolsOpen ? 'Đóng công cụ' : 'Bố cục, thêm khối & AI'}
            </button>
            <aside
              className={toolsOpen ? 'mk-panel mk-left is-open' : 'mk-panel mk-left'}
              aria-label="Yêu cầu AI và bố cục"
            >
              <div className="mk-outline">
                <h2>Bố cục trang · {document.sections.length}/20</h2>
                <p className="mk-muted">
                  Nhấn vào chữ trên trang để sửa. Kéo khối mới vào vị trí bạn muốn hoặc nhấn để thêm
                  vào cuối trang.
                </p>
                {document.sections.map((item, index) => (
                  <div key={item.id} className="mk-outline-row" {...target(index)}>
                    {handle(item, index)}
                    <button
                      type="button"
                      className={`mk-outline-select${item.id === section.id ? ' is-selected' : ''}`}
                      aria-pressed={item.id === section.id}
                      onClick={() => selectBlock(item.id)}
                    >
                      {item.heading || SECTION_NAMES[item.type]}
                      {!item.visible && ' (ẩn)'}
                    </button>
                    <button
                      className="mk-icon-button"
                      aria-label={`Di chuyển ${item.heading} lên`}
                      disabled={busy || index <= 1}
                      type="button"
                      onClick={() => move(index, index - 1)}
                    >
                      <ArrowUp size={14} />
                    </button>
                    <button
                      className="mk-icon-button"
                      aria-label={`Di chuyển ${item.heading} xuống`}
                      disabled={busy || index === 0 || index === document.sections.length - 1}
                      type="button"
                      onClick={() => move(index, index + 1)}
                    >
                      <ArrowDown size={14} />
                    </button>
                  </div>
                ))}
              </div>

              <DesignPresets brand={document.brand} busy={busy} change={change} />
              <div className="mk-library">
                <h2>Thêm khối</h2>
                {Object.entries(SECTION_NAMES)
                  .filter(([type]) => type !== 'hero')
                  .map(([type, name]) => (
                    <button
                      key={type}
                      type="button"
                      className="mk-button"
                      disabled={busy || document.sections.length >= 20}
                      {...dragProps({ type })}
                      onClick={() => insert(type, document.sections.length)}
                    >
                      <Plus size={14} />
                      {name}
                    </button>
                  ))}
              </div>
              <details className="mk-page-settings mk-ai" ref={aiPanel}>
                <summary>
                  Tạo với AI
                  {activeJob
                    ? ' · Đang xử lý…'
                    : job?.status === 'succeeded'
                      ? ' · Có đề xuất'
                      : ''}
                </summary>
                <div className="mk-template-buttons">
                  {editor.library.templates.map((template) => (
                    <button
                      className="mk-button"
                      key={template.id}
                      type="button"
                      onClick={() => setPrompt(template.prompt)}
                      disabled={busy}
                    >
                      {template.name}
                    </button>
                  ))}
                  <button
                    className="mk-button"
                    onClick={() => setPrompt('')}
                    disabled={busy}
                    type="button"
                  >
                    Tự nhập
                  </button>
                </div>
                <label>
                  Yêu cầu của bạn
                  <textarea
                    value={prompt}
                    maxLength={4000}
                    placeholder="Mô tả mục tiêu, đối tượng và phong cách trang…"
                    onChange={(e) => setPrompt(e.target.value)}
                    disabled={busy}
                  />
                </label>
                {!editor.library.aiAvailable && (
                  <p className="mk-muted">
                    Tạo nội dung AI chưa được bật. Bạn có thể dùng mẫu và chỉnh sửa thủ công.
                  </p>
                )}
                {editor.library.aiAvailable && (
                  <button
                    className="mk-button mk-primary"
                    type="button"
                    disabled={locked || activeJob || !editor.library.aiAvailable || !prompt.trim()}
                    onClick={() => editor.generate(prompt, section.id)}
                  >
                    <Sparkles size={16} />
                    Viết lại · {section.heading || SECTION_NAMES[section.type]}
                  </button>
                )}{' '}
                <button
                  className="mk-button"
                  type="button"
                  disabled={locked || activeJob || !editor.library.aiAvailable || !prompt.trim()}
                  onClick={() => editor.generate(prompt)}
                >
                  <Sparkles size={16} />
                  Tạo toàn trang
                </button>
                {job && (
                  <div className="mk-job" role="status">
                    {job.status === 'succeeded' ? (
                      <>
                        <strong>Đề xuất đã sẵn sàng</strong>
                        <p>Bản nháp chưa thay đổi. Kiểm tra đề xuất trước khi áp dụng.</p>
                        <details>
                          <summary>Xem nội dung đề xuất</summary>
                          {job.result?.sections.map((item) => (
                            <section key={item.id}>
                              <h3>{item.heading}</h3>
                              <p>{item.body}</p>
                            </section>
                          ))}
                        </details>
                        <button
                          className="mk-button"
                          type="button"
                          onClick={editor.apply}
                          disabled={
                            locked || editor.dirty || job.baseRevisionId !== page.workingRevisionId
                          }
                        >
                          Áp dụng đề xuất
                        </button>
                        {(editor.dirty || job.baseRevisionId !== page.workingRevisionId) && (
                          <p>Bản nháp đã thay đổi; hãy tạo đề xuất mới.</p>
                        )}
                      </>
                    ) : (
                      <p>{JOB_MESSAGES[job.status] || 'Đang kiểm tra yêu cầu…'}</p>
                    )}
                  </div>
                )}
              </details>
              <details className="mk-page-settings">
                <summary>Thương hiệu &amp; SEO</summary>
                <label>
                  Tên hiển thị
                  <input
                    value={document.brand.name}
                    maxLength={160}
                    disabled={busy}
                    onChange={(e) => change({ brand: { ...document.brand, name: e.target.value } })}
                  />
                </label>
                <label>
                  Logo khách sạn
                  <input
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    disabled={locked}
                    onChange={(e) => editor.uploadLogo(e.target.files?.[0])}
                  />
                </label>
                <label>
                  Đường dẫn logo
                  <input
                    value={document.brand.logoUrl || ''}
                    disabled={busy}
                    placeholder="URL ảnh đã tải lên"
                    onChange={(e) =>
                      change({ brand: { ...document.brand, logoUrl: e.target.value } })
                    }
                  />
                </label>
                <label>
                  Ngôn ngữ
                  <select
                    value={document.locale}
                    disabled={busy}
                    onChange={(e) => change({ locale: e.target.value })}
                  >
                    <option value="vi">Tiếng Việt</option>
                    <option value="en">English</option>
                  </select>
                </label>
                <label>
                  Đường dẫn trang
                  <input
                    value={document.slug}
                    maxLength={80}
                    pattern="[a-z0-9]+(-[a-z0-9]+)*"
                    disabled={busy}
                    onChange={(e) => change({ slug: e.target.value })}
                  />
                </label>
                <label>
                  Nhãn nút chính
                  <input
                    value={document.cta.label}
                    maxLength={60}
                    disabled={busy}
                    onChange={(e) => change({ cta: { ...document.cta, label: e.target.value } })}
                  />
                </label>
                <label>
                  Liên kết nút chính
                  <input
                    value={document.cta.url}
                    maxLength={2048}
                    placeholder="https://… hoặc tel:+84…"
                    disabled={busy}
                    onChange={(e) => change({ cta: { ...document.cta, url: e.target.value } })}
                  />
                </label>
                <label>
                  Tiêu đề SEO
                  <input
                    value={document.seo.title}
                    maxLength={100}
                    disabled={busy}
                    onChange={(e) => change({ seo: { ...document.seo, title: e.target.value } })}
                  />
                </label>
                <label>
                  Mô tả SEO
                  <textarea
                    value={document.seo.description}
                    maxLength={320}
                    disabled={busy}
                    onChange={(e) =>
                      change({ seo: { ...document.seo, description: e.target.value } })
                    }
                  />
                </label>
              </details>
            </aside>
          </>
        )}
        <main className="mk-preview" aria-label="Xem trước trang khách sạn">
          <div className="mk-device-buttons">
            {!inReview && (
              <>
                <button
                  type="button"
                  className="mk-button"
                  title="Ctrl + Z"
                  disabled={busy || !editor.canUndo}
                  onClick={editor.undo}
                >
                  <Undo2 size={16} />
                  Hoàn tác
                </button>
                <button
                  type="button"
                  className="mk-button"
                  title="Ctrl + Shift + Z"
                  disabled={busy || !editor.canRedo}
                  onClick={editor.redo}
                >
                  <Redo2 size={16} />
                  Làm lại
                </button>
              </>
            )}
            {!inReview && (
              <button
                className="mk-button"
                type="button"
                aria-pressed={device === 'design'}
                onClick={() => setDevice('design')}
              >
                <Pencil size={16} />
                Thiết kế
              </button>
            )}
            <button
              className="mk-button"
              aria-pressed={device === 'desktop' || (inReview && device === 'design')}
              type="button"
              onClick={() => setDevice('desktop')}
            >
              <Monitor size={16} />
              Máy tính
            </button>
            <button
              className="mk-button"
              aria-pressed={device === 'mobile'}
              type="button"
              onClick={() => setDevice('mobile')}
            >
              <Smartphone size={16} />
              Điện thoại
            </button>
          </div>
          {!inReview && device === 'design' ? (
            <HotelCanvas
              ref={canvas}
              editor={editor}
              selected={section.id}
              select={setSectionId}
              navigate={selectBlock}
              handle={handle}
              target={target}
              move={move}
              insert={insert}
              change={change}
              canRewrite={!activeJob && editor.library.aiAvailable}
              rewrite={(id) => {
                setSectionId(id)
                setToolsOpen(true)
                aiPanel.current.open = true
                window.requestAnimationFrame?.(() =>
                  aiPanel.current?.querySelector('textarea').focus(),
                )
              }}
            />
          ) : (
            <>
              {editor.previewError && (
                <div className="mk-error" role="alert">
                  Xem trước chưa cập nhật: {editor.previewError}
                </div>
              )}
              <div className={`mk-preview-frame ${device === 'mobile' ? 'is-mobile' : ''}`}>
                <iframe
                  title={`Xem trước ${page.name}`}
                  srcDoc={editor.html || '<p>Đang dựng trang xem trước…</p>'}
                  sandbox=""
                  referrerPolicy="no-referrer"
                />
              </div>
            </>
          )}
        </main>
        {inReview ? (
          <aside className="mk-panel mk-review" aria-label="Duyệt trước khi xuất bản">
            <h2>Duyệt phiên bản v{page.revisionNumber}</h2>
            <p>Trang xuất bản sẽ dùng đúng bản xem trước này.</p>
            <div className="mk-checklist">
              {REVIEW_CHECKS.map(([key, label]) => (
                <label key={key} className="mk-check">
                  <input
                    type="checkbox"
                    checked={approved || Boolean(checklist[key])}
                    disabled={busy || approved}
                    onChange={(e) => setChecklist({ ...checklist, [key]: e.target.checked })}
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>
            <label>
              Ghi chú
              <textarea
                value={note}
                maxLength={2000}
                onChange={(e) => setNote(e.target.value)}
                disabled={busy}
              />
            </label>
            <button
              className="mk-button"
              type="button"
              disabled={busy || !note.trim()}
              onClick={() => editor.decide('changes_requested', checklist, note)}
            >
              Yêu cầu chỉnh sửa
            </button>
            <button
              className="mk-button mk-primary"
              type="button"
              disabled={busy || approved || !reviewComplete(checklist)}
              onClick={() => editor.decide('approved', checklist, note)}
            >
              {approved ? `Đã duyệt v${page.revisionNumber}` : `Duyệt v${page.revisionNumber}`}
            </button>
            <div className="mk-publish-summary">
              <p>
                Mỗi khách sạn chỉ có một trang công khai. Xuất bản sẽ thay thế trang đang hiển thị.
              </p>
              <span>Đường dẫn công khai</span>
              <strong>{artifact?.publicPath}</strong>
              <button
                className="mk-button mk-primary"
                disabled={busy || !approved || page.publishedRevisionId === page.workingRevisionId}
                type="button"
                onClick={editor.publish}
              >
                Xuất bản v{page.revisionNumber}
              </button>
            </div>
          </aside>
        ) : null}
      </div>
      <footer className="mk-footer">
        <span>Bản nháp và trang công khai được lưu độc lập.</span>
        {page.publishedUrl && (
          <div className="mk-actions">
            <a href={page.publishedUrl} target="_blank" rel="noreferrer">
              Mở trang công khai
            </a>
            <button
              className="mk-button mk-danger"
              type="button"
              onClick={() => setShowUnpublish(true)}
              disabled={busy}
            >
              Gỡ trang
            </button>
          </div>
        )}
      </footer>
      {showUnpublish && (
        <section className="mk-confirm" aria-label="Xác nhận gỡ trang">
          <h2>Gỡ trang khỏi đường dẫn công khai?</h2>
          <p>Bản nháp và lịch sử phiên bản được giữ lại.</p>
          <div className="mk-actions">
            <button
              className="mk-button"
              type="button"
              disabled={busy}
              onClick={() => setShowUnpublish(false)}
            >
              Hủy
            </button>
            <button
              className="mk-button mk-danger"
              type="button"
              disabled={locked}
              onClick={async () => {
                await editor.unpublish()
                setShowUnpublish(false)
              }}
            >
              Gỡ trang
            </button>
          </div>
        </section>
      )}
      {editor.historyOpen && (
        <section className="mk-history" aria-label="Lịch sử xuất bản">
          <div className="mk-actions">
            <h2>Lịch sử xuất bản</h2>
            <p>Khôi phục sẽ thay thế trang công khai và giữ nguyên bản nháp.</p>
            <button
              className="mk-button"
              type="button"
              onClick={() => editor.setHistoryOpen(false)}
            >
              Đóng
            </button>
          </div>
          {!editor.releases.length ? (
            <p>Chưa có phiên bản đã xuất bản.</p>
          ) : (
            editor.releases.map((release) => (
              <div className="mk-history-row" key={release.id}>
                <span>
                  Phiên bản v{release.revisionNumber} ·{' '}
                  {release.id === page.publishedReleaseId
                    ? 'Đang công khai'
                    : 'Đã xuất bản trước đây'}
                  <small>{release.slug}</small>
                </span>
                <button
                  className="mk-button"
                  type="button"
                  disabled={locked || release.id === page.publishedReleaseId}
                  onClick={() => editor.restore(release.id)}
                >
                  Khôi phục bản này
                </button>
              </div>
            ))
          )}
        </section>
      )}
    </div>
  )
}

export default function MarketingBuilder() {
  const { pageId } = useParams()
  const { marketingRequest, tenantId, tenant, authGeneration } = usePms()
  return (
    <Builder
      key={`${tenantId}:${pageId}:${authGeneration}`}
      request={marketingRequest}
      pageId={pageId}
      tenant={tenant}
    />
  )
}
