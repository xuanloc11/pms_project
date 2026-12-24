import { useEffect, useRef, useState } from 'react'
import { Send, RotateCcw } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import { usePms } from '../data/usePms'
import { useI18n } from '../../../shared/i18n/useI18n.js'
import {
  answerStatusKey,
  answerTimestamp,
  conversationInput,
  visibleAnswerContent,
} from './context'
import ThinkingProgress from './ThinkingProgress.jsx'
import { useResponseProgress } from './useResponseProgress.js'
import {
  providerQuestion,
  workspaceAnswer,
  workspaceClarification,
  workspaceQuestionSuggestions,
  workspaceReply,
  workspaceSuggestions,
  writeQuestion,
  normalizeQuestion,
} from './workspaceSearch.js'
import {
  isQuickQuestion,
  formatSnapshotTime,
  quickAnswer,
  quickSuggestions,
  reportSuggestions,
  workspaceReady,
} from './quickAnswers.js'
import './Chatbot.css'

export function ChatConversation({
  request,
  workspaceContext = null,
  workspaceScope = null,
  onRefreshWorkspace,
  responseDelayMs = 12000,
}) {
  const { t, locale } = useI18n()
  const progress = useResponseProgress(responseDelayMs)
  const [settings, setSettings] = useState(null)
  const [configVersion, setConfigVersion] = useState(0)
  const [messages, setMessages] = useState([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [denied, setDenied] = useState(false)
  const [, refreshExpiry] = useState(0)
  const [pending, setPending] = useState(null)
  const [refreshing, setRefreshing] = useState(false)
  const composer = useRef(null)
  const suggestions = [
    ...quickSuggestions(workspaceContext, workspaceScope, t),
    ...workspaceSuggestions(workspaceContext, workspaceScope, t),
  ]
  const localReady = workspaceReady(workspaceContext, workspaceScope) && suggestions.length > 0
  const reportPrompts = [
    ...(settings?.tools?.includes('reservations.details')
      ? [{ key: 'currentStays', text: t('chatbot.prompt.currentStays') }]
      : []),
    ...reportSuggestions(workspaceContext, workspaceScope, t),
  ]
  const mounted = useRef(true),
    inFlight = useRef(false),
    bottom = useRef(null)
  useEffect(() => {
    const delay = Date.parse(workspaceContext?.expiresAt) - Date.now()
    if (!Number.isFinite(delay) || delay <= 0 || delay > 330000) return
    const timer = setTimeout(() => refreshExpiry((value) => value + 1), delay + 1)
    return () => clearTimeout(timer)
  }, [workspaceContext?.expiresAt])
  useEffect(() => {
    mounted.current = true
    const abort = new AbortController()
    request('/chatbot/config', { signal: abort.signal, quiet: true })
      .then((result) => {
        if (!abort.signal.aborted) {
          setSettings(result)
          setDenied(false)
        }
      })
      .catch((e) => {
        if (!abort.signal.aborted) {
          setDenied([401, 403].includes(e.status))
          setError(e.message)
        }
      })
    return () => {
      mounted.current = false
      abort.abort()
    }
  }, [request, configVersion])
  useEffect(() => {
    if (messages.length || busy) bottom.current?.scrollIntoView({ block: 'nearest' })
  }, [messages, busy])
  async function deliver(intent) {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    progress.start()
    setError('')
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), 30000)
    try {
      const result = await request('/chatbot/messages', {
        method: 'POST',
        signal: controller.signal,
        body: intent.payload,
        intent: intent.key,
        quiet: true,
      })
      if (mounted.current) {
        clearTimeout(timer)
        const reply = { ...result.reply, requestId: result.requestId }
        if (
          reply.status === 'need_clarification' ||
          reply.intent === 'clarify' ||
          (reply.intent === 'documentation' && !reply.sources?.length)
        ) {
          reply.suggestedQuestions = reply.suggestedQuestions?.length
            ? reply.suggestedQuestions
            : workspaceQuestionSuggestions(
                intent.payload.messages.at(-1).content,
                workspaceContext,
                workspaceScope,
                t,
              )
        }
        await progress.wait()
        if (!mounted.current) return
        setMessages((previous) => [...previous, reply])
        setPending(null)
      }
    } catch (e) {
      if (!mounted.current) return
      setDenied([401, 403].includes(e.status))
      setError(controller.signal.aborted ? t('chatbot.timeout') : e.message)
      // Only keep the same request for an uncertain transport result or a running job.
      const rejected =
        [400, 401, 403, 404, 413, 422, 429].includes(e.status) ||
        (e.status === 409 &&
          !['chatbot_in_progress', 'chatbot_outcome_unknown'].includes(e.code)) ||
        [
          'chatbot_disabled',
          'chatbot_unconfigured',
          'chatbot_provider_failed',
          'chatbot_invalid_plan',
          'chatbot_source_unverified',
          'chatbot_tool_failed',
        ].includes(e.code)
      if (rejected) {
        setPending(null)
        setMessages((previous) => previous.slice(0, -1))
        setText(intent.payload.messages.at(-1).content)
      }
    } finally {
      clearTimeout(timer)
      inFlight.current = false
      if (mounted.current) setBusy(false)
      progress.stop()
    }
  }
  async function publishLocal(answer, question, origin = 'workspace') {
    if (inFlight.current) return
    inFlight.current = true
    setBusy(true)
    setError('')
    progress.start()
    setMessages((previous) => [...previous, { role: 'user', content: question.trim(), origin }])
    setText('')
    try {
      await progress.wait()
      if (mounted.current) setMessages((previous) => [...previous, answer])
    } finally {
      inFlight.current = false
      if (mounted.current) setBusy(false)
      progress.stop()
    }
  }
  async function submitQuestion(text, local = false) {
    if (inFlight.current || refreshing || pending || !text.trim()) return
    const ready = workspaceReady(workspaceContext, workspaceScope)
    // Slot replies ("Tháng trước", "VND") must reach the conversation engine.
    const lastReply = messages.filter((message) => message.role === 'assistant').at(-1)
    const question = normalizeQuestion(text)
    // Free-form input always reaches the semantic planner when AI is available.
    // Only an explicitly selected workspace shortcut uses the local search path.
    if (settings?.available && !local) {
      const intent = {
        key: crypto.randomUUID(),
        payload: conversationInput(messages, text, locale),
      }
      setMessages((previous) => [...previous, { role: 'user', content: text.trim() }])
      setText('')
      setPending(intent)
      deliver(intent)
      return
    }
    if (
      !settings?.available &&
      settings?.calendarAvailable &&
      (/(?:thang|month)\s*\d|\d\s*月/.test(question) || lastReply?.origin === 'calendar')
    ) {
      inFlight.current = true
      setBusy(true)
      progress.start()
      setError('')
      const controller = new AbortController()
      const timer = setTimeout(() => controller.abort(), 10000)
      try {
        const result = await request('/chatbot/context', {
          method: 'POST',
          signal: controller.signal,
          readOnly: true,
          quiet: true,
          body: conversationInput(messages, text, locale),
        })
        if (!mounted.current) return
        if (result.handled) {
          clearTimeout(timer)
          setMessages((previous) => [...previous, { role: 'user', content: text.trim() }])
          setText('')
          await progress.wait()
          if (mounted.current) setMessages((previous) => [...previous, result.reply])
          return
        }
      } catch (e) {
        if (mounted.current) {
          setDenied([401, 403].includes(e.status))
          setError(controller.signal.aborted ? t('chatbot.timeout') : e.message)
        }
        return
      } finally {
        clearTimeout(timer)
        inFlight.current = false
        if (mounted.current) setBusy(false)
        progress.stop()
      }
    }
    const answer =
      ready && writeQuestion(text)
        ? workspaceReply(t('chatbot.readOnly'), workspaceContext)
        : !providerQuestion(text) &&
          (quickAnswer(text, workspaceContext, workspaceScope, t) ||
            workspaceAnswer(text, workspaceContext, workspaceScope, t) ||
            (ready && workspaceClarification(text, workspaceContext, workspaceScope, t)))
    if (answer) {
      publishLocal(answer, text)
      return
    }
    if (!ready && (isQuickQuestion(text, t) || (workspaceContext && !providerQuestion(text)))) {
      setError(t('chatbot.workspaceStale'))
      return
    }
    if (!settings?.available) {
      if (ready) {
        publishLocal(workspaceClarification(text, workspaceContext, workspaceScope, t), text)
      } else setError(t('chatbot.quickUnavailable'))
      return
    }
    const intent = { key: crypto.randomUUID(), payload: conversationInput(messages, text, locale) }
    setMessages((previous) => [...previous, { role: 'user', content: text.trim() }])
    setText('')
    setPending(intent)
    deliver(intent)
  }
  function send(event) {
    event.preventDefault()
    submitQuestion(text)
  }
  function choose(prompt, local = false) {
    if (inFlight.current || refreshing || pending) return
    setText(prompt)
    setError('')
    submitQuestion(prompt, local)
    composer.current?.focus()
  }
  async function refreshData() {
    if (inFlight.current || refreshing || !onRefreshWorkspace) return
    setRefreshing(true)
    setError('')
    try {
      if ((await onRefreshWorkspace()) === false) setError(t('chatbot.refreshFailed'))
    } catch (e) {
      setError(e.message)
    } finally {
      setRefreshing(false)
    }
  }
  function reset() {
    if (inFlight.current) return
    setMessages([])
    setPending(null)
    setText('')
    setError('')
    setSettings(null)
    setConfigVersion((value) => value + 1)
  }
  return (
    <section className="pms-chat-embed" aria-label={t('chatbot.frameTitle')}>
      <header className="pms-chat-embed-toolbar">
        <span>{t('chatbot.poweredBy')}</span>
        <button
          type="button"
          disabled={busy}
          onClick={reset}
          aria-label={t('chatbot.newConversation')}
        >
          <RotateCcw size={15} aria-hidden="true" />
          {t('chatbot.newConversation')}
        </button>
      </header>
      {settings?.available && settings?.plannerVersion && (
        <p className="pms-chat-status">{t('chatbot.semanticPrivacy')}</p>
      )}
      <div
        className="pms-chat-messages"
        role="log"
        aria-live="polite"
        aria-relevant="additions text"
        aria-label={t('chatbot.messages')}
      >
        {!messages.length && <p className="pms-chat-welcome">{t('chatbot.welcome')}</p>}
        {(suggestions.length > 0 || reportPrompts.length > 0) && (
          <details className="pms-chat-suggestions" open={!messages.length}>
            <summary>{t('chatbot.suggestions')}</summary>
            {suggestions.length > 0 && (
              <div role="group" aria-label={t('chatbot.quickGroup')}>
                <h3>{t('chatbot.quickGroup')}</h3>
                {suggestions.map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    disabled={busy || refreshing || Boolean(pending)}
                    onClick={() => choose(item.text, true)}
                  >
                    {item.text}
                  </button>
                ))}
              </div>
            )}
            {reportPrompts.length > 0 && (
              <div role="group" aria-label={t('chatbot.reportGroup')}>
                <h3>{t('chatbot.reportGroup')}</h3>
                {reportPrompts.map((item) => (
                  <button
                    key={item.key}
                    type="button"
                    disabled={busy || refreshing || Boolean(pending) || !settings?.available}
                    onClick={() => choose(item.text)}
                  >
                    {item.text}
                  </button>
                ))}
              </div>
            )}
          </details>
        )}
        {workspaceContext && (
          <div className="pms-chat-snapshot">
            <p>{t(localReady ? 'chatbot.workspaceReady' : 'chatbot.workspaceStale')}</p>
            {onRefreshWorkspace && (
              <button
                type="button"
                disabled={busy || refreshing || Boolean(pending)}
                onClick={refreshData}
              >
                {t('chatbot.refreshWorkspace')}
              </button>
            )}
          </div>
        )}
        {messages.map((message, index) => {
          const timestamp =
            message.role === 'assistant' && answerTimestamp(message, workspaceContext?.timezone)
          return (
            <article className={`pms-chat-message is-${message.role}`} key={index}>
              <span>
                {message.role === 'user'
                  ? t('chatbot.you')
                  : `${t('chatbot.title')} · ${t(answerStatusKey(message))}`}
              </span>
              <pre>{visibleAnswerContent(message)}</pre>
              {timestamp && (
                <p className="pms-chat-source">
                  {t('chatbot.workspaceSource', {
                    asOf: formatSnapshotTime(timestamp, locale),
                  })}
                </p>
              )}
              {message.suggestedQuestions?.length > 0 && (
                <div
                  className="pms-chat-rephrases"
                  role="group"
                  aria-label={t('chatbot.rephraseQuestions')}
                >
                  {message.suggestedQuestions.map((question) => (
                    <button
                      type="button"
                      key={question}
                      disabled={busy || refreshing || Boolean(pending)}
                      onClick={() => choose(question)}
                    >
                      {question}
                    </button>
                  ))}
                </div>
              )}
            </article>
          )
        })}
        {busy && <ThinkingProgress />}
        <div ref={bottom} />
      </div>
      {error && (
        <div className="pms-chat-error" role="alert">
          <p>{error}</p>
          {!denied && reportPrompts.length > 0 && (
            <a href="/id/reports" target="_top">
              {t('chatbot.openReports')}
            </a>
          )}
          {pending ? (
            <button type="button" disabled={busy} onClick={() => deliver(pending)}>
              {t('chatbot.checkAgain')}
            </button>
          ) : (
            !settings && (
              <button
                type="button"
                onClick={() => {
                  setError('')
                  setConfigVersion((value) => value + 1)
                }}
              >
                {t('chatbot.checkAgain')}
              </button>
            )
          )}
        </div>
      )}
      {settings && !settings.available && (
        <p className="pms-chat-status" role="status">
          {t(
            localReady
              ? 'chatbot.localOnly'
              : settings.state
                ? `chatbot.state.${settings.state}`
                : 'chatbot.unavailable',
          )}
        </p>
      )}
      <form className="pms-chat-composer" onSubmit={send}>
        <label htmlFor="chatbot-message">{t('chatbot.input')}</label>
        <textarea
          id="chatbot-message"
          ref={composer}
          value={text}
          onChange={(event) => setText(event.target.value)}
          maxLength={4000}
          disabled={
            busy ||
            refreshing ||
            Boolean(pending) ||
            (!settings?.available && !settings?.calendarAvailable && !localReady)
          }
          placeholder={t('chatbot.placeholder')}
        />
        <button
          type="submit"
          disabled={
            busy ||
            refreshing ||
            Boolean(pending) ||
            !text.trim() ||
            (!settings?.available && !settings?.calendarAvailable && !localReady)
          }
        >
          <Send size={16} aria-hidden="true" />
          {t('chatbot.send')}
        </button>
      </form>
    </section>
  )
}

export default function ChatbotEmbed() {
  const { t } = useI18n()
  const [params] = useSearchParams()
  const target = params.get('tenant')
  const {
    user,
    tenantId,
    selectTenant,
    requestTenant,
    authGeneration,
    role,
    chatbotWorkspace,
    workspaceLoading,
    workspaceSyncError,
    writeReceipt,
    pendingRequests,
    refreshWorkspace,
  } = usePms()
  const allowed = user?.memberships?.some((m) => m.tenantId === target && m.active !== false)
  const [selectionError, setSelectionError] = useState('')
  useEffect(() => {
    if (!allowed || tenantId === target) return
    let current = true
    Promise.resolve(selectTenant(target)).catch((error) => {
      if (current) setSelectionError(error.message)
    })
    return () => {
      current = false
    }
  }, [target, tenantId, allowed, selectTenant])
  if (!allowed)
    return (
      <p className="pms-chat-status" role="alert">
        {t('chatbot.tenantDenied')}
      </p>
    )
  if (selectionError)
    return (
      <p className="pms-chat-status" role="alert">
        {selectionError}
      </p>
    )
  if (tenantId !== target)
    return (
      <p className="pms-chat-status" role="status">
        {t('common.loading')}
      </p>
    )
  return (
    <ChatConversation
      key={`${target}:${user?.id}:${role}:${authGeneration}:${chatbotWorkspace?.accessVersion || ''}`}
      request={requestTenant}
      workspaceContext={chatbotWorkspace}
      workspaceScope={{
        tenantId: target,
        actorId: user?.id,
        role,
        blocked: Boolean(
          workspaceLoading ||
          workspaceSyncError ||
          pendingRequests?.writes ||
          (writeReceipt && !writeReceipt.synchronized),
        ),
      }}
      onRefreshWorkspace={refreshWorkspace}
    />
  )
}
