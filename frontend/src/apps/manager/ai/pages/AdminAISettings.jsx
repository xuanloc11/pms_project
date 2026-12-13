import { useEffect, useRef, useState } from 'react'
import { usePms } from '../../../pms/data/usePms'
import { useI18n } from '../../../../shared/i18n/useI18n.js'
import './AdminAISettings.css'

export default function AdminAISettings() {
  const { user } = usePms()
  const { t } = useI18n()
  const [provider, setProvider] = useState('chatbot')
  if (user?.globalRole !== 'SUPER_ADMIN') return <p role="alert">{t('chatbot.adminOnly')}</p>
  return (
    <>
      <div className="manager-ai-tabs" role="tablist" aria-label={t('ai.services')}>
        {['chatbot', 'marketing'].map((item) => (
          <button
            type="button"
            role="tab"
            key={item}
            aria-selected={provider === item}
            onClick={() => setProvider(item)}
          >
            {t(`ai.${item}`)}
          </button>
        ))}
      </div>
      <SettingsForm key={`${user.id}:${provider}`} provider={provider} />
    </>
  )
}

function SettingsForm({ provider }) {
  const { requestSystem } = usePms()
  const { t } = useI18n()
  const [config, setConfig] = useState(null)
  const [apiKey, setApiKey] = useState('')
  const [clearKey, setClearKey] = useState(false)
  const [useChatbotKey, setUseChatbotKey] = useState(false)
  const endpoint = '/api/admin/ai/' + provider
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [reload, setReload] = useState(0)
  const saving = useRef(false)
  useEffect(() => {
    const abort = new AbortController()
    requestSystem(endpoint, { signal: abort.signal })
      .then((data) => {
        if (!abort.signal.aborted) setConfig(data)
      })
      .catch((e) => {
        if (!abort.signal.aborted) setError(e.message)
      })
    return () => abort.abort()
  }, [requestSystem, reload, endpoint])
  async function save(event) {
    event.preventDefault()
    if (saving.current || !config) return
    saving.current = true
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const result = await requestSystem(endpoint, {
        method: 'PUT',
        body: {
          enabled: config.enabled,
          model: config.model,
          dailyLimit: Number(config.dailyLimit),
          version: config.version,
          apiKey,
          clearApiKey: clearKey,
          ...(provider === 'marketing' ? { useChatbotKey } : {}),
        },
      })
      setConfig(result)
      setApiKey('')
      setClearKey(false)
      setUseChatbotKey(false)
      setNotice(t(provider === 'chatbot' ? 'chatbot.settingsSaved' : 'ai.marketingSaved'))
    } catch (e) {
      setError(e.message)
    } finally {
      saving.current = false
      setBusy(false)
    }
  }
  return (
    <section className="manager-ai-settings" aria-labelledby="ai-settings-title">
      <h1 id="ai-settings-title">
        {t(provider === 'chatbot' ? 'chatbot.settingsTitle' : 'ai.marketingTitle')}
      </h1>
      <p>{t(provider === 'chatbot' ? 'chatbot.adminDescription' : 'ai.marketingDescription')}</p>
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      <button
        type="button"
        disabled={busy}
        onClick={() => {
          setError('')
          setApiKey('')
          setClearKey(false)
          setUseChatbotKey(false)
          setConfig(null)
          setReload((v) => v + 1)
        }}
      >
        {t('chatbot.reloadSettings')}
      </button>
      {config && (
        <form onSubmit={save}>
          {!config.storageReady && <p role="alert">{t('chatbot.storageSetup')}</p>}
          {config.storageError && <p role="alert">{t('chatbot.storageError')}</p>}
          {!config.serverEnabled && (
            <p role="status">
              {t(provider === 'chatbot' ? 'chatbot.state.server_disabled' : 'ai.marketingDisabled')}
            </p>
          )}
          <label>
            <input
              type="checkbox"
              checked={config.enabled}
              disabled={busy}
              onChange={(e) => setConfig({ ...config, enabled: e.target.checked })}
            />
            {t(provider === 'chatbot' ? 'chatbot.globalSwitch' : 'ai.marketingSwitch')}
          </label>
          <label>
            {t('chatbot.modelLabel')}
            <input
              name="model"
              value={config.model}
              maxLength={120}
              required={config.enabled}
              disabled={busy}
              onChange={(e) => setConfig({ ...config, model: e.target.value })}
            />
          </label>
          <label>
            {t('chatbot.apiKey')}
            <input
              name="apiKey"
              type="password"
              autoComplete="new-password"
              value={apiKey}
              maxLength={1024}
              disabled={busy || clearKey || useChatbotKey}
              onChange={(e) => setApiKey(e.target.value)}
            />
          </label>
          <p>{t(config.apiKeyConfigured ? 'chatbot.keyPresent' : 'chatbot.keyMissing')}</p>
          {provider === 'marketing' && (
            <label>
              <input
                type="checkbox"
                checked={useChatbotKey}
                disabled={busy || clearKey}
                onChange={(e) => {
                  setUseChatbotKey(e.target.checked)
                  setApiKey('')
                }}
              />
              {t('ai.reuseChatbotKey')}
            </label>
          )}
          <label>
            <input
              type="checkbox"
              checked={clearKey}
              disabled={busy}
              onChange={(e) => {
                setClearKey(e.target.checked)
                setApiKey('')
                setUseChatbotKey(false)
              }}
            />
            {t('chatbot.clearKey')}
          </label>
          <label>
            {t('chatbot.dailyLimit')}
            <input
              name="dailyLimit"
              type="number"
              min={1}
              max={1000}
              required
              value={config.dailyLimit}
              disabled={busy}
              onChange={(e) => setConfig({ ...config, dailyLimit: e.target.value })}
            />
          </label>
          <p>{t('chatbot.saveHint')}</p>
          <button type="submit" disabled={busy || !config.storageReady}>
            {t(provider === 'chatbot' ? 'chatbot.saveSettings' : 'ai.saveMarketing')}
          </button>
        </form>
      )}
    </section>
  )
}
