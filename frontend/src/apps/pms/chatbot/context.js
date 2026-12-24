export function conversationInput(messages, text, locale = 'vi') {
  const context = [...messages, { role: 'user', content: text.trim() }]
    .filter((message) => message.origin !== 'workspace')
    .map(({ role, content, privateData }) => ({
      role,
      content:
        role === 'assistant' && privateData
          ? '[Private hotel data omitted]'
          : content.slice(0, 4000),
    }))
    .slice(-11)
  if (context[0]?.role === 'assistant') context.shift()
  while (context.length > 1 && context.reduce((sum, item) => sum + item.content.length, 0) > 16000)
    context.splice(0, 2)
  const previousRequestId = messages.findLast(
    (message) =>
      message.role === 'assistant' && message.requestId && message.origin !== 'workspace',
  )?.requestId
  return { messages: context, locale, ...(previousRequestId ? { previousRequestId } : {}) }
}

export function embedPath(tenantId) {
  return '/id/chatbot/embed?' + new URLSearchParams({ tenant: tenantId })
}

export function visibleAnswerContent(message) {
  if (message.role !== 'assistant') return message.content
  // Old cached replies can still carry a source line in their text body.
  return message.content
    .split('\n')
    .filter((line) => !/^\s*(?:Nguồn|Source|来源)\s*[:：]/iu.test(line))
    .join('\n')
    .trim()
}

export function answerStatusKey(message) {
  const status = message.status || (message.intent === 'clarify' ? 'need_clarification' : '')
  return (
    {
      need_clarification: 'chatbot.response.needClarification',
      need_data: 'chatbot.response.needData',
      unsupported: 'chatbot.response.unsupported',
    }[status] || 'chatbot.progress.result'
  )
}

export function answerTimestamp(message, timezone) {
  const source = message.sources?.find((item) => item.asOf)
  const asOf = source?.asOf || message.retrievedAt
  if (!asOf || !Number.isFinite(Date.parse(asOf))) return null
  return { asOf, timezone: source?.timezone || message.timezone || timezone }
}
