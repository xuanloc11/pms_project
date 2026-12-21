import useDraftHistory from './useDraftHistory'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useDraftGuard } from '../../../shared/drafts/DraftGuardProvider'
import { createMarketingApi, errorText } from './api'

export default function useMarketingPage(request, pageId) {
  const api = useMemo(() => createMarketingApi(request), [request])
  const [page, setPage] = useState(null)
  const history = useDraftHistory()
  const { document, setDocument, loadDraft, syncDraft } = history
  const [saving, setSaving] = useState(false)
  const [saveFailure, setSaveFailure] = useState(null)
  const [library, setLibrary] = useState({ templates: [], aiAvailable: false })
  const [html, setHtml] = useState('')
  const [images, setImages] = useState(new Map())
  const [previewError, setPreviewError] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [stage, setStage] = useState('edit')
  const [artifact, setArtifact] = useState(null)
  const [job, setJob] = useState(null)
  const [releases, setReleases] = useState([])
  const [historyOpen, setHistoryOpen] = useState(false)
  const alive = useRef(true)
  const pending = useRef(false)
  const dirtyRef = useRef(false)
  const operationVersion = useRef(0)
  const jobDeadline = useRef({ id: null, at: 0 })
  const dirty = Boolean(
    page && document && JSON.stringify(page.document) !== JSON.stringify(document),
  )
  useLayoutEffect(() => {
    dirtyRef.current = dirty
  }, [dirty])
  const { requestLeave } = useDraftGuard({
    dirty: () => dirtyRef.current,
    pending: () => pending.current,
  })
  const base = `/pages/${encodeURIComponent(pageId)}`
  const load = useCallback(
    async (signal) => {
      const version = ++operationVersion.current
      try {
        const [next, templates] = await Promise.all([
          request(base, { signal }),
          request('/templates', { signal }),
        ])
        if (alive.current && version === operationVersion.current) {
          setPage(next)
          loadDraft(next.document)
          setSaveFailure(null)
          setLibrary(templates)
          setArtifact(null)
          setHistoryOpen(false)
          setNotice('')
          setStage('edit')
          setJob(null)
          setError('')
          dirtyRef.current = false
        }
      } catch (e) {
        if (alive.current && !signal?.aborted && version === operationVersion.current)
          setError(errorText(e))
      }
    },
    [request, base, loadDraft],
  )
  useEffect(() => {
    alive.current = true
    const controller = new AbortController()
    const timer = setTimeout(() => load(controller.signal), 0)
    return () => {
      alive.current = false
      operationVersion.current += 1
      clearTimeout(timer)
      controller.abort()
    }
  }, [load])
  useEffect(() => {
    if (!document || stage !== 'edit') return
    const controller = new AbortController()
    const timer = setTimeout(() => {
      request(base + '/preview', {
        method: 'POST',
        body: { document },
        readOnly: true,
        quiet: true,
        signal: controller.signal,
      })
        .then((result) => {
          if (alive.current && !controller.signal.aborted) {
            setHtml(result.html)
            setImages(previewImages(result.html, document))
            setPreviewError('')
          }
        })
        .catch((e) => {
          if (alive.current && !controller.signal.aborted) setPreviewError(errorText(e))
        })
    }, 350)
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [request, base, document, stage])
  useEffect(() => {
    if (!job || !['queued', 'running'].includes(job.status)) return
    const controller = new AbortController()
    const timer = setTimeout(
      () => {
        request(`/generation-jobs/${encodeURIComponent(job.id)}`, {
          signal: controller.signal,
          quiet: true,
        })
          .then((result) => {
            if (alive.current && !controller.signal.aborted) setJob(result)
          })
          .catch((e) => {
            if (alive.current && !controller.signal.aborted) {
              setError(errorText(e))
              setJob((previous) => ({ ...previous, pollStopped: true }))
            }
          })
      },
      job.pollStopped ? 10000 : 2000,
    )
    return () => {
      clearTimeout(timer)
      controller.abort()
    }
  }, [request, job])

  useEffect(() => {
    if (!job?.id || !['queued', 'running'].includes(job.status)) return
    const jobId = job.id
    if (jobDeadline.current.id !== jobId)
      jobDeadline.current = { id: jobId, at: Date.now() + 30000 }
    const timer = setTimeout(
      () => {
        if (!alive.current) return
        setJob((current) =>
          current?.id === jobId && ['queued', 'running'].includes(current.status)
            ? { ...current, status: 'unknown', errorCode: 'provider_timeout' }
            : current,
        )
        setError(
          'AI quá thời gian 30 giây. Bản nháp và trang công khai giữ nguyên. Bạn có thể tiếp tục sửa thủ công.',
        )
      },
      Math.max(0, jobDeadline.current.at - Date.now()),
    )
    return () => clearTimeout(timer)
  }, [job?.id, job?.status])

  // Autosave never replaces the live draft. A newer edit or undo during
  // the request is saved against the returned version on the next idle pass.
  useEffect(() => {
    if (
      stage !== 'edit' ||
      busy ||
      saving ||
      !dirty ||
      saveFailure?.conflict ||
      saveFailure?.draft === document
    )
      return
    const timer = setTimeout(async () => {
      if (pending.current) return
      pending.current = true
      const version = operationVersion.current
      setSaving(true)
      try {
        const next = await postRevision(request, base, page, document)
        if (!alive.current || version !== operationVersion.current) return
        // Keep the exact input snapshot as the comparison point (the server trims whitespace).
        setPage({ ...next, document })
        setArtifact(null)
        setSaveFailure(null)
        setNotice('')
      } catch (e) {
        if (alive.current && version === operationVersion.current)
          setSaveFailure({
            draft: document,
            message: errorText(e),
            conflict: e.status === 409 || e.code === 'marketing_revision_conflict',
          })
      } finally {
        pending.current = false
        if (alive.current) setSaving(false)
      }
    }, 2000)
    return () => clearTimeout(timer)
  }, [stage, busy, saving, dirty, document, page, base, request, saveFailure])

  async function run(action) {
    if (pending.current) return
    pending.current = true
    setBusy(true)
    setError('')
    setNotice('')
    try {
      return await action()
    } catch (e) {
      if (alive.current) setError(errorText(e))
      return undefined
    } finally {
      pending.current = false
      if (alive.current) setBusy(false)
    }
  }
  function accept(next) {
    if (!alive.current) return
    setPage(next)
    syncDraft(next.document)
    setSaveFailure(null)
    dirtyRef.current = false
  }
  async function saveIfDirty() {
    if (!dirtyRef.current) return page
    const next = await postRevision(request, base, page, document)
    accept(next)
    setArtifact(null)
    return next
  }
  const save = () =>
    run(async () => {
      const next = await saveIfDirty()
      if (alive.current) setNotice(`Đã lưu bản nháp v${next.revisionNumber}.`)
    })
  const review = () =>
    run(async () => {
      const next = await saveIfDirty()
      if (!alive.current) return
      const snapshot = await request(base + '/review-requests', {
        method: 'POST',
        body: { expectedVersion: next.version },
      })
      if (alive.current) {
        setArtifact(snapshot)
        setStage('review')
        setNotice(`Đang xem đúng bản nháp v${next.revisionNumber}.`)
      }
    })
  const decide = (decision, checklist, note) =>
    run(async () => {
      const next = await request(base + '/reviews', {
        method: 'POST',
        body: {
          expectedVersion: page.version,
          artifactId: artifact.artifactId,
          manifestHash: artifact.manifestHash,
          decision,
          checklist,
          note,
        },
      })
      accept(next)
      if (alive.current) {
        setNotice(
          decision === 'approved'
            ? `Đã duyệt v${next.revisionNumber}. Bạn có thể xuất bản.`
            : 'Đã ghi nhận yêu cầu chỉnh sửa.',
        )
        if (decision === 'changes_requested') setStage('edit')
      }
    })
  const publish = () =>
    run(async () => {
      const next = await api.mutation(base + '/publish', {
        expectedVersion: page.version,
        expectedPublishedReleaseId: page.publishedReleaseId,
        approvalId: page.review?.id,
        manifestHash: artifact.manifestHash,
      })
      accept(next)
      if (alive.current) {
        setHistoryOpen(false)
        setNotice(`Đã xuất bản phiên bản v${next.revisionNumber}.`)
      }
    })
  const unpublish = () =>
    run(async () => {
      const next = await api.mutation(base + '/unpublish', {
        expectedVersion: page.version,
        expectedPublishedReleaseId: page.publishedReleaseId,
      })
      // Unpublishing must not discard an unrelated unsaved draft.
      if (alive.current) {
        setPage(next)
        setNotice('Đã gỡ trang công khai. Bản nháp và lịch sử vẫn được giữ.')
      }
    })
  const openHistory = () =>
    run(async () => {
      const result = await request(base + '/releases')
      if (alive.current) {
        setReleases(result.releases)
        setHistoryOpen(true)
      }
    })
  const restore = (releaseId) =>
    run(async () => {
      const next = await api.mutation(base + '/restore', {
        expectedVersion: page.version,
        expectedPublishedReleaseId: page.publishedReleaseId,
        targetReleaseId: releaseId,
      })
      if (alive.current) {
        setPage(next)
        setHistoryOpen(false)
        setNotice('Đã khôi phục trang công khai. Bản nháp không thay đổi.')
      }
    })
  const generate = (prompt, sectionId) =>
    run(async () => {
      const next = await saveIfDirty()
      if (!alive.current) return
      const result = await api.mutation(base + '/generations', {
        expectedVersion: next.version,
        baseRevisionId: next.workingRevisionId,
        prompt,
        ...(sectionId ? { sectionId } : {}),
      })
      if (alive.current) {
        setJob(result)
        setNotice('Đã gửi yêu cầu. Bạn có thể tiếp tục xem trang trong lúc AI xử lý.')
      }
    })
  const apply = () =>
    run(async () => {
      if (dirtyRef.current)
        throw new Error(
          'Bản nháp có thay đổi chưa lưu. Lưu nội dung rồi tạo đề xuất mới để tránh ghi đè.',
        )
      const next = await api.mutation(`/generation-jobs/${encodeURIComponent(job.id)}/apply`, {
        expectedVersion: page.version,
      })
      if (alive.current) {
        setDocument(next.document)
        setPage(next)
        setJob(null)
        setNotice('Đã áp dụng đề xuất vào bản nháp. Cần xem trước và duyệt lại.')
      }
    })
  const uploadImage = (file, sectionId, itemId) =>
    run(async () => {
      if (
        !file ||
        file.size > 700000 ||
        !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)
      )
        throw new Error('Chọn ảnh JPEG, PNG hoặc WebP tối đa 700 KB.')
      const encoded = await new Promise((resolve, reject) => {
        const reader = new FileReader()
        reader.onload = () => resolve(String(reader.result).split(',')[1])
        reader.onerror = () => reject(new Error('Không thể đọc ảnh đã chọn.'))
        reader.readAsDataURL(file)
      })
      if (!alive.current) return
      const result = await request('/assets', { method: 'POST', body: { data: encoded } })
      if (alive.current) {
        setDocument((previous) => ({
          ...previous,
          brand: sectionId == null ? { ...previous.brand, logoUrl: result.url } : previous.brand,
          sections: previous.sections.map((section) => {
            if (section.id !== sectionId) return section
            if (itemId == null) return { ...section, imageUrl: result.url }
            if (!section.items) return section
            return {
              ...section,
              items: section.items.map((card) =>
                card.id === itemId ? { ...card, imageUrl: result.url } : card,
              ),
            }
          }),
        }))
        setNotice(
          sectionId == null
            ? 'Đã tải logo. Lưu bản nháp để giữ thay đổi.'
            : 'Đã tải ảnh. Bổ sung mô tả ảnh và lưu bản nháp.',
        )
      }
    })
  return {
    page,
    ...history,
    saving,
    saveConflict: dirty && saveFailure?.conflict,
    saveError:
      dirty && (saveFailure?.conflict || saveFailure?.draft === document)
        ? saveFailure.message
        : null,
    library,
    images,
    html: stage === 'review' ? artifact?.html || '' : html,
    previewError: stage === 'review' ? '' : previewError,
    error,
    notice,
    busy,
    dirty,
    stage,
    artifact,
    job,
    releases,
    historyOpen,
    setHistoryOpen,
    save,
    review,
    decide,
    publish,
    unpublish,
    openHistory,
    restore,
    generate,
    apply,
    uploadImage,
    uploadLogo: (file) => uploadImage(file, null),
    setStage,
    reload: () => requestLeave(() => load()),
  }
}

// Read only embedded hotel assets from the inert preview. Keep the source URL
// as the key so a pending preview never paints an old photo on a new block.
export function previewImages(html, draft) {
  const images = new Map()
  const template = document.createElement('template')
  template.innerHTML = html
  function collect(url, img) {
    const src = img?.getAttribute('src')
    if (url && src?.startsWith('data:image/jpeg;base64,')) images.set(url, src)
  }
  collect(draft.brand.logoUrl, template.content.querySelector('.brand-logo'))
  for (const item of draft.sections) {
    if (!item.visible) continue
    // Published markup puts the section photo first, followed by card photos in order.
    const photos = template.content.getElementById(item.id)?.querySelectorAll('img')
    let index = 0
    if (item.imageUrl) collect(item.imageUrl, photos?.[index++])
    for (const card of item.items || []) {
      if (card.imageUrl) collect(card.imageUrl, photos?.[index++])
    }
  }
  return images
}

function postRevision(request, base, page, document) {
  return request(base + '/revisions', {
    method: 'POST',
    body: { expectedVersion: page.version, baseRevisionId: page.workingRevisionId, document },
  })
}
