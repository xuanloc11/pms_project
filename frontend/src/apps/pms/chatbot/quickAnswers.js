const metrics = [
  'roomsTotal',
  'roomsBookableTonight',
  'roomsDirty',
  'roomsClean',
  'roomsInspection',
  'roomsMaintenance',
  'bookingsInHouse',
  'arrivalsToday',
  'departuresToday',
]
const normalize = (value) =>
  value
    .trim()
    .toLowerCase()
    .replaceAll('đ', 'd')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '')
    .replace(/[?!.]+$/u, '')
    .replace(/\s+/gu, ' ')
    .trim()
const aliases = {
  roomsTotal: ['co bao nhieu phong', 'tong so phong'],
  roomsBookableTonight: ['toi nay con bao nhieu phong co the dat', 'phong trong toi nay'],
  roomsDirty: ['co bao nhieu phong ban', 'bao nhieu phong ban', 'phong ban can don'],
  roomsClean: ['co bao nhieu phong sach', 'bao nhieu phong sach'],
  roomsInspection: ['co bao nhieu phong can kiem tra'],
  roomsMaintenance: ['co bao nhieu phong bao tri'],
  bookingsInHouse: ['co bao nhieu booking dang luu tru', 'bao nhieu booking dang o'],
  arrivalsToday: ['hom nay co bao nhieu booking du kien nhan phong'],
  departuresToday: ['hom nay co bao nhieu booking den ngay tra phong'],
}

function countMetric(text) {
  const question = normalize(text)
  if (!/bao nhieu|tong so|so luong|co may|how many|多少/.test(question)) return null
  const words = new Set(
    'khach san cua toi cho biet hien tai dang co bao nhieu tong so luong may phong ban sach can kiem tra bao tri trong toi nay the dat booking du kien nhan tra hom luu tru o how many rooms are dirty clean inspection maintenance available in house'.split(
      ' ',
    ),
  )
  if (!question.split(' ').every((word) => words.has(word))) return null
  if (/tang|khu |phong\s+\d+|room\s+\d+|floor|ngay mai|\d{4}-\d{2}-\d{2}/.test(question))
    return null
  if (/loai phong|hang phong|dich vu|(?:so|nhieu|may) khach\b|room types|services/.test(question))
    return null
  if (/booking|dat phong|luu tru/.test(question)) {
    if (/nhan phong|khach den/.test(question)) return 'arrivalsToday'
    if (/tra phong|khach di/.test(question)) return 'departuresToday'
    if (/dang o|dang luu tru|in house/.test(question)) return 'bookingsInHouse'
    return null
  }
  if (!/phong|room/.test(question)) return null
  // Combining availability with a room condition needs individual records.
  const availability = /trong|co the dat|available/.test(question)
  if (
    availability &&
    /bao tri|maintenance|kiem tra|inspection|\bban\b|dirty|\bsach\b|clean/.test(question)
  )
    return null
  if (/bao tri|maintenance/.test(question)) return 'roomsMaintenance'
  if (/kiem tra|inspection/.test(question)) return 'roomsInspection'
  if (/\bban\b|dirty/.test(question)) return 'roomsDirty'
  if (/\bsach\b|clean/.test(question.replace(/danh sach/g, ''))) return 'roomsClean'
  if (availability) return 'roomsBookableTonight'
  return 'roomsTotal'
}

export function workspaceReady(context, scope, now = Date.now()) {
  if (!context || context.version !== 1 || !scope || scope.blocked) return false
  const asOf = Date.parse(context.asOf),
    expires = Date.parse(context.expiresAt)
  return (
    context.tenantId === scope.tenantId &&
    context.actorId === scope.actorId &&
    context.role === scope.role &&
    Number.isFinite(asOf) &&
    Number.isFinite(expires) &&
    asOf <= now + 30000 &&
    expires > now &&
    expires - asOf <= 300000 &&
    expires > asOf
  )
}

export function quickSuggestions(context, scope, t, now = Date.now()) {
  if (!workspaceReady(context, scope, now)) return []
  return metrics
    .filter((key) => Number.isSafeInteger(context.metrics?.[key]) && context.metrics[key] >= 0)
    .map((key) => ({ key, text: t(`chatbot.prompt.${key}`) }))
}

export function quickAnswer(text, context, scope, t, now = Date.now()) {
  const question = normalize(text)
  const match = quickSuggestions(context, scope, t, now).find(
    ({ key, text: prompt }) =>
      question === normalize(prompt) ||
      aliases[key]?.includes(question) ||
      key === countMetric(text),
  )
  if (!match) return null
  const count = context.metrics[match.key]
  return {
    role: 'assistant',
    origin: 'workspace',
    content: t(`chatbot.answer.${match.key}`, { count }),
    sources: [
      {
        source: context.source,
        asOf: context.asOf,
        businessDate: context.businessDate,
        timezone: context.timezone,
      },
    ],
  }
}

export function isQuickQuestion(text, t) {
  const question = normalize(text)
  return (
    Boolean(countMetric(text)) ||
    metrics.some(
      (key) =>
        question === normalize(t(`chatbot.prompt.${key}`)) || aliases[key]?.includes(question),
    )
  )
}

export function formatSnapshotTime(source, locale = 'vi') {
  try {
    return new Intl.DateTimeFormat(locale === 'vi' ? 'vi-VN' : locale, {
      dateStyle: 'short',
      timeStyle: 'medium',
      timeZone: source.timezone,
    }).format(new Date(source.asOf))
  } catch {
    return source.asOf
  }
}

export function reportSuggestions(context, scope, t, now = Date.now()) {
  if (!workspaceReady(context, scope, now) || !context.reportPeriod) return []
  const { start, end, currency } = context.reportPeriod
  if (
    !/^\d{4}-\d{2}-\d{2}$/.test(start) ||
    !/^\d{4}-\d{2}-\d{2}$/.test(end) ||
    !/^[A-Z]{3}$/.test(currency)
  )
    return []
  return ['revenue', 'payments', 'occupancy'].map((key) => ({
    key,
    text: t(`chatbot.prompt.${key}`, { start, end, currency }),
  }))
}
