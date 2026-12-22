import { useCallback, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { createMemoryRouter, Outlet, RouterProvider } from 'react-router-dom'
import { PmsContext } from '../../src/apps/pms/data/usePms'
import { ChatConversation } from '../../src/apps/pms/chatbot/ChatbotEmbed'
import LanguageSwitcher from '../../src/shared/i18n/LanguageSwitcher.jsx'
import AdminAISettings from '../../src/apps/manager/ai/pages/AdminAISettings'
import AdminMetrics from '../../src/apps/manager/ai/pages/AdminMetrics'
import MarketingPages from '../../src/apps/pms/marketing/pages/MarketingPages'
import MarketingBuilder from '../../src/apps/pms/marketing/pages/MarketingBuilder'
import MarketingBrand from '../../src/apps/pms/marketing/pages/MarketingBrand'
import { DraftGuardProvider } from '../../src/shared/drafts/DraftGuardProvider'
import { setLocale } from '../../src/shared/i18n/store'
import './harness.css'

setLocale('vi')
const mode = new URLSearchParams(location.search).get('view') || 'builder'
await fetch('/__test__/identity', {
  method: 'POST',
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify({ actor: ['ai-settings', 'metrics'].includes(mode) ? 'system' : 'owner-a' }),
})

function Host() {
  const [tenantId, setTenantId] = useState('hotel-a')
  const [workspace, setWorkspace] = useState(null)
  const request = useCallback(
    async (path, options = {}) => {
      const result = await fetch(
        path.startsWith('/api/') ? path : `/api/tenants/${tenantId}${path}`,
        {
          method: options.method || 'GET',
          signal: options.signal,
          headers: {
            'Content-Type': 'application/json',
            'X-CSRF-Token': 'csrf',
            ...(options.intent ? { 'Idempotency-Key': options.intent } : {}),
          },
          body: options.body === undefined ? undefined : JSON.stringify(options.body),
        },
      )
      const value = await result.json()
      if (!result.ok)
        throw Object.assign(new Error(value.error?.message || 'Request failed'), {
          status: result.status,
          code: value.error?.code,
          details: value.error?.details,
        })
      return value
    },
    [tenantId],
  )
  const marketingRequest = useCallback(
    (path, options) => request('/marketing' + path, options),
    [request],
  )
  const refreshWorkspace = useCallback(async () => {
    const data = await request('/workspace')
    setWorkspace(data.chatbotWorkspace)
    return true
  }, [request])
  useEffect(() => {
    if (mode !== 'chat-workspace') return
    let current = true
    request('/workspace').then((data) => {
      if (current) setWorkspace(data.chatbotWorkspace)
    })
    return () => {
      current = false
    }
  }, [request])
  const value = {
    tenantId,
    tenant: { id: tenantId, name: tenantId === 'hotel-a' ? 'Hotel A' : 'Hotel B' },
    authGeneration: 1,
    marketingRequest,
    requestTenant: request,
    requestSystem: request,
    user: {
      id: ['ai-settings', 'metrics'].includes(mode) ? 'system' : 'owner-a',
      globalRole: ['ai-settings', 'metrics'].includes(mode) ? 'SUPER_ADMIN' : 'USER',
    },
    access: () => ({ allowed: true }),
  }
  return (
    <PmsContext.Provider value={value}>
      <nav className="fixture-controls">
        <LanguageSwitcher compact />
        <span>Môi trường SQLite / AI giả lập</span>
        <button onClick={() => setTenantId(tenantId === 'hotel-a' ? 'hotel-b' : 'hotel-a')}>
          Đổi khách sạn
        </button>
        <span data-testid="tenant">{tenantId}</span>
      </nav>
      {mode === 'chat' || mode === 'chat-workspace' ? (
        <ChatConversation
          key={tenantId}
          responseDelayMs={new URLSearchParams(window.location.search).has('thinking') ? 12000 : 0}
          request={request}
          workspaceContext={workspace}
          workspaceScope={{ tenantId, actorId: 'owner-a', role: 'HOTEL_OWNER' }}
          onRefreshWorkspace={mode === 'chat-workspace' ? refreshWorkspace : undefined}
        />
      ) : mode === 'ai-settings' ? (
        <AdminAISettings key={tenantId} />
      ) : mode === 'metrics' ? (
        <AdminMetrics />
      ) : (
        <Outlet />
      )}
    </PmsContext.Provider>
  )
}

const router = createMemoryRouter(
  [
    {
      element: (
        <DraftGuardProvider>
          <Host />
        </DraftGuardProvider>
      ),
      children: [
        { path: '/id/marketing/pages', element: <MarketingPages /> },
        { path: '/id/marketing/pages/:pageId/edit', element: <MarketingBuilder /> },
        { path: '/id/marketing/brand', element: <MarketingBrand /> },
      ],
    },
  ],
  { initialEntries: ['/id/marketing/pages'] },
)
createRoot(document.getElementById('root')).render(<RouterProvider router={router} />)
